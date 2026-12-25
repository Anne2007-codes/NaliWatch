"""Trip photos, breakdown/redirect, payment records and report follow-up."""
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..db import get_db
from ..deps import require_roles
from ..models import ACTIVE_TRIP, Payment, Plant, Report, ReportFollowUp, TripPhoto, User, now
from ..services import privacy, storage
from .trips import _get

router = APIRouter(tags=["extras"])


@router.post("/trips/{trip_id}/photos", status_code=201)
def add_photo(trip_id: int, photo: UploadFile = File(...), kind: str = Form(...), lat: float = Form(...),
              lng: float = Form(...), stop_id: int | None = Form(None), note: str | None = Form(None),
              user: User = Depends(require_roles("driver", "plant")), db: Session = Depends(get_db)):
    trip = _get(db, user, trip_id)
    allowed = ("plant",) if user.role == "plant" else ("pickup", "issue")
    if kind not in allowed or trip.status not in ACTIVE_TRIP:
        raise HTTPException(409, "this photo cannot be added now")
    if (kind == "pickup") != (stop_id is not None) or (stop_id and stop_id not in [s.id for s in trip.stops]):
        raise HTTPException(422, "a pick-up photo needs a stop from this trip")
    if kind == "issue" and not note:
        raise HTTPException(422, "give the reason")
    data = photo.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "photo is too large")
    try:
        data, _ = privacy.blur_faces(privacy.normalize_photo(data))
    except Exception:
        raise HTTPException(422, "could not read that photo")
    key = storage.put(f"trips/{uuid.uuid4().hex}.jpg", data)
    db.add(TripPhoto(trip_id=trip.id, stop_id=stop_id, kind=kind, photo_key=key, lat=lat, lng=lng, note=note,
                     taken_by=user.id))
    audit.log(db, user, f"photo_{kind}", f"trip:{trip.id}")
    db.commit()
    return {"saved": True}


class Redirect(BaseModel):
    plant_id: int


@router.post("/trips/{trip_id}/redirect")
def redirect(trip_id: int, body: Redirect, user: User = Depends(require_roles("officer")), db: Session = Depends(get_db)):
    """Plant closed or tanker broke down: the officer names where the load goes. The trip stays open."""
    trip = _get(db, user, trip_id)
    plant = db.get(Plant, body.plant_id)
    if trip.status not in ACTIVE_TRIP or not plant or plant.status != "active":
        raise HTTPException(409, "trip is closed or plant is not active")
    trip.plant_id = plant.id
    audit.log(db, user, "redirect", f"trip:{trip.id}", plant_id=plant.id)
    db.commit()
    return {"plant_id": plant.id}


class PaymentIn(BaseModel):
    amount_due: int = Field(ge=0)
    amount_paid: int = Field(ge=0)


@router.put("/trips/{trip_id}/payment")
def payment(trip_id: int, body: PaymentIn, user: User = Depends(require_roles("operator")), db: Session = Depends(get_db)):
    trip = _get(db, user, trip_id)
    if trip.status not in ("verified", "closed_reviewed"):
        raise HTTPException(409, "record payment after the trip is verified")
    db.merge(Payment(trip_id=trip.id, **body.model_dump()))
    audit.log(db, user, "payment", f"trip:{trip.id}", **body.model_dump())
    db.commit()
    return body


class FollowUp(BaseModel):
    called_back: bool = False
    plate: str | None = Field(None, max_length=20)
    outcome: str | None = None


@router.post("/reports/{report_id}/follow-up")
def follow_up(report_id: int, body: FollowUp, user: User = Depends(require_roles("officer")),
              db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r or (user.role == "officer" and r.ward != user.ward):
        raise HTTPException(404, "report not found")
    f = db.get(ReportFollowUp, r.id) or ReportFollowUp(report_id=r.id)
    if body.called_back and not f.called_back_at:
        f.called_back_at = now()
    f.plate, f.outcome = body.plate or f.plate, body.outcome or f.outcome
    db.add(f)
    audit.log(db, user, "follow_up", f"report:{r.id}")
    db.commit()
    return {"called_back_at": f.called_back_at, "plate": f.plate, "outcome": f.outcome}
