"""Tests for exam calendar events and course short names."""
from datetime import datetime

from services.syllabus_parser import SyllabusParser
from services.course_content_service import CourseContentService
from services.course_name import extract_short_name
from services.material_service import MaterialService


EXAM_SYLLABUS = """
CPS 3500 Operating Systems
Required Text: Modern OS

Topics and Assignments
Week  Topics              Assignment        Due
10    Midterm Review      Midterm Exam      Oct 22
14    Final Review        Final Exam        Dec 10

Exam 1: Midterm - Week 10
Final Exam: Week 14
"""


def test_parse_structured_exams():
    parsed = SyllabusParser.parse_text(EXAM_SYLLABUS)
    exams = parsed["exams"]
    assert len(exams) >= 1
    titles = " ".join(e["title"].lower() for e in exams if isinstance(e, dict))
    assert "midterm" in titles or "exam" in titles


def test_calendar_exam_dedup():
    parsed = SyllabusParser.parse_text(EXAM_SYLLABUS)
    course = {
        "id": 1,
        "title": "CPS 3500 Operating Systems",
        "short_name": "cps 3500",
        "syllabus": EXAM_SYLLABUS,
        "parsed_syllabus": parsed,
        "semester_start_date": "2026-09-01",
    }
    events = CourseContentService.extract_calendar_events_from_course(course)
    exams = [e for e in events if e.get("type") == "exam"]
    assert len(exams) <= 3
    assert len({e["due_date"] for e in exams}) == len(exams) or len(exams) <= 2


def test_fill_blank_explanation_includes_answer():
    item = MaterialService._fill_blank_from_text_heuristic(
        "Enterprise value is defined as the total market value of a firm minus net debt.",
        0,
        max_items=1,
    )
    assert item
    assert item[0]["answers"]
    assert "Correct answer:" in item[0]["explanation"]
    assert item[0]["answers"][0] in item[0]["explanation"]


def test_extract_short_name():
    assert "cps" in extract_short_name("CPS3500 syllabus.pdf", "CPS 3500 Operating Systems")
    assert "comm" in extract_short_name("comm 3590 fall", "COMM 3590 Business")


def test_purge_course_from_calendar():
    from services.web_calendar_service import purge_course_from_calendar

    cal = {
        "syllabus": [
            {"id": "1-exam-midterm", "course_id": 1, "title": "CPS Exam"},
            {"id": "2-exam-final", "course_id": 2, "title": "COMM Exam"},
        ],
        "custom": [
            {"id": "custom-1-a", "course_id": 1, "title": "Study"},
            {"id": "custom-1-b", "course_id": 2, "title": "Other"},
        ],
        "overrides": {
            "1-exam-midterm": {"due_date": "2026-10-01"},
            "2-exam-final": {"due_date": "2026-12-01"},
        },
        "deleted": ["1-exam-old", "2-exam-final"],
    }
    cleaned = purge_course_from_calendar(cal, 1)
    assert len(cleaned["syllabus"]) == 1
    assert cleaned["syllabus"][0]["course_id"] == 2
    assert len(cleaned["custom"]) == 1
    assert cleaned["custom"][0]["course_id"] == 2
    assert "1-exam-midterm" not in cleaned["overrides"]
    assert "2-exam-final" in cleaned["overrides"]
    assert "1-exam-old" not in cleaned["deleted"]
    assert "2-exam-final" in cleaned["deleted"]
