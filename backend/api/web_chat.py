import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy.orm import Session
from jose import jwt, JWTError

from database import get_db, SessionLocal
from core.config import JWT_SECRET_KEY, JWT_ALGORITHM
from core.security import get_current_user
from models.db_models import User, Course, ChatHistory, GeneralChat
from services.ollama_service import ollama_service

router = APIRouter(prefix="/api/chat", tags=["Web Chat"])


class ChatMessageRequest(BaseModel):
    message: str
    context: str = ""
    course_id: Optional[int] = None


def _get_course_history(db: Session, user_id: int, course_id: int) -> ChatHistory:
    hist = db.query(ChatHistory).filter(
        ChatHistory.user_id == user_id, ChatHistory.course_id == course_id,
    ).first()
    if not hist:
        hist = ChatHistory(user_id=user_id, course_id=course_id, messages=[])
        db.add(hist)
        db.commit()
        db.refresh(hist)
    return hist


def _get_general_history(db: Session, user_id: int) -> GeneralChat:
    hist = db.query(GeneralChat).filter(GeneralChat.user_id == user_id).first()
    if not hist:
        hist = GeneralChat(user_id=user_id, messages=[])
        db.add(hist)
        db.commit()
        db.refresh(hist)
    return hist


def _build_course_prompt(course: Course, message: str, context: str = "") -> str:
    return f"""You are an expert tutor for: {course.title}

Syllabus:
{(course.syllabus or '')[:3000]}

Context: {context}

Student: {message}

Provide a clear, helpful answer."""


def _build_general_prompt(message: str, context: str = "") -> str:
    return f"""You are an expert AI study tutor. The student may not have uploaded a course yet.
You can help with any topic: explain concepts, create quiz questions, study tips, or answer homework-style questions.

If the student asks for quiz questions, provide well-formatted multiple choice questions with answers and explanations.

Context: {context}

Student: {message}

Provide a clear, helpful, detailed answer."""


def _generate_answer(prompt: str, offline_hint: str, history: list | None = None) -> str:
    if not ollama_service.is_available():
        return (
            f"AI tutor is offline. Start Ollama with `ollama serve` and pull a model "
            f"(e.g. `ollama pull {ollama_service.model}`). "
            f"Meanwhile: {offline_hint}"
        )

    messages = [{"role": "system", "content": "You are a helpful academic tutor."}]
    for msg in (history or [])[-8:]:
        role = msg.get("role")
        content = msg.get("content", "")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": prompt})
    try:
        return ollama_service.chat(messages, temperature=0.7)
    except Exception:
        return ollama_service.generate_response(prompt, temperature=0.7)


def _auth_ws(token: str, db: Session) -> User:
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid token")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


async def _stream_answer(websocket: WebSocket, answer: str):
    chunk_size = 12
    for i in range(0, len(answer), chunk_size):
        await websocket.send_json({"type": "chunk", "content": answer[i:i + chunk_size]})
    await websocket.send_json({"type": "done", "content": answer})


@router.get("/history/general")
def get_general_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    hist = db.query(GeneralChat).filter(GeneralChat.user_id == user.id).first()
    return hist.messages if hist else []


@router.get("/history/{course_id}")
def get_history(course_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    hist = _get_course_history(db, user.id, course_id)
    return hist.messages or []


@router.post("/message")
def send_message(body: ChatMessageRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc).isoformat()

    if body.course_id is None:
        prompt = _build_general_prompt(body.message, body.context)
        hist = _get_general_history(db, user.id)
        messages = list(hist.messages or [])
        answer = _generate_answer(
            prompt, "Try breaking your question into smaller study topics.", history=messages,
        )
        messages.append({"role": "user", "content": body.message, "timestamp": now})
        messages.append({"role": "assistant", "content": answer, "timestamp": now})
        hist.messages = messages
        hist.updated_at = datetime.now(timezone.utc)
        db.commit()
        return {"answer": answer}

    course = db.query(Course).filter(Course.id == body.course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")

    prompt = _build_course_prompt(course, body.message, body.context)
    hist = _get_course_history(db, user.id, course.id)
    messages = list(hist.messages or [])
    answer = _generate_answer(
        prompt, f"Review your syllabus for: {body.message}", history=messages,
    )
    messages.append({"role": "user", "content": body.message, "timestamp": now})
    messages.append({"role": "assistant", "content": answer, "timestamp": now})
    hist.messages = messages
    hist.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"answer": answer}


@router.websocket("/ws/general")
async def websocket_general(websocket: WebSocket):
    await websocket.accept()
    db = SessionLocal()
    try:
        token = websocket.query_params.get("token", "")
        user = _auth_ws(token, db)

        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)
            message = payload.get("message", "").strip()
            if not message:
                continue

            await websocket.send_json({"type": "typing", "active": True})
            hist = _get_general_history(db, user.id)
            prior = list(hist.messages or [])
            prompt = _build_general_prompt(message, payload.get("context", ""))
            answer = _generate_answer(prompt, "Describe the topic you want to study.", history=prior)
            await _stream_answer(websocket, answer)
            now = datetime.now(timezone.utc).isoformat()
            messages = list(hist.messages or [])
            messages.append({"role": "user", "content": message, "timestamp": now})
            messages.append({"role": "assistant", "content": answer, "timestamp": now})
            hist.messages = messages
            db.commit()
            await websocket.send_json({"type": "typing", "active": False})

    except WebSocketDisconnect:
        pass
    finally:
        db.close()


@router.websocket("/ws/{course_id}")
async def websocket_chat(websocket: WebSocket, course_id: int):
    await websocket.accept()
    db = SessionLocal()
    try:
        token = websocket.query_params.get("token", "")
        user = _auth_ws(token, db)
        course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
        if not course:
            await websocket.send_json({"type": "error", "message": "Course not found"})
            await websocket.close()
            return

        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)
            message = payload.get("message", "").strip()
            if not message:
                continue

            await websocket.send_json({"type": "typing", "active": True})
            hist = _get_course_history(db, user.id, course.id)
            prior = list(hist.messages or [])
            prompt = _build_course_prompt(course, message, payload.get("context", ""))
            answer = _generate_answer(prompt, "Review your course materials.", history=prior)
            await _stream_answer(websocket, answer)
            now = datetime.now(timezone.utc).isoformat()
            messages = list(hist.messages or [])
            messages.append({"role": "user", "content": message, "timestamp": now})
            messages.append({"role": "assistant", "content": answer, "timestamp": now})
            hist.messages = messages
            db.commit()
            await websocket.send_json({"type": "typing", "active": False})

    except WebSocketDisconnect:
        pass
    finally:
        db.close()
