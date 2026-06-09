"""Tests for DOCX text extraction and garbled-text detection."""
import io
import zipfile

from services.docx_text_extractor import (
    W_NS,
    M_NS,
    extract_docx_text,
    is_garbled_text,
    is_readable_study_text,
)


def _minimal_docx_xml(*paragraphs: str) -> bytes:
    body = "".join(
        f'<w:p xmlns:w="{W_NS}"><w:r><w:t>{p}</w:t></w:r></w:p>'
        for p in paragraphs
    )
    math = (
        f'<w:p xmlns:w="{W_NS}" xmlns:m="{M_NS}">'
        f'<m:oMath><m:r><m:t>E=mc</m:t></m:r><m:sSup><m:e><m:r><m:t>2</m:t></m:r></m:e></m:sSup></m:oMath>'
        f"</w:p>"
    )
    document_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}" xmlns:m="{M_NS}">'
        f"<w:body>{body}{math}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def test_extract_docx_with_math():
    raw = _minimal_docx_xml(
        "Enterprise value equals market capitalization minus net debt.",
        "The formula below describes energy:",
    )
    text = extract_docx_text(raw)
    assert "Enterprise value" in text
    assert "E=mc" in text
    assert is_readable_study_text(text)


def test_detect_garbled_binary_text():
    garbage = "7Sھ= j &RƎod dňeWMK!ò)a e eRf/ITVj @ < &Fk.Cpc"
    assert is_garbled_text(garbage)
    assert not is_readable_study_text(garbage)


def test_rejects_binary_docx_fallback():
    fake_docx = b"PK\x03\x04" + b"\xff\xfe" * 200
    text = extract_docx_text(fake_docx)
    assert text == ""
    assert not is_readable_study_text(text)
