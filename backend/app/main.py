"""Yatra-Vani FastAPI backend: GTFS + Live AMTS GTFS-RT + Zero-Key Local Voice ASR."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .asr import LocalWhisperASR, transcribe_with_groq

load_dotenv()
from .gtfs_loader import GTFSStore
from .gtfs_rt import LiveTransitPoller
from .llm_nlu import nlu_status, parse_with_nlu_provider
from .responses import (
    format_missing_slot_reply,
    format_no_results_reply,
    format_results_reply,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("yatra_vani.api")

DATA_DIR = Path(os.getenv("GTFS_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data" / "gtfs")))

gtfs_store = GTFSStore(data_dir=DATA_DIR)
live_poller = LiveTransitPoller(ttl_seconds=15)
local_asr = LocalWhisperASR()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Yatra-Vani backend (GTFS_DATA_DIR=%s)...", DATA_DIR)
    gtfs_store.ensure_initialized()
    live_poller.refresh_if_needed(force=True)
    yield


app = FastAPI(title="Yatra-Vani API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    text: str
    lang: str = "hi"  # "hi", "gu", "en"
    prev_origin: Optional[str] = None
    prev_destination: Optional[str] = None
    carry_over: bool = False
    feed_override: Optional[str] = None  # "ahmedabad" or "gsrtc"
    nlu_provider: str = "deterministic"  # "deterministic", "ollama", "groq"


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "requires_api_key": False,
        "gtfs": gtfs_store.stats() if gtfs_store.ready else {},
        "live_amts": live_poller.get_status(),
        "asr": local_asr.status(),
        "nlu": nlu_status(),
    }


@app.get("/api/live/status")
def live_status():
    return live_poller.get_status()


@app.get("/api/stops/suggest")
def suggest_stops(feed: str = "ahmedabad", q: str = "", limit: int = 6):
    if feed not in ("ahmedabad", "gsrtc"):
        raise HTTPException(status_code=400, detail="feed must be 'ahmedabad' or 'gsrtc'")
    matches = gtfs_store.find_stops(feed, q, limit=limit)
    return {
        "feed": feed,
        "results": [
            {"stop_id": s.stop_id, "stop_name": s.stop_name, "lat": s.lat, "lon": s.lon, "score": round(sc, 1)}
            for s, sc in matches
        ],
    }


@app.post("/api/voice/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    lang: Optional[str] = Form(default=None),
    engine: str = Form(default="local-base"),
):
    audio_bytes = await file.read()
    if len(audio_bytes) < 500:
        raise HTTPException(status_code=400, detail="Audio recording too short.")
    suffix = Path(file.filename or "audio.webm").suffix or ".webm"
    try:
        if engine in ("whisper-large-v3", "whisper-large-v3-turbo"):
            text, detected_lang = transcribe_with_groq(
                audio_bytes,
                filename=file.filename or f"audio{suffix}",
                model=engine,
                lang=lang,
            )
            used_engine = f"groq:{engine}"
        else:
            text, detected_lang = local_asr.transcribe_bytes(audio_bytes, suffix=suffix, lang=lang)
            used_engine = "faster-whisper-local"
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("ASR failed")
        raise HTTPException(status_code=500, detail=f"ASR error: {exc}") from exc
    return {"transcript": text, "language": detected_lang, "engine": used_engine}


@app.post("/api/query")
def query_transit(req: QueryRequest):
    lang = req.lang if req.lang in ("hi", "gu", "en") else "hi"
    parsed, used_nlu = parse_with_nlu_provider(
        req.text,
        provider=req.nlu_provider,
        prev_origin=req.prev_origin,
        prev_destination=req.prev_destination,
        carry_over=req.carry_over,
    )

    if parsed.missing_slots:
        reply = format_missing_slot_reply(parsed.missing_slots, lang, parsed.origin, parsed.destination)
        return {
            "status": "needs_info",
            "parsed": parsed.__dict__,
            "reply_text": reply,
            "feed": parsed.mode_hint,
            "origin_stop": None,
            "dest_stop": None,
            "trips": [],
            "live_vehicles": [],
        }

    feed = req.feed_override if req.feed_override in ("ahmedabad", "gsrtc") else parsed.mode_hint
    if feed == "auto":
        feed = "ahmedabad"

    origin_matches = gtfs_store.find_stops(feed, parsed.origin or "", limit=10)
    dest_matches = gtfs_store.find_stops(feed, parsed.destination or "", limit=10)

    # Auto-switch between ahmedabad and gsrtc if one feed has no stop match
    if (not origin_matches or not dest_matches) and not req.feed_override:
        alt_feed = "gsrtc" if feed == "ahmedabad" else "ahmedabad"
        alt_o = gtfs_store.find_stops(alt_feed, parsed.origin or "", limit=10)
        alt_d = gtfs_store.find_stops(alt_feed, parsed.destination or "", limit=10)
        if alt_o and alt_d:
            feed = alt_feed
            origin_matches, dest_matches = alt_o, alt_d

    if not origin_matches or not dest_matches:
        reply = format_no_results_reply(parsed.origin or "", parsed.destination or "", feed, lang)
        return {
            "status": "no_stop_match",
            "parsed": parsed.__dict__,
            "reply_text": reply,
            "feed": feed,
            "origin_stop": None,
            "dest_stop": None,
            "trips": [],
            "live_vehicles": [],
        }

    o_ids = [s.stop_id for s, _ in origin_matches]
    d_ids = [s.stop_id for s, _ in dest_matches]

    trips = gtfs_store.find_direct_trips(
        feed=feed,
        origin_stop_ids=o_ids,
        dest_stop_ids=d_ids,
        after_time=parsed.after_time,
        before_time=parsed.before_time,
        limit=60,
    )

    # If no trips left later today, show earliest trips from tomorrow morning
    showing_next_day = False
    if not trips and parsed.after_time:
        trips = gtfs_store.find_direct_trips(
            feed=feed,
            origin_stop_ids=o_ids,
            dest_stop_ids=d_ids,
            limit=60,
        )
        showing_next_day = bool(trips)

    primary_origin = origin_matches[0][0]
    primary_dest = dest_matches[0][0]

    live_vehicles = []
    if feed == "ahmedabad" and trips:
        route_ids = list({t["route_id"] for t in trips})
        live_vehicles = live_poller.get_vehicles_for_routes(
            route_ids=route_ids,
            origin_lat=primary_origin.lat,
            origin_lon=primary_origin.lon,
        )
        route_meta = gtfs_store.get_route_meta("ahmedabad", route_ids)
        for v in live_vehicles:
            meta = route_meta.get(v["route_id"], {})
            v["route_short_name"] = meta.get("route_short_name", v["route_id"])
            v["route_long_name"] = meta.get("route_long_name", "")
            v["agency_id"] = meta.get("agency_id", "AMTS")

    if not trips:
        reply = format_no_results_reply(primary_origin.stop_name, primary_dest.stop_name, feed, lang)
        status = "no_trips"
    else:
        status = "ok"
        first_trip = trips[0]
        live_eta = live_vehicles[0]["eta_min"] if live_vehicles else None
        first_route = (
            live_vehicles[0].get("route_short_name")
            if live_vehicles
            else (first_trip.get("route_short_name") or first_trip.get("route_id"))
        )
        reply = format_results_reply(
            origin=primary_origin.stop_name,
            destination=primary_dest.stop_name,
            feed=feed,
            lang=lang,
            trips_count=len(trips),
            first_dep=first_trip["departure_time"],
            first_route=first_route,
            live_eta_min=live_eta,
            live_count=len(live_vehicles),
        )
        if showing_next_day and lang == "en":
            reply += " (Showing tomorrow's earliest departures.)"

    return {
        "status": status,
        "nlu_used": used_nlu,
        "parsed": parsed.__dict__,
        "reply_text": reply,
        "feed": feed,
        "showing_next_day": showing_next_day,
        "origin_stop": {
            "stop_id": primary_origin.stop_id,
            "stop_name": primary_origin.stop_name,
            "lat": primary_origin.lat,
            "lon": primary_origin.lon,
        },
        "dest_stop": {
            "stop_id": primary_dest.stop_id,
            "stop_name": primary_dest.stop_name,
            "lat": primary_dest.lat,
            "lon": primary_dest.lon,
        },
        "trips": trips[:12],
        "live_vehicles": live_vehicles[:20],
    }


# Serve built React frontend when running in Docker / production
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
