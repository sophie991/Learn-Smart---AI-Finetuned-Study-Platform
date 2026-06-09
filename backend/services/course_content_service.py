"""Service for weekly course content, video recommendations, and progress."""
import json
import os
import re
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional

from services.ollama_service import ollama_service
from services.syllabus_parser import SyllabusParser
from services.course_name import extract_short_name
from services.calendar_utils import stable_event_id
from services.event_labels import format_event_label
from services.event_classifier import classify_event_title


COURSE_COLORS = [
    "#5E3EEE", "#00B4D8", "#27AE60", "#F39C12",
    "#E74C3C", "#9B59B6", "#1ABC9C", "#E67E22",
]

CALENDAR_EVENT_TYPES = frozenset({
    "exam", "quiz", "assignment", "presentation", "project",
})


class CourseContentService:
    """Generate and manage weekly course content."""

    @staticmethod
    def _course_color(course_id: str) -> str:
        return COURSE_COLORS[hash(course_id) % len(COURSE_COLORS)]

    @staticmethod
    def _display_name(course: Dict[str, Any]) -> str:
        return course.get("short_name") or extract_short_name(
            course.get("title", ""), course.get("syllabus", ""),
        )

    @staticmethod
    def _parse_semester_start(course: Dict[str, Any]) -> datetime:
        raw = course.get("semester_start_date")
        if raw:
            try:
                return datetime.strptime(raw, "%Y-%m-%d")
            except ValueError:
                pass
        return datetime.strptime(SyllabusParser.default_semester_start(), "%Y-%m-%d")

    @staticmethod
    def _week_dates(semester_start: datetime, week_number: int) -> tuple[datetime, datetime]:
        start = semester_start + timedelta(days=(week_number - 1) * 7)
        end = start + timedelta(days=6)
        return start, end

    @staticmethod
    def _exam_due_date(
        exam: Dict[str, Any], semester_start: datetime, weeks: List[dict],
    ) -> datetime:
        if exam.get("due_date"):
            try:
                return datetime.strptime(exam["due_date"], "%Y-%m-%d")
            except ValueError:
                pass
        week_num = exam.get("week_number")
        if week_num:
            _, week_end = CourseContentService._week_dates(semester_start, int(week_num))
            return week_end
        title = exam.get("title", "")
        week_m = re.search(r"week\s*(\d{1,2})", title, re.I)
        if week_m:
            _, week_end = CourseContentService._week_dates(semester_start, int(week_m.group(1)))
            return week_end
        return semester_start + timedelta(days=56)

    @staticmethod
    def _default_videos(topic: str, week_number: int) -> List[Dict[str, Any]]:
        from urllib.parse import quote
        q = quote(topic)
        return [
            {
                "title": f"Bilibili · {topic} intro",
                "url": f"https://search.bilibili.com/all?keyword={q}",
                "duration": 20,
            },
            {
                "title": f"Bilibili · {topic} deep dive",
                "url": f"https://search.bilibili.com/all?keyword={quote(topic + ' tutorial')}",
                "duration": 15,
            },
        ]

    @staticmethod
    def generate_video_recommendations(
        course_title: str, week_topic: str, week_number: int, count: int = 2,
    ) -> List[Dict[str, Any]]:
        if not ollama_service.is_available():
            return CourseContentService._default_videos(week_topic, week_number)[:count]

        prompt = f"""Suggest {count} educational videos from Bilibili for:
Course: {course_title}
Week {week_number} Topic: {week_topic}

Return JSON array: [{{"title": "...", "url": "https://www.bilibili.com/video/BV...", "duration": minutes}}]
Use Bilibili video URLs when possible."""
        try:
            result = ollama_service.generate_json(prompt, temperature=0.5)
            if isinstance(result, list) and result:
                return result[:count]
        except Exception:
            pass
        return CourseContentService._default_videos(week_topic, week_number)[:count]

    @staticmethod
    def build_weekly_content(course: Dict[str, Any]) -> List[Dict[str, Any]]:
        parsed = course.get("parsed_syllabus", {})
        weeks_data = parsed.get("weeks", [])
        stored_weeks = course.get("weeks", [])
        stored_map = {w.get("week_number"): w for w in stored_weeks}
        semester_start = CourseContentService._parse_semester_start(course)
        weeks = []

        if weeks_data:
            for w in weeks_data:
                num = w.get("number", len(weeks) + 1)
                topic = w.get("content", f"Week {num}")
                readings = w.get("readings", "")
                if readings and readings not in topic:
                    topic = f"{topic} ({readings})"
                stored = stored_map.get(num, {})
                videos = stored.get("videos") or CourseContentService._default_videos(topic, num)
                start, end = CourseContentService._week_dates(semester_start, num)
                weeks.append({
                    "week_number": num,
                    "topic": topic,
                    "readings": w.get("readings", ""),
                    "assignment": w.get("assignment", ""),
                    "due_date": w.get("due_date"),
                    "date_range": f"{start.strftime('%b %d')}-{end.strftime('%b %d')}",
                    "videos": videos,
                    "quiz_generated": stored.get("quiz_generated", False),
                    "quiz_id": stored.get("quiz_id"),
                    "completed": stored.get("completed", False),
                })
        else:
            total = parsed.get("total_weeks", 12)
            for num in range(1, min(total, 12) + 1):
                stored = stored_map.get(num, {})
                topic = f"Week {num}"
                videos = stored.get("videos") or CourseContentService._default_videos(topic, num)
                start, end = CourseContentService._week_dates(semester_start, num)
                weeks.append({
                    "week_number": num,
                    "topic": topic,
                    "date_range": f"{start.strftime('%b %d')}-{end.strftime('%b %d')}",
                    "videos": videos,
                    "quiz_generated": stored.get("quiz_generated", False),
                    "quiz_id": stored.get("quiz_id"),
                    "completed": stored.get("completed", False),
                })

        return weeks

    @staticmethod
    def _infer_event_type(title: str) -> str:
        t = (title or "").lower()
        if re.search(r"\b(presentation|present|demo\s*day|oral\s*exam)\b", t):
            return "presentation"
        if re.search(r"\b(project|capstone|term\s*paper)\b", t):
            return "project"
        if re.search(r"\bquiz\b", t):
            return "quiz"
        if re.search(r"\b(exam|midterm|final)\b", t):
            return "exam"
        if re.search(r"\b(assignment|homework|hw|lab\s*due|paper\s*due)\b", t):
            return "assignment"
        return classify_event_title(title) if classify_event_title(title) != "other" else "assignment"

    @staticmethod
    def _normalize_calendar_title(title: str) -> str:
        t = re.sub(r"\bweek\s*\d+\b", " ", title or "", flags=re.I)
        t = re.sub(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}\b", " ", t, flags=re.I)
        t = re.sub(r"\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?", " ", t)
        t = re.sub(r"[^\w\s\u4e00-\u9fff]", " ", t.lower())
        return re.sub(r"\s+", " ", t).strip()

    @staticmethod
    def _ai_extract_calendar_events(course: Dict[str, Any]) -> List[Dict[str, Any]]:
        if os.getenv("CALENDAR_AI_EXTRACT", "").lower() not in ("1", "true", "yes"):
            return []
        if not ollama_service.is_available():
            return []
        syllabus = (course.get("syllabus") or "")[:12000]
        if len(syllabus) < 80:
            return []
        short = CourseContentService._display_name(course)
        prompt = f"""Extract academic deadline events from this course syllabus.

Course: {course.get('title', '')} ({short})

Syllabus excerpt:
{syllabus}

Return JSON array (max 25 items):
[{{"title": "short event name", "type": "exam|quiz|assignment|presentation|project", "due_date": "YYYY-MM-DD or null", "week_number": 1}}]

Rules:
- Include exams, quizzes, assignments, presentations, projects, labs with due dates
- Use ISO dates when stated; otherwise estimate week_number (1-16) from schedule
- type must be one of: exam, quiz, assignment, presentation, project
- Skip generic policies and readings without deadlines"""
        try:
            raw = ollama_service.generate_json(prompt, temperature=0.2)
            items = raw if isinstance(raw, list) else raw.get("events", [])
            out = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title", "")).strip()
                if not title:
                    continue
                etype = str(item.get("type", "assignment")).lower()
                if etype not in CALENDAR_EVENT_TYPES:
                    etype = CourseContentService._infer_event_type(title)
                due = item.get("due_date")
                if due and not re.match(r"\d{4}-\d{2}-\d{2}", str(due)):
                    due = None
                out.append({
                    "title": title,
                    "type": etype,
                    "due_date": due,
                    "week_number": item.get("week_number"),
                })
            return out
        except Exception:
            return []

    @staticmethod
    def extract_calendar_events_from_course(course: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Build calendar events from parsed syllabus (rule-based + optional AI)."""
        parsed = course.get("parsed_syllabus") or {}
        weeks = parsed.get("weeks") or []
        semester_start = CourseContentService._parse_semester_start(course)
        short = CourseContentService._display_name(course)
        cid = int(course.get("id") or 0)
        events: List[Dict[str, Any]] = []
        seen: set[str] = set()
        exam_dates: set[str] = set()

        def add_event(title: str, etype: str, due_date: Optional[str], week_number: Optional[int] = None):
            title = re.sub(r"\s+", " ", (title or "")).strip()[:120]
            if not title:
                return
            if not due_date and week_number:
                try:
                    _, week_end = CourseContentService._week_dates(semester_start, int(week_number))
                    due_date = week_end.strftime("%Y-%m-%d")
                except (ValueError, TypeError):
                    pass
            if not due_date:
                return
            norm_title = CourseContentService._normalize_calendar_title(title)
            key = f"{etype}:{due_date}:{norm_title}"
            if key in seen:
                return
            if etype == "exam":
                date_key = f"{cid}:{due_date}"
                if date_key in exam_dates:
                    return
                exam_dates.add(date_key)
            seen.add(key)
            label = format_event_label(short, etype, raw_title=title)
            eid = stable_event_id(cid, etype, title + str(due_date))
            events.append({
                "id": eid,
                "course_id": cid,
                "course_name": short,
                "type": etype,
                "title": label,
                "display_label": label,
                "due_date": due_date,
                "description": title,
                "icon": {
                    "exam": "📊", "quiz": "📋", "assignment": "📝",
                    "presentation": "🎤", "project": "📁", "review": "🧠",
                }.get(etype, "📌"),
                "color": CourseContentService._course_color(str(cid)),
                "editable": True,
                "source": "syllabus",
            })

        for exam in parsed.get("exams") or []:
            title = exam.get("title", "Exam")
            due_dt = CourseContentService._exam_due_date(exam, semester_start, weeks)
            add_event(title, "exam", due_dt.strftime("%Y-%m-%d"), exam.get("week_number"))

        for assignment in parsed.get("assignments") or []:
            etype = CourseContentService._infer_event_type(assignment)
            if etype == "exam":
                continue
            week_num = None
            due_date = None
            week_m = re.search(r"week\s*(\d{1,2})", assignment, re.I)
            if week_m:
                week_num = int(week_m.group(1))
            date_m = SyllabusParser._parse_date_token(assignment)
            if date_m:
                due_date = date_m
            add_event(assignment, etype, due_date, week_num)

        for week in weeks:
            num = week.get("number")
            val = (week.get("assignment") or "").strip()
            if not val or len(val) < 4:
                continue
            etype = CourseContentService._infer_event_type(val)
            if etype == "exam":
                continue
            add_event(val, etype, week.get("due_date"), num)

        for item in CourseContentService._ai_extract_calendar_events(course):
            add_event(
                item.get("title", ""),
                item.get("type", "assignment"),
                item.get("due_date"),
                item.get("week_number"),
            )

        events.sort(key=lambda e: e.get("due_date", ""))
        return events
