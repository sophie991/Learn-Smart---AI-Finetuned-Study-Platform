import pytest
from fastapi.testclient import TestClient
from main import app
from database import init_db, SessionLocal
from models.db_models import User

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_db():
    init_db()
    db = SessionLocal()
    from models.db_models import QuizAttempt, ChatHistory, Quiz, Course, User
    db.query(QuizAttempt).delete()
    db.query(ChatHistory).delete()
    db.query(Quiz).delete()
    db.query(Course).delete()
    db.query(User).delete()
    db.commit()
    db.close()
    yield


def test_register_then_login():
    r = client.post("/api/auth/register", json={
        "username": "testuser", "password": "secret123", "name": "Test User",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["username"] == "testuser"
    assert "message" in body
    assert "access_token" not in body

    r2 = client.post("/api/auth/login", json={"username": "testuser", "password": "secret123"})
    assert r2.status_code == 200
    token = r2.json()["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "testuser"


def test_duplicate_username_rejected():
    client.post("/api/auth/register", json={
        "username": "dupuser", "password": "secret123", "name": "A",
    })
    r = client.post("/api/auth/register", json={
        "username": "dupuser", "password": "other123", "name": "B",
    })
    assert r.status_code == 400
    assert "taken" in r.json()["detail"].lower() or "已" in r.json()["detail"]


def test_login_legacy_email_still_works():
    reg = client.post("/api/auth/register", json={
        "username": "legacy1", "password": "pass1234", "name": "Legacy",
    })
    assert reg.status_code == 200
    db = SessionLocal()
    user = db.query(User).filter(User.username == "legacy1").first()
    user.email = "legacy@example.com"
    db.commit()
    db.close()

    r = client.post("/api/auth/login", json={"username": "legacy@example.com", "password": "pass1234"})
    assert r.status_code == 200


def test_protected_courses():
    reg = client.post("/api/auth/register", json={
        "username": "user2", "password": "pass1234", "name": "User2",
    })
    assert reg.status_code == 200
    login = client.post("/api/auth/login", json={"username": "user2", "password": "pass1234"})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    create = client.post("/api/courses", json={
        "title": "Web Course", "syllabus": "Week 1: Intro\nWeek 2: Advanced",
    }, headers=headers)
    assert create.status_code == 200

    courses = client.get("/api/courses", headers=headers)
    assert len(courses.json()) == 1
