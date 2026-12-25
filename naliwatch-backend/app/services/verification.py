"""Disposal verification. A trip is verified only if it entered an authorized plant geofence inside its
time window and the received volume is within tolerance of the pumped volume. Anything else becomes a flag."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from geoalchemy2.shape import to_shape
from shapely.geometry import Point
from sqlalchemy import select

from .. import events
from ..config import settings
from ..geo import latlng
from ..models import Disposal, Flag, GpsPoint, Job, Plant, Report, Trip, TripPhoto, now


@dataclass
class Fix:
    t: datetime
    lat: float
    lng: float


def volume_ok(pumped: int, received: int, pct: float, min_litres: int) -> tuple[bool, int, float]:
    tol = max(pumped * pct / 100.0, float(min_litres))
    diff = received - pumped
    return abs(diff) <= tol, diff, tol


def entered_geofence(fixes: list[Fix], polygon, start: datetime, end: datetime) -> bool:
    return any(start <= f.t <= end and polygon.contains(Point(f.lng, f.lat)) for f in fixes)


def find_gaps(fixes: list[Fix], max_minutes: int) -> list[tuple[datetime, datetime]]:
    fs = sorted(fixes, key=lambda f: f.t)
    return [(a.t, b.t) for a, b in zip(fs, fs[1:]) if (b.t - a.t) > timedelta(minutes=max_minutes)]


def long_stop(fixes: list[Fix], polygon, after: datetime, minutes: int = 20, radius_m: int = 50) -> bool:
    """Tanker stayed put (outside the plant) after the last pick-up."""
    anchor = None
    for f in sorted(fixes, key=lambda x: x.t):
        if f.t <= after or polygon.contains(Point(f.lng, f.lat)):
            anchor = None
            continue
        if not anchor or abs(f.lat - anchor.lat) * 111000 > radius_m or abs(f.lng - anchor.lng) * 105000 > radius_m:
            anchor = f
        elif f.t - anchor.t >= timedelta(minutes=minutes):
            return True
    return False


def evaluate(*, pumped: int, received: int, fixes: list[Fix], polygon, start: datetime, end: datetime,
             arrival: datetime, plant_valid: bool, confirmed_stops: int) -> tuple[list[str], dict]:
    """Pure decision function. Returns (reasons, detail). Empty reasons == verified."""
    reasons: list[str] = []
    detail: dict = {}
    if not plant_valid:
        reasons.append("plant_not_authorized")
    if confirmed_stops == 0:
        reasons.append("no_confirmed_stops")
    ok, diff, tol = volume_ok(pumped, received, settings.volume_tolerance_pct, settings.volume_tolerance_min_litres)
    detail.update(pumped=pumped, received=received, diff=diff, tolerance=round(tol, 1))
    if not ok:
        reasons.append("volume_mismatch")
    gaps = find_gaps(fixes, settings.gps_gap_minutes)
    entered = entered_geofence(fixes, polygon, start, end)
    if gaps:
        detail["gaps"] = [[a.isoformat(), b.isoformat()] for a, b in gaps]
        if entered:
            reasons.append("gps_lost")
    if not entered:
        if not fixes:
            reasons.append("no_gps_trail")
        elif gaps:
            reasons.append("gps_gap_unverified")  # check gaps before suspecting dumping
        elif any(f.t > end and polygon.contains(Point(f.lng, f.lat)) for f in fixes):
            reasons.append("outside_time_window")
        else:
            reasons.append("no_geofence_entry")
    return reasons, detail


def verify_disposal(db, trip: Trip, plant: Plant, volume_received: int, confirmed_by: int,
                    arrival: datetime | None = None) -> Disposal:
    if trip.status not in ("in_progress", "awaiting_plant"):
        raise ValueError(f"trip is {trip.status}, not waiting for a plant")
    arrival = arrival or now()
    start = trip.started_at or arrival
    stops = [s for s in trip.stops if s.confirmed_at is not None]
    pumped = sum(s.volume_pumped_litres or 0 for s in stops)
    fixes = _fixes(db, trip)
    last_pickup = max((s.confirmed_at for s in stops), default=start)
    end = last_pickup + timedelta(hours=settings.trip_window_hours)

    reasons, detail = evaluate(
        pumped=pumped, received=volume_received, fixes=fixes, polygon=to_shape(plant.geofence), start=last_pickup, end=end,
        arrival=arrival, plant_valid=plant.status == "active" and plant.valid_until >= arrival.date(),
        confirmed_stops=len(stops),
    )
    if any(s.job.tank and (s.volume_pumped_litres or 0) > s.job.tank.capacity_litres for s in stops):
        reasons.append("exceeds_tank_capacity")
    if any(s.job.tank and not s.otp_confirmed for s in stops):
        reasons.append("household_not_confirmed")
    if long_stop(fixes, to_shape(plant.geofence), last_pickup):
        reasons.append("long_unplanned_stop")
    photos = db.scalars(select(TripPhoto).where(TripPhoto.trip_id == trip.id)).all()
    have = {p.stop_id for p in photos if p.kind == "pickup"}
    if any(s.id not in have for s in stops) or not any(p.kind == "plant" for p in photos):
        reasons.append("missing_photo")
    disposal = Disposal(trip_id=trip.id, plant_id=plant.id, arrival_time=arrival, volume_received_litres=volume_received,
                        confirmed_by=confirmed_by, result="mismatch" if reasons else "matched",
                        detail={**detail, "reasons": reasons})
    db.add(disposal)
    trip.finished_at = trip.finished_at or arrival
    ward = _trip_ward(db, trip)
    if reasons:
        trip.status = "flagged"
        db.add(Flag(trip_id=trip.id, reason=reasons[0], ward=ward, detail={**detail, "reasons": reasons}))
    else:
        trip.status = "verified"
        _resolve_reports(db, trip)
    db.flush()
    events.publish("trip", ward, id=trip.id, status=trip.status)
    return disposal


def flag_skipped_plants(db, force: bool = False) -> int:
    """Trips whose time window ended with no plant confirmation become flags (for a human to review)."""
    t, n = now(), 0
    trips = db.scalars(select(Trip).where(Trip.status.in_(("in_progress", "awaiting_plant")))).all()
    for trip in trips:
        if not trip.started_at:
            continue
        picked = [s.confirmed_at for s in trip.stops if s.confirmed_at]
        # no pick-up yet: allow a 12 hour shift before asking an officer to look
        deadline = max(picked) + timedelta(hours=settings.trip_window_hours) if picked else trip.started_at + timedelta(hours=12)
        reached = picked and entered_geofence(_fixes(db, trip), to_shape(trip.plant.geofence), max(picked), deadline)
        if not reached and (force or deadline < t):
            trip.status = "flagged"
            ward = _trip_ward(db, trip)
            db.add(Flag(trip_id=trip.id, reason="plant_skipped", ward=ward, detail={"reasons": ["plant_skipped"]}))
            events.publish("trip", ward, id=trip.id, status="flagged")
            n += 1
    return n


def _fixes(db, trip: Trip) -> list[Fix]:
    rows = db.scalars(select(GpsPoint).where(GpsPoint.trip_id == trip.id).order_by(GpsPoint.recorded_at))
    return [Fix(g.recorded_at, *latlng(g.location)) for g in rows]


def _trip_ward(db, trip: Trip) -> str | None:
    for s in trip.stops:
        job = s.job or db.get(Job, s.job_id)
        if job and job.ward:
            return job.ward
    return None


def _resolve_reports(db, trip: Trip) -> None:
    for s in trip.stops:
        job = s.job or db.get(Job, s.job_id)
        if job and job.report_id:
            r = db.get(Report, job.report_id)
            if r and r.status != "resolved":
                r.status, r.resolved_at = "resolved", now()
