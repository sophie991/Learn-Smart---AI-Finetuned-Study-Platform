"""LLM-as-a-judge evaluation for generated quizzes."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def judge_quiz(
    course_material: str,
    questions: List[Dict[str, Any]],
    judge_model: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        import sys
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        backend = root / "backend"
        if str(backend) not in sys.path:
            sys.path.insert(0, str(backend))
        from services.ollama_service import ollama_service
        from ml.training.lora_config import load_training_config
    except Exception as e:
        logger.warning("Judge unavailable: %s", e)
        return {"score": 5, "feedback": "Judge model unavailable", "available": False}

    cfg = load_training_config()
    model = judge_model or cfg.get("evaluation", {}).get("judge_model", "llama3.2")
    prompt = f"""You are an expert educational assessment reviewer.

Course material excerpt:
{course_material[:4000]}

Generated quiz:
{json.dumps(questions[:15], ensure_ascii=False, indent=2)}

Rate the quiz quality on pedagogical correctness, distractor quality, clarity, and coverage.
Return ONLY JSON: {{"score": 1-10, "feedback": "brief explanation"}}"""

    try:
        raw = ollama_service.generate_json(prompt, temperature=0.2, model=model)
        if isinstance(raw, dict):
            score = int(raw.get("score", 5))
            return {
                "score": max(1, min(10, score)),
                "feedback": str(raw.get("feedback", "")),
                "available": True,
            }
    except Exception as e:
        logger.warning("Judge call failed: %s", e)
    return {"score": 5, "feedback": "Judge evaluation failed", "available": False}
