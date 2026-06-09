"""Tests for chapter materials and hub generation."""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from main import app
from database import init_db, SessionLocal
from models.db_models import ChapterFile, MaterialArtifact, Course, User

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_db():
    init_db()
    db = SessionLocal()
    db.query(MaterialArtifact).delete()
    db.query(ChapterFile).delete()
    db.query(Course).delete()
    db.query(User).delete()
    db.commit()
    db.close()
    yield


def _headers():
    client.post("/api/auth/register", json={
        "username": "mat_user", "password": "pass1234", "name": "Mat",
    })
    r = client.post("/api/auth/login", json={"username": "mat_user", "password": "pass1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_chapters_list():
    headers = _headers()
    course = client.post("/api/courses", json={
        "title": "Test Course",
        "syllabus": "Week 1: Intro\nWeek 2: Advanced",
        "credits": 3,
    }, headers=headers)
    cid = course.json()["id"]
    r = client.get(f"/api/materials/courses/{cid}/chapters", headers=headers)
    assert r.status_code == 200
    chapters = r.json()["chapters"]
    assert len(chapters) >= 1


@patch("services.material_service.ollama_service.is_ready", return_value=True)
@patch("services.material_service.ollama_service.generate_json")
def test_material_hub_bootstrap(mock_gen, mock_ready):
    mock_gen.return_value = {
        "items": [{"id": "q1", "question": "Test?", "options": [
            {"id": "A", "text": "yes"}, {"id": "B", "text": "no"},
            {"id": "C", "text": "x"}, {"id": "D", "text": "y"},
        ], "correct_answer": "A", "explanation": "ok"}]
    }
    headers = _headers()
    course = client.post("/api/courses", json={
        "title": "Mat Course", "syllabus": "Chapter 1: Basics", "credits": 3,
    }, headers=headers)
    cid = course.json()["id"]
    ch = client.get(f"/api/materials/courses/{cid}/chapters", headers=headers).json()["chapters"][0]

    upload = client.post(
        f"/api/materials/courses/{cid}/chapters/{ch['key']}/upload",
        headers=headers,
        files={"file": ("notes.txt", b"Operating systems manage processes and memory.", "text/plain")},
        data={"chapter_title": ch["title"]},
    )
    assert upload.status_code == 200
    fid = upload.json()["id"]

    hub = client.get(f"/api/materials/files/{fid}/hub", headers=headers)
    assert hub.status_code == 200
    assert len(hub.json()["icons"]) >= 1
