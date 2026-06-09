"""Classify calendar event titles into study-related types."""
from __future__ import annotations

import re
from typing import Optional

STUDY_ANCHOR_TYPES = frozenset({"exam", "quiz", "assignment", "presentation", "project"})

_NON_STUDY_RE = re.compile(
    r"pick\s*up|package|parcel|快递|取件|取快递|interview|gym|workout|laundry|"
    r"doctor|dentist|flight|travel|birthday|party|dinner|lunch|movie|haircut|"
    r"shopping|groceries|meeting(?!.*exam)",
    re.I,
)
_EXAM_RE = re.compile(r"\bexam\b|midterm|final\s*exam|期末考试|考试|测验周", re.I)
_QUIZ_RE = re.compile(r"\bquiz\b|小测|随堂测", re.I)
_ASSIGNMENT_RE = re.compile(
    r"\bassignment\b|\bhomework\b|\bhw\b|作业|论文截止|due\s*date",
    re.I,
)
_PROJECT_RE = re.compile(r"\bproject\b|capstone|term\s*paper", re.I)
_PRESENTATION_RE = re.compile(r"\bpresentation\b|\bpresent\b|demo\s*day", re.I)


def classify_event_title(title: str, ai_type: Optional[str] = None) -> str:
    """Return exam | quiz | assignment | other."""
    t = (title or "").strip().lower()
    if not t:
        return "other"

    if _NON_STUDY_RE.search(t):
        return "other"

    if _EXAM_RE.search(t):
        return "exam"
    if _QUIZ_RE.search(t):
        return "quiz"
    if _ASSIGNMENT_RE.search(t):
        return "assignment"
    if _PROJECT_RE.search(t):
        return "project"
    if _PRESENTATION_RE.search(t):
        return "presentation"

    if ai_type in STUDY_ANCHOR_TYPES:
        return ai_type

    return "other"


def classify_event_title_with_ai(title: str, ollama_service) -> str:
    """Rule-based first, then optional Ollama classification."""
    base = classify_event_title(title)
    if base != "other" or not ollama_service.is_available():
        return base
    prompt = f"""Classify this calendar event title for a student schedule.

Title: "{title}"

Return ONLY one word:
- exam (tests, midterms, finals)
- quiz (quizzes, short tests)
- assignment (homework, projects, papers due)
- other (personal errands, packages, interviews, social events — NOT academic)

If unsure, return other."""
    try:
        raw = ollama_service.generate(prompt, temperature=0.1)
        token = (raw or "").strip().lower().split()[0] if raw else "other"
        token = token.strip(".,\"'")
        return classify_event_title(title, ai_type=token if token in STUDY_ANCHOR_TYPES else "other")
    except Exception:
        return "other"
