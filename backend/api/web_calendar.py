from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from core.security import get_current_user
from models.db_models import User
from services.web_calendar_service import (
    list_merged_events,
    update_event,
    create_event,
    delete_event,
    ai_adjust_reviews,
    sync_syllabus_to_calendar,
)

router = APIRouter(prefix="/api/calendar", tags=["Web Calendar"])


class EventUpdate(BaseModel):
    title: Optional[str] = None
    due_date: Optional[str] = None
    type: Optional[str] = None
    description: Optional[str] = None
    course_id: Optional[int] = None


class EventCreate(BaseModel):
    title: str
    due_date: str
    type: str = "assignment"
    description: str = ""
    course_id: Optional[int] = None
    course_name: str = ""


class AiAdjustRequest(BaseModel):
    prompt: str = ""


class SyllabusSyncRequest(BaseModel):
    course_id: Optional[int] = None


@router.get("/events")
def list_events(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return list_merged_events(db, user)


@router.put("/events/{event_id}")
def put_event(
    event_id: str, body: EventUpdate,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    try:
        return update_event(db, user, event_id, body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/events")
def post_event(
    body: EventCreate,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    try:
        return create_event(db, user, body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/events/{event_id}")
def remove_event(
    event_id: str,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    delete_event(db, user, event_id)
    return {"ok": True}


@router.post("/ai-adjust-reviews")
def adjust_reviews(
    body: AiAdjustRequest,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    events = ai_adjust_reviews(db, user, body.prompt)
    return {"events": events, "message": "Review schedule updated"}


@router.post("/sync-syllabus")
def sync_syllabus(
    body: SyllabusSyncRequest,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    try:
        return sync_syllabus_to_calendar(db, user, body.course_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
