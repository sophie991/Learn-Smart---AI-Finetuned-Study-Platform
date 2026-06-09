"""Training sample schema for LoRA quiz generation."""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, TypedDict


class QuizInput(TypedDict):
    course_material: str
    quiz_length: int
    question_types: List[str]


class MCQOptions(TypedDict, total=False):
    A: str
    B: str
    C: str
    D: str


class QuizQuestion(TypedDict, total=False):
    question: str
    question_type: Literal["mcq", "fill_blank"]
    options: MCQOptions
    answer: str
    answers: List[str]
    difficulty: str
    coverage_topic: str
    explanation: str


class QuizOutput(TypedDict):
    questions: List[QuizQuestion]


class TrainingSample(TypedDict):
    instruction: str
    input: QuizInput
    output: QuizOutput


INSTRUCTION_DEFAULT = "Generate a quiz from the provided course material"


def normalize_question(raw: Dict[str, Any], index: int) -> Optional[QuizQuestion]:
    qtype = str(raw.get("question_type") or ("mcq" if raw.get("options") else "fill_blank")).lower()
    question = str(raw.get("question") or "").strip()
    if not question:
        return None

    item: QuizQuestion = {
        "question": question,
        "question_type": "mcq" if qtype == "mcq" else "fill_blank",
        "difficulty": str(raw.get("difficulty") or "medium"),
        "coverage_topic": str(raw.get("coverage_topic") or raw.get("subtopic") or f"topic_{index + 1}"),
        "explanation": str(raw.get("explanation") or ""),
    }

    if item["question_type"] == "mcq":
        opts = raw.get("options")
        if isinstance(opts, dict):
            item["options"] = {k: str(v) for k, v in opts.items() if k in "ABCD"}
        elif isinstance(opts, list):
            mapped: MCQOptions = {}
            for i, o in enumerate(opts[:4]):
                key = chr(65 + i)
                if isinstance(o, dict):
                    oid = str(o.get("id") or key).strip().upper()[:1]
                    mapped[oid] = str(o.get("text") or o.get("option") or "")
                else:
                    mapped[key] = str(o)
            item["options"] = mapped
        option_list = [{"id": k, "text": v} for k, v in sorted((item.get("options") or {}).items())]
        from services.quiz_service import QuizService
        item["answer"] = QuizService.resolve_mcq_correct_answer(
            option_list,
            raw.get("correct_answer") or raw.get("answer"),
        )
    else:
        ans = raw.get("answers") or raw.get("answer") or []
        if isinstance(ans, str):
            ans = [ans]
        item["answers"] = [str(a) for a in ans if str(a).strip()]
        if not item["answers"]:
            return None
    return item


def build_training_sample(
    course_material: str,
    questions: List[Dict[str, Any]],
    quiz_length: Optional[int] = None,
    question_types: Optional[List[str]] = None,
) -> TrainingSample:
    normalized: List[QuizQuestion] = []
    for i, q in enumerate(questions):
        row = normalize_question(q, i)
        if row:
            normalized.append(row)
    length = quiz_length or max(len(normalized), 10)
    return {
        "instruction": INSTRUCTION_DEFAULT,
        "input": {
            "course_material": course_material[:50000],
            "quiz_length": length,
            "question_types": question_types or ["mcq", "fill_blank"],
        },
        "output": {"questions": normalized},
    }


def sample_to_prompt_text(sample: TrainingSample) -> str:
    import json
    return (
        f"### Instruction:\n{sample['instruction']}\n\n"
        f"### Input:\n{json.dumps(sample['input'], ensure_ascii=False)}\n\n"
        f"### Response:\n{json.dumps(sample['output'], ensure_ascii=False)}"
    )
