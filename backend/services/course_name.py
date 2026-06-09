import re
from typing import Optional


CODE_RE = re.compile(
    r"\b([A-Za-z]{2,8})\s*[-_]?\s*(\d{3,4}[A-Za-z]?)\b",
    re.IGNORECASE,
)
COMPACT_RE = re.compile(r"\b([A-Za-z]{2,8}\d{3,4}[A-Za-z]?)\b", re.IGNORECASE)


def normalize_course_text(text: str) -> str:
    """Strip leading slashes and normalize spacing for course labels."""
    t = (text or "").strip()
    t = re.sub(r"^[/\\|]+", "", t)
    t = re.sub(r"[/\\|]+", " ", t)
    t = re.sub(r"[_\-]+", " ", t)
    t = re.sub(r"([A-Za-z]{2,8})(\d{3,4}[A-Za-z]?)", r"\1 \2", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def extract_short_name(title: str, syllabus: str = "") -> str:
    """Extract display code like 'cps 3500' or 'comm 3590'."""
    title = normalize_course_text(title)
    syllabus = normalize_course_text(syllabus)
    for source in (title, syllabus[:800]):
        if not source:
            continue
        m = CODE_RE.search(source)
        if m:
            return f"{m.group(1).lower()} {m.group(2).lower()}"
        m = COMPACT_RE.search(source.replace("_", " ").replace("-", " "))
        if m:
            code = m.group(1).lower()
            digits = re.search(r"\d", code)
            if digits:
                i = digits.start()
                return f"{code[:i]} {code[i:]}"
    cleaned = normalize_course_text(title)
    return cleaned[:24].lower() if cleaned else "course"
