"""Build LoRA training datasets from platform data."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from ml.dataset.schema import INSTRUCTION_DEFAULT, build_training_sample

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "ml" / "config" / "training.yaml"


def load_config() -> Dict[str, Any]:
    with CONFIG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _quality_from_rating(rating: Optional[int], score_percent: Optional[float]) -> float:
    base = 3.0
    if rating is not None:
        base = float(rating)
    if score_percent is not None and score_percent >= 80:
        base += 0.5
    return min(5.0, max(1.0, base))


def build_samples_from_db(db_session) -> List[Dict[str, Any]]:
    """Collect training samples from SQLAlchemy session."""
    from models.db_models import (
        LoRATrainingSample,
        ChapterFile,
        Quiz,
        MaterialArtifact,
        QuizFeedback,
    )

    samples: List[Dict[str, Any]] = []

    for row in db_session.query(LoRATrainingSample).filter(
        LoRATrainingSample.used_in_training.is_(False),
        LoRATrainingSample.quality_score >= 3.5,
    ).order_by(LoRATrainingSample.quality_score.desc()).all():
        samples.append({
            "instruction": row.instruction,
            "input": row.input_json,
            "output": row.output_json,
            "quality_score": row.quality_score,
            "source": row.source,
            "id": row.id,
        })

    for quiz in db_session.query(Quiz).filter(Quiz.questions != None).all():  # noqa: E711
        course = quiz.course
        material = (course.syllabus or "")[:50000] if course else ""
        if not material or not quiz.questions:
            continue
        sample = build_training_sample(material, quiz.questions, quiz_length=len(quiz.questions))
        samples.append({**sample, "quality_score": 3.5, "source": "historical_quiz"})

    for artifact in db_session.query(MaterialArtifact).filter(
        MaterialArtifact.artifact_type.in_(["mcq", "fill_blank"]),
    ).all():
        content = artifact.content or {}
        items = content.get("items") or []
        if not items:
            continue
        chapter_file = db_session.query(ChapterFile).filter(ChapterFile.id == artifact.file_id).first()
        if not chapter_file or not chapter_file.extracted_text:
            continue
        qtype = artifact.artifact_type
        typed_items = []
        for it in items:
            row = dict(it)
            row["question_type"] = qtype
            typed_items.append(row)
        sample = build_training_sample(
            chapter_file.extracted_text,
            typed_items,
            quiz_length=len(typed_items),
            question_types=[qtype],
        )
        samples.append({**sample, "quality_score": 3.0, "source": "material_artifact"})

    rated = db_session.query(QuizFeedback).filter(QuizFeedback.rating >= 4).all()
    for fb in rated:
        if not fb.sample_payload:
            continue
        payload = fb.sample_payload
        samples.append({
            "instruction": payload.get("instruction", INSTRUCTION_DEFAULT),
            "input": payload.get("input", {}),
            "output": payload.get("output", {}),
            "quality_score": _quality_from_rating(fb.rating, fb.score_percent),
            "source": "user_feedback",
        })

    logger.info("Built %d raw training samples", len(samples))
    return samples


def export_jsonl(samples: List[Dict[str, Any]], path: Optional[Path] = None) -> Path:
    cfg = load_config()
    out = path or Path(cfg["paths"]["dataset_dir"]) / f"quiz_lora_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    with out.open("w", encoding="utf-8") as f:
        for s in samples:
            key = json.dumps(s.get("output", {}), sort_keys=True, ensure_ascii=False)[:500]
            if key in seen:
                continue
            seen.add(key)
            row = {
                "instruction": s.get("instruction", INSTRUCTION_DEFAULT),
                "input": s.get("input", {}),
                "output": s.get("output", {}),
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    logger.info("Exported %d samples to %s", len(seen), out)
    return out


def build_and_export(db_session, path: Optional[Path] = None) -> Path:
    samples = build_samples_from_db(db_session)
    return export_jsonl(samples, path)
