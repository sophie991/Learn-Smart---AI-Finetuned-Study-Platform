"""Web calendar: merge syllabus events with user edits and AI review adjustment."""
import copy
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from models.db_models import User, Course
from services.calendar_utils import stable_event_id, _slug
from services.course_content_service import CourseContentService
from services.course_name import extract_short_name
from services.ollama_service import ollama_service
from services.event_labels import format_event_label
from services.event_classifier import (
    STUDY_ANCHOR_TYPES,
    classify_event_title_with_ai,
)


def _course_dict(course: Course) -> dict:
    short = course.short_name or extract_short_name(course.title, course.syllabus)
    return {
        "id": course.id,
        "title": course.title,
        "short_name": short,
        "syllabus": course.syllabus,
        "parsed_syllabus": course.parsed_syllabus or {},
        "semester_start_date": course.semester_start_date,
    }


def _normalize_generated(events: List[dict]) -> List[dict]:
    for ev in events:
        cid = ev.get("course_id", "")
        etype = ev.get("type", "event")
        key = ev.get("title", "") + str(ev.get("due_date", ""))
        ev["id"] = stable_event_id(int(cid) if cid else 0, etype, key)
        ev["editable"] = True
        ev["source"] = "syllabus"
    return events


def get_user_calendar_data(user: User) -> dict:
    data = user.calendar_data or {}
    return {
        "overrides": data.get("overrides") or {},
        "custom": data.get("custom") or [],
        "syllabus": data.get("syllabus") or [],
        "deleted": data.get("deleted") or [],
    }


def save_user_calendar_data(db: Session, user: User, data: dict):
    user.calendar_data = copy.deepcopy(data)
    flag_modified(user, "calendar_data")
    db.commit()
    db.refresh(user)


def purge_course_from_calendar(cal: dict, course_id: int) -> dict:
    """Remove syllabus, custom, override, and deleted entries for one course."""
    cal = copy.deepcopy(cal)
    cid = int(course_id)

    def matches_course_id(value) -> bool:
        try:
            return int(value or 0) == cid
        except (TypeError, ValueError):
            return False

    def matches_course(ev: dict) -> bool:
        return isinstance(ev, dict) and matches_course_id(ev.get("course_id"))

    def event_id_belongs_to_course(eid: str) -> bool:
        return str(eid).startswith(f"{cid}-")

    cal["syllabus"] = [e for e in cal.get("syllabus") or [] if not matches_course(e)]
    cal["custom"] = [e for e in cal.get("custom") or [] if not matches_course(e)]
    cal["overrides"] = {
        eid: ov for eid, ov in (cal.get("overrides") or {}).items()
        if not (matches_course(ov) or event_id_belongs_to_course(str(eid)))
    }
    cal["deleted"] = [
        eid for eid in cal.get("deleted") or []
        if not event_id_belongs_to_course(str(eid))
    ]
    return cal


def remove_course_calendar_events(db: Session, user: User, course_id: int) -> None:
    """Drop all calendar events linked to a course when the course is deleted."""
    cal = get_user_calendar_data(user)
    cleaned = purge_course_from_calendar(cal, course_id)
    save_user_calendar_data(db, user, cleaned)


def _display_title(raw_title: str, event_type: str, formatted: str) -> str:
    """Keep original casing for personal (other) events, especially non-ASCII titles."""
    if event_type != "other":
        return formatted
    title = (raw_title or "").strip()
    return title or formatted


def list_merged_events(db: Session, user: User) -> List[dict]:
    cal = get_user_calendar_data(user)
    deleted = set(cal["deleted"])
    events: List[dict] = []
    seen_ids: set[str] = set()

    courses = db.query(Course).filter(Course.user_id == user.id).all()
    course_by_id = {c.id: c for c in courses}

    for syl in cal.get("syllabus") or []:
        eid = syl.get("id")
        if not eid or eid in deleted:
            continue
        ov = cal.get("overrides", {}).get(eid, {})
        if ov.get("deleted"):
            continue
        row = {**syl, **{k: v for k, v in ov.items() if v is not None}}
        cid = row.get("course_id")
        if cid is not None and int(cid or 0) not in course_by_id:
            continue
        course = course_by_id.get(cid) if cid else None
        short = (course.short_name if course else None) or row.get("course_name", "")
        row["course_name"] = short
        row["editable"] = True
        row["source"] = "syllabus"
        if not row.get("display_label"):
            row["display_label"] = row.get("title", "")
        events.append(row)
        seen_ids.add(eid)

    for custom in cal["custom"]:
        eid = custom.get("id")
        if not eid or eid in deleted:
            continue
        cid = custom.get("course_id")
        if cid is not None and int(cid or 0) not in course_by_id:
            continue
        course = course_by_id.get(cid) if cid else None
        short = (course.short_name if course else None) or custom.get("course_name", "")
        row = {
            **custom,
            "course_name": short,
            "editable": True,
            "source": "custom",
        }
        if not row.get("display_label"):
            row["display_label"] = row.get("title", "")
        events.append(row)
        seen_ids.add(eid)

    for eid, ov in (cal.get("overrides") or {}).items():
        if eid in deleted or eid in seen_ids or ov.get("deleted"):
            continue
        if not ov.get("due_date"):
            continue
        cid = ov.get("course_id")
        if cid is not None and int(cid or 0) not in course_by_id:
            continue
        course = course_by_id.get(cid) if cid else None
        short = (course.short_name if course else None) or ov.get("course_name", "")
        etype = ov.get("type", "review")
        title = ov.get("title") or ov.get("display_label") or format_event_label(short, etype)
        events.append({
            "id": eid,
            "course_id": cid,
            "course_name": short,
            "type": etype,
            "title": title,
            "display_label": ov.get("display_label") or title,
            "due_date": ov.get("due_date"),
            "description": ov.get("description", ""),
            "icon": {"exam": "📊", "quiz": "📋", "assignment": "📝", "review": "🧠"}.get(etype, "📌"),
            "color": CourseContentService._course_color(str(cid or user.id)),
            "editable": True,
            "source": "override",
        })

    events.sort(key=lambda e: e.get("due_date", ""))
    events = [e for e in events if e.get("type") != "review"]
    return _apply_review_zones(events)


def _apply_review_zones(events: List[dict]) -> List[dict]:
    """Mark study anchor days (red) and prep window 1-5 days before (green)."""
    anchors = [
        e for e in events
        if e.get("type") in STUDY_ANCHOR_TYPES and e.get("due_date")
    ]

    for ev in events:
        etype = ev.get("type", "other")
        if etype == "exam":
            ev["zone"] = "exam_day"
            ev["zone_color"] = "#FECACA"
        elif etype == "quiz":
            ev["zone"] = "quiz_day"
            ev["zone_color"] = "#FECACA"
        elif etype == "assignment":
            ev["zone"] = "assignment_day"
            ev["zone_color"] = "#FECACA"
        elif etype in ("presentation", "project"):
            ev["zone"] = f"{etype}_day"
            ev["zone_color"] = "#FECACA"
        elif etype == "review":
            ev["zone"] = "review_before"
            ev["zone_color"] = "#BBF7D0"
        else:
            ev["zone"] = "normal"
            ev["zone_color"] = ""

    for anchor in anchors:
        ad = anchor.get("due_date")
        if not ad:
            continue
        try:
            anchor_dt = datetime.strptime(ad, "%Y-%m-%d")
        except ValueError:
            continue
        for ev in events:
            if ev.get("type") != "review":
                continue
            try:
                rdt = datetime.strptime(ev.get("due_date", ""), "%Y-%m-%d")
            except ValueError:
                continue
            diff = (anchor_dt - rdt).days
            if 1 <= diff <= 5 and ev.get("course_id") == anchor.get("course_id"):
                ev["zone"] = "review_before"
                ev["zone_color"] = "#BBF7D0"
                ev["anchor_type"] = anchor.get("type")

    return events


def _auto_sync_reviews(db: Session, user: User):
    """Remove legacy review events — prep days are shown via green zones only."""
    cal = get_user_calendar_data(user)
    stale = [
        eid for eid, ov in cal.get("overrides", {}).items()
        if ov.get("type") == "review"
    ]
    if not stale:
        return
    for eid in stale:
        cal["overrides"].pop(eid, None)
    save_user_calendar_data(db, user, cal)


def update_event(db: Session, user: User, event_id: str, patch: dict) -> dict:
    cal = get_user_calendar_data(user)
    merged = {e["id"]: e for e in list_merged_events(db, user)}

    if event_id not in merged and not event_id.startswith("custom-"):
        raise ValueError("Event not found")

    allowed = {"title", "due_date", "type", "description", "course_id"}
    changes = {k: v for k, v in patch.items() if k in allowed and v is not None}
    if not changes:
        raise ValueError("No valid fields to update")

    if "title" in changes:
        raw_title = str(changes["title"]).strip()
        etype = classify_event_title_with_ai(raw_title, ollama_service)
        changes["type"] = etype
        course_name = ""
        if event_id in merged:
            course_name = merged[event_id].get("course_name", "")
        formatted = format_event_label(course_name, etype, custom=True, raw_title=raw_title)
        changes["title"] = _display_title(raw_title, etype, formatted)
        changes["display_label"] = changes["title"]

    if event_id.startswith("custom-"):
        for i, c in enumerate(cal["custom"]):
            if c.get("id") == event_id:
                updated = {**c, **changes}
                if "display_label" not in updated and "title" in changes:
                    updated["display_label"] = changes["title"]
                cal["custom"][i] = updated
                save_user_calendar_data(db, user, cal)
                _auto_sync_reviews(db, user)
                refreshed = {e["id"]: e for e in list_merged_events(db, user)}
                return refreshed.get(event_id, updated)
        raise ValueError("Event not found")

    ov = cal["overrides"].get(event_id, {})
    ov.update(changes)
    cal["overrides"][event_id] = ov
    save_user_calendar_data(db, user, cal)
    _auto_sync_reviews(db, user)
    refreshed = {e["id"]: e for e in list_merged_events(db, user)}
    return refreshed.get(event_id, {**changes, "id": event_id})


def create_event(db: Session, user: User, body: dict) -> dict:
    cal = get_user_calendar_data(user)
    course_id = body.get("course_id")
    course = None
    if course_id:
        course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
        if not course:
            raise ValueError("Course not found")

    title = body.get("title", "").strip()
    due_date = body.get("due_date", "").strip()
    if not title or not due_date:
        raise ValueError("title and due_date required")

    event_type = classify_event_title_with_ai(title, ollama_service)
    short = (course.short_name if course else None) or body.get("course_name", "")
    formatted = format_event_label(short, event_type, custom=True, raw_title=title)
    display = _display_title(title, event_type, formatted)

    eid = f"custom-{user.id}-{_slug(title + due_date + str(len(cal['custom'])))}"
    ev = {
        "id": eid,
        "course_id": course_id,
        "course_name": short,
        "type": event_type,
        "title": display,
        "due_date": due_date,
        "description": body.get("description", ""),
        "icon": {"exam": "📊", "quiz": "📋", "assignment": "📝", "review": "🧠"}.get(event_type, "📌"),
        "color": CourseContentService._course_color(str(course_id or user.id)),
        "editable": True,
        "source": "custom",
    }
    ev["display_label"] = display
    cal["custom"].append(ev)
    save_user_calendar_data(db, user, cal)
    _auto_sync_reviews(db, user)
    return ev


def delete_event(db: Session, user: User, event_id: str):
    cal = get_user_calendar_data(user)
    if event_id.startswith("custom-"):
        cal["custom"] = [c for c in cal["custom"] if c.get("id") != event_id]
    else:
        cal["deleted"] = list(set(cal["deleted"]) | {event_id})
        if event_id in cal["overrides"]:
            cal["overrides"][event_id]["deleted"] = True
    save_user_calendar_data(db, user, cal)
    _auto_sync_reviews(db, user)


def ai_adjust_reviews(db: Session, user: User, prompt: str = "") -> List[dict]:
    """Reschedule review events based on quizzes/exams and optional user instruction."""
    events = list_merged_events(db, user)
    reviews = [e for e in events if e.get("type") == "review"]
    anchors = [e for e in events if e.get("type") in ("quiz", "exam", "assignment")]
    if not reviews:
        return events

    anchor_summary = "\n".join(
        f"- {a.get('due_date')} {a.get('type')}: {a.get('title')} ({a.get('course_name')})"
        for a in sorted(anchors, key=lambda x: x.get("due_date", ""))[:30]
    )
    review_summary = "\n".join(
        f"- {r['id']} {r.get('due_date')}: {r.get('title')}"
        for r in reviews[:20]
    )

    adjustments: Dict[str, str] = {}
    if ollama_service.is_available():
        ai_prompt = f"""You are a study planner. Reschedule AI review sessions to 1-3 days BEFORE related quizzes, exams, or assignments.

Current reviews:
{review_summary}

Upcoming deadlines:
{anchor_summary}

User instruction: {prompt or 'Optimize review timing before each assessment.'}

Return ONLY JSON array: [{{"event_id": "...", "new_due_date": "YYYY-MM-DD", "reason": "..."}}]
Use exact event_id values from the review list."""
        try:
            raw = ollama_service.generate_json(
                ai_prompt, temperature=0.3, model=ollama_service.model_planner,
            )
            items = raw if isinstance(raw, list) else raw.get("adjustments", [])
            for item in items:
                eid = item.get("event_id")
                nd = item.get("new_due_date")
                if eid and nd and re.match(r"\d{4}-\d{2}-\d{2}", nd):
                    adjustments[eid] = nd
        except Exception:
            pass

    if not adjustments:
        for review in reviews:
            course_anchors = [
                a for a in anchors
                if a.get("course_id") == review.get("course_id") and a.get("due_date", "") >= review.get("due_date", "")
            ]
            if not course_anchors:
                course_anchors = [a for a in anchors if a.get("course_id") == review.get("course_id")]
            if course_anchors:
                target = min(course_anchors, key=lambda a: a.get("due_date", "9999"))
                try:
                    d = datetime.strptime(target["due_date"], "%Y-%m-%d") - timedelta(days=2)
                    adjustments[review["id"]] = d.strftime("%Y-%m-%d")
                except ValueError:
                    continue

    cal = get_user_calendar_data(user)
    for eid, new_date in adjustments.items():
        if eid.startswith("custom-"):
            for i, c in enumerate(cal["custom"]):
                if c.get("id") == eid:
                    cal["custom"][i]["due_date"] = new_date
        else:
            ov = cal["overrides"].get(eid, {})
            ov["due_date"] = new_date
            cal["overrides"][eid] = ov
    save_user_calendar_data(db, user, cal)
    return list_merged_events(db, user)


def sync_syllabus_to_calendar(db: Session, user: User, course_id: Optional[int] = None) -> dict:
    """AI/rule-based import of syllabus deadlines into the user calendar."""
    courses = db.query(Course).filter(Course.user_id == user.id)
    if course_id:
        courses = courses.filter(Course.id == course_id)
    course_rows = courses.all()
    if course_id and not course_rows:
        raise ValueError("Course not found")

    cal = get_user_calendar_data(user)
    existing_ids = {e.get("id") for e in cal.get("syllabus") or []}
    imported: List[dict] = []
    deleted = set(cal.get("deleted") or [])

    merged_syllabus = list(cal.get("syllabus") or [])
    if course_id:
        merged_syllabus = [
            e for e in merged_syllabus
            if not isinstance(e, dict) or e.get("course_id") != course_id
        ]
        existing_ids = {e.get("id") for e in merged_syllabus}
    merged_ids = {e.get("id") for e in merged_syllabus}

    for course in course_rows:
        cdict = _course_dict(course)
        for ev in CourseContentService.extract_calendar_events_from_course(cdict):
            eid = ev["id"]
            if eid in deleted:
                continue
            if eid not in existing_ids:
                imported.append(ev)
                existing_ids.add(eid)

    for ev in imported:
        if ev["id"] not in merged_ids:
            merged_syllabus.append(ev)
            merged_ids.add(ev["id"])

    cal["syllabus"] = merged_syllabus
    save_user_calendar_data(db, user, cal)
    _auto_sync_reviews(db, user)
    events = list_merged_events(db, user)
    return {
        "imported_count": len(imported),
        "total_syllabus_events": len(merged_syllabus),
        "events": events,
    }
