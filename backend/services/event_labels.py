import re


def course_code(short_name: str) -> str:
    """comm 3590 -> 3590, cps 3500 -> 3500"""
    if not short_name:
        return ""
    m = re.search(r"\d{3,5}", short_name)
    if m:
        return m.group(0)
    return short_name.replace(" ", "").lower()[:12]


def format_event_label(
    short_name: str,
    event_type: str,
    custom: bool = False,
    raw_title: str = "",
    anchor_type: str = "",
) -> str:
    """3590exam, 3590quiz, review 3830 exam, or user titles like job interview."""
    if custom and raw_title:
        return raw_title.strip()[:40]
    code = course_code(short_name)
    etype = event_type.lower()
    if etype == "review":
        anchor = (anchor_type or "exam").lower()
        if code:
            return f"review {code} {anchor}"
        return f"review {anchor}"
    if code:
        return f"{code}{etype}"
    return etype
