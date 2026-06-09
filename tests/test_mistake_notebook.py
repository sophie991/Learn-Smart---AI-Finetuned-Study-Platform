"""Tests for per-course mistake notebook."""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from main import app
from database import init_db, SessionLocal
from models.db_models import WrongAnswerEntry, Course, Quiz, QuizAttempt, User

client = TestClient(app)


def _auth_headers():
    client.post("/api/auth/register", json={
        "username": "mistake_user", "password": "pass1234", "name": "Mistake User",
    })
    r = client.post("/api/auth/login", json={"username": "mistake_user", "password": "pass1234"})
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def clean_db():
    init_db()
    db = SessionLocal()
    db.query(WrongAnswerEntry).delete()
    db.query(QuizAttempt).delete()
    db.query(Quiz).delete()
    db.query(Course).delete()
    db.query(User).delete()
    db.commit()
    db.close()
    yield


def _create_course_and_quiz(headers):
    course = client.post("/api/courses", json={
        "title": "Algorithms 101",
        "syllabus": "Week 1: Sorting algorithms",
        "credits": 3,
    }, headers=headers)
    course_id = course.json()["id"]

    with patch("services.quiz_service.ollama_service.is_available", return_value=False):
        quiz = client.post("/api/quiz/generate", json={
            "course_id": course_id, "count": 2, "difficulty": "medium",
        }, headers=headers)
    return course_id, quiz.json()


def test_wrong_answers_saved_on_submit():
    headers = _auth_headers()
    course_id, quiz = _create_course_and_quiz(headers)
    questions = quiz["questions"]
    wrong_answers = {}
    for i, q in enumerate(questions):
        wrong_answers[q["id"]] = "B" if q["correct_answer"] != "B" else "C"

    r = client.post("/api/quiz/submit", json={
        "quiz_id": quiz["id"],
        "answers": wrong_answers,
        "time_taken": 60,
    }, headers=headers)
    assert r.status_code == 200

    mistakes = client.get(f"/api/mistakes?course_id={course_id}", headers=headers)
    assert mistakes.status_code == 200
    data = mistakes.json()
    assert len(data) == len(questions)
    assert all("explanation" in m for m in data)
    assert all(m["user_answer"] != m["correct_answer"] for m in data)


def test_mistakes_summary():
    headers = _auth_headers()
    course_id, quiz = _create_course_and_quiz(headers)
    q = quiz["questions"][0]
    client.post("/api/quiz/submit", json={
        "quiz_id": quiz["id"],
        "answers": {q["id"]: "B" if q["correct_answer"] != "B" else "C"},
        "time_taken": 30,
    }, headers=headers)

    summary = client.get("/api/mistakes/summary", headers=headers)
    assert summary.status_code == 200
    rows = summary.json()
    assert len(rows) == 1
    assert rows[0]["course_id"] == course_id
    assert rows[0]["total"] >= 1


@patch("services.ollama_service.ollama_service.is_ready", return_value=True)
@patch("services.ollama_service.ollama_service.generate_json")
def test_generate_similar_question(mock_gen, mock_ready):
    mock_gen.return_value = {
        "id": "sim1",
        "question": "What is the time complexity of merge sort?",
        "options": [
            {"id": "A", "text": "O(n log n)"},
            {"id": "B", "text": "O(n)"},
            {"id": "C", "text": "O(n^2)"},
            {"id": "D", "text": "O(log n)"},
        ],
        "correct_answer": "A",
        "explanation": "Merge sort divides and merges in log n levels.",
    }

    headers = _auth_headers()
    course_id, quiz = _create_course_and_quiz(headers)
    q = quiz["questions"][0]
    client.post("/api/quiz/submit", json={
        "quiz_id": quiz["id"],
        "answers": {q["id"]: "B" if q["correct_answer"] != "B" else "C"},
        "time_taken": 30,
    }, headers=headers)

    mistakes = client.get(f"/api/mistakes?course_id={course_id}", headers=headers).json()
    entry_id = mistakes[0]["id"]

    r = client.post(f"/api/mistakes/{entry_id}/generate-similar", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["question"]["question"]
    assert body["lora_enabled"] is True
