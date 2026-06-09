"""Chapter structure from syllabus for course UI."""
from typing import Any, Dict, List

from models.db_models import Course, ChapterFile


class ChapterService:
    @staticmethod
    def list_chapters(course: Course) -> List[Dict[str, Any]]:
        parsed = course.parsed_syllabus or {}
        modules = parsed.get("modules") or []
        chapters: List[Dict[str, Any]] = []

        if modules:
            for i, mod in enumerate(modules):
                key = f"mod-{i + 1}"
                title = mod.get("title") or mod.get("name") or f"Chapter {i + 1}"
                topics = mod.get("topics") or mod.get("lessons") or []
                chapters.append({
                    "key": key,
                    "title": title,
                    "description": mod.get("description", ""),
                    "topics": topics[:8],
                })
        else:
            weeks = parsed.get("weeks") or []
            if weeks:
                for w in weeks:
                    num = w.get("number", len(chapters) + 1)
                    chapters.append({
                        "key": f"week-{num}",
                        "title": w.get("content") or f"Week {num}",
                        "description": w.get("readings", ""),
                        "topics": [t for t in [w.get("assignment"), w.get("readings")] if t],
                    })
            else:
                total = int(parsed.get("total_weeks") or 8)
                for num in range(1, min(total, 12) + 1):
                    chapters.append({
                        "key": f"chapter-{num}",
                        "title": f"Chapter {num}",
                        "description": "",
                        "topics": [],
                    })

        return chapters

    @staticmethod
    def chapter_with_files(db, course: Course) -> List[Dict[str, Any]]:
        chapters = ChapterService.list_chapters(course)
        files = (
            db.query(ChapterFile)
            .filter(ChapterFile.course_id == course.id)
            .order_by(ChapterFile.created_at.asc())
            .all()
        )
        by_key: Dict[str, List[Dict[str, Any]]] = {}
        for f in files:
            by_key.setdefault(f.chapter_key, []).append({
                "id": f.id,
                "filename": f.filename,
                "file_type": f.file_type,
                "created_at": f.created_at.isoformat() if f.created_at else "",
            })
        for ch in chapters:
            ch["files"] = by_key.get(ch["key"], [])
        return chapters
