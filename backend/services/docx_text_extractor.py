"""Extract readable text from DOCX, including Office Math (OMML) formulas."""
from __future__ import annotations

import io
import re
import zipfile
from typing import List
from xml.etree import ElementTree as ET

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W = f"{{{W_NS}}}"
M = f"{{{M_NS}}}"


def _paragraph_text(paragraph: ET.Element) -> str:
    parts: List[str] = []
    for elem in paragraph.iter():
        tag = elem.tag
        if tag in (f"{W}t", f"{M}t"):
            if elem.text:
                parts.append(elem.text)
        elif tag == f"{W}tab":
            parts.append("\t")
        elif tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return re.sub(r"\s+\n", "\n", "".join(parts)).strip()


def _table_text(table: ET.Element) -> str:
    rows: List[str] = []
    for tr in table.findall(f".//{W}tr"):
        cells: List[str] = []
        for tc in tr.findall(f"{W}tc"):
            cell_parts = [
                _paragraph_text(p)
                for p in tc.findall(f".//{W}p")
            ]
            cell = " ".join(p for p in cell_parts if p)
            if cell:
                cells.append(cell)
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _body_text(body: ET.Element) -> str:
    blocks: List[str] = []
    for child in body:
        if child.tag == f"{W}p":
            text = _paragraph_text(child)
            if text:
                blocks.append(text)
        elif child.tag == f"{W}tbl":
            text = _table_text(child)
            if text:
                blocks.append(text)
    return "\n\n".join(blocks)


def _extract_from_document_xml(xml_bytes: bytes) -> str:
    root = ET.fromstring(xml_bytes)
    body = root.find(f".//{W}body")
    if body is None:
        return ""
    return _body_text(body)


def _extract_with_python_docx(path: str) -> str:
    try:
        import docx  # type: ignore
    except ImportError:
        return ""
    try:
        doc = docx.Document(path)
    except Exception:
        return ""
    parts: List[str] = []
    for paragraph in doc.paragraphs:
        text = (paragraph.text or "").strip()
        if text:
            parts.append(text)
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n\n".join(parts)


def extract_docx_text(contents: bytes, tmp_path: str = "") -> str:
    """Return plain text from a DOCX file, including math formula characters."""
    xml_text = ""
    try:
        with zipfile.ZipFile(io.BytesIO(contents)) as zf:
            with zf.open("word/document.xml") as handle:
                xml_text = _extract_from_document_xml(handle.read())
    except Exception:
        xml_text = ""

    docx_lib_text = _extract_with_python_docx(tmp_path) if tmp_path else ""

    candidates = [t for t in (xml_text, docx_lib_text) if t and t.strip()]
    if not candidates:
        return ""

    # Prefer the extraction with more readable words.
    def score(text: str) -> int:
        return len(re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]{2,}", text))

    return max(candidates, key=score)


def is_garbled_text(text: str) -> bool:
    """True when text looks like binary decoded as UTF-8, not study material."""
    sample = (text or "").strip()
    if not sample:
        return False
    sample = sample[:12000]
    if "\x00" in sample or sample.count("\ufffd") > 3:
        return True
    words = re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]{2,}", sample)
    min_words = max(3, len(sample) // 200)
    if len(words) < min_words and len(sample) > 35:
        return True
    has_natural_language = bool(
        re.search(r"[a-z]{5,}", sample)
        or re.search(r"[\u4e00-\u9fff]{2,}", sample)
        or len(re.findall(r"[A-Za-z]{4,}", sample)) >= 5
    )
    if not has_natural_language and len(sample) > 40:
        return True
    readable = len(re.findall(r"[\w\s\u4e00-\u9fff.,;:!?\'\"()\[\]{}<>\/+=\-—–%$@#&]", sample))
    if readable / max(len(sample), 1) < 0.55:
        return True
    weird = len(re.findall(r"[\u0080-\u00ff\u0100-\u024f\u0400-\u04ff]", sample))
    if weird / max(len(sample), 1) > 0.12 and len(words) < min_words:
        return True
    return False


def is_readable_study_text(text: str) -> bool:
    if is_garbled_text(text):
        return False
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if len(cleaned) < 40:
        return False
    words = re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]{2,}", cleaned)
    return len(words) >= 5
