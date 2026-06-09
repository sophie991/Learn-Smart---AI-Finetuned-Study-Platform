"""LoRA quiz pipeline API (implicit fine-tuning)."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db, SessionLocal
from core.security import get_current_user
from models.db_models import User, Course, ChapterFile, MaterialArtifact, Quiz
from services.quiz_lora_service import QuizLoRAService
from services.material_service import MaterialService

router = APIRouter(prefix="/api/quiz-lora", tags=["Quiz LoRA"])


class GenerateQuizRequest(BaseModel):
    course_material: str = Field(..., min_length=50)
    quiz_length: int = Field(10, ge=3, le=30)
    question_types: List[str] = Field(default_factory=lambda: ["mcq", "fill_blank"])
    course_id: Optional[int] = None
    file_id: Optional[int] = None


class EvaluateQuizRequest(BaseModel):
    course_material: str
    questions: List[Dict[str, Any]]


class FeedbackRequest(BaseModel):
    source_type: str
    source_id: int
    rating: Optional[int] = Field(None, ge=1, le=5)
    thumbs_up: Optional[bool] = None
    course_id: Optional[int] = None
    score_percent: Optional[float] = None
    correct_count: int = 0
    total_count: int = 0
    course_material: str = ""
    questions: List[Dict[str, Any]] = Field(default_factory=list)


@router.get("/model-status")
def model_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return QuizLoRAService.model_status(db)


@router.post("/generate-quiz")
def generate_quiz(body: GenerateQuizRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    material = body.course_material
    if body.file_id:
        chapter_file = MaterialService.get_file(db, user.id, body.file_id)
        if chapter_file:
            material = MaterialService._material_text(chapter_file)
    result = QuizLoRAService.generate_quiz_from_material(
        material, body.quiz_length, body.question_types,
    )
    if not result.get("questions"):
        raise HTTPException(status_code=503, detail="Quiz generation failed; check Ollama model")
    QuizLoRAService.store_training_sample(
        db,
        course_material=material,
        questions=result["questions"],
        user_id=user.id,
        course_id=body.course_id,
        source="api_generate",
    )
    return result


@router.post("/evaluate-quiz")
def evaluate_quiz(body: EvaluateQuizRequest, user: User = Depends(get_current_user)):
    return QuizLoRAService.evaluate_quiz(body.course_material, body.questions)


@router.post("/feedback")
def submit_feedback(body: FeedbackRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.rating is None and body.thumbs_up is None:
        raise HTTPException(status_code=400, detail="Provide rating (1-5) or thumbs_up")
    return QuizLoRAService.record_feedback(
        db,
        user_id=user.id,
        source_type=body.source_type,
        source_id=body.source_id,
        rating=body.rating,
        thumbs_up=body.thumbs_up,
        course_id=body.course_id,
        score_percent=body.score_percent,
        correct_count=body.correct_count,
        total_count=body.total_count,
        course_material=body.course_material,
        questions=body.questions,
    )


class RunPipelineRequest(BaseModel):
    force: bool = False
    min_samples: Optional[int] = None


@router.post("/retrain-trigger")
def retrain_trigger(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pending = QuizLoRAService.pending_sample_count(db)
    threshold = QuizLoRAService.model_status(db)["retrain_threshold"]
    if pending < threshold:
        return {
            "scheduled": False,
            "message": f"Need {threshold - pending} more samples (have {pending})",
            "pending_samples": pending,
        }
    from ml.feedback.retrain_scheduler import trigger_retrain_async
    trigger_retrain_async(SessionLocal)
    return {"scheduled": True, "pending_samples": pending}


@router.post("/run-pipeline")
def run_pipeline(
    body: RunPipelineRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run full LoRA finetune pipeline (train → merge → deploy). Use force=true for dev."""
    from ml.feedback.retrain_scheduler import run_training_pipeline
    return run_training_pipeline(db, force=body.force, min_samples=body.min_samples)
