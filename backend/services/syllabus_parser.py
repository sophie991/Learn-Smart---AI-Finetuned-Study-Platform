from pathlib import Path
import re
import json
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple


MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


class SyllabusParser:
    """Parse syllabus documents and extract structured information"""

    SCHEDULE_HEADINGS = re.compile(
        r"(?:Topics?\s+and\s+Assignments?|Course\s+Schedule|Weekly\s+Schedule|"
        r"Schedule\s+of\s+Topics|Class\s+Schedule|Lecture\s+Schedule)",
        re.IGNORECASE,
    )

    @staticmethod
    def _extract_textbook(text: str) -> str:
        patterns = [
            r"(?:Required\s+)?Text(?:book)?s?\s*[:\-]\s*([^\n]+)",
            r"Text\s*[:\-]\s*([^\n]+)",
            r"Primary\s+Text\s*[:\-]\s*([^\n]+)",
            r"Reading\s+Material\s*[:\-]\s*([^\n]+)",
        ]
        for pat in patterns:
            m = re.search(pat, text, re.I)
            if m:
                return m.group(1).strip()
        return ""

    @staticmethod
    def _parse_date_token(token: str, default_year: Optional[int] = None) -> Optional[str]:
        token = token.strip()
        if not token:
            return None
        year = default_year or datetime.now().year
        m = re.search(
            r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
            r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
            r"\s*(\d{1,2})(?:,?\s*(\d{4}))?",
            token, re.I,
        )
        if m:
            month = MONTH_MAP[m.group(1)[:3].lower()]
            day = int(m.group(2))
            yr = int(m.group(3)) if m.group(3) else year
            return f"{yr:04d}-{month:02d}-{day:02d}"
        m = re.search(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?", token)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            yr = int(m.group(3)) if m.group(3) else year
            if yr < 100:
                yr += 2000
            month, day = (a, b) if a <= 12 else (b, a)
            if 1 <= month <= 12 and 1 <= day <= 31:
                return f"{yr:04d}-{month:02d}-{day:02d}"
        return None

    @staticmethod
    def _split_table_row(line: str) -> List[str]:
        if "|" in line:
            return [c.strip() for c in line.split("|") if c.strip()]
        if "\t" in line:
            return [c.strip() for c in line.split("\t") if c.strip()]
        parts = re.split(r"\s{2,}", line.strip())
        return [p.strip() for p in parts if p.strip()]

    @staticmethod
    def _parse_schedule_section(text: str) -> List[Dict[str, Any]]:
        """Parse the Topics and Assignments table common in syllabus PDFs."""
        m = SyllabusParser.SCHEDULE_HEADINGS.search(text)
        if not m:
            return []

        section = text[m.end():]
        section = re.split(
            r"\n\s*(?:Course\s+Policies|Grading|Academic\s+Integrity|Required\s+Text|"
            r"Textbook|Instructor|Office\s+Hours|Learning\s+Outcomes)\b",
            section, maxsplit=1, flags=re.I,
        )[0]
        lines = [ln.strip() for ln in section.split("\n") if ln.strip()]
        if not lines:
            return []

        weeks: List[Dict[str, Any]] = []
        header_idx = -1
        for i, line in enumerate(lines[:8]):
            low = line.lower()
            if "week" in low and ("topic" in low or "assignment" in low or "reading" in low):
                header_idx = i
                break
            cols = SyllabusParser._split_table_row(line)
            if len(cols) >= 3 and any(k in low for k in ("week", "topic", "assignment", "reading", "due")):
                header_idx = i
                break

        data_lines = lines[header_idx + 1:] if header_idx >= 0 else lines

        for line in data_lines:
            if len(line) < 3:
                continue
            low = line.lower()
            if re.match(r"^(week|topic|date|reading|assignment|due)\b", low):
                continue

            cols = SyllabusParser._split_table_row(line)
            week_num = None
            topic = ""
            readings = ""
            assignment = ""
            due_date = None

            week_m = re.match(r"^(?:week\s*)?(\d{1,2})\b", line, re.I)
            if week_m:
                week_num = int(week_m.group(1))

            if len(cols) >= 2:
                if cols[0].isdigit():
                    week_num = int(cols[0])
                elif re.match(r"^week\s*(\d+)", cols[0], re.I):
                    week_num = int(re.match(r"^week\s*(\d+)", cols[0], re.I).group(1))

                rest = cols[1:] if week_num is not None else cols
                if week_num is None and cols[0].isdigit():
                    rest = cols[1:]

                for col in rest:
                    col_low = col.lower()
                    if re.search(r"ch(?:apter)?s?\s*\d", col, re.I) or "read" in col_low:
                        readings = col if not readings else f"{readings}; {col}"
                    elif re.search(r"(?:assignment|homework|hw|project|lab|due)", col_low):
                        assignment = col if not assignment else f"{assignment}; {col}"
                        due_date = due_date or SyllabusParser._parse_date_token(col)
                    elif re.search(
                        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d",
                        col, re.I,
                    ):
                        due_date = due_date or SyllabusParser._parse_date_token(col)
                    elif not topic:
                        topic = col
                    elif not readings and len(col) < 40:
                        readings = col

            if week_num is None:
                continue
            if not topic:
                topic = re.sub(r"^(?:week\s*)?\d+\s*[\.\:\-\|]?\s*", "", line, flags=re.I).strip()
                topic = re.split(r"\s{2,}|\t|\|", topic)[0].strip()

            entry: Dict[str, Any] = {
                "number": week_num,
                "content": topic[:200] if topic else f"Week {week_num}",
                "readings": readings,
                "assignment": assignment,
            }
            if due_date:
                entry["due_date"] = due_date
            weeks.append(entry)

        deduped: Dict[int, Dict[str, Any]] = {}
        for w in weeks:
            deduped[w["number"]] = w
        return sorted(deduped.values(), key=lambda x: x["number"])

    @staticmethod
    def _parse_week_lines(text: str) -> List[Dict[str, Any]]:
        weeks = []
        patterns = [
            r"(?:Week|Module|Unit)\s+(\d{1,2})[:\.\-\s]+([^\n]+)",
            r"^(\d{1,2})[:\.\)]\s+([A-Z][^\n]{4,80})$",
        ]
        seen = set()
        for pat in patterns:
            for num, content in re.findall(pat, text, re.IGNORECASE | re.MULTILINE):
                n = int(num)
                if n in seen or n > 20:
                    continue
                seen.add(n)
                content = content.strip()
                readings = ""
                assignment = ""
                ch = re.search(r"ch(?:apter)?s?\s*([\d\-,\s]+)", content, re.I)
                if ch:
                    readings = f"Ch {ch.group(1).strip()}"
                if re.search(r"assignment|homework|hw|project", content, re.I):
                    assignment = content
                weeks.append({
                    "number": n,
                    "content": content,
                    "readings": readings,
                    "assignment": assignment,
                })
        return sorted(weeks, key=lambda x: x["number"])

    @staticmethod
    def _is_exam_text(value: str) -> bool:
        low = value.lower()
        if re.search(r"\b(quiz|hw|homework|assignment|project|lab)\b", low) and not re.search(
            r"\b(midterm|final\s*exam|final)\b", low,
        ):
            return False
        if re.search(r"\b(example|sample|practice|review\s+for|prepare\s+for)\b", low):
            return False
        return bool(re.search(
            r"\b(midterm(?:\s*exam)?|final\s*exam|\bfinal\b|exam\s*\d+)\b", low,
        ))

    @staticmethod
    def _parse_exams(text: str, weeks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Extract exam events with titles and optional due dates."""
        exams: List[Dict[str, Any]] = []
        seen = set()

        def add_exam(title: str, due_date: Optional[str] = None, week_number: Optional[int] = None):
            title = re.sub(r"\s+", " ", title).strip()[:120]
            if not title or len(title) < 3:
                return
            week_m = re.search(r"week\s*(\d{1,2})", title, re.I)
            if week_m:
                week_number = int(week_m.group(1))
            norm = re.sub(r"\bweek\s*\d+\b", " ", title, flags=re.I)
            norm = re.sub(r"\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?", " ", norm)
            norm = re.sub(r"[^\w\s]", " ", norm.lower())
            norm = re.sub(r"\s+", " ", norm).strip()
            key = f"{due_date or ''}:{week_number or ''}:{norm[:50]}"
            if key in seen:
                return
            seen.add(key)
            entry: Dict[str, Any] = {"title": title}
            if due_date:
                entry["due_date"] = due_date
            if week_number:
                entry["week_number"] = week_number
            exams.append(entry)

        for week in weeks:
            num = week.get("number")
            for field in ("assignment", "content"):
                val = week.get(field, "")
                if val and SyllabusParser._is_exam_text(val):
                    due = week.get("due_date")
                    add_exam(val, due_date=due, week_number=num)

        patterns = [
            r"(?:Final\s*Exam|Midterm(?:\s*Exam)?|Exam\s*\d*)[:\s\-]*([^\n\|]+)",
            r"([^\n\|]*\b(?:Midterm|Final\s*Exam)\b[^\n\|]*)",
        ]
        for pat in patterns:
            for m in re.finditer(pat, text, re.IGNORECASE):
                chunk = m.group(0).strip()
                due = SyllabusParser._parse_date_token(chunk)
                week_m = re.search(r"week\s*(\d{1,2})", chunk, re.I)
                week_num = int(week_m.group(1)) if week_m else None
                if not due and week_num:
                    wk = next((w for w in weeks if w.get("number") == week_num), None)
                    if wk and wk.get("due_date"):
                        due = wk["due_date"]
                add_exam(chunk, due_date=due, week_number=week_num)

        return exams

    @staticmethod
    def parse_text(text: str) -> Dict[str, Any]:
        """Parse raw text from a syllabus and extract key information."""
        schedule_weeks = SyllabusParser._parse_schedule_section(text)
        line_weeks = SyllabusParser._parse_week_lines(text)

        weeks_map: Dict[int, Dict[str, Any]] = {}
        for w in schedule_weeks:
            weeks_map[w["number"]] = w
        for w in line_weeks:
            if w["number"] not in weeks_map:
                weeks_map[w["number"]] = w
            else:
                existing = weeks_map[w["number"]]
                if len(w.get("content", "")) > len(existing.get("content", "")):
                    existing["content"] = w["content"]
                for field in ("readings", "assignment", "due_date"):
                    if w.get(field) and not existing.get(field):
                        existing[field] = w[field]

        weeks = sorted(weeks_map.values(), key=lambda x: x["number"])

        assignments = []
        for w in weeks:
            if w.get("assignment"):
                assignments.append(w["assignment"])
        assignments += re.findall(
            r"(?:Assignment|Project|Homework|HW)\s*[\#:]?\s*([^\n\|]+)",
            text, re.IGNORECASE,
        )
        assignments = list(dict.fromkeys(a.strip() for a in assignments if a.strip()))

        exams = SyllabusParser._parse_exams(text, weeks)

        topics = re.findall(r"(?:Topic|Content|Subject)[:\s]*([^\n]+)", text, re.IGNORECASE)
        textbook = SyllabusParser._extract_textbook(text)

        parsed = {
            "weeks": weeks,
            "assignments": assignments,
            "exams": exams,
            "topics": list(set(topics)),
            "textbook": textbook,
            "total_weeks": len(weeks) if weeks else 12,
        }
        parsed["modules"] = SyllabusParser.extract_course_structure(text)
        parsed["weekly_workload"] = SyllabusParser.estimate_weekly_workload(parsed)
        return parsed

    @staticmethod
    def parse_pdf(file_path: str) -> str:
        """Extract text from a PDF file, preferring table-aware extraction."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"{file_path} not found")

        table_text = SyllabusParser._parse_pdf_tables(str(path))
        plain_text = SyllabusParser._parse_pdf_plain(str(path))

        if table_text and len(table_text) > len(plain_text) * 0.5:
            return f"{plain_text}\n\n{table_text}"
        return plain_text or table_text

    @staticmethod
    def _parse_pdf_plain(file_path: str) -> str:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            raise ValueError("PyPDF2 is required for PDF parsing. Install with: pip install PyPDF2")

        reader = PdfReader(file_path)
        parts = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                parts.append(page_text)
        return "\n".join(parts)

    @staticmethod
    def _parse_pdf_tables(file_path: str) -> str:
        try:
            import pdfplumber
        except ImportError:
            return ""

        rows_out = []
        try:
            with pdfplumber.open(file_path) as pdf:
                for page in pdf.pages:
                    tables = page.extract_tables() or []
                    for table in tables:
                        for row in table:
                            if not row:
                                continue
                            cells = [str(c).strip() if c else "" for c in row]
                            if any(cells):
                                rows_out.append(" | ".join(cells))
        except Exception:
            return ""
        return "\n".join(rows_out)

    @staticmethod
    def parse_file(filepath: str) -> Dict[str, Any]:
        """Parse a syllabus file (text, PDF, or json format)."""
        path = Path(filepath)

        if not path.exists():
            raise FileNotFoundError(f"{filepath} not found")

        file_ext = path.suffix.lower()

        if file_ext in [".txt", ".md"]:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
            return SyllabusParser.parse_text(text)

        if file_ext == ".pdf":
            text = SyllabusParser.parse_pdf(filepath)
            return SyllabusParser.parse_text(text)

        if file_ext == ".json":
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)

        raise ValueError(f"Unsupported file format: {file_ext}")

    @staticmethod
    def _is_valid_module_title(title: str) -> bool:
        t = (title or "").strip()
        if len(t) < 3:
            return False
        low = t.lower()
        skip_patterns = (
            r"online\s+materials?",
            r"course\s+policies?",
            r"grading\s+(policy|criteria|scale)?",
            r"academic\s+integrity",
            r"references?\s*$",
            r"bibliography",
            r"resources?\s*$",
            r"appendix",
            r"syllabus\s+overview",
            r"instructor\s+info",
            r"office\s+hours",
            r"course\s+info",
            r"learning\s+outcomes?\s*$",
            r"required\s+text",
            r"textbook\s*$",
            r"communication",
            r"attendance",
        )
        for pat in skip_patterns:
            if re.search(pat, low):
                return False
        return True

    @staticmethod
    def extract_course_structure(text: str) -> List[Dict[str, Any]]:
        """Identify modules, lessons, and topics from syllabus text."""
        modules = []
        current_module = None

        module_pattern = re.compile(
            r"^(?:Module|Unit|Chapter|Week)\s+(\d+)[:\.\-\s]*(.+)$",
            re.IGNORECASE | re.MULTILINE,
        )
        lesson_pattern = re.compile(
            r"^(?:Lesson|Lecture|Session|Day)\s+(\d+)[:\.\-\s]*(.+)$",
            re.IGNORECASE | re.MULTILINE,
        )
        topic_pattern = re.compile(r"^[\-\*\•]\s+(.+)$", re.MULTILINE)

        lines = text.split("\n")
        for line in lines:
            line = line.strip()
            if not line:
                continue

            module_match = module_pattern.match(line)
            if module_match:
                if current_module:
                    modules.append(current_module)
                current_module = {
                    "id": f"module_{module_match.group(1)}",
                    "number": int(module_match.group(1)),
                    "title": module_match.group(2).strip(),
                    "lessons": [],
                }
                continue

            lesson_match = lesson_pattern.match(line)
            if lesson_match and current_module:
                current_module["lessons"].append({
                    "id": f"lesson_{lesson_match.group(1)}",
                    "number": int(lesson_match.group(1)),
                    "title": lesson_match.group(2).strip(),
                    "topics": [],
                })
                continue

            topic_match = topic_pattern.match(line)
            if topic_match and current_module and current_module["lessons"]:
                current_module["lessons"][-1]["topics"].append(topic_match.group(1).strip())

        if current_module:
            modules.append(current_module)

        if not modules:
            weeks = SyllabusParser._parse_schedule_section(text) or SyllabusParser._parse_week_lines(text)
            for w in weeks:
                modules.append({
                    "id": f"module_{w['number']}",
                    "number": w["number"],
                    "title": w.get("content", f"Week {w['number']}"),
                    "lessons": [{
                        "id": f"lesson_{w['number']}_1",
                        "number": 1,
                        "title": w.get("content", ""),
                        "topics": [w.get("readings", "")] if w.get("readings") else [],
                    }],
                })

        return [m for m in modules if SyllabusParser._is_valid_module_title(m.get("title", ""))]

    @staticmethod
    def estimate_weekly_workload(content: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Calculate time requirements per week based on parsed content."""
        workload = []
        weeks = content.get("weeks", [])
        total_weeks = content.get("total_weeks", 12) or 12
        assignment_count = len(content.get("assignments", []))
        exam_count = len(content.get("exams", []))

        base_hours = 4
        if weeks:
            for week in weeks:
                hours = base_hours
                week_content = (week.get("content", "") + " " + week.get("assignment", "")).lower()
                if any(kw in week_content for kw in ["exam", "test", "midterm", "final"]):
                    hours += 3
                if any(kw in week_content for kw in ["project", "assignment", "homework"]):
                    hours += 2
                workload.append({
                    "week": week["number"],
                    "hours": hours,
                    "topics": [week.get("content", "")],
                })
        else:
            extra_per_week = (assignment_count * 2 + exam_count * 3) / max(total_weeks, 1)
            for w in range(1, total_weeks + 1):
                workload.append({
                    "week": w,
                    "hours": round(base_hours + extra_per_week, 1),
                    "topics": [f"Week {w} content"],
                })

        return workload

    @staticmethod
    def generate_course_summary(parsed_data: dict) -> str:
        """Generate a readable summary from parsed syllabus data."""
        summary = []

        if parsed_data.get("textbook"):
            summary.append(f"Textbook: {parsed_data['textbook']}")

        if parsed_data.get("weeks"):
            summary.append(f"Course Duration: {len(parsed_data['weeks'])} weeks")
            summary.append("\nWeekly Topics:")
            for week in parsed_data["weeks"][:5]:
                line = f"  Week {week['number']}: {week['content']}"
                if week.get("readings"):
                    line += f" ({week['readings']})"
                summary.append(line)

        if parsed_data.get("assignments"):
            summary.append("\nAssignments:")
            for assignment in parsed_data["assignments"][:3]:
                summary.append(f"  - {assignment}")

        if parsed_data.get("exams"):
            summary.append("\nAssessments:")
            for exam in parsed_data["exams"][:3]:
                title = exam.get("title", exam) if isinstance(exam, dict) else exam
                summary.append(f"  - {title}")

        return "\n".join(summary)

    @staticmethod
    def default_semester_start() -> str:
        """Suggest fall (Sep 1) or spring (Feb 17) semester start."""
        today = datetime.now()
        if today.month >= 8:
            return f"{today.year}-09-01"
        if today.month == 1:
            return f"{today.year}-02-17"
        return f"{today.year}-02-17" if today.month < 8 else f"{today.year}-09-01"
