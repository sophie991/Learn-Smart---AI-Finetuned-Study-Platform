"""Quiz generation via local GPU LoRA or Ollama-deployed model."""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, List, Optional

from ml.dataset.schema import normalize_question
from ml.inference.lora_warmup import _prefer_local_lora
from ml.training.lora_config import load_training_config

logger = logging.getLogger(__name__)

GENERATION_PROMPT = """Generate a quiz from the provided course material.

Input:
{input_json}

Requirements:
- Generate exactly {quiz_length} questions
- Include both MCQ and fill_blank types as specified
- Difficulty mix: 30% easy, 50% medium, 20% hard
- Cover all major concepts in the material
- Plausible distractors for MCQ; real sentence blanks for fill_blank
- Return ONLY valid JSON with a "questions" array"""


def _get_ollama():
    import sys
    from pathlib import Path
    backend = Path(__file__).resolve().parents[2] / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from services.ollama_service import ollama_service
    return ollama_service


def resolve_model_name() -> str:
    cfg = load_training_config()
    preferred = os.getenv("OLLAMA_MODEL_QUIZ_LORA", cfg["ollama_model_name"])
    if _prefer_local_lora():
        return "local-lora"
    ollama = _get_ollama()
    resolved = ollama.resolve_model(preferred)
    if resolved:
        return resolved
    from ml.inference.local_lora import has_local_lora
    if has_local_lora():
        return "local-lora"
    return ollama.resolve_model(ollama.model_quiz) or ollama.model_quiz


def _quiz_model_chain() -> List[tuple[str, int]]:
    """Return (model_name, timeout_seconds) pairs to try in order."""
    cfg = load_training_config()
    ollama = _get_ollama()
    chain: List[tuple[str, int]] = []
    seen: set[str] = set()

    lora_name = os.getenv("OLLAMA_MODEL_QUIZ_LORA", cfg["ollama_model_name"])
    lora_timeout = int(os.getenv("OLLAMA_LORA_TIMEOUT", "180"))
    resolved_lora = ollama.resolve_model(lora_name)
    if resolved_lora:
        chain.append((resolved_lora, lora_timeout))
        seen.add(resolved_lora)

    fallback = os.getenv(
        "OLLAMA_MODEL_QUIZ_FALLBACK",
        os.getenv("OLLAMA_MODEL_CHAT", "llama3.2"),
    )
    default_timeout = int(os.getenv("OLLAMA_TIMEOUT", "300"))
    resolved_fb = ollama.resolve_model(fallback)
    if resolved_fb and resolved_fb not in seen:
        chain.append((resolved_fb, default_timeout))
        seen.add(resolved_fb)

    resolved_quiz = ollama.resolve_model(ollama.model_quiz)
    if resolved_quiz and resolved_quiz not in seen:
        chain.append((resolved_quiz, default_timeout))

    return chain


def _parse_questions(raw: Any) -> List[Dict[str, Any]]:
    import sys
    from pathlib import Path
    backend = Path(__file__).resolve().parents[2] / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from services.quiz_service import QuizService

    if isinstance(raw, dict):
        items = raw.get("questions") or raw.get("items") or []
    elif isinstance(raw, list):
        items = raw
    else:
        items = []
    out = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        qtype = str(item.get("question_type") or ("mcq" if item.get("options") else "fill_blank")).lower()
        if qtype == "mcq" or item.get("options"):
            norm = QuizService._normalize_question(
                item, i, str(item.get("difficulty") or "medium"),
            )
            if norm:
                row = dict(norm)
                row["question_type"] = "mcq"
                out.append(row)
            continue
        norm = normalize_question(item, i)
        if norm:
            out.append(dict(norm))
    return out


def _try_local_lora(
    course_material: str,
    quiz_length: int,
    question_types: Optional[List[str]],
    temperature: float,
) -> Optional[Dict[str, Any]]:
    from ml.inference.local_lora import generate_quiz_local, has_local_lora
    if not has_local_lora():
        return None
    try:
        result = generate_quiz_local(
            course_material, quiz_length, question_types, temperature,
        )
        if result.get("questions"):
            return result
    except Exception as exc:
        logger.warning("Local LoRA generation failed: %s", exc)
    return None


def generate_quiz(
    course_material: str,
    quiz_length: int = 10,
    question_types: Optional[List[str]] = None,
    temperature: float = 0.35,
) -> Dict[str, Any]:
    cfg = load_training_config()
    types = question_types or cfg.get("question_types", ["mcq", "fill_blank"])
    input_obj = {
        "course_material": course_material[:50000],
        "quiz_length": quiz_length,
        "question_types": types,
    }
    prompt = GENERATION_PROMPT.format(
        input_json=json.dumps(input_obj, ensure_ascii=False, indent=2),
        quiz_length=quiz_length,
    )

    if _prefer_local_lora():
        local = _try_local_lora(course_material, quiz_length, question_types, temperature)
        if local:
            logger.info("Quiz generated via local GPU LoRA (%d questions)", len(local["questions"]))
            return local

    ollama = _get_ollama()
    chain = _quiz_model_chain()
    if not chain:
        local = _try_local_lora(course_material, quiz_length, question_types, temperature)
        return local or {"questions": [], "model": "", "source": "failed"}

    last_model = chain[0][0]
    for model, timeout in chain:
        last_model = model
        is_lora = "aistudy" in model
        logger.info(
            "Generating quiz with model %s, length=%d, timeout=%ds",
            model, quiz_length, timeout,
        )
        try:
            raw = ollama.generate_json(
                prompt,
                temperature=temperature,
                model=model,
                timeout=timeout,
                prefer_chat=not is_lora,
                num_predict=2048 if is_lora else None,
            )
            questions = _parse_questions(raw)
            if questions:
                source = "lora_ollama" if is_lora else "ollama_fallback"
                return {"questions": questions, "model": model, "source": source}
        except Exception as e:
            logger.warning("Quiz generation failed with %s: %s", model, e)

    local = _try_local_lora(course_material, quiz_length, question_types, temperature)
    if local:
        logger.info("Quiz generated via local GPU LoRA fallback")
        return local

    return {"questions": [], "model": last_model, "source": "failed"}


def split_by_type(questions: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    mcq, fill_blank = [], []
    for i, q in enumerate(questions):
        q = dict(q)
        q["id"] = q.get("id") or f"q{i + 1}"
        if str(q.get("question_type", "mcq")) == "fill_blank":
            q["id"] = f"fb{len(fill_blank) + 1}"
            fill_blank.append(q)
        else:
            q["id"] = f"q{len(mcq) + 1}"
            mcq.append(q)
    return {"mcq": mcq, "fill_blank": fill_blank}
