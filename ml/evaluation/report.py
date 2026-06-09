"""Generate evaluation reports after training or inference."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from ml.evaluation.automatic import evaluate_quiz
from ml.evaluation.llm_judge import judge_quiz
from ml.training.lora_config import load_training_config


def build_report(
    course_material: str,
    questions: List[Dict[str, Any]],
    run_meta: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    automatic = evaluate_quiz(course_material, questions)
    judge = judge_quiz(course_material, questions)
    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "automatic_metrics": automatic,
        "llm_judge": judge,
        "question_count": len(questions),
        "meta": run_meta or {},
    }
    return report


def save_report(report: Dict[str, Any], path: Path | None = None) -> Path:
    cfg = load_training_config()
    out_dir = Path(cfg["paths"]["reports_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    out = path or out_dir / f"eval_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return out
