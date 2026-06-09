import json
import re
import uuid
from typing import List, Dict, Any, Optional

from sqlalchemy.orm import Session

from database import SessionLocal
from services.ollama_service import ollama_service
from services.quiz_lora_service import QuizLoRAService
from services.textbook_chapter_service import TextbookChapterService


class QuizGenerationError(Exception):
    """Raised when Ollama is required but cannot generate quiz content."""


class QuizService:
    """Service for generating AI quizzes and evaluating answers"""

    DIFFICULTY_LEVELS = {
        "easy": "basic comprehension questions",
        "medium": "application and understanding questions",
        "hard": "critical thinking and analysis questions",
    }

    @staticmethod
    def _quiz_model() -> str:
        return QuizLoRAService.resolve_quiz_model()

    @staticmethod
    def _few_shot_prompt(
        topic: str,
        difficulty: str,
        subtopics: List[str],
        db: Optional[Session] = None,
    ) -> str:
        return ""

    @staticmethod
    def _unwrap_questions(raw: Any) -> List[Dict[str, Any]]:
        if isinstance(raw, list):
            return raw
        if isinstance(raw, dict):
            for key in ("questions", "quiz", "items", "data"):
                val = raw.get(key)
                if isinstance(val, list):
                    return val
        return []

    @staticmethod
    def _strip_option_prefix(text: str, option_id: str = "") -> str:
        t = (text or "").strip()
        if option_id:
            t = re.sub(rf"^{re.escape(option_id)}\s*[.\):：、]\s*", "", t, flags=re.I)
        t = re.sub(r"^[A-Da-d]\s*[.\):：、]\s*", "", t)
        return t.strip()

    @staticmethod
    def _is_placeholder_option(text: str, option_id: str = "") -> bool:
        t = (text or "").strip()
        if len(t) < 3:
            return True
        if re.match(r"^[A-D]$", t, re.I):
            return True
        if re.match(r"^option\s*[A-D]\.?$", t, re.I):
            return True
        if option_id and t.lower() == str(option_id).lower():
            return True
        return False

    @staticmethod
    def _is_low_quality_mcq(question: str, options: List[Dict[str, str]]) -> bool:
        q = (question or "").strip()
        if len(q) < 12:
            return True
        if re.search(r"_{3,}", q):
            return True
        ql = q.lower()
        generic_markers = (
            "which best describes", "section ", "key term for", "question count",
            "generate quiz", "placeholder",
        )
        if any(m in ql for m in generic_markers):
            return True
        if len(options) < 4:
            return True
        valid = [
            o for o in options
            if not QuizService._is_placeholder_option(str(o.get("text") or ""), str(o.get("id") or ""))
        ]
        return len(valid) < 4

    @staticmethod
    def _normalize_options(options: Any) -> List[Dict[str, str]]:
        if isinstance(options, dict):
            options = [{"id": k, "text": v} for k, v in sorted(options.items()) if k in "ABCD"]
        if not isinstance(options, list):
            return []
        normalized = []
        for i, opt in enumerate(options[:4]):
            if isinstance(opt, str):
                oid = chr(65 + i)
                text = QuizService._strip_option_prefix(opt, oid)
            elif isinstance(opt, dict):
                oid = (
                    opt.get("id")
                    or opt.get("option_id")
                    or opt.get("label")
                    or chr(65 + i)
                )
                oid = str(oid).strip().upper()[:1]
                text = opt.get("text") or opt.get("option") or opt.get("value") or ""
                text = QuizService._strip_option_prefix(str(text), oid)
            else:
                continue
            if QuizService._is_placeholder_option(text, oid):
                continue
            normalized.append({"id": oid, "text": text})
        return normalized

    @staticmethod
    def resolve_mcq_correct_answer(
        options: List[Dict[str, str]],
        raw_correct: Any,
    ) -> str:
        valid_ids = {str(o["id"]).upper() for o in options}
        raw = str(raw_correct or "").strip()
        if not options:
            return "A"
        letter = raw.upper()[:1]
        if len(raw) <= 2 and letter in valid_ids:
            return letter
        raw_low = raw.lower()
        for opt in options:
            oid = str(opt["id"]).upper()
            text = str(opt.get("text") or "").strip()
            if not text:
                continue
            text_low = text.lower()
            if raw_low == text_low or raw_low == oid.lower():
                return oid
            if len(raw_low) > 3 and (raw_low in text_low or text_low in raw_low):
                return oid
        return str(options[0]["id"]).upper()

    @staticmethod
    def _mcq_target_slot(question_index: int, question: str) -> int:
        """Pick a target slot so correct answers spread across A–D in a quiz set."""
        anchor = f"{question_index}|{question.strip().lower()[:160]}"
        return (int(question_index) + (hash(anchor) & 0x7FFFFFFF)) % 4

    @staticmethod
    def _rebalance_mcq_options(
        options: List[Dict[str, str]],
        correct_id: str,
        question_index: int,
        question: str,
    ) -> tuple[List[Dict[str, str]], str]:
        """Reorder options so the correct answer is not always A."""
        if len(options) < 2:
            return options, str(correct_id or "A").upper()
        correct_id = str(correct_id or "A").upper()[:1]
        correct_text = QuizService.mcq_option_text(options, correct_id).strip()
        distractors: List[str] = []
        seen = {correct_text.lower()} if correct_text else set()
        for opt in options:
            text = str(opt.get("text") or "").strip()
            key = text.lower()
            if not text or key in seen:
                continue
            seen.add(key)
            distractors.append(text)
        while len(distractors) < 3:
            filler = f"Alternative {len(distractors) + 1}"
            if filler.lower() not in seen:
                distractors.append(filler)
                seen.add(filler.lower())
        distractors = distractors[:3]
        slot = QuizService._mcq_target_slot(question_index, question)
        ordered = distractors[:slot] + [correct_text] + distractors[slot:]
        ordered = ordered[:4]
        new_options = [{"id": chr(65 + i), "text": ordered[i]} for i in range(len(ordered))]
        return new_options, chr(65 + min(slot, len(new_options) - 1))

    @staticmethod
    def mcq_option_text(options: List[Dict[str, str]], answer_id: str) -> str:
        aid = str(answer_id or "").upper()
        for opt in options:
            if str(opt.get("id", "")).upper() == aid:
                return str(opt.get("text") or aid)
        return aid

    @staticmethod
    def _normalize_question(q: Dict[str, Any], idx: int, difficulty: str) -> Optional[Dict[str, Any]]:
        if not isinstance(q, dict) or "question" not in q:
            return None
        question = str(q["question"]).strip()
        options = QuizService._normalize_options(q.get("options"))
        if QuizService._is_low_quality_mcq(question, options):
            return None
        correct = QuizService.resolve_mcq_correct_answer(
            options,
            q.get("correct_answer") or q.get("answer"),
        )
        options, correct = QuizService._rebalance_mcq_options(options, correct, idx, question)
        explanation = str(q.get("explanation") or "").strip()
        if not explanation:
            explanation = (
                f"The correct answer is {correct}: "
                f"{QuizService.mcq_option_text(options, correct)}"
            )
        else:
            explanation = re.sub(
                r"^The correct answer is [A-D]\b:?",
                f"The correct answer is {correct}:",
                explanation,
                count=1,
                flags=re.I,
            )
        return {
            "id": str(q.get("id") if q.get("id") is not None else f"q{idx + 1}"),
            "question": question,
            "options": options,
            "correct_answer": correct,
            "explanation": explanation,
            "difficulty": difficulty,
        }

    @staticmethod
    def _extract_subtopics(
        topic: str,
        syllabus: str,
        parsed_syllabus: Optional[Dict[str, Any]] = None,
        week_number: Optional[int] = None,
        count: int = 5,
    ) -> List[str]:
        parsed = parsed_syllabus or {}
        weeks = parsed.get("weeks", [])
        week = next((w for w in weeks if w.get("number") == week_number), None) if week_number else None

        subtopics: List[str] = []
        if week:
            content = week.get("content", "").strip()
            if content:
                subtopics.append(content)
            readings = week.get("readings", "").strip()
            if readings:
                subtopics.append(f"Readings: {readings}")
            for ch in re.findall(r"ch(?:apter)?s?\s*([\d]+(?:\s*[-–]\s*\d+)?)", readings, re.I):
                subtopics.append(f"Chapter {ch}")
            assignment = week.get("assignment", "").strip()
            if assignment:
                subtopics.append(f"Assignment: {assignment}")

        textbook = parsed.get("textbook", "").strip()
        if textbook:
            subtopics.append(f"Textbook: {textbook}")

        if week_number and not week:
            subtopics.append(f"Week {week_number}: {topic}")

        for ch in re.findall(r"ch(?:apter)?s?\s*([\d]+(?:\s*[-–]\s*\d+)?)", syllabus[:4000], re.I):
            subtopics.append(f"Chapter {ch}")

        bullets = re.findall(r"^[\-\*\•]\s+(.+)$", syllabus, re.MULTILINE)
        subtopics.extend(b.strip() for b in bullets[:count * 2])

        if topic and topic not in subtopics:
            subtopics.insert(0, topic)

        seen = set()
        unique = []
        for s in subtopics:
            key = s.lower()
            if key and key not in seen:
                seen.add(key)
                unique.append(s)

        if not unique:
            unique = [topic or "course material"]

        base_len = len(unique)
        idx = 0
        while len(unique) < count:
            unique.append(f"{unique[idx % base_len]} (concept {len(unique) + 1})")
            idx += 1
        return unique[:count]

    @staticmethod
    def _ollama_server_up() -> bool:
        return ollama_service.is_available()

    @staticmethod
    def _ollama_can_generate() -> bool:
        return ollama_service.is_ready(ollama_service.model_quiz)

    @staticmethod
    def _ensure_ollama_or_offline():
        """If Ollama server is running but no model is installed, fail loudly."""
        if QuizService._ollama_server_up() and not QuizService._ollama_can_generate():
            model = ollama_service.model_quiz
            raise QuizGenerationError(
                f"Ollama 已启动但未安装模型。请运行: ollama pull {model}"
            )

    @staticmethod
    def _parse_ollama_questions(raw: Any, difficulty: str, start_index: int = 0) -> List[Dict[str, Any]]:
        items = QuizService._unwrap_questions(raw)
        validated: List[Dict[str, Any]] = []
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            normalized = QuizService._normalize_question(item, start_index + i, difficulty)
            if normalized:
                normalized["ai_generated"] = True
                validated.append(normalized)
        return validated

    @staticmethod
    def _generate_batch_via_ollama(
        topic: str,
        syllabus: str,
        subtopics: List[str],
        difficulty: str,
        count: int,
        db: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        """Generate multiple MCQs in one Ollama call from syllabus context."""
        QuizService._ensure_ollama_or_offline()
        if not QuizService._ollama_can_generate():
            return []

        difficulty_desc = QuizService.DIFFICULTY_LEVELS.get(difficulty, difficulty)
        topics_block = "\n".join(f"- {s}" for s in subtopics[:count])
        few_shot = QuizService._few_shot_prompt(topic, difficulty, subtopics, db)
        prompt = f"""You are an expert teacher creating a university quiz.

Course / topic: {topic}
Difficulty: {difficulty} ({difficulty_desc})
Number of questions: {count}

Syllabus context:
{syllabus[:5000]}

Cover these subtopics (one question each when possible):
{topics_block}
{few_shot}
Return ONLY a JSON array of exactly {count} objects.
Each object must have:
- id (string, e.g. "q1")
- question (string, specific and non-generic)
- options (array of 4 objects with id A-D and text)
- correct_answer (A, B, C, or D)
- explanation (string)

IMPORTANT: Questions must test knowledge of the course subject and syllabus content.
Do NOT create questions about quiz generation, question counts, or the user's instructions.
Do NOT use placeholder text like "Option A" or generic templates."""

        for attempt in range(2):
            try:
                raw = ollama_service.generate_json(
                    prompt,
                    temperature=0.4 if attempt == 0 else 0.6,
                    model=QuizService._quiz_model(),
                )
                questions = QuizService._parse_ollama_questions(raw, difficulty)
                if questions:
                    return questions[:count]
            except Exception:
                if attempt == 1:
                    break
        return []

    @staticmethod
    def _generate_single_via_ollama(
        topic: str,
        syllabus: str,
        subtopic: str,
        difficulty: str,
        q_index: int,
        db: Optional[Session] = None,
    ) -> Optional[Dict[str, Any]]:
        if not QuizService._ollama_can_generate():
            return None
        difficulty_desc = QuizService.DIFFICULTY_LEVELS.get(difficulty, difficulty)
        few_shot = QuizService._few_shot_prompt(topic, difficulty, [subtopic], db)
        prompt = f"""Create 1 multiple choice question for a university course.

Course: {topic}
Subtopic: {subtopic}
Difficulty: {difficulty} ({difficulty_desc})

Reference material:
{syllabus[:3500]}
{few_shot}
Return ONLY one JSON object with: id, question, options (4 items id A-D), correct_answer, explanation."""
        try:
            raw = ollama_service.generate_json(prompt, temperature=0.5, model=QuizService._quiz_model())
            if isinstance(raw, list) and raw:
                raw = raw[0]
            if isinstance(raw, dict):
                normalized = QuizService._normalize_question(raw, q_index, difficulty)
                if normalized:
                    normalized["ai_generated"] = True
                    normalized["id"] = f"q{q_index + 1}"
                    return normalized
        except Exception:
            pass
        return None

    @staticmethod
    def _fallback_questions(
        topic: str,
        difficulty: str,
        count: int,
        subtopics: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Generate distinct placeholder questions when Ollama is unavailable."""
        topics = subtopics or [topic]
        templates = [
            ("definition", "Which statement best defines the concept of {sub}?"),
            ("application", "In the context of {sub}, which approach is most appropriate?"),
            ("comparison", "How does {sub} differ from related ideas in this unit?"),
            ("analysis", "What is the most important implication of {sub}?"),
            ("evaluation", "Which example best illustrates {sub}?"),
        ]
        distractor_sets = [
            ["Correct core idea", "Opposite misconception", "Unrelated detail", "Overly narrow view"],
            ["Primary mechanism", "Common confusion", "Irrelevant fact", "Edge case only"],
            ["Key principle", "Partial truth", "Wrong domain", "Trivial example"],
            ["Main takeaway", "Misapplied rule", "Off-topic concept", "Outdated approach"],
            ["Best illustration", "Weak analogy", "Wrong context", "Incomplete picture"],
        ]
        questions = []
        for i in range(min(count, 10)):
            sub = topics[i % len(topics)]
            kind, q_tpl = templates[i % len(templates)]
            distractors = distractor_sets[i % len(distractor_sets)]
            qid = f"q{i + 1}"
            questions.append({
                "id": qid,
                "question": f"[离线占位] {q_tpl.format(sub=sub)}",
                "options": [
                    {"id": "A", "text": distractors[0]},
                    {"id": "B", "text": distractors[1]},
                    {"id": "C", "text": distractors[2]},
                    {"id": "D", "text": distractors[3]},
                ],
                "correct_answer": "A",
                "explanation": f"This question focuses on {sub} ({kind}).",
                "difficulty": difficulty,
                "subtopic": sub,
                "ai_generated": False,
            })
        return questions

    @staticmethod
    def create_quiz(
        topic: str,
        syllabus: str = "",
        difficulty: str = "medium",
        num_questions: int = 10,
        parsed_syllabus: Optional[Dict[str, Any]] = None,
        week_number: Optional[int] = None,
        db: Optional[Session] = None,
        user_id: Optional[int] = None,
        course_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        return QuizService.generate_quiz(
            topic, syllabus, difficulty, num_questions, parsed_syllabus, week_number,
            db=db, user_id=user_id, course_id=course_id,
        )

    @staticmethod
    def _generate_chapter_question(
        chapter_ctx: Dict[str, str],
        difficulty: str,
        q_index: int,
    ) -> Optional[Dict[str, Any]]:
        """Generate one question grounded in a full textbook chapter context."""
        ch = chapter_ctx.get("chapter", "?")
        content = chapter_ctx.get("content", "")
        textbook = chapter_ctx.get("textbook", "")
        difficulty_desc = QuizService.DIFFICULTY_LEVELS.get(difficulty, "medium")

        QuizService._ensure_ollama_or_offline()
        if not QuizService._ollama_can_generate():
            sub = f"Chapter {ch} of {textbook}"
            return QuizService._fallback_questions(sub, difficulty, 1, [sub])[0]

        prompt = f"""Generate exactly 1 multiple choice question from this textbook chapter.

Textbook: {textbook}
Chapter: {ch}
Difficulty: {difficulty} ({difficulty_desc})

FULL CHAPTER CONTENT (base your question ONLY on this material):
{content[:5000]}

Rules:
- Question must test a specific concept from this chapter content
- 4 options (ids A-D), one clearly correct based on the chapter
- Return ONLY one JSON object: id, question, options, correct_answer, explanation"""
        try:
            raw = ollama_service.generate_json(prompt, temperature=0.5, model=QuizService._quiz_model())
            if isinstance(raw, list) and raw:
                raw = raw[0]
            if isinstance(raw, dict):
                normalized = QuizService._normalize_question(raw, q_index, difficulty)
                if normalized:
                    normalized["chapter"] = ch
                    normalized["id"] = f"q{q_index + 1}"
                    normalized["ai_generated"] = True
                    return normalized
        except Exception:
            pass
        if QuizService._ollama_server_up():
            return None
        sub = f"Chapter {ch}"
        fb = QuizService._fallback_questions(sub, difficulty, 1, [sub])[0]
        fb["id"] = f"q{q_index + 1}"
        fb["chapter"] = ch
        return fb

    @staticmethod
    def generate_quiz(
        course_title: str,
        syllabus: str,
        difficulty: str = "medium",
        count: int = 10,
        parsed_syllabus: Optional[Dict[str, Any]] = None,
        week_number: Optional[int] = None,
        db: Optional[Session] = None,
        user_id: Optional[int] = None,
        course_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Generate quiz questions via Ollama, grounded in syllabus/chapter context."""
        QuizService._ensure_ollama_or_offline()

        subtopics = QuizService._extract_subtopics(
            course_title, syllabus, parsed_syllabus, week_number, count,
        )
        validated: List[Dict[str, Any]] = []

        if QuizService._ollama_can_generate():
            validated = QuizService._generate_batch_via_ollama(
                course_title, syllabus, subtopics, difficulty, count, db,
            )

        if len(validated) < count and QuizService._ollama_can_generate():
            start = len(validated)
            for i in range(start, count):
                sub = subtopics[i % len(subtopics)]
                q = QuizService._generate_single_via_ollama(
                    course_title, syllabus, sub, difficulty, i, db,
                )
                if q:
                    validated.append(q)

        if len(validated) < count and QuizService._ollama_can_generate() and week_number:
            chapters = TextbookChapterService.get_week_chapters(
                parsed_syllabus, week_number, syllabus,
            )
            start = len(validated)
            for i in range(count - start):
                ch_ctx = chapters[i % len(chapters)] if chapters else {
                    "chapter": str(i + 1),
                    "textbook": (parsed_syllabus or {}).get("textbook", ""),
                    "content": subtopics[i % len(subtopics)],
                }
                q = QuizService._generate_chapter_question(ch_ctx, difficulty, start + i)
                if q:
                    validated.append(q)

        if QuizService._ollama_server_up() and len(validated) < count:
            raise QuizGenerationError(
                "Ollama 生成题目失败，请确认模型已安装且响应正常。"
                f" 建议运行: ollama pull {ollama_service.model_quiz}"
            )

        if len(validated) < count:
            extras = QuizService._fallback_questions(
                course_title, difficulty, count - len(validated), subtopics,
            )
            for j, eq in enumerate(extras):
                eq["id"] = f"q{len(validated) + j + 1}"
                validated.append(eq)

        ai_count = sum(1 for q in validated if q.get("ai_generated"))
        chapters_used = list(dict.fromkeys(
            q.get("chapter") for q in validated if q.get("chapter")
        ))

        lora_status = None
        if QuizLoRAService.is_enabled():
            owns_session = db is None
            session = db or SessionLocal()
            try:
                lora_status = QuizLoRAService.model_status(session)
                QuizLoRAService.store_training_sample(
                    session,
                    course_material=syllabus,
                    questions=validated[:count],
                    user_id=user_id,
                    course_id=course_id,
                    source="quiz_generate",
                )
            finally:
                if owns_session:
                    session.close()

        return {
            "id": str(uuid.uuid4()),
            "course_title": course_title,
            "difficulty": difficulty,
            "questions": validated[:count],
            "total_questions": len(validated[:count]),
            "chapters_used": chapters_used,
            "ai_generated": ai_count > 0,
            "ai_question_count": ai_count,
            "ollama_model": QuizService._quiz_model(),
            "lora": lora_status,
        }

    @staticmethod
    def generate_essay_questions(
        course_title: str, syllabus: str, count: int = 5,
    ) -> List[Dict[str, str]]:
        """Generate essay/short answer questions."""
        if not ollama_service.is_available():
            return [
                {"id": f"e{i+1}", "question": f"Explain a key concept from {course_title}.", "suggested_points": 10}
                for i in range(min(count, 3))
            ]

        prompt = f"""Generate {count} essay questions for: {course_title}
Syllabus: {syllabus[:1500]}
Return JSON array: id, question, suggested_points"""
        try:
            result = ollama_service.generate_json(
                prompt, temperature=0.5, model=ollama_service.model_quiz,
            )
            return QuizService._unwrap_questions(result) or []
        except Exception:
            return []

    @staticmethod
    def evaluate_answer(
        question: str, user_answer: str, correct_answer: str, context: str = "",
    ) -> Dict[str, Any]:
        """Evaluate if user's answer is correct and provide feedback."""
        if user_answer.upper() == correct_answer.upper():
            return {"correct": True, "score": 100, "feedback": "Correct!"}

        if ollama_service.is_available():
            prompt = f"""Grade this answer:
Question: {question}
User Answer: {user_answer}
Correct Answer: {correct_answer}
Return JSON: correct (bool), score (0-100), feedback (string)"""
            try:
                return ollama_service.generate_json(
                    prompt, temperature=0.3, model=ollama_service.model_quiz,
                )
            except Exception:
                pass

        return {
            "correct": user_answer.lower().strip() == correct_answer.lower().strip(),
            "score": 100 if user_answer.lower().strip() == correct_answer.lower().strip() else 0,
            "feedback": "Answer evaluated",
        }

    @staticmethod
    def evaluate_answers(
        quiz_id: str, user_answers: Dict[str, str], quiz: Dict[str, Any] = None,
    ) -> Dict[str, Any]:
        """Scoring and feedback for a full quiz submission."""
        if quiz is None:
            return {"correct": 0, "total": 0, "score": 0, "passed": False}

        correct_answers = {q.get("id"): q.get("correct_answer") for q in quiz.get("questions", [])}
        return QuizService.calculate_quiz_score(user_answers, correct_answers)

    @staticmethod
    def calculate_quiz_score(
        answers: Dict[str, str], correct_answers: Dict[str, str],
    ) -> Dict[str, Any]:
        """Calculate quiz score and performance metrics."""
        total = len(correct_answers)
        correct = sum(1 for qid, ans in answers.items() if correct_answers.get(qid) == ans)
        score = (correct / total * 100) if total > 0 else 0

        return {
            "correct": correct,
            "total": total,
            "score": round(score, 1),
            "percentage": f"{score:.1f}%",
            "passed": score >= 70,
            "performance": (
                "excellent" if score >= 90 else
                "good" if score >= 80 else
                "satisfactory" if score >= 70 else
                "needs improvement"
            ),
        }

    @staticmethod
    def generate_feedback(score_data: Dict[str, Any], quiz: Dict[str, Any]) -> str:
        """Generate human-readable feedback after quiz submission."""
        score = score_data.get("score", 0)
        difficulty = quiz.get("difficulty", "medium")
        if score >= 90:
            return f"Excellent work on this {difficulty} quiz! You demonstrate strong mastery."
        if score >= 70:
            return f"Good job! Review the questions you missed to strengthen your understanding."
        return f"Keep studying! Focus on the core topics from {quiz.get('course_title', 'this course')}."
