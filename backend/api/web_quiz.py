import re
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from core.security import get_current_user
from models.db_models import User, Course, Quiz, QuizAttempt, StandaloneQuiz
from services.quiz_service import QuizService, QuizGenerationError
from services.quiz_lora_service import QuizLoRAService
from services.mistake_notebook_service import MistakeNotebookService

router = APIRouter(prefix="/api/quiz", tags=["Web Quiz"])


class QuizGenerateRequest(BaseModel):
    course_id: Optional[int] = None
    topic: Optional[str] = None
    difficulty: str = "medium"
    count: int = 5
    week_number: Optional[int] = None
    user_prompt: Optional[str] = None


class StandaloneQuizRequest(BaseModel):
    user_prompt: str
    difficulty: str = "medium"
    count: int = 5


class QuizSubmitRequest(BaseModel):
    quiz_id: int
    answers: dict
    time_taken: int = 0


def _quiz_out(q: Quiz) -> dict:
    return {
        "id": q.id,
        "course_id": q.course_id,
        "week_number": q.week_number,
        "title": q.title,
        "difficulty": q.difficulty,
        "questions": q.questions,
        "created_at": q.created_at.isoformat() if q.created_at else "",
    }


def _parse_question_count_from_prompt(prompt: str, default: int = 5) -> int:
    if not prompt:
        return default
    patterns = [
        r"(\d+)\s*(道题|题|questions?|qs?)\b",
        r"(?:generate|create|make|生成|出)\s*(\d+)",
        r"(\d+)\s*[-]?\s*question",
    ]
    for pat in patterns:
        m = re.search(pat, prompt, re.I)
        if m:
            return min(50, max(1, int(m.group(1))))
    return default


def _resolve_quiz_topic(prompt: str, fallback: str) -> str:
    p = (prompt or "").strip()
    if not p:
        return fallback
    if re.match(
        r"^(generate|create|make|生成|出)?\s*\d+\s*(道题|题|questions?|qs?)\b",
        p,
        re.I,
    ):
        return fallback
    return p


def _get_user_course(db: Session, user: User, course_id: int) -> Course:
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


@router.post("/generate")
def generate_quiz(body: QuizGenerateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.course_id is None:
        raise HTTPException(status_code=400, detail="course_id required for course quiz")
    course = _get_user_course(db, user, body.course_id)
    raw_prompt = body.user_prompt or body.topic or ""
    topic = _resolve_quiz_topic(raw_prompt, course.title)
    if body.week_number:
        weeks = (course.parsed_syllabus or {}).get("weeks", [])
        week = next((w for w in weeks if w.get("number") == body.week_number), None)
        if week:
            topic = f"Week {body.week_number}: {week.get('content', '')}"
    if raw_prompt:
        count = _parse_question_count_from_prompt(raw_prompt, body.count)
        diff = "hard" if "hard" in raw_prompt.lower() else "easy" if "easy" in raw_prompt.lower() else body.difficulty
    else:
        count, diff = body.count, body.difficulty

    try:
        data = QuizService.create_quiz(
            topic, course.syllabus, diff, count,
            parsed_syllabus=course.parsed_syllabus or {},
            week_number=body.week_number,
            db=db, user_id=user.id, course_id=course.id,
        )
    except QuizGenerationError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    quiz = Quiz(
        course_id=course.id,
        week_number=body.week_number,
        title=data.get("course_title", f"Quiz: {topic}"),
        difficulty=diff,
        questions=data.get("questions", []),
    )
    db.add(quiz)
    db.commit()
    db.refresh(quiz)

    if body.week_number:
        weeks_data = list(course.weeks_data or [])
        updated = False
        for sw in weeks_data:
            if sw.get("week_number") == body.week_number:
                sw["quiz_id"] = quiz.id
                sw["quiz_generated"] = True
                updated = True
        if not updated:
            weeks_data.append({"week_number": body.week_number, "quiz_id": quiz.id, "quiz_generated": True})
        course.weeks_data = weeks_data
        db.commit()

    out = _quiz_out(quiz)
    out["ai_generated"] = data.get("ai_generated", False)
    out["ai_question_count"] = data.get("ai_question_count", 0)
    out["ollama_model"] = data.get("ollama_model")
    out["lora"] = data.get("lora")
    return out


@router.post("/generate-from-chat")
def generate_from_chat(body: QuizGenerateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    body.user_prompt = body.user_prompt or body.topic or ""
    if body.course_id is None:
        return generate_standalone(StandaloneQuizRequest(
            user_prompt=body.user_prompt, difficulty=body.difficulty, count=body.count,
        ), user, db)
    return generate_quiz(body, user, db)


@router.post("/standalone/generate")
def generate_standalone(body: StandaloneQuizRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    raw_prompt = body.user_prompt
    count = _parse_question_count_from_prompt(raw_prompt, body.count)
    topic = _resolve_quiz_topic(raw_prompt, "General knowledge")
    diff = "hard" if "hard" in raw_prompt.lower() else "easy" if "easy" in raw_prompt.lower() else body.difficulty

    try:
        data = QuizService.create_quiz(topic, raw_prompt, diff, count, db=db, user_id=user.id)
    except QuizGenerationError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    quiz = StandaloneQuiz(
        user_id=user.id,
        title=data.get("course_title", f"Quiz: {topic[:50]}"),
        difficulty=diff,
        questions=data.get("questions", []),
        history=[],
    )
    db.add(quiz)
    db.commit()
    db.refresh(quiz)
    return {
        "id": quiz.id,
        "standalone": True,
        "title": quiz.title,
        "difficulty": quiz.difficulty,
        "questions": quiz.questions,
        "course_id": None,
        "ai_generated": data.get("ai_generated", False),
        "ai_question_count": data.get("ai_question_count", 0),
        "ollama_model": data.get("ollama_model"),
    }


@router.get("/standalone/history")
def standalone_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quizzes = db.query(StandaloneQuiz).filter(StandaloneQuiz.user_id == user.id).order_by(StandaloneQuiz.created_at.desc()).all()
    results = []
    for q in quizzes:
        history = q.history or []
        best = max((h.get("score", 0) for h in history), default=None)
        results.append({
            "quiz_id": q.id,
            "standalone": True,
            "title": q.title,
            "question_count": len(q.questions or []),
            "best_score": best,
            "attempts": len(history),
        })
    return results


@router.get("/standalone/{quiz_id}/take")
def take_standalone(quiz_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(StandaloneQuiz).filter(StandaloneQuiz.id == quiz_id, StandaloneQuiz.user_id == user.id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    return {
        "id": quiz.id,
        "standalone": True,
        "title": quiz.title,
        "questions": [
            {k: v for k, v in q.items() if k not in ("correct_answer", "explanation")}
            for q in (quiz.questions or [])
        ],
    }


@router.post("/standalone/submit")
def submit_standalone(body: QuizSubmitRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(StandaloneQuiz).filter(
        StandaloneQuiz.id == body.quiz_id, StandaloneQuiz.user_id == user.id,
    ).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")

    quiz_dict = {"questions": quiz.questions or []}
    score_data = QuizService.evaluate_answers(str(quiz.id), body.answers, quiz_dict)
    feedback = QuizService.generate_feedback(score_data, {"difficulty": quiz.difficulty, "course_title": quiz.title})

    history = list(quiz.history or [])
    history.append({
        "taken_at": datetime.utcnow().isoformat(),
        "score": score_data.get("correct", 0),
        "total": score_data.get("total", 0),
        "percentage": score_data.get("score", 0),
        "answers": body.answers,
    })
    quiz.history = history
    db.commit()

    QuizLoRAService.store_training_sample(
        db,
        course_material=quiz.title,
        questions=quiz.questions or [],
        user_id=user.id,
        source="standalone_submit",
    )

    per_question = []
    for q in quiz.questions or []:
        qid = q.get("id")
        user_ans = body.answers.get(qid, "")
        correct = q.get("correct_answer", "")
        per_question.append({
            "question_id": qid,
            "is_correct": user_ans == correct,
            "score": "1/1" if user_ans == correct else "0/1",
            "explanation": q.get("explanation", ""),
            "correct_answer": correct,
            "user_answer": user_ans,
            "question": q.get("question", ""),
        })

    return {"score_data": score_data, "feedback": feedback, "per_question": per_question, "standalone": True}


@router.get("/history/{course_id}/{chapter}")
def quiz_history(course_id: int, chapter: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _get_user_course(db, user, course_id)
    try:
        week_num = int(chapter.replace("week", "").strip()) if chapter != "all" else None
    except ValueError:
        week_num = None

    quizzes = db.query(Quiz).filter(Quiz.course_id == course_id).all()
    results = []
    for q in quizzes:
        if week_num and q.week_number != week_num:
            continue
        attempts = db.query(QuizAttempt).filter(
            QuizAttempt.quiz_id == q.id, QuizAttempt.user_id == user.id,
        ).all()
        best = max((a.score for a in attempts), default=None)
        results.append({
            "quiz_id": q.id,
            "title": q.title,
            "week_number": q.week_number,
            "question_count": len(q.questions or []),
            "best_score": best,
            "attempts": len(attempts),
            "last_taken": attempts[-1].taken_at.isoformat() if attempts else None,
        })
    return results


@router.get("/{quiz_id}/take")
def take_quiz(quiz_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    _get_user_course(db, user, quiz.course_id)
    safe = _quiz_out(quiz)
    safe["questions"] = [
        {k: v for k, v in q.items() if k not in ("correct_answer", "explanation")}
        for q in (quiz.questions or [])
    ]
    return safe


@router.get("/{quiz_id}")
def get_quiz(quiz_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    _get_user_course(db, user, quiz.course_id)
    return _quiz_out(quiz)


@router.post("/submit")
def submit_quiz(body: QuizSubmitRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.query(Quiz).filter(Quiz.id == body.quiz_id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    _get_user_course(db, user, quiz.course_id)

    quiz_dict = {"questions": quiz.questions or []}
    score_data = QuizService.evaluate_answers(str(quiz.id), body.answers, quiz_dict)
    feedback = QuizService.generate_feedback(score_data, {"difficulty": quiz.difficulty, "course_title": quiz.title})

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=user.id,
        answers=body.answers,
        score=score_data.get("correct", 0),
        total=score_data.get("total", 0),
        percentage=score_data.get("percentage", "0%"),
        time_taken=body.time_taken,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    if quiz.course_id:
        course = db.query(Course).filter(Course.id == quiz.course_id).first()
        if course:
            MistakeNotebookService.save_from_submit(
                db,
                user_id=user.id,
                course_id=course.id,
                quiz_id=quiz.id,
                attempt_id=attempt.id,
                topic=course.title,
                difficulty=quiz.difficulty,
                questions=quiz.questions or [],
                answers=body.answers,
            )
            QuizLoRAService.store_training_sample(
                db,
                course_material=course.syllabus or "",
                questions=quiz.questions or [],
                user_id=user.id,
                course_id=course.id,
                source="quiz_submit",
            )

    per_question = []
    for q in quiz.questions or []:
        qid = q.get("id")
        user_ans = body.answers.get(qid, "")
        correct = q.get("correct_answer", "")
        per_question.append({
            "question_id": qid,
            "question": q.get("question", ""),
            "user_answer": user_ans,
            "correct_answer": correct,
            "is_correct": user_ans == correct,
            "score": "1/1" if user_ans == correct else "0/1",
            "explanation": q.get("explanation", ""),
        })

    return {
        "score_data": score_data,
        "feedback": feedback,
        "per_question": per_question,
        "submitted_at": datetime.utcnow().isoformat(),
    }
