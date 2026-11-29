"""GTFS static loader and SQLite indexer for Ahmedabad (AMTS/Janmarg/GTSL) and GSRTC."""
from __future__ import annotations

import csv
import io
import logging
import os
import sqlite3
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import re

import httpx
from rapidfuzz import fuzz, process

from .translit import has_indic, phonetic_key

logger = logging.getLogger("yatra_vani.gtfs_loader")

# The GSRTC feed lists some cities twice under different names; search both.
STOP_SYNONYMS = {
    "vadodara": ["baroda"],
    "baroda": ["vadodara"],
    "ankleshwar": ["ankleshwer"],
}

# Candidate URLs per feed, tried in order. The first is pinned to a known-good commit of
# reclaimchennai/India_GTFS so upstream reorganisations can't break startup (the repo moved
# gujarat/<feed>.zip -> gujarat/<feed>/bus.zip on 28 Nov 2026); the others track main.
_GTFS_PIN = "6e5173658370540153540ef7c8ab440d6beff24c"
_GTFS_RAW = "https://raw.githubusercontent.com/reclaimchennai/India_GTFS"
GTFS_FEEDS = {
    "ahmedabad": [
        f"{_GTFS_RAW}/{_GTFS_PIN}/gujarat/ahmedabad/bus.zip",
        f"{_GTFS_RAW}/main/gujarat/ahmedabad/bus.zip",
        f"{_GTFS_RAW}/main/gujarat/ahmedabad.zip",
    ],
    "gsrtc": [
        f"{_GTFS_RAW}/{_GTFS_PIN}/gujarat/gsrtc/bus.zip",
        f"{_GTFS_RAW}/main/gujarat/gsrtc/bus.zip",
        f"{_GTFS_RAW}/main/gujarat/gsrtc.zip",
    ],
}

USER_AGENT = "YatraVani/1.0 (+https://github.com/rA9k/Yatra-Vani)"


@dataclass
class StopInfo:
    feed: str
    stop_id: str
    stop_name: str
    lat: float
    lon: float


class GTFSStore:
    """Manages static GTFS data in SQLite with fast in-memory stop/route lookup."""

    def __init__(self, data_dir: str | Path = "/data/gtfs") -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "yatra_gtfs.db"
        self.conn: Optional[sqlite3.Connection] = None
        self.stops_by_feed: Dict[str, List[StopInfo]] = {"ahmedabad": [], "gsrtc": []}
        self.stop_names_by_feed: Dict[str, List[str]] = {"ahmedabad": [], "gsrtc": []}
        self.stop_keys_by_feed: Dict[str, list] = {"ahmedabad": [], "gsrtc": []}
        self._trip_stop_cache: Dict[Tuple[str, str], List[dict]] = {}
        self.ready = False

    def ensure_initialized(self) -> None:
        """Download feeds if missing, build SQLite index if needed, and load stop caches."""
        for feed, urls in GTFS_FEEDS.items():
            zip_path = self.data_dir / f"{feed}.zip"
            if zip_path.exists() and zip_path.stat().st_size >= 10_000:
                continue
            for url in urls:
                logger.info("Downloading %s GTFS from %s...", feed, url)
                try:
                    with httpx.Client(timeout=60.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
                        resp = client.get(url)
                        resp.raise_for_status()
                    zip_path.write_bytes(resp.content)
                    logger.info("Saved %s (%d bytes)", zip_path, zip_path.stat().st_size)
                    break
                except httpx.HTTPError as exc:
                    logger.warning("Could not download %s GTFS from %s: %s", feed, url, exc)
            else:
                logger.error("All download URLs failed for %s GTFS; this feed will be unavailable.", feed)

        needs_build = not self.db_path.exists() or self.db_path.stat().st_size < 50_000
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

        if needs_build:
            self._build_database()
        else:
            # Verify tables exist
            cur = self.conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='stops'")
            if cur.fetchone() is None:
                self._build_database()

        self._load_stop_cache()
        self.ready = True
        logger.info(
            "GTFSStore ready: ahmedabad=%d stops, gsrtc=%d stops",
            len(self.stops_by_feed["ahmedabad"]),
            len(self.stops_by_feed["gsrtc"]),
        )

    def _build_database(self) -> None:
        assert self.conn is not None
        logger.info("Building SQLite GTFS index at %s...", self.db_path)
        cur = self.conn.cursor()
        cur.executescript(
            """
            DROP TABLE IF EXISTS stops;
            DROP TABLE IF EXISTS routes;
            DROP TABLE IF EXISTS trips;
            DROP TABLE IF EXISTS stop_times;

            CREATE TABLE stops (
                feed TEXT NOT NULL,
                stop_id TEXT NOT NULL,
                stop_name TEXT NOT NULL,
                stop_lat REAL NOT NULL,
                stop_lon REAL NOT NULL,
                PRIMARY KEY (feed, stop_id)
            );
            CREATE TABLE routes (
                feed TEXT NOT NULL,
                route_id TEXT NOT NULL,
                agency_id TEXT,
                route_short_name TEXT,
                route_long_name TEXT,
                PRIMARY KEY (feed, route_id)
            );
            CREATE TABLE trips (
                feed TEXT NOT NULL,
                trip_id TEXT NOT NULL,
                route_id TEXT NOT NULL,
                trip_headsign TEXT,
                PRIMARY KEY (feed, trip_id)
            );
            CREATE TABLE stop_times (
                feed TEXT NOT NULL,
                trip_id TEXT NOT NULL,
                stop_id TEXT NOT NULL,
                stop_sequence INTEGER NOT NULL,
                arrival_time TEXT NOT NULL,
                departure_time TEXT NOT NULL
            );
            """
        )

        for feed in GTFS_FEEDS:
            zip_path = self.data_dir / f"{feed}.zip"
            if not zip_path.exists():
                logger.error("Skipping %s: %s not found", feed, zip_path)
                continue
            with zipfile.ZipFile(zip_path, "r") as zf:
                self._ingest_csv(zf, "stops.txt", lambda r: (
                    feed,
                    r["stop_id"],
                    r["stop_name"].strip(),
                    float(r.get("stop_lat") or 0.0),
                    float(r.get("stop_lon") or 0.0),
                ), "INSERT OR REPLACE INTO stops VALUES (?, ?, ?, ?, ?)")

                self._ingest_csv(zf, "routes.txt", lambda r: (
                    feed,
                    r["route_id"],
                    r.get("agency_id", ""),
                    r.get("route_short_name", ""),
                    r.get("route_long_name", ""),
                ), "INSERT OR REPLACE INTO routes VALUES (?, ?, ?, ?, ?)")

                self._ingest_csv(zf, "trips.txt", lambda r: (
                    feed,
                    r["trip_id"],
                    r["route_id"],
                    r.get("trip_headsign", ""),
                ), "INSERT OR REPLACE INTO trips VALUES (?, ?, ?, ?)")

                self._ingest_csv(zf, "stop_times.txt", lambda r: (
                    feed,
                    r["trip_id"],
                    r["stop_id"],
                    int(r.get("stop_sequence") or 0),
                    r.get("arrival_time", ""),
                    r.get("departure_time", ""),
                ), "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?)")

        cur.executescript(
            """
            CREATE INDEX idx_stops_name ON stops(feed, stop_name);
            CREATE INDEX idx_trips_route ON trips(feed, route_id);
            CREATE INDEX idx_st_trip ON stop_times(feed, trip_id, stop_sequence);
            CREATE INDEX idx_st_stop ON stop_times(feed, stop_id, departure_time);
            """
        )
        self.conn.commit()
        logger.info("SQLite GTFS index built successfully.")

    def _ingest_csv(self, zf: zipfile.ZipFile, filename: str, mapper, sql: str) -> None:
        assert self.conn is not None
        if filename not in zf.namelist():
            return
        with zf.open(filename) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
            batch = []
            for row in reader:
                batch.append(mapper(row))
                if len(batch) >= 5000:
                    self.conn.executemany(sql, batch)
                    batch.clear()
            if batch:
                self.conn.executemany(sql, batch)

    def _load_stop_cache(self) -> None:
        assert self.conn is not None
        self.stops_by_feed = {"ahmedabad": [], "gsrtc": []}
        self.stop_names_by_feed = {"ahmedabad": [], "gsrtc": []}
        self.stop_keys_by_feed = {"ahmedabad": [], "gsrtc": []}
        for row in self.conn.execute("SELECT feed, stop_id, stop_name, stop_lat, stop_lon FROM stops"):
            info = StopInfo(
                feed=row["feed"],
                stop_id=row["stop_id"],
                stop_name=row["stop_name"],
                lat=row["stop_lat"],
                lon=row["stop_lon"],
            )
            self.stops_by_feed[info.feed].append(info)
            self.stop_names_by_feed[info.feed].append(info.stop_name)
            self.stop_keys_by_feed[info.feed].append(
                (phonetic_key(info.stop_name), {phonetic_key(w) for w in re.split(r"[\s()\-/,.]+", info.stop_name) if w})
            )

    def find_stops(self, feed: str, query: str, limit: int = 10) -> List[Tuple[StopInfo, float]]:
        """Match a stop or city name in the given GTFS feed without noisy partial matches."""
        names = self.stop_names_by_feed.get(feed, [])
        stops = self.stops_by_feed.get(feed, [])
        q = query.strip()
        if not names or not q:
            return []
        # Spoken names in Devanagari/Gujarati: match by phonetic key against English stop names
        if has_indic(q):
            return self._phonetic_matches(feed, q, limit, allow_prefix=True)

        q_low = q.lower()
        terms = [q_low] + [s for s in STOP_SYNONYMS.get(q_low, [])]

        # 1+2. Exact names first, then stops that contain the name ("Kalupur" -> "Kalupur Terminus").
        # Both are kept: a place is served by several physically separate stops, and keeping only
        # the exact-name ones missed e.g. all 121 Kalupur -> Paldi trips.
        substr: List[Tuple[StopInfo, float]] = []
        seen_ids = set()
        term_res = [(t, re.compile(rf"(?<![a-z]){re.escape(t)}")) for t in terms]
        for i, n in enumerate(names):
            n_low = n.lower()
            for t, t_re in term_res:
                if t not in n_low:  # cheap pre-check before the regex
                    continue
                if n_low == t:
                    score = 100.0
                elif t_re.search(n_low):
                    score = 95.0 if n_low.startswith(t) else 88.0
                else:
                    continue
                st = stops[i]
                if st.stop_id not in seen_ids:
                    seen_ids.add(st.stop_id)
                    substr.append((st, score))
                break
        if substr:
            substr.sort(key=lambda x: (-x[1], len(x[0].stop_name)))
            return substr[:limit]

        phon = self._phonetic_matches(feed, q, limit, allow_prefix=False)
        if phon:
            return phon

        # 3. Strict fuzzy fallback for typos/phonetic spelling (avoid partial_ratio inflation)
        matches = process.extract(q, names, scorer=fuzz.token_sort_ratio, limit=limit * 2)
        results: List[Tuple[StopInfo, float]] = []
        for _, score, idx in matches:
            stop = stops[idx]
            if stop.stop_id not in seen_ids and score >= 88:  # 75 matched "Kalupur" to "Malpur"
                seen_ids.add(stop.stop_id)
                results.append((stop, float(score)))
            if len(results) >= limit:
                break
        return results

    def _phonetic_matches(
        self, feed: str, query: str, limit: int, allow_prefix: bool = True
    ) -> List[Tuple[StopInfo, float]]:
        # Prefix matching is only for Indic-script input; for Latin input it caused false hits
        # ("Airport" -> "Hirapur Tanki"), so there we accept only whole-name / whole-word keys.
        key = phonetic_key(query)
        if len(key) < 3:
            return []
        stops = self.stops_by_feed.get(feed, [])
        keys = self.stop_keys_by_feed.get(feed, [])
        out: List[Tuple[StopInfo, float]] = []
        seen = set()
        for st, (full, words) in zip(stops, keys):
            if full == key:
                score = 92.0
            elif key in words or (allow_prefix and len(key) >= 4 and full.startswith(key)):
                score = 85.0
            else:
                continue
            if st.stop_id not in seen:
                seen.add(st.stop_id)
                out.append((st, score))
        out.sort(key=lambda x: (-x[1], len(x[0].stop_name)))
        return out[:limit]

    def trip_stops(self, feed: str, trip_id: str) -> List[dict]:
        """Ordered stops of one trip with coordinates (cached; used for live-bus position)."""
        ck = (feed, trip_id)
        if ck not in self._trip_stop_cache:
            assert self.conn is not None
            rows = self.conn.execute(
                """SELECT st.stop_sequence AS seq, st.stop_id, st.departure_time, s.stop_lat AS lat, s.stop_lon AS lon
                   FROM stop_times st JOIN stops s ON s.feed = st.feed AND s.stop_id = st.stop_id
                   WHERE st.feed = ? AND st.trip_id = ? ORDER BY st.stop_sequence""",
                (feed, trip_id),
            ).fetchall()
            if len(self._trip_stop_cache) > 5000:
                self._trip_stop_cache.clear()
            self._trip_stop_cache[ck] = [dict(r) for r in rows]
        return self._trip_stop_cache[ck]

    def find_direct_trips(
        self,
        feed: str,
        origin_stop_ids: List[str],
        dest_stop_ids: List[str],
        after_time: Optional[str] = None,
        before_time: Optional[str] = None,
        limit: int = 12,
        trip_ids: Optional[List[str]] = None,
    ) -> List[dict]:
        """Find scheduled trips connecting any origin stop to any destination stop in sequence."""
        assert self.conn is not None
        if not origin_stop_ids or not dest_stop_ids:
            return []

        o_placeholders = ",".join("?" for _ in origin_stop_ids)
        d_placeholders = ",".join("?" for _ in dest_stop_ids)
        time_clauses = []
        params: List[object] = [feed, *origin_stop_ids, *dest_stop_ids]

        if after_time:
            time_clauses.append("st1.departure_time >= ?")
            params.append(after_time)
        if before_time:
            time_clauses.append("st1.departure_time <= ?")
            params.append(before_time)

        if trip_ids is not None:
            if not trip_ids:
                return []
            time_clauses.append(f"st1.trip_id IN ({','.join('?' for _ in trip_ids)})")
            params.extend(trip_ids)
        extra_where = (" AND " + " AND ".join(time_clauses)) if time_clauses else ""

        sql = f"""
        SELECT
            t.trip_id,
            t.route_id,
            t.trip_headsign,
            r.agency_id,
            r.route_short_name,
            r.route_long_name,
            st1.stop_id AS origin_stop_id,
            s1.stop_name AS origin_name,
            st1.departure_time,
            st1.stop_sequence AS origin_seq,
            st2.stop_id AS dest_stop_id,
            s2.stop_name AS dest_name,
            st2.arrival_time,
            st2.stop_sequence AS dest_seq
        FROM stop_times st1
        JOIN stop_times st2
          ON st1.feed = st2.feed
         AND st1.trip_id = st2.trip_id
         AND st1.stop_sequence < st2.stop_sequence
        JOIN trips t ON t.feed = st1.feed AND t.trip_id = st1.trip_id
        JOIN routes r ON r.feed = t.feed AND r.route_id = t.route_id
        JOIN stops s1 ON s1.feed = st1.feed AND s1.stop_id = st1.stop_id
        JOIN stops s2 ON s2.feed = st2.feed AND s2.stop_id = st2.stop_id
        WHERE st1.feed = ?
          AND st1.stop_id IN ({o_placeholders})
          AND st2.stop_id IN ({d_placeholders})
          {extra_where}
        ORDER BY st1.departure_time ASC
        LIMIT ?
        """
        params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def get_stop(self, feed: str, stop_id: str) -> Optional[StopInfo]:
        for s in self.stops_by_feed.get(feed, []):
            if s.stop_id == stop_id:
                return s
        return None

    def get_route_meta(self, feed: str, route_ids: List[str]) -> Dict[str, dict]:
        assert self.conn is not None
        if not route_ids:
            return {}
        placeholders = ",".join("?" for _ in route_ids)
        sql = f"SELECT route_id, agency_id, route_short_name, route_long_name FROM routes WHERE feed=? AND route_id IN ({placeholders})"
        rows = self.conn.execute(sql, [feed, *route_ids]).fetchall()
        return {r["route_id"]: dict(r) for r in rows}

    def stats(self) -> dict:
        assert self.conn is not None
        out = {}
        for feed in GTFS_FEEDS:
            r_cnt = self.conn.execute("SELECT COUNT(*) FROM routes WHERE feed=?", (feed,)).fetchone()[0]
            s_cnt = self.conn.execute("SELECT COUNT(*) FROM stops WHERE feed=?", (feed,)).fetchone()[0]
            t_cnt = self.conn.execute("SELECT COUNT(*) FROM trips WHERE feed=?", (feed,)).fetchone()[0]
            out[feed] = {"routes": r_cnt, "stops": s_cnt, "trips": t_cnt}
        return out
