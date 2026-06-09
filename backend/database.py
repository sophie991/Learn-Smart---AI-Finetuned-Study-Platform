import re

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from core.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate_schema():
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    if "courses" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("courses")}
        if "semester_start_date" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE courses ADD COLUMN semester_start_date VARCHAR(10)"))

    if "courses" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("courses")}
        if "short_name" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE courses ADD COLUMN short_name VARCHAR(64)"))

    if "users" not in insp.get_table_names():
        _backfill_short_names()
        return
    user_cols = {c["name"] for c in insp.get_columns("users")}
    with engine.begin() as conn:
        if "username" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN username VARCHAR(64)"))
        if "calendar_data" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN calendar_data JSON"))
        if "progress_data" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN progress_data JSON"))

    if "courses" in insp.get_table_names():
        course_cols = {c["name"] for c in insp.get_columns("courses")}
        if "video_library" not in course_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE courses ADD COLUMN video_library JSON"
                ))

    if "chapter_files" in insp.get_table_names():
        cf_cols = {c["name"] for c in insp.get_columns("chapter_files")}
        if "suppressed_bootstrap_types" not in cf_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE chapter_files ADD COLUMN suppressed_bootstrap_types JSON"
                ))

    if "material_artifacts" in insp.get_table_names():
        ma_cols = {c["name"] for c in insp.get_columns("material_artifacts")}
        with engine.begin() as conn:
            if "pos_x" not in ma_cols:
                conn.execute(text("ALTER TABLE material_artifacts ADD COLUMN pos_x FLOAT DEFAULT 0"))
            if "pos_y" not in ma_cols:
                conn.execute(text("ALTER TABLE material_artifacts ADD COLUMN pos_y FLOAT DEFAULT 0"))

    if "wrong_answer_entries" in insp.get_table_names():
        wa_cols = {c["name"] for c in insp.get_columns("wrong_answer_entries")}
        with engine.begin() as conn:
            if "question_type" not in wa_cols:
                conn.execute(text(
                    "ALTER TABLE wrong_answer_entries ADD COLUMN question_type VARCHAR(32) DEFAULT 'mcq'"
                ))
            if "source_file_id" not in wa_cols:
                conn.execute(text(
                    "ALTER TABLE wrong_answer_entries ADD COLUMN source_file_id INTEGER"
                ))

    _backfill_usernames()
    _backfill_short_names()


def _backfill_short_names():
    from models.db_models import Course
    from services.course_name import extract_short_name

    db = SessionLocal()
    try:
        for course in db.query(Course).filter(Course.short_name.is_(None)).all():
            course.short_name = extract_short_name(course.title, course.syllabus or "")
        db.commit()
    finally:
        db.close()


def _backfill_usernames():
    from sqlalchemy.orm import Session
    from models.db_models import User

    db = SessionLocal()
    try:
        taken = {u.username.lower() for u in db.query(User).filter(User.username.isnot(None)).all()}
        for user in db.query(User).filter(User.username.is_(None)).all():
            base = ""
            if user.email and "@" in user.email:
                base = user.email.split("@")[0]
            elif user.name:
                base = user.name
            else:
                base = f"user{user.id}"
            base = re.sub(r"[^\w]", "_", base.lower().strip())[:32] or f"user{user.id}"
            candidate = base
            n = 1
            while candidate.lower() in taken:
                candidate = f"{base}_{n}"
                n += 1
            user.username = candidate
            taken.add(candidate.lower())
        db.commit()
    finally:
        db.close()


def init_db():
    from models import db_models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _migrate_schema()
