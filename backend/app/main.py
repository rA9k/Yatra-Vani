"""Yatra-Vani FastAPI backend: GTFS + Live AMTS GTFS-RT + Zero-Key Local Voice ASR."""
from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .asr import LocalWhisperASR, transcribe_with_groq

load_dotenv()
from .gtfs_loader import GTFSStore
from .gtfs_rt import LiveTransitPoller, haversine_km
from .llm_nlu import nlu_status, parse_with_nlu_provider
from .nlu import IST
from .responses import (
    format_missing_slot_reply,
    format_no_results_reply,
    format_results_reply,
    format_transfer_reply,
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
    # Load data on a background thread so the port opens immediately: on a fresh
    # `docker compose up` the page must show the app, not a connection error, while
    # the bus timetables download and index (can take a minute the first time).
    def warm_up() -> None:
        try:
            gtfs_store.ensure_initialized()
        except Exception:  # never take the server down; /api/health reports it
            logger.exception("GTFS initialisation failed")
        try:
            live_poller.refresh_if_needed(force=True)
        except Exception:
            logger.exception("Live feed refresh failed")
        live_poller.start_background()

    threading.Thread(target=warm_up, name="warm-up", daemon=True).start()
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
    nlu_provider: str = "deterministic"  # "deterministic", "ollama", "groq" (LLMs need a key)


def _require_data() -> None:
    if not gtfs_store.ready:
        raise HTTPException(status_code=503, detail="data_loading")


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "data_ready": gtfs_store.ready,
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
    _require_data()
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


def _dedupe_trips(trips: list) -> list:
    """One row per trip (a trip can touch several matched stops of the same place)."""
    seen, out = set(), []
    for t in trips:
        if t["trip_id"] not in seen:
            seen.add(t["trip_id"])
            out.append(t)
    return out


def _gtfs_secs(hms: str) -> int:
    h, m, sec = (int(x) for x in hms.split(":"))
    return h * 3600 + m * 60 + sec


def _approaching_live_vehicles(o_ids: list, d_ids: list) -> list:
    """Live buses whose trip goes origin -> destination and that have NOT yet passed the origin.

    The AMTS feed gives GPS + trip_id but no stop sequence, so we snap each bus to the nearest
    stop of its own trip and use the timetable gap between that stop and the origin as the ETA.
    """
    vehicles = [v for v in live_poller.get_all_vehicles() if v.trip_id]
    live_trip_ids = list({v.trip_id for v in vehicles})
    # Only look at trips that have a bus on the road right now (fast: ~250 ids, not 14k trips)
    trip_rows = gtfs_store.find_direct_trips("ahmedabad", o_ids, d_ids, limit=5000, trip_ids=live_trip_ids)
    origin_by_trip = {}
    for t in trip_rows:
        origin_by_trip.setdefault(t["trip_id"], (t["origin_stop_id"], t["origin_seq"]))
    out = []
    for v in vehicles:
        if v.trip_id not in origin_by_trip:
            continue
        origin_stop_id, origin_seq = origin_by_trip[v.trip_id]
        stops = gtfs_store.trip_stops("ahmedabad", v.trip_id)
        if not stops:
            continue
        nearest = min(stops, key=lambda st: haversine_km(v.lat, v.lon, st["lat"], st["lon"]))
        if nearest["seq"] > origin_seq:
            continue  # already passed the user's stop
        origin_row = next((st for st in stops if st["seq"] == origin_seq), None)
        if origin_row is None:
            continue
        try:
            eta = round((_gtfs_secs(origin_row["departure_time"]) - _gtfs_secs(nearest["departure_time"])) / 60)
        except ValueError:
            eta = 0
        dist = haversine_km(v.lat, v.lon, origin_row["lat"], origin_row["lon"])
        out.append({
            "vehicle_id": v.vehicle_id,
            "label": v.label,
            "route_id": v.route_id,
            "trip_id": v.trip_id,
            "lat": v.lat,
            "lon": v.lon,
            "speed_kmh": v.speed_kmh,
            "distance_km": round(dist, 2),
            "eta_min": max(1, eta),
            "stops_away": sum(1 for st in stops if nearest["seq"] <= st["seq"] < origin_seq),
            "delay_sec": live_poller.trip_delay(v.trip_id),
        })
    out.sort(key=lambda x: x["eta_min"])
    return out


@app.post("/api/query")
def query_transit(req: QueryRequest):
    _require_data()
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
            "nlu_used": used_nlu,
        "parsed": parsed.__dict__,
            "reply_text": reply,
            "feed": parsed.mode_hint,
            "origin_stop": None,
            "dest_stop": None,
            "trips": [],
            "live_vehicles": [],
        }

    # A named window ("evening") that has already passed today means tomorrow's buses;
    # one that is in progress starts from now. Timetables here run every day ("daily").
    window_is_tomorrow = False
    if parsed.time_window and parsed.time_window != "now" and parsed.before_time:
        now_hms = datetime.now(IST).strftime("%H:%M:%S")
        if parsed.before_time < now_hms:
            window_is_tomorrow = True
        elif parsed.after_time and parsed.after_time < now_hms:
            parsed.after_time = now_hms

    feed = req.feed_override if req.feed_override in ("ahmedabad", "gsrtc") else parsed.mode_hint
    if feed == "auto":
        feed = "ahmedabad"

    origin_matches = gtfs_store.find_stops(feed, parsed.origin or "", limit=25)
    dest_matches = gtfs_store.find_stops(feed, parsed.destination or "", limit=25)

    # Intercity search from/to a local Ahmedabad stop (e.g. Geeta Mandir, the main ST stand):
    # GSRTC lists the city, not the local stop, so use "Ahmedabad".
    if feed == "gsrtc":
        def _is_local_stop(place: str, matches: list) -> bool:
            best_gsrtc = matches[0][1] if matches else 0
            local = gtfs_store.find_stops("ahmedabad", place or "", limit=1)
            return bool(local) and local[0][1] >= 85 and best_gsrtc < 95

        if _is_local_stop(parsed.origin, origin_matches):
            origin_matches = gtfs_store.find_stops("gsrtc", "Ahmedabad", limit=25)
        if _is_local_stop(parsed.destination, dest_matches):
            dest_matches = gtfs_store.find_stops("gsrtc", "Ahmedabad", limit=25)

    # Auto-switch between ahmedabad and gsrtc if one feed has no stop match
    if (not origin_matches or not dest_matches) and not req.feed_override:
        alt_feed = "gsrtc" if feed == "ahmedabad" else "ahmedabad"
        alt_o = gtfs_store.find_stops(alt_feed, parsed.origin or "", limit=25)
        alt_d = gtfs_store.find_stops(alt_feed, parsed.destination or "", limit=25)
        if alt_o and alt_d:
            feed = alt_feed
            origin_matches, dest_matches = alt_o, alt_d

    if not origin_matches or not dest_matches:
        reply = format_no_results_reply(parsed.origin or "", parsed.destination or "", feed, lang)
        return {
            "status": "no_stop_match",
            "nlu_used": used_nlu,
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
        limit=400,
    )

    # If no trips left later today, show earliest trips from tomorrow morning
    showing_next_day = window_is_tomorrow
    if not trips and parsed.after_time and not window_is_tomorrow:
        trips = gtfs_store.find_direct_trips(
            feed=feed,
            origin_stop_ids=o_ids,
            dest_stop_ids=d_ids,
            limit=400,
        )
        showing_next_day = bool(trips)

    trips = _dedupe_trips(trips)
    primary_origin = origin_matches[0][0]
    primary_dest = dest_matches[0][0]
    if trips:  # show the stops the first bus actually uses
        primary_origin = gtfs_store.get_stop(feed, trips[0]["origin_stop_id"]) or primary_origin
        primary_dest = gtfs_store.get_stop(feed, trips[0]["dest_stop_id"]) or primary_dest

    live_vehicles = []
    if feed == "ahmedabad":
        live_vehicles = _approaching_live_vehicles(o_ids, d_ids)
        route_ids = list({v["route_id"] for v in live_vehicles})
        route_meta = gtfs_store.get_route_meta("ahmedabad", route_ids)
        for v in live_vehicles:
            meta = route_meta.get(v["route_id"], {})
            v["route_short_name"] = meta.get("route_short_name", v["route_id"])
            v["route_long_name"] = meta.get("route_long_name", "")
            v["agency_id"] = meta.get("agency_id", "AMTS")

    # No direct bus: look for a journey with one change before giving up
    transfers: list = []
    transfer_stop = None
    if not trips:
        city = feed == "ahmedabad"
        kw = dict(first_leg_window_min=90 if city else 240, max_wait_min=45 if city else 120, min_change_min=3)
        start = parsed.after_time or datetime.now(IST).strftime("%H:%M:%S")
        transfers = gtfs_store.find_one_transfer(feed, o_ids, d_ids, start, **kw)
        if not transfers and not window_is_tomorrow:
            # Nothing tonight: early-morning service is thin, so try a few windows
            for morning in ("05:30:00", "07:00:00", "08:30:00"):
                transfers = gtfs_store.find_one_transfer(feed, o_ids, d_ids, morning, **kw)
                if transfers:
                    showing_next_day = True
                    break
        if transfers:
            first = transfers[0]
            primary_origin = gtfs_store.get_stop(feed, first["origin_stop_id"]) or primary_origin
            primary_dest = gtfs_store.get_stop(feed, first["dest_stop_id"]) or primary_dest
            transfer_stop = gtfs_store.get_stop(feed, first["transfer_arrive_stop_id"])
            if feed == "ahmedabad" and transfer_stop:
                # Live buses for the first leg: heading from the origin towards the change stop
                x_ids = [s.stop_id for s in gtfs_store.stops_by_feed["ahmedabad"] if s.stop_name == transfer_stop.stop_name]
                live_vehicles = _approaching_live_vehicles(o_ids, x_ids)
                meta = gtfs_store.get_route_meta("ahmedabad", list({v["route_id"] for v in live_vehicles}))
                for v in live_vehicles:
                    m = meta.get(v["route_id"], {})
                    v["route_short_name"] = m.get("route_short_name", v["route_id"])
                    v["route_long_name"] = m.get("route_long_name", "")
                    v["agency_id"] = m.get("agency_id", "AMTS")

    if transfers:
        status = "ok"
        reply = format_transfer_reply(transfers[0], primary_origin.stop_name, primary_dest.stop_name, lang)
        if showing_next_day:
            reply += {"en": " (Tomorrow morning.)", "gu": " (આવતીકાલે સવારે.)"}.get(lang, " (कल सुबह।)")
    elif not trips:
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
            next_day=showing_next_day,
        )
        if showing_next_day:
            reply += {
                "en": " (These are tomorrow's departures.)",
                "gu": " (આ આવતીકાલની બસો છે.)",
            }.get(lang, " (ये कल की बसें हैं।)")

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
        "transfers": transfers,
        "transfer_stop": (
            {"stop_id": transfer_stop.stop_id, "stop_name": transfer_stop.stop_name,
             "lat": transfer_stop.lat, "lon": transfer_stop.lon}
            if transfer_stop else None
        ),
        "live_vehicles": live_vehicles[:20],
    }


# Serve built React frontend when running in Docker / production
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
