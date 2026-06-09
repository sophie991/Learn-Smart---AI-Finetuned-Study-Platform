#!/usr/bin/env python3
"""Simulate user decisions that produce LoRA training samples."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from database import init_db, SessionLocal
from models.db_models import User, LoRATrainingSample
from services.quiz_lora_service import QuizLoRAService

COMM_MATERIAL = """
COMM 3590 Business and Professional Communication — Chapter 2: Listening and Feedback

Recall Listening involves correctly interpreting and remembering another person's message.
Four processes: receiving, attending, assigning meaning, remembering.

Techniques for recall listening:
1. Invite people to talk — show you care about hearing from them.
2. Motivate yourself to listen — listen for ideas that benefit you or the organization.
3. Focus on content rather than delivery.
4. Defer judgment until you fully understand the speaker.
5. Probe with open-ended questions (who, what, when, where, why, how).
6. Take notes — behavioral involvement increases attention and recall.

Empathic Listening is interpreting nonverbal behavior and responding appropriately.
Components: attitude of acceptance, paying attention to nonverbal signs (vocal qualities,
facial expressions, gestures), providing effective nonverbal feedback (eye contact, nods),
and verbal feedback that confirms rather than disconfirms the speaker.
""".strip()

OS_MATERIAL = """
Operating Systems — Processes and Memory

An operating system manages processes, memory, file systems, and I/O devices.
A process is a program in execution with its own address space and state.
The scheduler assigns CPU time using algorithms such as round-robin and priority scheduling.
Virtual memory uses paging to map virtual addresses to physical frames.
Page faults occur when a referenced page is not in RAM; the OS loads it from disk.
""".strip()


def _mcq_set(material_topic: str) -> list[dict]:
    if "Listening" in material_topic or "COMM" in material_topic:
        return [
            {
                "question": "Recall listening involves a person's ability to correctly interpret and remember what?",
                "question_type": "mcq",
                "options": {"A": "The content of another person's message", "B": "Only nonverbal cues", "C": "The speaker's appearance", "D": "Your own response plan"},
                "answer": "A",
                "difficulty": "easy",
                "coverage_topic": "recall listening",
                "explanation": "Recall listening focuses on understanding and remembering message content.",
            },
            {
                "question": "Which technique helps assign meaning through who, what, when, where, why, and how?",
                "question_type": "mcq",
                "options": {"A": "Defer judgment", "B": "Open-ended questions", "C": "Taking notes only", "D": "Stereotyping"},
                "answer": "B",
                "difficulty": "medium",
                "coverage_topic": "open-ended questions",
                "explanation": "Open-ended questions use the 5 Ws plus how.",
            },
            {
                "question": "Empathic listening requires interpreting others' _____ and responding appropriately.",
                "question_type": "fill_blank",
                "answers": ["nonverbal behavior", "nonverbal signs"],
                "difficulty": "medium",
                "coverage_topic": "empathic listening",
                "explanation": "Empathy includes reading vocal qualities, expressions, and gestures.",
            },
            {
                "question": "Effective listeners should defer judgment until they have heard and properly understood everything the speaker has to say.",
                "question_type": "mcq",
                "options": {"A": "True", "B": "False", "C": "Only for supervisors", "D": "Only in written messages"},
                "answer": "A",
                "difficulty": "easy",
                "coverage_topic": "defer judgment",
                "explanation": "Deferring judgment keeps focus on the message.",
            },
            {
                "question": "Taking notes increases behavioral involvement and improves _____ to the message.",
                "question_type": "fill_blank",
                "answers": ["attention", "recall"],
                "difficulty": "hard",
                "coverage_topic": "note taking",
                "explanation": "Note takers recall information better than non-note takers.",
            },
        ]
    return [
        {
            "question": "What does an operating system primarily manage?",
            "question_type": "mcq",
            "options": {"A": "Processes, memory, and I/O", "B": "Only web browsers", "C": "GPU shaders only", "D": "Spreadsheet formulas"},
            "answer": "A",
            "difficulty": "easy",
            "coverage_topic": "OS role",
            "explanation": "OS manages processes, memory, files, and devices.",
        },
        {
            "question": "A _____ is a program in execution with its own address space.",
            "question_type": "fill_blank",
            "answers": ["process"],
            "difficulty": "easy",
            "coverage_topic": "process",
            "explanation": "Processes encapsulate running programs.",
        },
        {
            "question": "Virtual memory commonly uses _____ to map virtual addresses to physical frames.",
            "question_type": "fill_blank",
            "answers": ["paging"],
            "difficulty": "medium",
            "coverage_topic": "virtual memory",
            "explanation": "Paging divides memory into fixed-size pages.",
        },
        {
            "question": "When a referenced page is not in RAM, the OS handles a _____. ",
            "question_type": "fill_blank",
            "answers": ["page fault"],
            "difficulty": "hard",
            "coverage_topic": "page fault",
            "explanation": "The missing page is loaded from disk.",
        },
    ]


def _ensure_user(db) -> User:
    user = db.query(User).first()
    if user:
        return user
    raise RuntimeError("No user in DB; register via /api/auth/register first")


def simulate_flows(min_samples: int = 8) -> dict:
    init_db()
    db = SessionLocal()
    user = _ensure_user(db)
    created_ids: list[int] = []
    feedback_count = 0

    scenarios = [
        ("material_artifact", COMM_MATERIAL, 5, 5, 90.0),
        ("quiz_generate", COMM_MATERIAL, 5, 4, 80.0),
        ("api_generate", OS_MATERIAL, 4, 5, 100.0),
        ("mistake_notebook", OS_MATERIAL, 4, 4, 75.0),
        ("user_feedback", COMM_MATERIAL, 5, 5, 85.0),
        ("material_artifact", OS_MATERIAL, 4, 5, 95.0),
        ("quiz_generate", COMM_MATERIAL, 5, 3, 60.0),  # lower rating, still stored via generate
        ("api_generate", OS_MATERIAL, 4, 5, 88.0),
    ]

    for source, material, quiz_len, rating, score_pct in scenarios[:max(min_samples, len(scenarios))]:
        questions = _mcq_set(material)[:quiz_len]
        sid = QuizLoRAService.store_training_sample(
            db,
            course_material=material,
            questions=questions,
            user_id=user.id,
            course_id=None,
            source=source,
            user_rating=rating,
            quality_score=min(5.0, rating + (0.5 if score_pct >= 80 else 0)),
        )
        created_ids.append(sid)

        if rating >= 4:
            QuizLoRAService.record_feedback(
                db,
                user_id=user.id,
                source_type=source,
                source_id=sid,
                rating=rating,
                thumbs_up=True,
                score_percent=score_pct,
                correct_count=int(len(questions) * score_pct / 100),
                total_count=len(questions),
                course_material=material,
                questions=questions,
            )
            feedback_count += 1

    pending = QuizLoRAService.pending_sample_count(db)
    total = db.query(LoRATrainingSample).count()
    username = user.username
    db.close()
    return {
        "user": username,
        "samples_created": len(created_ids),
        "feedback_submitted": feedback_count,
        "pending_samples": pending,
        "total_samples": total,
        "sample_ids": created_ids,
    }


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--min-samples", type=int, default=8)
    args = p.parse_args()
    print(simulate_flows(args.min_samples))
