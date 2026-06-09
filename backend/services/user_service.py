import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session
from models.db_models import User
from core.security import hash_password, verify_password

USERNAME_RE = re.compile(r"^[\w.-]{3,32}$", re.UNICODE)


class UserService:
    @staticmethod
    def normalize_username(username: str) -> str:
        return username.strip().lower()

    @staticmethod
    def validate_username(username: str) -> str:
        name = username.strip()
        if not USERNAME_RE.match(name):
            raise ValueError("Username must be 3-32 characters (letters, numbers, _ . -)")
        return name.lower()

    @staticmethod
    def create_user(db: Session, username: str, password: str, name: str = "") -> User:
        uname = UserService.validate_username(username)
        if db.query(User).filter(User.username == uname).first():
            raise ValueError("用户名已被占用")
        placeholder_email = f"{uname}@local.app"
        if db.query(User).filter(User.email == placeholder_email).first():
            raise ValueError("用户名已被占用")

        display_name = (name or username).strip()
        user = User(
            username=uname,
            email=placeholder_email,
            name=display_name,
            hashed_password=hash_password(password),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    @staticmethod
    def _find_user(db: Session, identifier: str) -> User | None:
        key = identifier.strip().lower()
        user = db.query(User).filter(User.username == key).first()
        if user:
            return user
        if "@" in key:
            return db.query(User).filter(User.email == key).first()
        return db.query(User).filter(User.email == f"{key}@").first()  # noop fallback

    @staticmethod
    def authenticate(db: Session, username: str, password: str) -> User | None:
        key = username.strip().lower()
        user = db.query(User).filter(User.username == key).first()
        if not user and "@" in key:
            user = db.query(User).filter(User.email == key).first()
        if not user:
            return None
        if not verify_password(password, user.hashed_password):
            return None
        return user

    @staticmethod
    def get_by_id(db: Session, user_id: int) -> User | None:
        return db.query(User).filter(User.id == user_id).first()

    @staticmethod
    def get_artifact_progress(user: User, artifact_id: int) -> Dict[str, Any]:
        data = user.progress_data or {}
        return (data.get("artifacts") or {}).get(str(artifact_id)) or {}

    @staticmethod
    def save_artifact_progress(
        db: Session,
        user_id: int,
        artifact_id: int,
        *,
        answers: Dict[str, str],
        feedback: Dict[str, str],
        submitted: bool,
        score: int = 0,
        correct: int = 0,
        total: int = 0,
        explanations: Optional[Dict[str, str]] = None,
    ) -> None:
        user = UserService.get_by_id(db, user_id)
        if not user:
            return
        data = dict(user.progress_data or {})
        artifacts = dict(data.get("artifacts") or {})
        entry = {
            "answers": answers,
            "feedback": feedback,
            "submitted": submitted,
            "score": score,
            "correct": correct,
            "total": total,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if explanations is not None:
            entry["explanations"] = explanations
        artifacts[str(artifact_id)] = entry
        data["artifacts"] = artifacts
        user.progress_data = data
        db.commit()

    @staticmethod
    def clear_artifact_progress(db: Session, user_id: int, artifact_id: int) -> None:
        user = UserService.get_by_id(db, user_id)
        if not user:
            return
        data = dict(user.progress_data or {})
        artifacts = dict(data.get("artifacts") or {})
        if str(artifact_id) not in artifacts:
            return
        artifacts.pop(str(artifact_id), None)
        data["artifacts"] = artifacts
        user.progress_data = data
        db.commit()
