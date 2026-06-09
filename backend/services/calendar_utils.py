import hashlib
import re


def _slug(text: str) -> str:
    s = re.sub(r"[^\w]+", "-", text.lower()).strip("-")
    return hashlib.md5(s.encode()).hexdigest()[:10] if len(s) > 40 else (s[:40] or "event")


def stable_event_id(course_id: int, event_type: str, key: str) -> str:
    return f"{course_id}-{event_type}-{_slug(key)}"
