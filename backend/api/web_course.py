import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from core.security import get_current_user
from core.config import UPLOADS_DIR
from pathlib import Path as FilePath

from models.db_models import User, Course, ChatHistory, QuizFeedback, ChapterFile
from services.syllabus_parser import SyllabusParser
from services.course_content_service import CourseContentService
from services.course_name import extract_short_name, normalize_course_text
from services.ollama_service import ollama_service
from services.web_calendar_service import remove_course_calendar_events

router = APIRouter(prefix="/api/courses", tags=["Web Courses"])


class CourseCreate(BaseModel):
    title: str
    syllabus: str = ""
    professor: str = ""
    credits: int = 3
    semester_start_date: Optional[str] = None


class CourseUpdate(BaseModel):
    semester_start_date: Optional[str] = None
    title: Optional[str] = None
    short_name: Optional[str] = None


class CourseOut(BaseModel):
    id: int
    title: str
    professor: str
    credits: int
    syllabus: str

    class Config:
        from_attributes = True


def _course_to_dict(c: Course) -> dict:
    short = c.short_name or extract_short_name(c.title, c.syllabus or "")
    return {
        "id": c.id,
        "title": c.title,
        "short_name": short,
        "display_name": short,
        "professor": c.professor,
        "credits": c.credits,
        "syllabus": c.syllabus,
        "parsed_syllabus": c.parsed_syllabus or {},
        "weeks": c.weeks_data or [],
        "semester_start_date": c.semester_start_date or SyllabusParser.default_semester_start(),
        "created_at": c.created_at.isoformat() if c.created_at else "",
    }


@router.get("")
def list_courses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    courses = db.query(Course).filter(Course.user_id == user.id).all()
    return [_course_to_dict(c) for c in courses]


def _parse_syllabus_text(text: str) -> dict:
    if not text:
        return {}
    rule_parsed = SyllabusParser.parse_text(text)
    return ollama_service.enrich_parsed_syllabus(text, rule_parsed)


@router.post("")
def create_course(body: CourseCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    parsed = _parse_syllabus_text(body.syllabus) if body.syllabus else {}
    semester_start = body.semester_start_date or SyllabusParser.default_semester_start()
    clean_title = normalize_course_text(body.title)
    clean_syllabus = normalize_course_text(body.syllabus) if body.syllabus else body.syllabus
    short_name = extract_short_name(clean_title, clean_syllabus or "")
    course = Course(
        user_id=user.id,
        title=clean_title,
        short_name=short_name,
        syllabus=clean_syllabus or "",
        professor=body.professor,
        credits=body.credits,
        parsed_syllabus=parsed,
        modules=parsed.get("modules", []),
        semester_start_date=semester_start,
        legacy_id=str(uuid.uuid4()),
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return _course_to_dict(course)


@router.patch("/{course_id}")
def update_course(
    course_id: int, body: CourseUpdate,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    if body.semester_start_date is not None:
        course.semester_start_date = body.semester_start_date
    if body.title is not None:
        course.title = normalize_course_text(body.title)
    if body.short_name is not None:
        course.short_name = normalize_course_text(body.short_name)[:48]
    elif body.title is not None:
        sn = extract_short_name(course.title, "")
        if sn and sn != "course" and any(ch.isdigit() for ch in sn):
            course.short_name = sn
        else:
            course.short_name = normalize_course_text(course.title)[:48]
    db.commit()
    db.refresh(course)
    return _course_to_dict(course)


@router.delete("/{course_id}")
def delete_course(course_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    for chapter_file in db.query(ChapterFile).filter(ChapterFile.course_id == course_id).all():
        path = FilePath(chapter_file.file_path) if chapter_file.file_path else None
        if path and path.exists():
            try:
                path.unlink()
            except OSError:
                pass
    db.query(ChatHistory).filter(ChatHistory.course_id == course_id).delete()
    db.query(QuizFeedback).filter(QuizFeedback.course_id == course_id).delete()
    remove_course_calendar_events(db, user, course_id)
    db.delete(course)
    db.commit()
    return {"ok": True}


@router.get("/{course_id}")
def get_course(course_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    return _course_to_dict(course)


@router.post("/parse-syllabus")
async def parse_syllabus(file: UploadFile = File(...), user: User = Depends(get_current_user)):
    contents = await file.read()
    filename = file.filename or "syllabus.txt"
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        save_path = UPLOADS_DIR / f"{user.id}_{uuid.uuid4()}{ext}"
        save_path.write_bytes(contents)
        text = SyllabusParser.parse_pdf(str(save_path))
    else:
        text = contents.decode("utf-8")
    parsed = _parse_syllabus_text(text)
    return {
        "filename": filename,
        "text": text,
        "parsed": parsed,
        "ai_enriched": parsed.get("ai_enriched", False),
        "ollama": ollama_service.health_status(),
    }


@router.get("/{course_id}/weekly-content")
def weekly_content(course_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    cdict = _course_to_dict(course)
    weeks = CourseContentService.build_weekly_content(cdict)
    for w in weeks:
        stored = next((x for x in (course.weeks_data or []) if x.get("week_number") == w["week_number"]), {})
        if stored.get("quiz_id"):
            w["quiz_id"] = stored["quiz_id"]
            w["quiz_generated"] = True
    return {
        "course_id": course.id,
        "title": course.title,
        "weeks": weeks,
        "color": CourseContentService._course_color(str(course.id)),
    }


class VideoRequest(BaseModel):
    week_number: int = 1
    count: int = 2


@router.post("/{course_id}/generate-video-recommendations")
def video_recommendations(
    course_id: int, body: VideoRequest,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    cdict = _course_to_dict(course)
    weeks = CourseContentService.build_weekly_content(cdict)
    week = next((w for w in weeks if w["week_number"] == body.week_number), None)
    topic = week["topic"] if week else f"Week {body.week_number}"
    videos = CourseContentService.generate_video_recommendations(
        course.title, topic, body.week_number, body.count,
    )
    weeks_data = list(course.weeks_data or [])
    found = False
    for sw in weeks_data:
        if sw.get("week_number") == body.week_number:
            sw["videos"] = videos
            found = True
    if not found:
        weeks_data.append({"week_number": body.week_number, "videos": videos})
    course.weeks_data = weeks_data
    db.commit()
    return {"week_number": body.week_number, "videos": videos}
