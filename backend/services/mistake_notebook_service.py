"""Per-user per-course wrong-answer notebook."""
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from models.db_models import Course, WrongAnswerEntry
from services.course_name import extract_short_name
from services.quiz_lora_service import QuizLoRAService
from services.quiz_service import QuizService, QuizGenerationError


class MistakeNotebookService:
    @staticmethod
    def _option_label(options: List[Any], answer_id: str) -> str:
        for opt in options or []:
            if isinstance(opt, dict) and str(opt.get("id", "")).upper() == str(answer_id).upper():
                return str(opt.get("text", answer_id))
        return answer_id

    @staticmethod
    def _course_display_name(course: Course) -> str:
        return course.short_name or extract_short_name(course.title, course.syllabus or "")

    @staticmethod
    def _entry_out(entry: WrongAnswerEntry, course_title: str = "") -> Dict[str, Any]:
        options = entry.options or []
        return {
            "id": entry.id,
            "course_id": entry.course_id,
            "course_title": course_title,
            "quiz_id": entry.quiz_id,
            "question_id": entry.question_id,
            "topic": entry.topic,
            "subtopic": entry.subtopic,
            "difficulty": entry.difficulty,
            "question": entry.question_text,
            "options": options,
            "user_answer": entry.user_answer,
            "user_answer_text": MistakeNotebookService._option_label(options, entry.user_answer),
            "correct_answer": entry.correct_answer,
            "correct_answer_text": MistakeNotebookService._option_label(options, entry.correct_answer),
            "explanation": entry.explanation,
            "question_type": entry.question_type or "mcq",
            "source_file_id": entry.source_file_id,
            "reviewed": entry.reviewed,
            "created_at": entry.created_at.isoformat() if entry.created_at else "",
        }

    @staticmethod
    def save_from_submit(
        db: Session,
        *,
        user_id: int,
        course_id: int,
        quiz_id: int,
        attempt_id: Optional[int],
        topic: str,
        difficulty: str,
        questions: List[Dict[str, Any]],
        answers: Dict[str, str],
        question_type: str = "mcq",
    ) -> int:
        saved = 0
        qmap = {str(q.get("id")): q for q in questions}
        for qid, user_ans in answers.items():
            q = qmap.get(str(qid))
            if not q:
                continue
            correct = str(q.get("correct_answer", ""))
            if user_ans == correct:
                continue
            qtext = str(q.get("question", "")).strip()
            if not qtext:
                continue
            existing = (
                db.query(WrongAnswerEntry)
                .filter(
                    WrongAnswerEntry.user_id == user_id,
                    WrongAnswerEntry.course_id == course_id,
                    WrongAnswerEntry.question_text == qtext,
                )
                .first()
            )
            subtopic = str(q.get("subtopic") or q.get("chapter") or topic)[:500]
            if existing:
                existing.user_answer = user_ans
                existing.correct_answer = correct
                existing.explanation = str(q.get("explanation", existing.explanation or ""))
                existing.options = q.get("options") or existing.options
                existing.quiz_id = quiz_id
                existing.attempt_id = attempt_id
                existing.reviewed = False
            else:
                db.add(WrongAnswerEntry(
                    user_id=user_id,
                    course_id=course_id,
                    quiz_id=quiz_id,
                    attempt_id=attempt_id,
                    question_id=str(qid),
                    question_type=question_type,
                    topic=topic[:255],
                    subtopic=subtopic,
                    difficulty=difficulty,
                    question_text=qtext,
                    options=q.get("options") or [],
                    user_answer=user_ans,
                    correct_answer=correct,
                    explanation=str(q.get("explanation", "")),
                ))
            saved += 1
        if saved:
            db.commit()
        return saved

    @staticmethod
    def save_from_material(
        db: Session,
        *,
        user_id: int,
        course_id: int,
        source_file_id: int,
        question_type: str,
        item: Dict[str, Any],
        user_answer: str,
        topic: str,
    ) -> None:
        qtext = str(item.get("question", "")).strip()
        if not qtext:
            return
        if question_type == "mcq":
            correct = str(item.get("correct_answer", ""))
            options = item.get("options") or []
        else:
            answers = item.get("answers") or []
            correct = ", ".join(str(a) for a in answers)
            options = []
        existing = (
            db.query(WrongAnswerEntry)
            .filter(
                WrongAnswerEntry.user_id == user_id,
                WrongAnswerEntry.course_id == course_id,
                WrongAnswerEntry.question_text == qtext,
                WrongAnswerEntry.question_type == question_type,
            )
            .first()
        )
        if existing:
            existing.user_answer = user_answer
            existing.correct_answer = correct
            existing.explanation = str(item.get("explanation", existing.explanation or ""))
            existing.source_file_id = source_file_id
            existing.reviewed = False
        else:
            db.add(WrongAnswerEntry(
                user_id=user_id,
                course_id=course_id,
                source_file_id=source_file_id,
                question_type=question_type,
                topic=topic[:255],
                subtopic=topic[:500],
                question_text=qtext,
                options=options,
                user_answer=user_answer,
                correct_answer=correct,
                explanation=str(item.get("explanation", "")),
            ))
        db.commit()

    @staticmethod
    def list_entries(
        db: Session,
        user_id: int,
        course_id: Optional[int] = None,
        reviewed: Optional[bool] = None,
        question_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        q = db.query(WrongAnswerEntry).filter(WrongAnswerEntry.user_id == user_id)
        if course_id is not None:
            q = q.filter(WrongAnswerEntry.course_id == course_id)
        if reviewed is not None:
            q = q.filter(WrongAnswerEntry.reviewed == reviewed)
        if question_type is not None:
            q = q.filter(WrongAnswerEntry.question_type == question_type)
        rows = q.order_by(WrongAnswerEntry.created_at.desc()).all()
        course_ids = {r.course_id for r in rows}
        titles = {}
        if course_ids:
            for c in db.query(Course).filter(Course.id.in_(course_ids)).all():
                titles[c.id] = MistakeNotebookService._course_display_name(c)
        return [MistakeNotebookService._entry_out(r, titles.get(r.course_id, "")) for r in rows]

    @staticmethod
    def summary(db: Session, user_id: int) -> List[Dict[str, Any]]:
        entries = (
            db.query(WrongAnswerEntry)
            .filter(WrongAnswerEntry.user_id == user_id)
            .order_by(WrongAnswerEntry.created_at.desc())
            .all()
        )
        by_course: Dict[int, Dict[str, Any]] = {}
        for e in entries:
            bucket = by_course.setdefault(e.course_id, {
                "course_id": e.course_id,
                "total": 0,
                "unreviewed": 0,
            })
            bucket["total"] += 1
            if not e.reviewed:
                bucket["unreviewed"] += 1
        if not by_course:
            return []
        courses = {
            c.id: MistakeNotebookService._course_display_name(c)
            for c in db.query(Course).filter(Course.id.in_(by_course.keys())).all()
        }
        return [
            {**v, "course_title": courses.get(v["course_id"], "")}
            for v in by_course.values()
        ]

    @staticmethod
    def get_entry(db: Session, user_id: int, entry_id: int) -> Optional[WrongAnswerEntry]:
        return (
            db.query(WrongAnswerEntry)
            .filter(WrongAnswerEntry.id == entry_id, WrongAnswerEntry.user_id == user_id)
            .first()
        )

    @staticmethod
    def mark_reviewed(db: Session, user_id: int, entry_id: int, reviewed: bool = True) -> bool:
        entry = MistakeNotebookService.get_entry(db, user_id, entry_id)
        if not entry:
            return False
        entry.reviewed = reviewed
        db.commit()
        return True

    @staticmethod
    def delete_entry(db: Session, user_id: int, entry_id: int) -> bool:
        entry = MistakeNotebookService.get_entry(db, user_id, entry_id)
        if not entry:
            return False
        db.delete(entry)
        db.commit()
        return True

    @staticmethod
    def generate_similar(
        db: Session,
        user_id: int,
        entry_id: int,
    ) -> Dict[str, Any]:
        entry = MistakeNotebookService.get_entry(db, user_id, entry_id)
        if not entry:
            raise ValueError("Mistake entry not found")

        course = db.query(Course).filter(
            Course.id == entry.course_id, Course.user_id == user_id,
        ).first()
        if not course:
            raise ValueError("Course not found")

        original = {
            "question": entry.question_text,
            "options": entry.options or [],
            "correct_answer": entry.correct_answer,
            "explanation": entry.explanation,
            "subtopic": entry.subtopic,
        }
        question = QuizLoRAService.generate_similar_question(
            db,
            original=original,
            topic=entry.topic or course.title,
            subtopic=entry.subtopic or entry.topic,
            syllabus=course.syllabus or "",
            difficulty=entry.difficulty,
        )
        if not question:
            raise QuizGenerationError(
                "无法生成相似题目，请确认 Ollama 已启动并安装了模型"
            )

        QuizLoRAService.store_training_sample(
            db,
            course_material=course.syllabus or "",
            questions=[question],
            user_id=user_id,
            course_id=course.id,
            source="similar_question",
        )

        return {
            "entry_id": entry.id,
            "knowledge_point": entry.subtopic or entry.topic,
            "question": question,
            "ollama_model": QuizLoRAService.resolve_quiz_model(),
            "lora_enabled": QuizLoRAService.is_enabled(),
        }
