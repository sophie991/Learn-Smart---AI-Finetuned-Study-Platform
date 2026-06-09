"""Material file extraction and Ollama-powered artifact generation."""
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from core.config import UPLOADS_DIR
from models.db_models import ChapterFile, MaterialArtifact, Course
from services.ollama_service import ollama_service
from services.quiz_lora_service import QuizLoRAService
from services.quiz_service import QuizService
from services.syllabus_parser import SyllabusParser
from services.docx_text_extractor import (
    extract_docx_text,
    is_garbled_text,
    is_readable_study_text,
)

ICON_OFFSETS = {
    "mcq": (240, -100),
    "fill_blank": (-240, -100),
    "knowledge": (-240, 160),
    "video": (240, 160),
}

SLIDE_SEP = "\n---SLIDE---\n"

ARTIFACT_LABELS = {
    "mcq": "Multiple Choice",
    "fill_blank": "Fill in the Blank",
    "knowledge": "Key Points",
    "video": "Videos",
}


class MaterialService:
    ROOT_TYPES = ("fill_blank", "mcq", "knowledge", "video")

    @staticmethod
    def extract_text(contents: bytes, filename: str) -> str:
        ext = Path(filename).suffix.lower()
        if ext == ".pdf":
            tmp = UPLOADS_DIR / f"extract_{uuid.uuid4()}.pdf"
            try:
                tmp.write_bytes(contents)
                return SyllabusParser.parse_pdf(str(tmp)) or ""
            finally:
                if tmp.exists():
                    tmp.unlink()
        if ext in (".txt", ".md"):
            return contents.decode("utf-8", errors="ignore")
        if ext == ".docx":
            tmp = UPLOADS_DIR / f"extract_{uuid.uuid4()}.docx"
            try:
                tmp.write_bytes(contents)
                text = extract_docx_text(contents, str(tmp))
                if is_garbled_text(text):
                    return ""
                return text
            except Exception:
                return ""
            finally:
                tmp.unlink(missing_ok=True)
        if ext == ".doc":
            return ""
        if ext in (".ppt", ".pptx"):
            try:
                from pptx import Presentation  # type: ignore
                tmp = UPLOADS_DIR / f"extract_{uuid.uuid4()}.pptx"
                tmp.write_bytes(contents)
                prs = Presentation(str(tmp))
                slides = []
                for slide in prs.slides:
                    parts = []
                    for shape in slide.shapes:
                        if hasattr(shape, "text") and shape.text.strip():
                            parts.append(shape.text.strip())
                    if parts:
                        slides.append("\n".join(parts))
                tmp.unlink(missing_ok=True)
                return SLIDE_SEP.join(slides) if slides else ""
            except Exception:
                return ""
        return ""

    @staticmethod
    def _is_garbled_text(text: str) -> bool:
        return is_garbled_text(text)

    @staticmethod
    def _is_readable_study_text(text: str) -> bool:
        return is_readable_study_text(text)

    @staticmethod
    def refresh_extracted_text(db: Session, chapter_file: ChapterFile) -> str:
        """Re-read file from disk when stored text is missing or garbled."""
        text = (chapter_file.extracted_text or "").strip()
        if text and not MaterialService._is_garbled_text(text):
            return text
        path = Path(chapter_file.file_path) if chapter_file.file_path else None
        if not path or not path.exists():
            return "" if MaterialService._is_garbled_text(text) else text
        fresh = MaterialService.extract_text(path.read_bytes(), chapter_file.filename or path.name)
        if MaterialService._is_readable_study_text(fresh):
            chapter_file.extracted_text = fresh
            db.commit()
            db.refresh(chapter_file)
            return fresh
        if MaterialService._is_garbled_text(text):
            chapter_file.extracted_text = ""
            db.commit()
            db.refresh(chapter_file)
            return ""
        return text

    @staticmethod
    def _material_text(chapter_file: ChapterFile, max_len: int = 50000) -> str:
        text = (chapter_file.extracted_text or "").strip()
        if MaterialService._is_garbled_text(text):
            text = ""
        if not text:
            return ""
        return MaterialService._clean_study_text(text)[:max_len]

    @staticmethod
    def bilibili_embed_url(url: str, autoplay: bool = True) -> str:
        if not url:
            return ""
        if "player.bilibili.com" in url:
            base = url.split("&autoplay=")[0].split("?autoplay=")[0]
            return f"{base}&autoplay={'1' if autoplay else '0'}&muted=0"
        bvid = re.search(r"(BV[\w]{10,})", url, re.I)
        ap = "1" if autoplay else "0"
        if bvid:
            return (
                f"https://player.bilibili.com/player.html?isOutside=true&bvid={bvid.group(1)}"
                f"&high_quality=1&autoplay={ap}&muted=0"
            )
        avid = re.search(r"[?&/]av(\d+)", url, re.I)
        if avid:
            return (
                f"https://player.bilibili.com/player.html?isOutside=true&aid={avid.group(1)}"
                f"&high_quality=1&autoplay={ap}&muted=0"
            )
        return url

    @staticmethod
    def youtube_embed_url(url: str) -> str:
        if not url:
            return ""
        m = re.search(
            r"(?:youtube\.com/watch\?v=|youtube\.com/embed/|youtu\.be/)([\w-]{6,})",
            url,
            re.I,
        )
        if m:
            return f"https://www.youtube.com/embed/{m.group(1)}"
        return url

    @staticmethod
    def video_embed_url(url: str) -> str:
        u = (url or "").lower()
        if "youtube.com" in u or "youtu.be" in u:
            return MaterialService.youtube_embed_url(url)
        if "bilibili.com" in u or re.search(r"BV[\w]{10,}", url or "", re.I):
            return MaterialService.bilibili_embed_url(url)
        return url

    @staticmethod
    def is_embeddable_video_url(url: str) -> bool:
        embed = MaterialService.video_embed_url(url)
        return "player.bilibili.com" in embed or "youtube.com/embed" in embed

    @staticmethod
    def _load_video_library(course: Course) -> Dict[str, Any]:
        lib = course.video_library if isinstance(course.video_library, dict) else {}
        items = lib.get("items") or []
        deleted = lib.get("deleted_urls") or []
        return {
            "items": items if isinstance(items, list) else [],
            "deleted_urls": deleted if isinstance(deleted, list) else [],
        }

    @staticmethod
    def _save_video_library(db: Session, course: Course, lib: Dict[str, Any]) -> None:
        course.video_library = lib
        flag_modified(course, "video_library")
        db.commit()
        db.refresh(course)

    @staticmethod
    def _bilibili_api_headers() -> Dict[str, str]:
        return {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": "https://www.bilibili.com",
            "Accept": "application/json, text/plain, */*",
        }

    @staticmethod
    def _fetch_bilibili_title(url_or_bvid: str) -> str:
        bvid_m = re.search(r"(BV[\w]{10,})", url_or_bvid, re.I)
        if not bvid_m:
            return ""
        bvid = bvid_m.group(1)
        try:
            resp = requests.get(
                "https://api.bilibili.com/x/web-interface/view",
                params={"bvid": bvid},
                headers=MaterialService._bilibili_api_headers(),
                timeout=12,
            )
            if resp.status_code == 200:
                payload = resp.json()
                if payload.get("code") == 0:
                    title = str(payload.get("data", {}).get("title") or "").strip()
                    if title:
                        return title
        except Exception:
            pass
        return ""

    @staticmethod
    def _is_junk_video_item(item: Dict[str, Any]) -> bool:
        url = str(item.get("url") or "").lower()
        title = str(item.get("title") or "").strip()
        if "search.bilibili.com" in url:
            return True
        if not MaterialService._is_playable_bilibili_url(url) and not (
            "youtube.com" in url or "youtu.be" in url
        ):
            return True
        junk_titles = (
            "哔哩哔哩 ·", "bilibili ·", "material 教程", "material教程",
        )
        if any(j.lower() in title.lower() for j in junk_titles):
            return True
        if title.lower() in ("material", "bilibili", "video"):
            return True
        reason = str(item.get("reason") or "")
        if "搜索与材料相关" in reason or "search bilibili" in reason.lower():
            if "search.bilibili.com" in url:
                return True
        if title and not MaterialService._is_meaningful_video_title(title):
            return True
        return False

    @staticmethod
    def _is_meaningful_video_title(title: str) -> bool:
        t = (title or "").strip()
        if len(t) < 4:
            return False
        if re.match(r"^BV[\w]+$", t, re.I):
            return False
        readable = len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", t))
        if readable / max(len(t), 1) < 0.35:
            return False
        junk = ("哔哩哔哩 ·", "bilibili ·", "material 教程", "search.bilibili")
        return not any(j.lower() in t.lower() for j in junk)

    @staticmethod
    def _finalize_video_item(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        url = str(item.get("url") or "").strip()
        if not url or MaterialService._is_junk_video_item(item):
            return None
        row = dict(item)
        api_title = MaterialService._fetch_bilibili_title(url)
        if api_title:
            row["title"] = api_title
        elif not row.get("title") or str(row["title"]).startswith("Bilibili ·"):
            row["title"] = api_title or url
        if not MaterialService._is_meaningful_video_title(str(row.get("title") or "")):
            return None
        row.pop("reason", None)
        row["embed_url"] = MaterialService.video_embed_url(url)
        return row

    @staticmethod
    def get_course_video_items(db: Session, course: Course) -> List[Dict[str, Any]]:
        lib = MaterialService._load_video_library(course)
        items: List[Dict[str, Any]] = []
        changed = False
        kept: List[Dict[str, Any]] = []
        for item in lib["items"]:
            if not isinstance(item, dict):
                changed = True
                continue
            finalized = MaterialService._finalize_video_item(item)
            if finalized:
                items.append(finalized)
                kept.append({
                    "id": finalized.get("id", item.get("id")),
                    "url": finalized["url"],
                    "title": finalized.get("title", ""),
                    "source_file_id": item.get("source_file_id", 0),
                    "duration": item.get("duration"),
                })
            else:
                changed = True
        if changed:
            lib["items"] = kept
            MaterialService._save_video_library(db, course, lib)
        return items

    @staticmethod
    def _normalize_video_item(item: Dict[str, Any], source_file_id: int) -> Optional[Dict[str, Any]]:
        url = str(item.get("url") or "").strip()
        if not url:
            return None
        return {
            "id": str(item.get("id") or f"v-{uuid.uuid4().hex[:12]}"),
            "url": url,
            "title": str(item.get("title") or url),
            "source_file_id": source_file_id,
            "duration": item.get("duration"),
        }

    @staticmethod
    def append_course_videos_from_material(
        db: Session,
        course: Course,
        chapter_file: ChapterFile,
        text: str,
        user_focus: str = "",
    ) -> List[Dict[str, Any]]:
        model = MaterialService._resolve_knowledge_model()
        generated = MaterialService._generate_bilibili_videos(
            chapter_file, text, user_focus, model, course_title=course.title or "",
        )
        lib = MaterialService._load_video_library(course)
        existing_urls = {
            str(i.get("url") or "").strip()
            for i in lib["items"] if isinstance(i, dict)
        }
        deleted = {str(u).strip() for u in lib["deleted_urls"]}
        added: List[Dict[str, Any]] = []
        for raw in generated.get("items") or []:
            if not isinstance(raw, dict):
                continue
            norm = MaterialService._normalize_video_item(raw, chapter_file.id)
            if not norm:
                continue
            finalized = MaterialService._finalize_video_item({**norm, **raw})
            if not finalized:
                continue
            norm = finalized
            if norm["url"] in existing_urls or norm["url"] in deleted:
                continue
            stored = {
                "id": norm.get("id"),
                "url": norm["url"],
                "title": norm.get("title", ""),
                "source_file_id": chapter_file.id,
                "duration": norm.get("duration"),
            }
            lib["items"].append(stored)
            existing_urls.add(norm["url"])
            added.append(norm)
        if not added:
            search_query = MaterialService._extract_video_search_query(
                chapter_file, text, user_focus, MaterialService._resolve_knowledge_model(),
                course_title=course.title or "",
            )
            for hit in MaterialService._video_items_from_search(
                search_query, material=text, course_title=course.title or "",
            ):
                norm = MaterialService._normalize_video_item(hit, chapter_file.id)
                if not norm:
                    continue
                finalized = MaterialService._finalize_video_item(norm)
                if not finalized or finalized["url"] in existing_urls or finalized["url"] in deleted:
                    continue
                lib["items"].append({
                    "id": finalized.get("id", norm.get("id")),
                    "url": finalized["url"],
                    "title": finalized.get("title", ""),
                    "source_file_id": chapter_file.id,
                    "duration": finalized.get("duration"),
                })
                existing_urls.add(finalized["url"])
                added.append(finalized)
                break
        if added:
            MaterialService._save_video_library(db, course, lib)
        return added

    @staticmethod
    def add_course_video(
        db: Session, course: Course, url: str, title: str = "",
    ) -> Dict[str, Any]:
        url = url.strip()
        if not url:
            raise ValueError("URL is required")
        lib = MaterialService._load_video_library(course)
        for item in lib["items"]:
            if isinstance(item, dict) and str(item.get("url") or "").strip() == url:
                raise ValueError("URL already in list")
        lib["deleted_urls"] = [u for u in lib["deleted_urls"] if str(u).strip() != url]
        row = MaterialService._normalize_video_item({"url": url, "title": title or url}, 0)
        if not row:
            raise ValueError("Invalid URL")
        finalized = MaterialService._finalize_video_item(row)
        if not finalized:
            raise ValueError("Invalid or unsupported video URL")
        lib["items"].append({
            "id": finalized["id"],
            "url": finalized["url"],
            "title": finalized.get("title", url),
            "source_file_id": 0,
            "duration": finalized.get("duration"),
        })
        MaterialService._save_video_library(db, course, lib)
        return finalized

    @staticmethod
    def delete_course_video(db: Session, course: Course, video_id: str) -> bool:
        lib = MaterialService._load_video_library(course)
        removed_url = ""
        kept: List[Dict[str, Any]] = []
        for item in lib["items"]:
            if not isinstance(item, dict):
                continue
            if str(item.get("id") or "") == video_id:
                removed_url = str(item.get("url") or "").strip()
            else:
                kept.append(item)
        if not removed_url:
            return False
        lib["items"] = kept
        if removed_url and removed_url not in lib["deleted_urls"]:
            lib["deleted_urls"].append(removed_url)
        MaterialService._save_video_library(db, course, lib)
        return True

    @staticmethod
    def course_video_content(db: Session, course: Course) -> Dict[str, Any]:
        return {"items": MaterialService.get_course_video_items(db, course)}

    @staticmethod
    def _sanitize_mcq_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            normalized = QuizService._normalize_question(item, i, "medium")
            if normalized:
                normalized["id"] = f"q{len(out) + 1}"
                out.append(normalized)
        return out

    @staticmethod
    def _resolve_quiz_generation_model() -> str:
        """Fast, reliable model for chunked MCQ/fill-blank when LoRA is slow or unavailable."""
        preferred = os.getenv("OLLAMA_MODEL_QUIZ_FALLBACK", ollama_service.model_chat)
        resolved = ollama_service.resolve_model(preferred)
        if resolved:
            return resolved
        return QuizLoRAService.resolve_quiz_model()

    @staticmethod
    def _parse_video_items(raw: Any) -> List[Dict[str, Any]]:
        items: List[Any] = []
        if isinstance(raw, dict):
            items = raw.get("items") or raw.get("videos") or [raw]
        elif isinstance(raw, list):
            items = raw
        out: List[Dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            out.append({
                "title": str(item.get("title") or url),
                "url": url,
                "duration": item.get("duration"),
            })
        return out

    @staticmethod
    def _is_playable_bilibili_url(url: str) -> bool:
        u = (url or "").lower()
        if "search.bilibili.com" in u:
            return False
        return bool(re.search(r"BV[\w]{10,}", url, re.I) or re.search(r"/video/av\d+", u, re.I))

    @staticmethod
    def _bilibili_search_videos(query: str, page_size: int = 12) -> List[Dict[str, Any]]:
        """Search Bilibili via the WBI endpoint (works without auth)."""
        q = MaterialService._clean_video_search_terms(query)
        if not q:
            return []
        try:
            resp = requests.get(
                "https://api.bilibili.com/x/web-interface/wbi/search/type",
                params={
                    "search_type": "video",
                    "keyword": q,
                    "page": 1,
                    "page_size": page_size,
                },
                headers=MaterialService._bilibili_api_headers(),
                timeout=15,
            )
            if resp.status_code != 200:
                return []
            payload = resp.json()
            if payload.get("code") != 0:
                return []
            hits = payload.get("data", {}).get("result") or []
            results: List[Dict[str, Any]] = []
            for hit in hits:
                bvid = str(hit.get("bvid") or "").strip()
                if not bvid:
                    continue
                title = re.sub(r"<[^>]+>", "", str(hit.get("title") or "")).strip()
                if not title:
                    title = MaterialService._fetch_bilibili_title(bvid)
                if not title or not MaterialService._is_meaningful_video_title(title):
                    continue
                results.append({
                    "title": title,
                    "url": f"https://www.bilibili.com/video/{bvid}",
                    "duration": hit.get("duration") or hit.get("length"),
                })
            return results
        except Exception:
            return []

    @staticmethod
    def _video_search_keywords(query: str, material: str = "", course_title: str = "") -> set[str]:
        words: set[str] = set()
        for src in (query, course_title, material[:4000]):
            for w in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{3,}", src):
                words.add(w.lower())
        return words

    @staticmethod
    def _video_relevance_score(title: str, keywords: set[str]) -> float:
        if not title or not keywords:
            return 0.0
        tl = title.lower()
        hits = sum(1 for k in keywords if k in tl)
        return hits / max(len(keywords), 1)

    @staticmethod
    def _bilibili_search_first_video(query: str) -> Optional[Dict[str, Any]]:
        hits = MaterialService._bilibili_search_videos(query, page_size=5)
        return hits[0] if hits else None

    @staticmethod
    def _video_items_from_search(
        query: str,
        material: str = "",
        course_title: str = "",
        max_items: int = 2,
    ) -> List[Dict[str, Any]]:
        candidates = MaterialService._bilibili_search_videos(query, page_size=12)
        if not candidates:
            return []
        keywords = MaterialService._video_search_keywords(query, material, course_title)
        scored = [
            (MaterialService._video_relevance_score(c["title"], keywords), c)
            for c in candidates
        ]
        scored.sort(key=lambda row: row[0], reverse=True)
        out: List[Dict[str, Any]] = []
        seen_urls: set[str] = set()
        for score, candidate in scored:
            if score <= 0 and out:
                continue
            url = candidate["url"]
            if url in seen_urls:
                continue
            seen_urls.add(url)
            row = dict(candidate)
            row["embed_url"] = MaterialService.bilibili_embed_url(url)
            out.append(row)
            if len(out) >= max_items:
                break
        if not out and scored:
            row = dict(scored[0][1])
            row["embed_url"] = MaterialService.bilibili_embed_url(row["url"])
            out.append(row)
        return out

    @staticmethod
    def _is_low_quality_fill_blank(question: str) -> bool:
        q = (question or "").strip()
        if "___" not in q:
            return True
        ql = q.lower()
        generic_markers = (
            "key term for", "the keyword", "keyword for", "section ", "best describes",
        )
        if any(m in ql for m in generic_markers):
            return True
        if re.search(r"https?://|www\.|\.com\b|\.org\b|freerangestock", q, re.I):
            return True
        if re.search(r"\b[A-Z]{2,5}\s*\d{3,5}\b", q):
            return True
        stripped = re.sub(r"___+", "", q).strip()
        min_len = 12 if re.search(r"[\u4e00-\u9fff]", q) else 20
        if len(stripped) < min_len:
            return True
        words = re.findall(r"[\w\u4e00-\u9fff]+", q.replace("___", ""))
        if words:
            cap = sum(1 for w in words if w[:1].isupper())
            if cap / len(words) > 0.55 and len(q) < 140:
                return True
        return False

    @staticmethod
    def _is_noise_line(line: str) -> bool:
        s = line.strip()
        if not s or len(s) < 8:
            return True
        low = s.lower()
        if re.search(r"https?://|www\.|\.com|freerangestock|copyright|all rights reserved", low):
            return True
        if re.match(r"^(page\s*)?\d+$", low, re.I):
            return True
        if re.match(r"^[A-Z]{2,5}\s*\d{3,5}\b", s) and len(s.split()) <= 12:
            return True
        return False

    @staticmethod
    def _clean_study_text(text: str) -> str:
        lines: List[str] = []
        for raw in (text or "").splitlines():
            line = re.sub(r"https?://\S+", "", raw).strip()
            if MaterialService._is_noise_line(line):
                continue
            if len(line) >= 12:
                lines.append(line)
        return "\n".join(lines)

    @staticmethod
    def _is_valid_blank_term(term: str) -> bool:
        t = (term or "").strip()
        if len(t) < 2 or len(t) > 36:
            return False
        low = t.lower()
        if low in {"the", "and", "for", "with", "from", "that", "this", "are", "was", "were", "section"}:
            return False
        if re.search(r"https?://|www\.|\.com\b", t, re.I):
            return False
        if re.match(r"^[A-Z]{2,5}\s*\d{3,5}$", t):
            return False
        if re.match(r"^[A-Z]{2,5}\s*\d{3,5}\s", t):
            return False
        if re.match(r"^(business|professional|communication)\b", low) and len(t.split()) <= 2:
            return False
        return True

    @staticmethod
    def _extract_blankable_terms(sentence: str, limit: int = 8) -> List[str]:
        terms: List[str] = []
        patterns = [
            r'[「『"\u201c]([^」』"\u201d]{2,30})[」』"\u201d]',
            r"\*\*([^*]{2,30})\*\*",
            r"`([^`]{2,30})`",
            r"(?:称为|叫做|是指|定义为)[「『\"]?([^」』\"\n。，,；;]{2,20})",
            r"([^\s，,。]{2,16})(?:是指|定义为|叫做)",
            r"(?:is defined as|is called|is known as|refers to)\s+([A-Za-z][\w\s-]{1,28})",
            r"([A-Za-z][\w\s-]{2,28})\s+(?:is defined as|is called|is known as|refers to)",
        ]
        for pat in patterns:
            for m in re.findall(pat, sentence):
                term = str(m).strip(" \"'「」『』，,。;；")
                if MaterialService._is_valid_blank_term(term) and term not in terms:
                    terms.append(term)
                if len(terms) >= limit:
                    return terms
        return terms

    @staticmethod
    def _is_generic_fill_blank_explanation(text: str) -> bool:
        low = (text or "").strip().lower()
        if not low:
            return True
        markers = (
            "answer comes from a key term",
            "answer comes from the uploaded material",
            "from the uploaded material",
            "from the material.",
        )
        return any(m in low for m in markers)

    @staticmethod
    def _fill_blank_explanation(sentence: str, term: str, question: str = "") -> str:
        answer = (term or "").strip()
        base = (question or sentence or "").strip()
        if "___" in base:
            filled = re.sub(r"___+", answer, base, count=1)
        else:
            filled = base
        return f"Correct answer: {answer}. {filled}"

    @staticmethod
    def _pick_blank_term(sentence: str) -> Optional[str]:
        for term in MaterialService._extract_blankable_terms(sentence, limit=8):
            return term
        patterns = [
            r"\b([A-Z][A-Za-z\-]{4,}(?:\s+[a-z]{2,}){0,2})\s+(?:is|are|means|refers to|定义为|是指|叫做)\b",
            r"(?:is|are|means|refers to|定义为|是指|叫做)\s+[「『\"']?([^」』\"'\n。，,；;]{2,40})",
            r"\(([^()]{3,40})\)",
            r"[:：]\s*([A-Za-z\u4e00-\u9fff][\w\s\u4e00-\u9fff-]{2,36})\s*(?:[。.,]|$)",
        ]
        for pat in patterns:
            for m in re.findall(pat, sentence):
                term = str(m).strip(" \"'「」『』，,。;；")
                if MaterialService._is_valid_blank_term(term):
                    return term
        stop = {
            "which", "where", "there", "their", "these", "those", "about", "after",
            "before", "other", "would", "could", "should", "because", "through",
        }
        words = [
            w for w in re.findall(r"\b[A-Za-z]{5,}\b", sentence)
            if w.lower() not in stop
        ]
        if words:
            return max(words, key=len)
        cjk = re.findall(r"[\u4e00-\u9fff]{2,8}", sentence)
        if cjk:
            return max(cjk, key=len)
        return None

    @staticmethod
    def _enrich_fill_blank_item(item: Dict[str, Any], source_sentence: str = "") -> Dict[str, Any]:
        row = dict(item)
        answers = row.get("answers") or row.get("answer") or []
        if isinstance(answers, str):
            answers = [answers]
        answers = [str(a).strip() for a in answers if str(a).strip()]
        if not answers and source_sentence:
            picked = MaterialService._pick_blank_term(source_sentence)
            if picked:
                answers = [picked]
        if not answers:
            picked = MaterialService._pick_blank_term(str(row.get("question") or ""))
            if picked:
                answers = [picked]
        if answers:
            row["answers"] = answers
        term = answers[0] if answers else ""
        question = str(row.get("question") or "")
        sentence = source_sentence or question.replace("___", term)
        if term and MaterialService._is_generic_fill_blank_explanation(str(row.get("explanation") or "")):
            row["explanation"] = MaterialService._fill_blank_explanation(sentence, term, question)
        return row

    @staticmethod
    def _fill_blank_from_text_heuristic(text: str, start_index: int = 0, max_items: int = 12) -> List[Dict[str, Any]]:
        clean = MaterialService._clean_study_text(text)
        sentences = re.split(r"(?<=[。.!?！？])\s*", clean.replace("\r", ""))
        items: List[Dict[str, Any]] = []
        seen_questions: set[str] = set()

        for sent in sentences:
            sent = sent.strip()
            if len(sent) < 24 or MaterialService._is_noise_line(sent):
                continue
            term = MaterialService._pick_blank_term(sent)
            if not term:
                continue
            try:
                blanked, n = re.subn(re.escape(term), "___", sent, count=1, flags=re.IGNORECASE)
            except re.error:
                continue
            if n == 0 or MaterialService._is_low_quality_fill_blank(blanked):
                continue
            key = blanked.lower()
            if key in seen_questions:
                continue
            seen_questions.add(key)
            item = MaterialService._enrich_fill_blank_item({
                "id": f"fb{start_index + len(items) + 1}",
                "question": MaterialService._sanitize_question_text(blanked),
                "answers": [term],
                "explanation": "",
            }, source_sentence=sent)
            if item.get("answers"):
                items.append(item)
            if len(items) >= max_items:
                return items
        return items

    @staticmethod
    def _fill_blank_dedup_key(item: Dict[str, Any]) -> str:
        q = re.sub(r"\s+", " ", str(item.get("question") or "").lower().strip())
        q = re.sub(r"___+", "___", q)
        answers = sorted(
            str(a).lower().strip()
            for a in (item.get("answers") or [])
            if str(a).strip()
        )
        return f"{q}|{'|'.join(answers)}"

    @staticmethod
    def _fill_blank_semantic_key(item: Dict[str, Any]) -> str:
        q = re.sub(r"___+", "", str(item.get("question") or "").lower())
        q = re.sub(r"[^\w\u4e00-\u9fff]", "", q)
        answers = sorted(
            str(a).lower().strip()
            for a in (item.get("answers") or [])
            if str(a).strip()
        )
        return f"{q}|{'|'.join(answers)}"

    @staticmethod
    def _dedupe_fill_blank_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        seen_exact: set[str] = set()
        seen_semantic: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            q = str(item.get("question") or "").strip()
            if not q or MaterialService._is_low_quality_fill_blank(q):
                continue
            exact = MaterialService._fill_blank_dedup_key(item)
            semantic = MaterialService._fill_blank_semantic_key(item)
            if exact in seen_exact or semantic in seen_semantic:
                continue
            seen_exact.add(exact)
            seen_semantic.add(semantic)
            out.append(MaterialService._enrich_fill_blank_item(dict(item)))
        for i, item in enumerate(out):
            item["id"] = f"fb{i + 1}"
        return out

    @staticmethod
    def _resolve_knowledge_model() -> str:
        """Use chat/general model for long summaries — not quiz LoRA."""
        preferred = os.getenv("OLLAMA_MODEL_KNOWLEDGE", ollama_service.model_chat)
        resolved = ollama_service.resolve_model(preferred)
        if resolved:
            return resolved
        return QuizLoRAService.resolve_quiz_model()

    @staticmethod
    def _ollama_usable() -> bool:
        return ollama_service.is_available() and (
            ollama_service.resolve_model(ollama_service.model_chat) is not None
            or ollama_service.resolve_model(ollama_service.model_quiz) is not None
        )

    @staticmethod
    def _knowledge_from_text_heuristic(text: str, label: str) -> Dict[str, Any]:
        chunks = MaterialService._text_chunks(text[:30000], size=2200)
        sections = []
        for i, chunk in enumerate(chunks[:12]):
            points = []
            for line in chunk.splitlines():
                line = line.strip(" •-\t")
                if 10 <= len(line) <= 320:
                    points.append(line)
                if len(points) >= 10:
                    break
            if not points:
                sentences = re.split(r"(?<=[.!?。！？])\s+", chunk)
                for sent in sentences:
                    sent = sent.strip()
                    if 20 <= len(sent) <= 320:
                        points.append(sent)
                    if len(points) >= 8:
                        break
            if points:
                sections.append({"heading": f"Section {i + 1}", "points": points[:10]})
        if not sections:
            sections = [{"heading": "Overview", "points": [f"Review the material in {label} carefully."]}]
        return {"title": f"Detailed Summary: {label}", "sections": sections}

    @staticmethod
    def _artifact_out(a: MaterialArtifact) -> Dict[str, Any]:
        content = dict(a.content or {})
        if a.artifact_type == "video":
            items = content.get("items") or []
            for item in items:
                if isinstance(item, dict) and item.get("url"):
                    item["embed_url"] = MaterialService.video_embed_url(str(item["url"]))
        return {
            "id": a.id,
            "file_id": a.file_id,
            "artifact_type": a.artifact_type,
            "parent_id": a.parent_id,
            "user_focus": a.user_focus,
            "content": content,
            "pos_x": a.pos_x or 0,
            "pos_y": a.pos_y or 0,
            "label": a.user_focus or MaterialService._default_label(a.artifact_type, a.id),
            "created_at": a.created_at.isoformat() if a.created_at else "",
        }

    @staticmethod
    def _default_label(artifact_type: str, artifact_id: int = 0) -> str:
        return ARTIFACT_LABELS.get(artifact_type, artifact_type.replace("_", " ").title())

    @staticmethod
    def _sanitize_question_text(text: str) -> str:
        t = (text or "").strip()
        t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
        t = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", t)
        t = re.sub(r"^[\*\-•●▪◦]+\s*", "", t)
        t = re.sub(r"^\d+[\.\)、]\s*", "", t)
        return t.strip()

    @staticmethod
    def _parse_requested_question_count(user_focus: str) -> Optional[int]:
        if not user_focus:
            return None
        patterns = [
            r"(\d+)\s*(道题|题|questions?|qs?)\b",
            r"(?:generate|create|make|生成|出)\s*(\d+)",
            r"(\d+)\s*[-]?\s*question",
        ]
        for pat in patterns:
            m = re.search(pat, user_focus, re.I)
            if m:
                return min(50, max(1, int(m.group(1))))
        return None

    @staticmethod
    def _is_pure_count_instruction(user_focus: str) -> bool:
        if not user_focus:
            return False
        stripped = user_focus.strip()
        return bool(re.match(
            r"^(generate|create|make|生成|出)?\s*\d+\s*(道题|题|questions?|qs?)\s*$",
            stripped,
            re.I,
        ))

    @staticmethod
    def _ppt_slide_chunks(chapter_file: ChapterFile) -> List[str]:
        path = Path(chapter_file.file_path) if chapter_file.file_path else None
        if path and path.suffix.lower() in (".ppt", ".pptx") and path.exists():
            try:
                from pptx import Presentation  # type: ignore
                prs = Presentation(str(path))
                slides: List[str] = []
                for slide in prs.slides:
                    parts = []
                    for shape in slide.shapes:
                        if hasattr(shape, "text") and shape.text.strip():
                            parts.append(shape.text.strip())
                    if parts:
                        cleaned = MaterialService._clean_study_text("\n".join(parts))
                        if cleaned.strip():
                            slides.append(cleaned)
                if slides:
                    return slides
            except Exception:
                pass
        text = chapter_file.extracted_text or ""
        if SLIDE_SEP in text:
            return [
                MaterialService._clean_study_text(s)
                for s in text.split(SLIDE_SEP)
                if s.strip()
            ]
        return []

    @staticmethod
    def _default_position(db: Session, file_id: int, artifact_type: str) -> tuple[float, float]:
        count = (
            db.query(MaterialArtifact)
            .filter(
                MaterialArtifact.file_id == file_id,
                MaterialArtifact.artifact_type == artifact_type,
            )
            .count()
        )
        bx, by = ICON_OFFSETS.get(artifact_type, (0, 200))
        return bx + count * 36, by + count * 28

    @staticmethod
    def get_file(db: Session, user_id: int, file_id: int) -> Optional[ChapterFile]:
        return (
            db.query(ChapterFile)
            .join(Course, Course.id == ChapterFile.course_id)
            .filter(ChapterFile.id == file_id, Course.user_id == user_id)
            .first()
        )

    @staticmethod
    def get_artifact(db: Session, user_id: int, artifact_id: int) -> Optional[MaterialArtifact]:
        return (
            db.query(MaterialArtifact)
            .join(ChapterFile, ChapterFile.id == MaterialArtifact.file_id)
            .join(Course, Course.id == ChapterFile.course_id)
            .filter(MaterialArtifact.id == artifact_id, Course.user_id == user_id)
            .first()
        )

    @staticmethod
    def list_artifacts(db: Session, file_id: int) -> List[MaterialArtifact]:
        return (
            db.query(MaterialArtifact)
            .filter(MaterialArtifact.file_id == file_id)
            .order_by(MaterialArtifact.created_at.asc())
            .all()
        )

    @staticmethod
    def _text_chunks(text: str, size: int = 2200) -> List[str]:
        text = (text or "").strip()
        if not text:
            return ["Course material"]
        parts = re.split(r"\n\s*\n", text)
        chunks: List[str] = []
        buf = ""
        for part in parts:
            piece = part.strip()
            if not piece:
                continue
            if len(buf) + len(piece) + 2 > size and buf:
                chunks.append(buf)
                buf = piece
            else:
                buf = f"{buf}\n\n{piece}" if buf else piece
        if buf:
            chunks.append(buf)
        if not chunks:
            for i in range(0, len(text), size):
                chunks.append(text[i:i + size])
        return chunks

    @staticmethod
    def _questions_per_chunk(chunk: str) -> int:
        words = len(re.findall(r"\w+", chunk))
        return max(2, min(8, words // 120 + 2))

    @staticmethod
    def _suppressed_types(chapter_file: ChapterFile) -> set[str]:
        raw = chapter_file.suppressed_bootstrap_types or []
        return {str(t) for t in raw if t}

    @staticmethod
    def _suppress_bootstrap_type(db: Session, chapter_file: ChapterFile, artifact_type: str) -> None:
        if artifact_type not in MaterialService.ROOT_TYPES:
            return
        suppressed = list(MaterialService._suppressed_types(chapter_file))
        if artifact_type not in suppressed:
            suppressed.append(artifact_type)
            chapter_file.suppressed_bootstrap_types = suppressed
            db.commit()

    @staticmethod
    def _unsuppress_bootstrap_type(db: Session, chapter_file: ChapterFile, artifact_type: str) -> None:
        suppressed = [t for t in MaterialService._suppressed_types(chapter_file) if t != artifact_type]
        if len(suppressed) != len(MaterialService._suppressed_types(chapter_file)):
            chapter_file.suppressed_bootstrap_types = suppressed
            db.commit()

    @staticmethod
    def ensure_bootstrap(db: Session, chapter_file: ChapterFile) -> List[MaterialArtifact]:
        existing_roots = MaterialService.list_artifacts(db, chapter_file.id)
        have = {a.artifact_type for a in existing_roots}
        suppressed = MaterialService._suppressed_types(chapter_file)
        created = list(existing_roots)
        text = MaterialService._material_text(chapter_file)
        if not text.strip():
            return MaterialService.list_artifacts(db, chapter_file.id)

        for atype in MaterialService.ROOT_TYPES:
            if atype in have or atype in suppressed:
                continue
            course = db.query(Course).filter(Course.id == chapter_file.course_id).first()
            if atype == "video":
                if course and text.strip():
                    MaterialService.append_course_videos_from_material(
                        db, course, chapter_file, text,
                    )
                content = MaterialService.course_video_content(db, course) if course else {"items": []}
            else:
                content = MaterialService._generate_artifact(
                    db, chapter_file, atype, text, user_focus="",
                )
            if content:
                px, py = MaterialService._default_position(db, chapter_file.id, atype)
                row = MaterialArtifact(
                    file_id=chapter_file.id,
                    artifact_type=atype,
                    user_focus=MaterialService._default_label(atype),
                    content=content,
                    pos_x=px,
                    pos_y=py,
                )
                db.add(row)
                created.append(row)
        if len(created) > len(existing_roots):
            db.commit()
        return MaterialService.list_artifacts(db, chapter_file.id)

    @staticmethod
    def _generate_artifact(
        db: Session,
        chapter_file: ChapterFile,
        artifact_type: str,
        text: str,
        user_focus: str = "",
        fast: bool = False,
    ) -> Optional[Dict[str, Any]]:
        if not MaterialService._ollama_usable():
            if artifact_type == "fill_blank":
                heuristic = MaterialService._fill_blank_from_text_heuristic(text, 0)
                if heuristic:
                    return {"items": MaterialService._dedupe_fill_blank_items(heuristic)}
            if artifact_type == "knowledge":
                return MaterialService._knowledge_from_text_heuristic(text, chapter_file.filename)
            return MaterialService._fallback_artifact(
                artifact_type, chapter_file.filename, user_focus, text,
            )

        if artifact_type in ("mcq", "fill_blank") and QuizLoRAService.is_enabled() and not fast:
            slide_chunks = MaterialService._ppt_slide_chunks(chapter_file) if artifact_type == "fill_blank" else []
            requested = MaterialService._parse_requested_question_count(user_focus)
            if requested:
                quiz_length = requested
            elif artifact_type == "fill_blank" and slide_chunks:
                quiz_length = len(slide_chunks)
            else:
                quiz_length = max(8, MaterialService._questions_per_chunk(text[:4000]) * 2)
            lora_result = QuizLoRAService.generate_quiz_from_material(
                text,
                quiz_length=quiz_length,
                question_types=[artifact_type] if artifact_type in ("mcq", "fill_blank") else ["mcq", "fill_blank"],
            )
            items = lora_result.get(artifact_type) or lora_result.get("questions") or []
            if requested:
                items = items[:requested]
            if items:
                if artifact_type == "mcq":
                    items = MaterialService._sanitize_mcq_items(items)
                elif artifact_type == "fill_blank":
                    items = MaterialService._dedupe_fill_blank_items(items)
                QuizLoRAService.store_training_sample(
                    db,
                    course_material=text,
                    questions=lora_result.get("questions") or items,
                    course_id=chapter_file.course_id,
                    source="material_bootstrap",
                )
                return {"items": items}

        model = MaterialService._resolve_quiz_generation_model()
        focus_line = f"\nUser focus: {user_focus}" if user_focus else ""
        few_shot = ""

        if artifact_type in ("mcq", "fill_blank"):
            return MaterialService._generate_comprehensive_questions(
                db, chapter_file, artifact_type, text, user_focus, model, few_shot, fast=fast,
            )
        if artifact_type == "knowledge":
            return MaterialService._generate_comprehensive_knowledge(
                chapter_file, text, user_focus,
            )
        if artifact_type == "video":
            course = db.query(Course).filter(Course.id == chapter_file.course_id).first()
            if course and text.strip():
                MaterialService.append_course_videos_from_material(
                    db, course, chapter_file, text, user_focus,
                )
            return MaterialService.course_video_content(db, course) if course else {"items": []}
        return None

    @staticmethod
    def _generate_comprehensive_questions(
        db: Session,
        chapter_file: ChapterFile,
        artifact_type: str,
        text: str,
        user_focus: str,
        model: str,
        few_shot: str,
        fast: bool = False,
    ) -> Dict[str, Any]:
        if artifact_type == "fill_blank":
            text = MaterialService._clean_study_text(text[:20000])
            slide_chunks = MaterialService._ppt_slide_chunks(chapter_file)
            chunks = slide_chunks if slide_chunks else MaterialService._text_chunks(text[:20000])
            if fast and len(chunks) > 8:
                chunks = chunks[:8]
        else:
            chunks = MaterialService._text_chunks(text[:20000])
            if fast:
                chunks = chunks[:3]

        requested_total = MaterialService._parse_requested_question_count(user_focus)
        focus_topic = ""
        if user_focus and not MaterialService._is_pure_count_instruction(user_focus):
            focus_topic = user_focus.strip()
            chunks = [f"Emphasis: {focus_topic}\n\n{c}" for c in chunks]

        all_items: List[Dict[str, Any]] = []
        q_index = 0

        for ci, chunk in enumerate(chunks):
            if requested_total:
                n = max(1, requested_total // len(chunks))
                if ci < requested_total % len(chunks):
                    n += 1
                if artifact_type == "fill_blank" and len(all_items) >= requested_total:
                    break
            elif artifact_type == "fill_blank":
                n = 1
            else:
                n = MaterialService._questions_per_chunk(chunk)

            if artifact_type == "mcq":
                prompt = f"""Create exactly {n} multiple-choice questions about the SUBJECT MATTER in this study material section.
Do NOT create questions about quiz instructions, question counts, or how to generate quizzes.
Section {ci + 1} of {len(chunks)}:
{chunk[:6000]}
{few_shot}
Return JSON array. Each item: id, question, options (4 with id A-D and text WITHOUT letter prefix), correct_answer (vary among A, B, C, D across questions), explanation.
Cover distinct concepts from the material; do not repeat."""
            else:
                prompt = f"""Create exactly {n} fill-in-the-blank question(s) from the study material below.

STRICT RULES:
1. Each question MUST be a real sentence copied from the material, with ONE important term/phrase replaced by ___.
2. The blank must be a meaningful concept, technical term, or key phrase that appears in that sentence.
3. Do NOT write meta questions like "The key term for section X is ___".
4. Do NOT prefix questions with *, bullets, or numbering.
5. Write questions in the same language as the material.

Section {ci + 1} of {len(chunks)} (one slide/page):
{chunk[:6000]}

Return JSON array. Each item: id, question (with ___), answers (array of correct phrases), explanation (must state the correct answer and quote the completed sentence from the material)."""

            try:
                raw = ollama_service.generate_json(prompt, temperature=0.35, model=model)
                batch = MaterialService._extract_items(raw, artifact_type, q_index, chunk)[:n]
                all_items.extend(batch)
                q_index += len(batch)
                if requested_total and len(all_items) >= requested_total:
                    break
            except Exception:
                batch = []

            if artifact_type == "fill_blank" and not batch:
                batch = MaterialService._fill_blank_from_text_heuristic(chunk, q_index, max_items=n)
                q_index += len(batch)
                all_items.extend(batch)
            elif artifact_type == "mcq" and not batch:
                fb = MaterialService._fallback_artifact(
                    artifact_type, chapter_file.filename, user_focus or f"section {ci + 1}",
                )
                for item in (fb.get("items") or [])[:n]:
                    item = dict(item)
                    item["id"] = f"mc{q_index + 1}"
                    q_index += 1
                    all_items.append(item)

        if not all_items:
            if artifact_type == "fill_blank":
                heuristic = MaterialService._fill_blank_from_text_heuristic(text, 0)
                if heuristic:
                    return {"items": MaterialService._dedupe_fill_blank_items(heuristic)}
            return MaterialService._fallback_artifact(artifact_type, chapter_file.filename, user_focus)
        if requested_total:
            all_items = all_items[:requested_total]
            if artifact_type == "fill_blank" and len(all_items) < requested_total:
                extra = MaterialService._fill_blank_from_text_heuristic(
                    text, len(all_items), max_items=requested_total - len(all_items),
                )
                all_items.extend(extra)
                all_items = all_items[:requested_total]
        if all_items:
            if artifact_type == "mcq":
                all_items = MaterialService._sanitize_mcq_items(all_items)
            elif artifact_type == "fill_blank":
                all_items = MaterialService._dedupe_fill_blank_items(all_items)
            QuizLoRAService.store_training_sample(
                db,
                course_material=text,
                questions=all_items[:24],
                course_id=chapter_file.course_id,
                source="material_chunk",
            )
        return {"items": all_items}

    @staticmethod
    def _parse_knowledge_json(raw: Any) -> tuple[str, List[Dict[str, Any]]]:
        """Normalize Ollama JSON into title + section list."""
        title = ""
        sections: List[Dict[str, Any]] = []
        if isinstance(raw, dict):
            title = str(raw.get("title") or "").strip()
            items = raw.get("sections") or raw.get("items") or []
            if isinstance(items, list):
                sections = [s for s in items if isinstance(s, dict)]
        elif isinstance(raw, list):
            sections = [s for s in raw if isinstance(s, dict) and (s.get("heading") or s.get("points"))]
        return title, sections

    @staticmethod
    def _merge_knowledge_sections(sections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        merged: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for sec in sections:
            heading = str(sec.get("heading") or "").strip()
            if not heading:
                continue
            key = heading.lower()
            points = [str(p).strip() for p in (sec.get("points") or []) if str(p).strip()]
            if not points:
                continue
            if key in seen:
                for row in merged:
                    if row["heading"].lower() == key:
                        existing = set(row["points"])
                        row["points"].extend(p for p in points if p not in existing)
                        break
            else:
                seen.add(key)
                merged.append({"heading": heading, "points": points[:16]})
        return merged

    @staticmethod
    def _generate_comprehensive_knowledge(
        chapter_file: ChapterFile,
        text: str,
        user_focus: str,
    ) -> Dict[str, Any]:
        full_text = MaterialService._clean_study_text(text[:50000])
        if not full_text.strip():
            raise ValueError("No extractable text in uploaded file")

        model = MaterialService._resolve_knowledge_model()
        focus_line = f"\nUser focus: {user_focus}" if user_focus else ""
        chunks = MaterialService._text_chunks(full_text, size=4500)
        if not chunks:
            chunks = [full_text[:4500]]

        title = f"Detailed Summary: {chapter_file.filename}"
        all_sections: List[Dict[str, Any]] = []

        for ci, chunk in enumerate(chunks[:14]):
            prompt = f"""You are writing detailed English lecture notes (like a full PPT handout) for students.

Document section {ci + 1} of {len(chunks)} from "{chapter_file.filename}":
{chunk[:4200]}
{focus_line}

Return ONLY one JSON object (not an array) with this shape:
{{
  "title": "short English title (section 1 only)",
  "sections": [
    {{
      "heading": "Topic name in English",
      "points": [
        "Term: definition — full explanation with context from the material",
        "Rule / condition: when X then Y — include examples",
        "Comparison or formula: label each part clearly"
      ]
    }}
  ]
}}

STRICT RULES:
- ALL English (headings and points), even if source is Chinese
- Produce 3–6 sections for this chunk, each with 6–10 detailed points (not one-liners)
- Each point should be a full sentence with term, definition, or procedural detail
- Extract real content only — no generic study advice"""
            try:
                raw = ollama_service.generate_json(prompt, temperature=0.35, model=model)
                chunk_title, chunk_sections = MaterialService._parse_knowledge_json(raw)
                if chunk_title and ci == 0:
                    title = chunk_title
                all_sections.extend(chunk_sections)
            except Exception:
                continue

        sections = MaterialService._merge_knowledge_sections(all_sections)
        total_points = sum(len(s.get("points") or []) for s in sections)

        if total_points < 24 and len(full_text) > 500:
            try:
                outline = ", ".join(s["heading"] for s in sections[:20]) or "full document"
                synth_prompt = f"""Expand these study notes into a comprehensive English summary document.

Source material (excerpt):
{full_text[:12000]}
{focus_line}

Existing outline: {outline}

Return ONLY one JSON object with 12–18 sections, each with 6–10 detailed points.
{{"title": "...", "sections": [{{"heading": "...", "points": ["..."]}}]}}"""
                raw = ollama_service.generate_json(synth_prompt, temperature=0.35, model=model)
                synth_title, synth_sections = MaterialService._parse_knowledge_json(raw)
                if synth_title:
                    title = synth_title
                synth = MaterialService._merge_knowledge_sections(synth_sections)
                if sum(len(s.get("points") or []) for s in synth) > total_points:
                    sections = synth
            except Exception:
                pass

        total_points = sum(len(s.get("points") or []) for s in sections)
        if len(sections) >= 2 and total_points >= 12:
            return {"title": title, "sections": sections}

        heuristic = MaterialService._knowledge_from_text_heuristic(full_text, chapter_file.filename)
        if len(sections) >= 1:
            heuristic["sections"] = MaterialService._merge_knowledge_sections(
                sections + heuristic.get("sections", []),
            )
            heuristic["title"] = title
        return heuristic

    @staticmethod
    def _clean_video_search_terms(raw: str) -> str:
        t = (raw or "").strip()
        noise = (
            r"\bch(?:apter)?\s*\d+\b", r"\bweek\s*\d+\b", r"\bsyllabus\b", r"\boverview\b",
            r"\blecture\s*\d+\b", r"\bslide\s*\d+\b", r"\bunit\s*\d+\b", r"\bpart\s*\d+\b",
            r"课程大纲", r"概述", r"简介",
        )
        for pat in noise:
            t = re.sub(pat, " ", t, flags=re.I)
        t = re.sub(r"[_\-/]+", " ", t)
        t = re.sub(r"\s+", " ", t).strip()
        return t

    @staticmethod
    def _extract_video_search_query(
        chapter_file: ChapterFile,
        text: str,
        user_focus: str,
        model: str,
        course_title: str = "",
    ) -> str:
        material = MaterialService._clean_study_text(text[:15000])
        focus_hint = ""
        if user_focus.strip() and not MaterialService._is_pure_count_instruction(user_focus):
            focus_hint = f"\nOptional user focus: {user_focus.strip()}"
        course_hint = ""
        if course_title.strip():
            course_hint = f"\nCourse name: {course_title.strip()}"

        prompt = f"""Analyze the study material below and produce ONE optimal Bilibili video search query.

Material:
{material[:9000]}
{course_hint}{focus_hint}

Rules:
- Summarize the MAIN topic/concept students need to learn from the material body
- Include the course subject when it helps (e.g. 商务沟通, operating systems)
- Do NOT use file names, slide numbers, week numbers, or generic words like "syllabus" / "overview"
- 4-12 words in Chinese or English (match the material language)
- Suitable for finding tutorial or lecture videos

Return ONLY JSON: {{"search_query": "your query here"}}"""

        knowledge_model = MaterialService._resolve_knowledge_model()
        try:
            raw = ollama_service.generate_json(
                prompt, temperature=0.2, model=knowledge_model,
            )
            if isinstance(raw, dict):
                query = MaterialService._clean_video_search_terms(
                    str(raw.get("search_query") or raw.get("query") or ""),
                )
                if len(query) >= 3:
                    return query[:80]
        except Exception:
            pass

        try:
            raw = ollama_service.generate(
                prompt + "\n\nReply with ONLY the search query string.",
                temperature=0.2,
                model=knowledge_model,
            )
            query = MaterialService._clean_video_search_terms((raw or "").strip().strip('"'))
            if len(query) >= 3:
                return query[:80]
        except Exception:
            pass

        sentences = re.split(r"(?<=[.!?。！？])\s+", material)
        for sent in sentences:
            sent = MaterialService._clean_video_search_terms(sent)
            if 12 <= len(sent) <= 80:
                return sent[:80]
        fallback = MaterialService._clean_video_search_terms(
            f"{course_title} {chapter_file.chapter_title or ''}".strip(),
        )
        return fallback[:80] or "university lecture"

    @staticmethod
    def _generate_bilibili_videos(
        chapter_file: ChapterFile,
        text: str,
        user_focus: str,
        model: str,
        course_title: str = "",
    ) -> Dict[str, Any]:
        search_query = MaterialService._extract_video_search_query(
            chapter_file, text, user_focus, model, course_title=course_title,
        )
        searched = MaterialService._video_items_from_search(
            search_query, material=text, course_title=course_title, max_items=2,
        )
        if searched:
            return {"items": searched}
        alt_query = MaterialService._clean_video_search_terms(
            f"{course_title} {chapter_file.chapter_title or ''}".strip(),
        )
        if alt_query and alt_query != search_query:
            searched = MaterialService._video_items_from_search(
                alt_query, material=text, course_title=course_title, max_items=2,
            )
            if searched:
                return {"items": searched}
        return {"items": []}

    @staticmethod
    def _extract_items(
        raw: Any,
        artifact_type: str,
        start_index: int,
        source_chunk: str = "",
    ) -> List[Dict[str, Any]]:
        items = QuizService._unwrap_questions(raw)
        if not items and isinstance(raw, list):
            items = raw
        if not items and isinstance(raw, dict):
            items = [raw]
        normalized = []
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            if artifact_type == "mcq":
                q = QuizService._normalize_question(item, start_index + i, "medium")
                if q:
                    q["id"] = f"q{start_index + len(normalized) + 1}"
                    q["question"] = MaterialService._sanitize_question_text(str(q.get("question") or ""))
                    normalized.append(q)
            else:
                qtext = str(item.get("question") or "").strip()
                if not qtext or MaterialService._is_low_quality_fill_blank(qtext):
                    continue
                answers = item.get("answers") or item.get("answer") or []
                if isinstance(answers, str):
                    answers = [answers]
                if not answers and source_chunk:
                    picked = MaterialService._pick_blank_term(qtext.replace("___", " "))
                    if picked and picked in source_chunk:
                        answers = [picked]
                    else:
                        for term in MaterialService._extract_blankable_terms(qtext.replace("___", " "), limit=3):
                            if term in source_chunk:
                                answers = [term]
                                break
                if not answers:
                    continue
                qid = str(item.get("id") or f"fb{start_index + len(normalized) + 1}")
                row = MaterialService._enrich_fill_blank_item({
                    "id": qid,
                    "question": MaterialService._sanitize_question_text(qtext),
                    "answers": [str(a) for a in answers],
                    "explanation": str(item.get("explanation") or ""),
                }, source_sentence=source_chunk)
                normalized.append(row)
        return normalized

    @staticmethod
    def _normalize_artifact_content(artifact_type: str, raw: Any) -> Dict[str, Any]:
        if artifact_type == "knowledge" and isinstance(raw, dict):
            return raw
        if artifact_type in ("fill_blank", "mcq", "video"):
            if artifact_type == "video":
                return {"items": MaterialService._parse_video_items(raw)}
            normalized = MaterialService._extract_items(raw, artifact_type, 0)
            return {"items": normalized}
        return {"items": []}

    @staticmethod
    def _fallback_artifact(
        artifact_type: str,
        filename: str,
        user_focus: str,
        source_text: str = "",
    ) -> Dict[str, Any]:
        label = user_focus or filename or "material"
        if artifact_type == "fill_blank":
            return {"items": []}
        if artifact_type == "mcq":
            items = []
            for i in range(6):
                items.append({
                    "id": f"mc{i + 1}",
                    "question": f"Which best describes {label}? (Section {i + 1})",
                    "options": [
                        {"id": "A", "text": "Core idea from material"},
                        {"id": "B", "text": "Common misconception"},
                        {"id": "C", "text": "Unrelated detail"},
                        {"id": "D", "text": "Edge case only"},
                    ],
                    "correct_answer": "A",
                    "explanation": "Based on uploaded material.",
                })
            return {"items": items}
        if artifact_type == "knowledge":
            return MaterialService._knowledge_from_text_heuristic(source_text or label, label)
        searched = MaterialService._video_items_from_search(label)
        if searched:
            return {"items": searched}
        return {"items": []}

    @staticmethod
    def hub_payload(db: Session, chapter_file: ChapterFile, bootstrap: bool = True) -> Dict[str, Any]:
        if bootstrap:
            MaterialService.ensure_bootstrap(db, chapter_file)
        artifacts = MaterialService.list_artifacts(db, chapter_file.id)
        icons = [MaterialService._artifact_out(a) for a in artifacts]
        return {
            "file": {
                "id": chapter_file.id,
                "course_id": chapter_file.course_id,
                "chapter_key": chapter_file.chapter_key,
                "chapter_title": chapter_file.chapter_title,
                "filename": chapter_file.filename,
                "file_type": chapter_file.file_type,
            },
            "icons": icons,
            "ollama_model": QuizLoRAService.resolve_quiz_model(),
        }

    @staticmethod
    def update_layout(db: Session, file_id: int, positions: Dict[int, Dict[str, float]]) -> None:
        for aid, pos in positions.items():
            row = db.query(MaterialArtifact).filter(
                MaterialArtifact.id == aid,
                MaterialArtifact.file_id == file_id,
            ).first()
            if row:
                row.pos_x = float(pos.get("x", row.pos_x or 0))
                row.pos_y = float(pos.get("y", row.pos_y or 0))
        db.commit()

    @staticmethod
    def generate_branch(
        db: Session,
        chapter_file: ChapterFile,
        artifact_type: str,
        user_focus: str,
    ) -> MaterialArtifact:
        if artifact_type not in ("fill_blank", "mcq", "knowledge", "video"):
            raise ValueError("Unsupported branch type")
        MaterialService.refresh_extracted_text(db, chapter_file)
        text = MaterialService._material_text(chapter_file)
        if not text.strip() and artifact_type == "knowledge":
            raise ValueError("File has no extractable text for Key Points")
        if not text.strip() and artifact_type != "video":
            raise ValueError(
                "Could not extract readable text from this file. "
                "For Word files with formulas, try saving as .docx with editable text or export to PDF."
            )
        try:
            content = MaterialService._generate_artifact(
                db, chapter_file, artifact_type, text, user_focus=user_focus, fast=True,
            )
        except ValueError:
            raise
        except Exception as exc:
            if artifact_type == "knowledge":
                raise ValueError(f"Key Points generation failed: {exc}") from exc
            content = None
        if not content:
            content = MaterialService._fallback_artifact(
                artifact_type, chapter_file.filename, user_focus, text,
            )
        if artifact_type == "knowledge":
            sections = (content or {}).get("sections") or []
            if not sections:
                raise ValueError("Key Points generation produced empty content")
        if user_focus.strip():
            content = {**content, "_generation_focus": user_focus.strip()}
        px, py = MaterialService._default_position(db, chapter_file.id, artifact_type)
        display_label = (
            user_focus.strip()
            if user_focus.strip() and not MaterialService._is_pure_count_instruction(user_focus)
            else MaterialService._default_label(artifact_type)
        )
        row = MaterialArtifact(
            file_id=chapter_file.id,
            artifact_type=artifact_type,
            user_focus=display_label,
            content=content,
            pos_x=px,
            pos_y=py,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        MaterialService._unsuppress_bootstrap_type(db, chapter_file, artifact_type)
        return row

    @staticmethod
    def grade_practice(
        db: Session,
        user_id: int,
        artifact_id: int,
        item_id: str,
        user_answer: str,
    ) -> Dict[str, Any]:
        from services.mistake_notebook_service import MistakeNotebookService

        artifact = db.query(MaterialArtifact).filter(MaterialArtifact.id == artifact_id).first()
        if not artifact:
            raise ValueError("Artifact not found")
        chapter_file = MaterialService.get_file(db, user_id, artifact.file_id)
        if not chapter_file:
            raise ValueError("File not found")

        items = (artifact.content or {}).get("items") or []
        if artifact.artifact_type == "knowledge":
            raise ValueError("Knowledge artifacts are not gradable")
        item = next((i for i in items if str(i.get("id")) == str(item_id)), None)
        if not item:
            raise ValueError("Question not found")

        qtype = artifact.artifact_type
        answered = bool(str(user_answer or "").strip())
        is_correct = False
        correct_id = ""
        correct_display = ""
        options = item.get("options") or []

        raw_answers: List[str] = []
        if qtype == "mcq":
            options = QuizService._normalize_options(options)
            correct_id = QuizService.resolve_mcq_correct_answer(
                options, item.get("correct_answer") or item.get("answer"),
            )
            correct_display = (
                f"{correct_id}. {QuizService.mcq_option_text(options, correct_id)}"
            )
            if answered:
                is_correct = str(user_answer).strip().upper() == correct_id
        else:
            raw_answers = [str(a).strip() for a in (item.get("answers") or [])]
            answers = [a.lower() for a in raw_answers]
            correct_display = ", ".join(raw_answers)
            correct_id = correct_display
            if answered:
                is_correct = str(user_answer).lower().strip() in answers

        explanation = str(item.get("explanation") or "").strip()
        if qtype == "fill_blank" and raw_answers:
            term = raw_answers[0]
            if MaterialService._is_generic_fill_blank_explanation(explanation):
                explanation = MaterialService._fill_blank_explanation(
                    str(item.get("question") or "").replace("___", term),
                    term,
                    str(item.get("question") or ""),
                )
        if not is_correct:
            if not explanation:
                if qtype == "mcq":
                    explanation = f"The correct answer is {correct_display}."
                else:
                    explanation = f"The correct answer is {correct_display}."
            if not answered:
                explanation = f"No answer submitted. {explanation}"
            MistakeNotebookService.save_from_material(
                db,
                user_id=user_id,
                course_id=chapter_file.course_id,
                source_file_id=chapter_file.id,
                question_type=qtype,
                item={**item, "correct_answer": correct_id, "options": options or item.get("options")},
                user_answer=user_answer or "(no answer)",
                topic=chapter_file.chapter_title,
            )

        return {
            "item_id": item_id,
            "is_correct": is_correct,
            "correct_answer": correct_display,
            "correct_answer_id": correct_id,
            "explanation": explanation,
            "answered": answered,
        }

    @staticmethod
    def grade_practice_batch(
        db: Session,
        user_id: int,
        artifact_id: int,
        answers: Dict[str, str],
    ) -> Dict[str, Any]:
        artifact = db.query(MaterialArtifact).filter(MaterialArtifact.id == artifact_id).first()
        if not artifact:
            raise ValueError("Artifact not found")
        items = (artifact.content or {}).get("items") or []
        results = []
        correct_count = 0
        for item in items:
            item_id = str(item.get("id"))
            user_answer = answers.get(item_id, "")
            row = MaterialService.grade_practice(
                db, user_id, artifact_id, item_id, user_answer,
            )
            results.append(row)
            if row["is_correct"]:
                correct_count += 1
        total = len(results)
        score = round(correct_count / total * 100) if total else 0
        feedback_map = {}
        explanation_map = {}
        for r in results:
            iid = r["item_id"]
            if r["is_correct"]:
                feedback_map[iid] = "Correct"
            elif not r.get("answered"):
                feedback_map[iid] = f"Not answered. Correct answer: {r['correct_answer']}"
            else:
                feedback_map[iid] = f"Incorrect. Answer: {r['correct_answer']}"
            exp = r.get("explanation") or (
                f"The correct answer is {r['correct_answer']}." if not r["is_correct"] else ""
            )
            if exp:
                explanation_map[iid] = exp
        from services.user_service import UserService
        UserService.save_artifact_progress(
            db, user_id, artifact_id,
            answers=answers,
            feedback=feedback_map,
            explanations=explanation_map,
            submitted=True,
            score=score,
            correct=correct_count,
            total=total,
        )
        return {
            "results": results,
            "correct": correct_count,
            "total": total,
            "score": score,
            "feedback": feedback_map,
            "explanations": explanation_map,
        }

    @staticmethod
    def _artifact_needs_regeneration(artifact: MaterialArtifact) -> bool:
        content = artifact.content or {}
        atype = artifact.artifact_type
        if atype in ("mcq", "fill_blank", "video"):
            if atype == "video":
                return False
            items = content.get("items") or []
            if not items:
                return True
            if atype == "fill_blank":
                return any(
                    MaterialService._is_low_quality_fill_blank(str(i.get("question", "")))
                    for i in items if isinstance(i, dict)
                )
            if atype == "video":
                return any(
                    "youtube.com" in str(i.get("url", "")).lower()
                    for i in items if isinstance(i, dict)
                )
            return False
        if atype == "knowledge":
            sections = content.get("sections") or []
            return not sections
        return False

    @staticmethod
    def ensure_artifact_content(db: Session, artifact: MaterialArtifact, chapter_file: ChapterFile) -> MaterialArtifact:
        if artifact.artifact_type == "video":
            course = db.query(Course).filter(Course.id == chapter_file.course_id).first()
            if course:
                text = MaterialService._material_text(chapter_file)
                items = MaterialService.get_course_video_items(db, course)
                if text.strip() and not items:
                    MaterialService.append_course_videos_from_material(
                        db, course, chapter_file, text, artifact.user_focus or "",
                    )
                artifact.content = MaterialService.course_video_content(db, course)
                db.commit()
                db.refresh(artifact)
            return artifact

        if artifact.artifact_type == "mcq":
            content = artifact.content or {}
            items = content.get("items") or []
            if items:
                sanitized = MaterialService._sanitize_mcq_items(items)
                if sanitized:
                    artifact.content = {**content, "items": sanitized}
                    db.commit()
                    db.refresh(artifact)
            return artifact

        if not MaterialService._artifact_needs_regeneration(artifact):
            return artifact
        text = MaterialService._material_text(chapter_file)
        content = MaterialService._generate_artifact(
            db, chapter_file, artifact.artifact_type, text, user_focus=artifact.user_focus or "",
        )
        if content:
            if artifact.artifact_type == "knowledge" and content.get("sections"):
                artifact.content = content
                db.commit()
                db.refresh(artifact)
            elif artifact.artifact_type != "knowledge" and content.get("items"):
                artifact.content = content
                db.commit()
                db.refresh(artifact)
        return artifact

    @staticmethod
    def regenerate_artifact(
        db: Session,
        artifact: MaterialArtifact,
        chapter_file: ChapterFile,
        user_id: Optional[int] = None,
    ) -> MaterialArtifact:
        if user_id is not None:
            from services.user_service import UserService
            UserService.clear_artifact_progress(db, user_id, artifact.id)
        if artifact.artifact_type == "video":
            course = db.query(Course).filter(Course.id == chapter_file.course_id).first()
            if course:
                text = MaterialService._material_text(chapter_file)
                prev = artifact.content or {}
                gen_focus = str(prev.get("_generation_focus") or artifact.user_focus or "")
                if text.strip():
                    MaterialService.append_course_videos_from_material(
                        db, course, chapter_file, text, gen_focus,
                    )
                artifact.content = MaterialService.course_video_content(db, course)
                db.commit()
                db.refresh(artifact)
            return artifact
        text = MaterialService._material_text(chapter_file)
        prev = artifact.content or {}
        gen_focus = str(prev.get("_generation_focus") or artifact.user_focus or "")
        content = MaterialService._generate_artifact(
            db, chapter_file, artifact.artifact_type, text, user_focus=gen_focus,
        )
        if content:
            artifact.content = content
            db.commit()
            db.refresh(artifact)
        return artifact

    @staticmethod
    def rename_file(db: Session, user_id: int, file_id: int, filename: str) -> Optional[ChapterFile]:
        chapter_file = MaterialService.get_file(db, user_id, file_id)
        if not chapter_file:
            return None
        chapter_file.filename = filename.strip()
        db.commit()
        db.refresh(chapter_file)
        return chapter_file

    @staticmethod
    def rename_artifact(db: Session, user_id: int, artifact_id: int, label: str) -> Optional[MaterialArtifact]:
        artifact = MaterialService.get_artifact(db, user_id, artifact_id)
        if not artifact:
            return None
        artifact.user_focus = label.strip()
        db.commit()
        db.refresh(artifact)
        return artifact

    @staticmethod
    def delete_artifact(db: Session, user_id: int, artifact_id: int) -> bool:
        artifact = MaterialService.get_artifact(db, user_id, artifact_id)
        if not artifact:
            return False
        file_id = artifact.file_id
        artifact_type = artifact.artifact_type
        chapter_file = MaterialService.get_file(db, user_id, file_id)
        db.query(MaterialArtifact).filter(MaterialArtifact.id == artifact_id).delete()
        db.commit()
        if chapter_file:
            remaining = db.query(MaterialArtifact).filter(
                MaterialArtifact.file_id == file_id,
                MaterialArtifact.artifact_type == artifact_type,
            ).count()
            if remaining == 0:
                MaterialService._suppress_bootstrap_type(db, chapter_file, artifact_type)
        return True

    @staticmethod
    def delete_file(db: Session, user_id: int, file_id: int) -> bool:
        chapter_file = MaterialService.get_file(db, user_id, file_id)
        if not chapter_file:
            return False
        db.query(MaterialArtifact).filter(MaterialArtifact.file_id == file_id).delete()
        db.delete(chapter_file)
        db.commit()
        return True
