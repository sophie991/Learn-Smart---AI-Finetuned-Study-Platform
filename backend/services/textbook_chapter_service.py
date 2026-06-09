"""Extract textbook chapters from syllabus and build chapter context for quizzes."""
import re
from typing import Any, Dict, List, Optional

from services.ollama_service import ollama_service


CHAPTER_RE = re.compile(r"ch(?:apter)?s?\s*([\d]+(?:\s*[-–]\s*[\d]+)?)", re.I)


class TextbookChapterService:
    @staticmethod
    def parse_chapter_numbers(readings: str) -> List[str]:
        if not readings:
            return []
        chapters = []
        for m in CHAPTER_RE.finditer(readings):
            raw = m.group(1).replace(" ", "")
            if "-" in raw or "–" in raw:
                parts = re.split(r"[-–]", raw)
                try:
                    start, end = int(parts[0]), int(parts[1])
                    chapters.extend(str(i) for i in range(start, end + 1))
                except (ValueError, IndexError):
                    chapters.append(parts[0])
            else:
                chapters.append(raw)
        return list(dict.fromkeys(chapters))

    @staticmethod
    def get_week_chapters(
        parsed_syllabus: Optional[Dict[str, Any]],
        week_number: Optional[int],
        syllabus: str,
    ) -> List[Dict[str, str]]:
        parsed = parsed_syllabus or {}
        textbook = parsed.get("textbook", "").strip()
        weeks = parsed.get("weeks", [])
        week = next((w for w in weeks if w.get("number") == week_number), None) if week_number else None

        chapter_nums: List[str] = []
        week_topic = ""
        if week:
            week_topic = week.get("content", "")
            chapter_nums = TextbookChapterService.parse_chapter_numbers(week.get("readings", ""))

        if not chapter_nums:
            for ch in CHAPTER_RE.findall(syllabus[:6000]):
                chapter_nums.extend(TextbookChapterService.parse_chapter_numbers(f"Ch {ch}"))
            chapter_nums = list(dict.fromkeys(chapter_nums))[:8]

        if not chapter_nums:
            chapter_nums = ["1"]

        result = []
        for ch in chapter_nums[:10]:
            content = TextbookChapterService.retrieve_chapter_content(
                textbook, ch, syllabus, week_topic,
            )
            result.append({
                "chapter": ch,
                "textbook": textbook or "Course textbook",
                "topic": week_topic,
                "content": content,
            })
        return result

    @staticmethod
    def retrieve_chapter_content(
        textbook: str,
        chapter: str,
        syllabus: str,
        week_topic: str = "",
    ) -> str:
        """Build chapter-level context from syllabus + AI expansion of textbook chapter."""
        local = TextbookChapterService._extract_syllabus_chapter_snippets(syllabus, chapter)
        base = (
            f"Textbook: {textbook or 'N/A'}\n"
            f"Chapter: {chapter}\n"
            f"Week topic: {week_topic}\n"
            f"Syllabus excerpts for this chapter:\n{local}"
        ).strip()

        if not ollama_service.is_ready():
            return base[:4000] or f"Chapter {chapter} topics from {textbook or 'syllabus'}."

        prompt = f"""You are retrieving content from a university textbook chapter for quiz generation.

Textbook: {textbook or 'See syllabus'}
Chapter: {chapter}
Course week topic: {week_topic or 'N/A'}

Syllabus references:
{local[:2500]}

Summarize the FULL key content of Chapter {chapter} as taught in this course:
- Main concepts, definitions, algorithms, formulas, examples
- Section headings and learning objectives
- 400-800 words, factual and specific enough to write exam questions

Return plain text only (no markdown fences)."""
        try:
            expanded = ollama_service.generate_response(prompt, temperature=0.4)
            if expanded and len(expanded) > 100:
                return f"{base}\n\n--- Chapter {chapter} Content ---\n{expanded}"[:6000]
        except Exception:
            pass
        return base[:4000]

    @staticmethod
    def _extract_syllabus_chapter_snippets(syllabus: str, chapter: str) -> str:
        lines = syllabus.split("\n")
        snippets = []
        ch_pattern = re.compile(rf"\bch(?:apter)?s?\s*{re.escape(chapter)}\b", re.I)
        range_pat = re.compile(rf"ch(?:apter)?s?\s*[\d\-–]*{re.escape(chapter)}", re.I)
        for i, line in enumerate(lines):
            if ch_pattern.search(line) or range_pat.search(line):
                block = "\n".join(lines[max(0, i - 1): min(len(lines), i + 4)])
                snippets.append(block.strip())
        if snippets:
            return "\n---\n".join(dict.fromkeys(snippets))[:3000]
        topic_lines = [ln for ln in lines if ln.strip() and len(ln) < 200][:40]
        return "\n".join(topic_lines)[:2500]
