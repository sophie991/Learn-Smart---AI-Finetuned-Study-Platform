"""Tests for Topics and Assignments table parsing."""
from services.syllabus_parser import SyllabusParser


SAMPLE_SCHEDULE = """
CS201 Data Structures
Required Text: Introduction to Algorithms, 3rd Edition

Topics and Assignments

Week  Topics                    Readings    Assignment      Due
1     Introduction              Ch 1-2      HW1             Sep 8
2     Arrays and Linked Lists   Ch 3-4      HW2             Sep 15
3     Trees                     Ch 5        Project 1       Sep 22

Course Policies
No late work accepted.
"""


def test_parse_schedule_table():
    parsed = SyllabusParser.parse_text(SAMPLE_SCHEDULE)
    weeks = parsed["weeks"]
    assert len(weeks) >= 3
    assert weeks[0]["number"] == 1
    assert "Introduction" in weeks[0]["content"]
    assert "Ch 1-2" in weeks[0]["readings"]
    assert "HW1" in weeks[0]["assignment"]
    assert weeks[0].get("due_date") == "2026-09-08" or weeks[0].get("due_date", "").endswith("-09-08")


def test_extract_textbook():
    parsed = SyllabusParser.parse_text(SAMPLE_SCHEDULE)
    assert "Algorithms" in parsed["textbook"]


def test_default_semester_start():
    start = SyllabusParser.default_semester_start()
    assert len(start) == 10
    assert start[4] == "-" and start[7] == "-"
