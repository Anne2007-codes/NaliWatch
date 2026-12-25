"""Worker records, pre-trip kit check, fuel entry and carbon comparison."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..deps import require_roles
from ..models import Driver, KitCheck, Operator, Trip, TripFuel, User, Worker
from ..services.welfare import KIT_ITEMS, blockers, compare_routes
from .trips import _driver_trip, _visible

router = APIRouter(tags=["welfare"])


class WorkerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    operator_id: int | None = None
    driver_id: int | None = None
    namaste_id: str | None = Field(None, max_length=60)
    training_on: date | None = None
    training_valid_until: date | None = None
    medical_fit: bool = False
    fit_valid_until: date | None = None


class KitIn(BaseModel):
    items: list[str]


class FuelIn(BaseModel):
    litres: float = Field(gt=0, le=500)


def _own(q, col, user):
    return q.where(col == user.operator_id) if user.role == "operator" else q


@router.get("/workers")
def workers(user: User = Depends(require_roles("operator", "admin")), db: Session = Depends(get_db)):
    rows = db.scalars(_own(select(Worker), Worker.operator_id, user).order_by(Worker.name))
    out = [{**{k: getattr(w, k) for k in WorkerIn.model_fields}, "id": w.id,
            "blockers": blockers(w, date.today())} for w in rows]
    drivers = db.scalars(_own(select(Driver), Driver.operator_id, user))
    ops = db.scalars(_own(select(Operator), Operator.id, user))
    return {"workers": out, "drivers": [{"id": d.id, "name": d.name} for d in drivers],
            "operators": [{"id": o.id, "name": o.company} for o in ops]}


@router.post("/workers", status_code=201)
def save_worker(body: WorkerIn, user: User = Depends(require_roles("operator", "admin")), db: Session = Depends(get_db)):
    """Creates a record, or renews the one with the same driver (or the same helper name)."""
    driver = db.get(Driver, body.driver_id) if body.driver_id else None
    if body.driver_id and not driver:
        raise HTTPException(404, "driver not found")
    op = driver.operator_id if driver else (body.operator_id or user.operator_id)
    if not op or (user.role == "operator" and op != user.operator_id):
        raise HTTPException(403, "choose a worker from your own company")
    match = Worker.driver_id == driver.id if driver else (
        (Worker.operator_id == op) & (Worker.name == body.name) & Worker.driver_id.is_(None))
    w = db.scalar(select(Worker).where(match)) or Worker()
    for k, v in body.model_dump().items():
        setattr(w, k, v)
    w.operator_id = op
    db.add(w)
    db.flush()
    audit.log(db, user, "save", f"worker:{w.id}")
    db.commit()
    return {"id": w.id, "blockers": blockers(w, date.today())}


@router.post("/trips/{trip_id}/checklist")
def checklist(trip_id: int, body: KitIn, user: User = Depends(require_roles("driver")), db: Session = Depends(get_db)):
    trip = _driver_trip(db, user, trip_id)
    missing = [i for i in KIT_ITEMS if i not in body.items]
    if missing:
        raise HTTPException(422, "missing equipment: " + ", ".join(missing).replace("_", " "))
    db.merge(KitCheck(trip_id=trip.id, items=list(KIT_ITEMS), checked_by=user.id))
    audit.log(db, user, "kit_check", f"trip:{trip.id}")
    db.commit()
    return {"ok": True}


@router.post("/trips/{trip_id}/fuel")
def fuel(trip_id: int, body: FuelIn, user: User = Depends(require_roles("driver")), db: Session = Depends(get_db)):
    trip = _driver_trip(db, user, trip_id)
    db.merge(TripFuel(trip_id=trip.id, litres=body.litres))
    db.commit()
    return {"ok": True}


@router.get("/carbon")
def carbon(user: User = Depends(require_roles("operator", "officer", "admin")), db: Session = Depends(get_db)):
    q = _own(select(Trip), Trip.operator_id, user).order_by(Trip.created_at.desc()).limit(100)
    out = []
    for t in db.scalars(q):
        row = compare_routes(t.planned_route)
        if row and (user.role == "admin" or _visible(db, user, t)):
            f = db.get(TripFuel, t.id)
            out.append({"trip_id": t.id, "date": t.planned_date, "actual_litres": f.litres if f else None, **row})
    return out
