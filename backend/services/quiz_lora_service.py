"""Bridge between FastAPI backend and ml/ LoRA pipeline."""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

logger = logging.getLogger(__name__)

LORA_ENABLED = __import__("os").getenv("QUIZ_LORA_ENABLED", "true").lower() in ("1", "true", "yes")


def _cfg():
    from ml.training.lora_config import load_training_config
    return load_training_config()


class QuizLoRAService:
    @staticmethod
    def is_enabled() -> bool:
        return LORA_ENABLED

    @staticmethod
    def resolve_quiz_model() -> str:
        try:
            from ml.inference.quiz_generator import resolve_model_name
            return resolve_model_name()
        except Exception:
            from services.ollama_service import ollama_service
            return ollama_service.resolve_model(ollama_service.model_quiz) or ollama_service.model_quiz

    @staticmethod
    def generate_quiz_from_material(
        course_material: str,
        quiz_length: int = 10,
        question_types: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        from ml.inference.quiz_generator import generate_quiz, split_by_type
        result = generate_quiz(course_material, quiz_length, question_types)
        split = split_by_type(result.get("questions") or [])
        return {**result, **split}

    @staticmethod
    def store_training_sample(
        db: Session,
        *,
        course_material: str,
        questions: List[Dict[str, Any]],
        user_id: Optional[int] = None,
        course_id: Optional[int] = None,
        source: str = "generated",
        user_rating: Optional[int] = None,
        quality_score: Optional[float] = None,
    ) -> int:
        from ml.dataset.schema import build_training_sample
        from ml.feedback.collector import quality_score_from_feedback
        from models.db_models import LoRATrainingSample

        sample = build_training_sample(course_material, questions, quiz_length=len(questions))
        qscore = quality_score or (quality_score_from_feedback(user_rating) if user_rating else 3.5)
        row = LoRATrainingSample(
            user_id=user_id,
            course_id=course_id,
            instruction=sample["instruction"],
            input_json=sample["input"],
            output_json=sample["output"],
            quality_score=qscore,
            user_rating=user_rating,
            source=source,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row.id

    @staticmethod
    def record_feedback(
        db: Session,
        *,
        user_id: int,
        source_type: str,
        source_id: int,
        rating: Optional[int] = None,
        thumbs_up: Optional[bool] = None,
        course_id: Optional[int] = None,
        score_percent: Optional[float] = None,
        correct_count: int = 0,
        total_count: int = 0,
        course_material: str = "",
        questions: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        from ml.feedback.collector import payload_from_quiz, quality_score_from_feedback
        from models.db_models import QuizFeedback
        from ml.feedback.retrain_scheduler import maybe_schedule_retrain
        from database import SessionLocal

        payload = {}
        if course_material and questions:
            payload = payload_from_quiz(course_material, questions, len(questions))

        fb = QuizFeedback(
            user_id=user_id,
            course_id=course_id,
            source_type=source_type,
            source_id=source_id,
            rating=rating,
            thumbs_up=thumbs_up,
            score_percent=score_percent,
            correct_count=correct_count,
            total_count=total_count,
            sample_payload=payload,
        )
        db.add(fb)

        if payload and (rating or thumbs_up):
            eff_rating = rating or (5 if thumbs_up else 2)
            QuizLoRAService.store_training_sample(
                db,
                course_material=course_material,
                questions=questions or [],
                user_id=user_id,
                course_id=course_id,
                source="user_feedback",
                user_rating=eff_rating,
                quality_score=quality_score_from_feedback(eff_rating, score_percent),
            )

        db.commit()

        retrain = maybe_schedule_retrain(db, SessionLocal)
        pending = QuizLoRAService.pending_sample_count(db)
        return {
            "ok": True,
            "pending_samples": pending,
            "retrain_threshold": int(_cfg().get("min_samples_for_retrain", 200)),
            "retrain": retrain,
        }

    @staticmethod
    def pending_sample_count(db: Session) -> int:
        from ml.feedback.retrain_scheduler import count_pending_samples
        return count_pending_samples(db)

    @staticmethod
    def model_status(db: Session) -> Dict[str, Any]:
        from models.db_models import ModelTrainingRun, LoRATrainingSample
        cfg = _cfg()
        last_run = db.query(ModelTrainingRun).order_by(ModelTrainingRun.id.desc()).first()
        total_samples = db.query(LoRATrainingSample).count()
        pending = QuizLoRAService.pending_sample_count(db)
        return {
            "enabled": QuizLoRAService.is_enabled(),
            "technique": "LoRA supervised fine-tuning + Ollama deployment",
            "base_model": cfg["base_model"],
            "ollama_model": cfg["ollama_model_name"],
            "active_model": QuizLoRAService.resolve_quiz_model(),
            "training_samples_total": total_samples,
            "pending_samples": pending,
            "retrain_threshold": int(cfg.get("min_samples_for_retrain", 200)),
            "last_training_run": {
                "id": last_run.id,
                "status": last_run.status,
                "sample_count": last_run.sample_count,
                "model_version": last_run.model_version,
                "finished_at": last_run.finished_at.isoformat() if last_run.finished_at else None,
            } if last_run else None,
        }

    @staticmethod
    def evaluate_quiz(course_material: str, questions: List[Dict[str, Any]]) -> Dict[str, Any]:
        from ml.evaluation.report import build_report
        return build_report(course_material, questions)

    @staticmethod
    def trigger_retrain(db: Session, *, force: bool = False, min_samples: Optional[int] = None) -> Dict[str, Any]:
        from ml.feedback.retrain_scheduler import run_training_pipeline
        return run_training_pipeline(db, force=force, min_samples=min_samples)

    @staticmethod
    def generate_similar_question(
        db: Session,
        *,
        original: Dict[str, Any],
        topic: str,
        subtopic: str,
        syllabus: str,
        difficulty: str,
    ) -> Optional[Dict[str, Any]]:
        from services.quiz_service import QuizService
        from services.ollama_service import ollama_service
        import json

        ref = {
            "question": original.get("question", ""),
            "options": original.get("options", []),
            "correct_answer": original.get("correct_answer", ""),
            "explanation": original.get("explanation", ""),
        }
        prompt = f"""Write ONE NEW multiple-choice question testing the same concept.

Reference (do not copy):
{json.dumps(ref, ensure_ascii=False)}

Topic: {topic} | Subtopic: {subtopic} | Difficulty: {difficulty}
Context: {syllabus[:3500]}

Return JSON: id, question, options (A-D), correct_answer, explanation."""

        try:
            raw = ollama_service.generate_json(
                prompt,
                temperature=0.45,
                model=QuizLoRAService.resolve_quiz_model(),
            )
            if isinstance(raw, list) and raw:
                raw = raw[0]
            if isinstance(raw, dict):
                normalized = QuizService._normalize_question(raw, 0, difficulty)
                if normalized:
                    normalized["ai_generated"] = True
                    return normalized
        except Exception:
            pass
        return None
