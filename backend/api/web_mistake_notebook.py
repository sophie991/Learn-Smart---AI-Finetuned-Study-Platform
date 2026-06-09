from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from core.security import get_current_user
from models.db_models import User, Course
from services.mistake_notebook_service import MistakeNotebookService
from services.quiz_service import QuizGenerationError

router = APIRouter(prefix="/api/mistakes", tags=["Mistake Notebook"])


class ReviewedBody(BaseModel):
    reviewed: bool = True


def _get_user_course(db: Session, user: User, course_id: int) -> Course:
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


@router.get("")
def list_mistakes(
    course_id: Optional[int] = None,
    reviewed: Optional[bool] = None,
    question_type: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if course_id is not None:
        _get_user_course(db, user, course_id)
    return MistakeNotebookService.list_entries(
        db, user.id, course_id, reviewed, question_type,
    )


@router.get("/summary")
def mistakes_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return MistakeNotebookService.summary(db, user.id)


@router.patch("/{entry_id}/reviewed")
def mark_reviewed(
    entry_id: int,
    body: ReviewedBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not MistakeNotebookService.mark_reviewed(db, user.id, entry_id, body.reviewed):
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"ok": True, "reviewed": body.reviewed}


@router.delete("/{entry_id}")
def delete_mistake(
    entry_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not MistakeNotebookService.delete_entry(db, user.id, entry_id):
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"ok": True}


@router.post("/{entry_id}/generate-similar")
def generate_similar(
    entry_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return MistakeNotebookService.generate_similar(db, user.id, entry_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except QuizGenerationError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
