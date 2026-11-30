"""Live GTFS-Realtime poller for Ahmedabad AMTS / Janmarg BRTS."""
from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

import httpx
from google.transit import gtfs_realtime_pb2

logger = logging.getLogger("yatra_vani.gtfs_rt")

AMTS_VEHICLE_URL = "https://maps.reclaim.city/amts/rt/vehicle_positions.pb"
AMTS_TRIP_UPDATES_URL = "https://maps.reclaim.city/amts/rt/trip_updates.pb"
AMTS_STATUS_URL = "https://maps.reclaim.city/amts/rt/status.json"
USER_AGENT = "YatraVani/1.0 (+https://github.com/rA9k/Yatra-Vani)"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@dataclass
class LiveVehicle:
    vehicle_id: str
    label: str
    route_id: str
    trip_id: str
    lat: float
    lon: float
    speed_kmh: float
    current_stop_seq: int
    stop_id: str
    timestamp: int


class LiveTransitPoller:
    """Polls and caches live Ahmedabad GTFS-RT vehicle positions and trip updates."""

    def __init__(self, ttl_seconds: int = 20) -> None:
        self.ttl_seconds = ttl_seconds
        self._last_fetch: float = 0.0
        self._vehicles: List[LiveVehicle] = []
        self._status: dict = {}
        self._trip_delays: Dict[str, int] = {}

    def start_background(self) -> None:
        """Refresh the feed on a daemon thread so user requests never wait on the network."""
        self._background = True

        def loop() -> None:
            while True:
                time.sleep(self.ttl_seconds)
                self.refresh_if_needed(force=True)

        threading.Thread(target=loop, name="gtfs-rt-poller", daemon=True).start()

    def refresh_if_needed(self, force: bool = False) -> None:
        if not force and getattr(self, "_background", False):
            return  # the background thread keeps the cache fresh
        now = time.time()
        if not force and self._vehicles and (now - self._last_fetch) < self.ttl_seconds:
            return
        try:
            with httpx.Client(timeout=10.0, headers={"User-Agent": USER_AGENT}) as client:
                vp_resp = client.get(AMTS_VEHICLE_URL)
                vp_resp.raise_for_status()
                feed = gtfs_realtime_pb2.FeedMessage()
                feed.ParseFromString(vp_resp.content)

                vehicles: List[LiveVehicle] = []
                for ent in feed.entity:
                    if not ent.HasField("vehicle"):
                        continue
                    v = ent.vehicle
                    pos = v.position
                    if not pos.latitude or not pos.longitude:
                        continue
                    speed_kmh = round(pos.speed * 3.6, 1) if pos.speed > 0 else 18.0
                    vehicles.append(
                        LiveVehicle(
                            vehicle_id=v.vehicle.id or ent.id,
                            label=v.vehicle.label or v.vehicle.id or ent.id,
                            route_id=v.trip.route_id or "",
                            trip_id=v.trip.trip_id or "",
                            lat=float(pos.latitude),
                            lon=float(pos.longitude),
                            speed_kmh=speed_kmh,
                            current_stop_seq=int(v.current_stop_sequence or 0),
                            stop_id=v.stop_id or "",
                            timestamp=int(v.timestamp or feed.header.timestamp or now),
                        )
                    )
                self._vehicles = vehicles

                # Fetch status.json (best-effort)
                try:
                    st_resp = client.get(AMTS_STATUS_URL)
                    if st_resp.status_code == 200:
                        self._status = st_resp.json()
                except Exception:
                    pass

                # Fetch trip_updates.pb (best-effort)
                try:
                    tu_resp = client.get(AMTS_TRIP_UPDATES_URL)
                    if tu_resp.status_code == 200:
                        tu_feed = gtfs_realtime_pb2.FeedMessage()
                        tu_feed.ParseFromString(tu_resp.content)
                        delays: Dict[str, int] = {}
                        for ent in tu_feed.entity:
                            if ent.HasField("trip_update") and ent.trip_update.trip.trip_id:
                                stus = ent.trip_update.stop_time_update
                                if stus and stus[0].HasField("arrival"):
                                    delays[ent.trip_update.trip.trip_id] = int(stus[0].arrival.delay)
                        self._trip_delays = delays
                except Exception:
                    pass

            self._last_fetch = now
            logger.info("Refreshed live AMTS feed: %d vehicles", len(self._vehicles))
        except Exception as exc:
            logger.warning("Failed to refresh GTFS-RT feed: %s", exc)

    def get_status(self) -> dict:
        self.refresh_if_needed()
        return {
            "network": self._status.get("network", "amts"),
            "vehicles_total": self._status.get("vehicles", len(self._vehicles)),
            "on_trip": self._status.get("on_trip", sum(1 for v in self._vehicles if v.trip_id)),
            "trip_updates": self._status.get("trip_updates", len(self._trip_delays)),
            "feed_time": self._status.get("feed_time", int(self._last_fetch)),
            "cached_vehicles": len(self._vehicles),
        }

    def get_all_vehicles(self) -> List[LiveVehicle]:
        self.refresh_if_needed()
        return list(self._vehicles)

    def trip_delay(self, trip_id: str) -> int:
        return self._trip_delays.get(trip_id, 0)

    def get_vehicles_for_routes(
        self,
        route_ids: List[str],
        origin_lat: Optional[float] = None,
        origin_lon: Optional[float] = None,
    ) -> List[dict]:
        """Return live vehicles on the requested route_ids, sorted by ETA/distance to origin."""
        self.refresh_if_needed()
        route_set = set(route_ids)
        matched = []
        for v in self._vehicles:
            if v.route_id not in route_set:
                continue
            dist_km = None
            eta_min = None
            if origin_lat is not None and origin_lon is not None:
                dist_km = round(haversine_km(v.lat, v.lon, origin_lat, origin_lon), 2)
                avg_speed = max(v.speed_kmh, 16.0)
                eta_min = max(1, round((dist_km / avg_speed) * 60))
            matched.append(
                {
                    "vehicle_id": v.vehicle_id,
                    "label": v.label,
                    "route_id": v.route_id,
                    "trip_id": v.trip_id,
                    "lat": v.lat,
                    "lon": v.lon,
                    "speed_kmh": v.speed_kmh,
                    "distance_km": dist_km,
                    "eta_min": eta_min,
                    "delay_sec": self._trip_delays.get(v.trip_id, 0),
                }
            )
        matched.sort(key=lambda x: x["eta_min"] if x["eta_min"] is not None else 9999)
        return matched
