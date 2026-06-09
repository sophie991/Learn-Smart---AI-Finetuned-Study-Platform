"""Collect user feedback and convert to training samples."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ml.dataset.schema import build_training_sample


def payload_from_quiz(course_material: str, questions: List[Dict[str, Any]], quiz_length: int) -> Dict[str, Any]:
    sample = build_training_sample(course_material, questions, quiz_length=quiz_length)
    return {
        "instruction": sample["instruction"],
        "input": sample["input"],
        "output": sample["output"],
    }


def quality_score_from_feedback(rating: int, score_percent: Optional[float] = None) -> float:
    base = float(rating)
    if score_percent is not None and score_percent >= 80:
        base = min(5.0, base + 0.5)
    if rating >= 4:
        base = min(5.0, base + 0.25)
    return max(1.0, min(5.0, base))
