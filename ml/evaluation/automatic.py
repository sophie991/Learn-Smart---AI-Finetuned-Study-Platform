"""Automatic quiz evaluation metrics."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional

from ml.training.lora_config import load_training_config


def _tokenize(text: str) -> set:
    return {t.lower() for t in re.findall(r"[\w\u4e00-\u9fff]{3,}", text or "")}


def coverage_score(course_material: str, questions: List[Dict[str, Any]]) -> float:
    doc_tokens = _tokenize(course_material)
    if not doc_tokens:
        return 0.0
    covered = set()
    for q in questions:
        blob = " ".join([
            str(q.get("question", "")),
            str(q.get("coverage_topic", "")),
            str(q.get("explanation", "")),
        ])
        covered |= _tokenize(blob)
    overlap = len(doc_tokens & covered)
    return round(min(1.0, overlap / max(len(doc_tokens) * 0.15, 1)), 3)


def difficulty_distribution_score(questions: List[Dict[str, Any]]) -> float:
    cfg = load_training_config()
    ratios = cfg["difficulty_ratios"]
    total = len(questions) or 1
    counts = Counter(str(q.get("difficulty", "medium")).lower() for q in questions)
    actual = {k: counts.get(k, 0) / total for k in ratios}
    error = sum(abs(actual.get(k, 0) - ratios[k]) for k in ratios)
    return round(max(0.0, 1.0 - error), 3)


def consistency_score(questions: List[Dict[str, Any]]) -> float:
    if not questions:
        return 0.0
    ok = 0
    for q in questions:
        qtype = str(q.get("question_type", "mcq")).lower()
        if qtype == "fill_blank":
            answers = q.get("answers") or []
            ok += 1 if answers and q.get("question") else 0
        else:
            opts = q.get("options") or {}
            ans = str(q.get("answer") or q.get("correct_answer") or "").upper()[:1]
            if isinstance(opts, dict) and ans in opts:
                ok += 1
            elif isinstance(opts, list) and ans:
                ok += 1
    return round(ok / len(questions), 3)


def format_correctness_score(questions: List[Dict[str, Any]]) -> float:
    required = ("question",)
    ok = 0
    for q in questions:
        if all(q.get(k) for k in required):
            ok += 1
    return round(ok / max(len(questions), 1), 3)


def distractor_quality_heuristic(questions: List[Dict[str, Any]]) -> float:
    mcqs = [q for q in questions if str(q.get("question_type", "mcq")) == "mcq"]
    if not mcqs:
        return 1.0
    scores = []
    for q in mcqs:
        opts = q.get("options") or {}
        if isinstance(opts, list):
            texts = [str(o.get("text", o) if isinstance(o, dict) else o) for o in opts]
        else:
            texts = list(opts.values())
        texts = [t for t in texts if t]
        if len(texts) < 4:
            scores.append(0.3)
            continue
        lens = [len(t) for t in texts]
        spread = max(lens) - min(lens)
        joke = any(w in " ".join(texts).lower() for w in ("obviously", "none of the above", "joke"))
        scores.append(0.9 if spread < 80 and not joke else 0.5)
    return round(sum(scores) / len(scores), 3)


def evaluate_quiz(course_material: str, questions: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "coverage_score": coverage_score(course_material, questions),
        "difficulty_distribution_score": difficulty_distribution_score(questions),
        "consistency_score": consistency_score(questions),
        "format_correctness_score": format_correctness_score(questions),
        "distractor_quality_score": distractor_quality_heuristic(questions),
        "overall": round(
            (
                coverage_score(course_material, questions)
                + difficulty_distribution_score(questions)
                + consistency_score(questions)
                + format_correctness_score(questions)
                + distractor_quality_heuristic(questions)
            ) / 5,
            3,
        ),
    }
