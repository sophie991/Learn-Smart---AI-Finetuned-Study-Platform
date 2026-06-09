"""Tests for LoRA quiz pipeline (schema, evaluation, API)."""
import pytest
from fastapi.testclient import TestClient

from main import app
from database import init_db, SessionLocal
from models.db_models import User, LoRATrainingSample, QuizFeedback

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_db():
    init_db()
    db = SessionLocal()
    db.query(QuizFeedback).delete()
    db.query(LoRATrainingSample).delete()
    db.query(User).delete()
    db.commit()
    db.close()
    yield


def _auth():
    client.post("/api/auth/register", json={"username": "lora_user", "password": "pass1234", "name": "L"})
    r = client.post("/api/auth/login", json={"username": "lora_user", "password": "pass1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_training_schema_normalize():
    from ml.dataset.schema import build_training_sample, normalize_question
    q = normalize_question({
        "question": "What is OS?",
        "question_type": "mcq",
        "options": {"A": "a", "B": "b", "C": "c", "D": "d"},
        "answer": "A",
        "difficulty": "easy",
        "coverage_topic": "OS",
        "explanation": "test",
    }, 0)
    assert q and q["question_type"] == "mcq"
    sample = build_training_sample("material text", [q], quiz_length=1)
    assert sample["input"]["quiz_length"] == 1
    assert len(sample["output"]["questions"]) == 1


def test_automatic_evaluation():
    from ml.evaluation.automatic import evaluate_quiz
    material = "Operating systems manage processes, memory, and file systems."
    questions = [{
        "question": "What manages processes?",
        "question_type": "mcq",
        "options": {"A": "OS", "B": "Browser", "C": "GPU", "D": "Router"},
        "answer": "A",
        "difficulty": "easy",
        "coverage_topic": "process",
        "explanation": "OS manages processes",
    }]
    report = evaluate_quiz(material, questions)
    assert report["overall"] > 0
    assert report["consistency_score"] == 1.0


def test_feedback_api():
    headers = _auth()
    r = client.post("/api/quiz-lora/feedback", headers=headers, json={
        "source_type": "material_artifact",
        "source_id": 1,
        "rating": 5,
        "score_percent": 80,
        "correct_count": 4,
        "total_count": 5,
        "course_material": "Test material about algorithms and data structures.",
        "questions": [{"question": "Q?", "question_type": "mcq", "options": {"A": "a"}, "answer": "A"}],
    })
    assert r.status_code == 200
    assert r.json()["ok"] is True

    status = client.get("/api/quiz-lora/model-status", headers=headers)
    assert status.status_code == 200
    assert status.json()["retrain_threshold"] == 200
