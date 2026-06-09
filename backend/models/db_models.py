from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, JSON, Boolean, Float
from sqlalchemy.orm import relationship
from database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, index=True, nullable=True)
    email = Column(String(255), unique=True, index=True, nullable=True)
    name = Column(String(255), default="")
    hashed_password = Column(String(255), nullable=False)
    calendar_data = Column(JSON, default=dict)
    progress_data = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utcnow)

    courses = relationship("Course", back_populates="user", cascade="all, delete-orphan")
    quiz_attempts = relationship("QuizAttempt", back_populates="user", cascade="all, delete-orphan")
    chat_histories = relationship("ChatHistory", back_populates="user", cascade="all, delete-orphan")
    wrong_answers = relationship("WrongAnswerEntry", back_populates="user", cascade="all, delete-orphan")


class Course(Base):
    __tablename__ = "courses"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    short_name = Column(String(64), nullable=True)
    syllabus = Column(Text, default="")
    professor = Column(String(255), default="")
    credits = Column(Integer, default=3)
    parsed_syllabus = Column(JSON, default=dict)
    modules = Column(JSON, default=list)
    weeks_data = Column(JSON, default=list)
    legacy_id = Column(String(64), nullable=True, index=True)
    semester_start_date = Column(String(10), nullable=True)
    video_library = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utcnow)

    user = relationship("User", back_populates="courses")
    quizzes = relationship("Quiz", back_populates="course", cascade="all, delete-orphan")
    wrong_answers = relationship("WrongAnswerEntry", back_populates="course", cascade="all, delete-orphan")
    chapter_files = relationship("ChapterFile", back_populates="course", cascade="all, delete-orphan")


class Quiz(Base):
    __tablename__ = "quizzes"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False, index=True)
    week_number = Column(Integer, nullable=True)
    title = Column(String(255), default="Quiz")
    difficulty = Column(String(32), default="medium")
    questions = Column(JSON, default=list)
    legacy_id = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime, default=utcnow)

    course = relationship("Course", back_populates="quizzes")
    attempts = relationship("QuizAttempt", back_populates="quiz", cascade="all, delete-orphan")


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id = Column(Integer, primary_key=True, index=True)
    quiz_id = Column(Integer, ForeignKey("quizzes.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    answers = Column(JSON, default=dict)
    score = Column(Integer, default=0)
    total = Column(Integer, default=0)
    percentage = Column(String(16), default="0%")
    time_taken = Column(Integer, default=0)
    taken_at = Column(DateTime, default=utcnow)

    quiz = relationship("Quiz", back_populates="attempts")
    user = relationship("User", back_populates="quiz_attempts")


class ChatHistory(Base):
    __tablename__ = "chat_histories"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False, index=True)
    messages = Column(JSON, default=list)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="chat_histories")


class GeneralChat(Base):
    """Chat history when no course is selected."""
    __tablename__ = "general_chats"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True, index=True)
    messages = Column(JSON, default=list)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class QuizFeedback(Base):
    """Implicit user feedback on quiz quality (star / thumbs)."""
    __tablename__ = "quiz_feedback"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=True, index=True)
    source_type = Column(String(32), nullable=False, index=True)
    source_id = Column(Integer, nullable=False, index=True)
    rating = Column(Integer, nullable=True)
    thumbs_up = Column(Boolean, nullable=True)
    score_percent = Column(Float, nullable=True)
    correct_count = Column(Integer, default=0)
    total_count = Column(Integer, default=0)
    sample_payload = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utcnow)


class LoRATrainingSample(Base):
    """Supervised LoRA training sample (instruction / input / output)."""
    __tablename__ = "lora_training_samples"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=True, index=True)
    instruction = Column(Text, default="Generate a quiz from the provided course material")
    input_json = Column(JSON, default=dict)
    output_json = Column(JSON, default=dict)
    quality_score = Column(Float, default=3.0)
    user_rating = Column(Integer, nullable=True)
    source = Column(String(32), default="generated")
    used_in_training = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow)


class ModelTrainingRun(Base):
    """LoRA training run metadata."""
    __tablename__ = "model_training_runs"

    id = Column(Integer, primary_key=True, index=True)
    status = Column(String(32), default="pending")
    sample_count = Column(Integer, default=0)
    model_version = Column(String(128), default="")
    metrics_json = Column(JSON, default=dict)
    error = Column(Text, default="")
    started_at = Column(DateTime, default=utcnow)
    finished_at = Column(DateTime, nullable=True)


class WrongAnswerEntry(Base):
    """Per-user, per-course mistake notebook item."""
    __tablename__ = "wrong_answer_entries"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False, index=True)
    quiz_id = Column(Integer, nullable=True, index=True)
    attempt_id = Column(Integer, nullable=True)
    question_id = Column(String(64), default="")
    question_type = Column(String(32), default="mcq")
    source_file_id = Column(Integer, nullable=True, index=True)
    topic = Column(String(255), default="")
    subtopic = Column(String(512), default="")
    difficulty = Column(String(32), default="medium")
    question_text = Column(Text, default="")
    options = Column(JSON, default=list)
    user_answer = Column(String(8), default="")
    correct_answer = Column(String(8), default="")
    explanation = Column(Text, default="")
    reviewed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow)

    user = relationship("User", back_populates="wrong_answers")
    course = relationship("Course", back_populates="wrong_answers")


class ChapterFile(Base):
    """Uploaded chapter material (PPT/Word/PDF)."""
    __tablename__ = "chapter_files"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False, index=True)
    chapter_key = Column(String(128), nullable=False, index=True)
    chapter_title = Column(String(255), default="")
    filename = Column(String(255), nullable=False)
    file_path = Column(String(512), nullable=False)
    file_type = Column(String(32), default="")
    extracted_text = Column(Text, default="")
    suppressed_bootstrap_types = Column(JSON, default=list)
    created_at = Column(DateTime, default=utcnow)

    course = relationship("Course", back_populates="chapter_files")
    artifacts = relationship("MaterialArtifact", back_populates="file", cascade="all, delete-orphan")


class MaterialArtifact(Base):
    """Generated content branch from a chapter file."""
    __tablename__ = "material_artifacts"

    id = Column(Integer, primary_key=True, index=True)
    file_id = Column(Integer, ForeignKey("chapter_files.id"), nullable=False, index=True)
    artifact_type = Column(String(32), nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey("material_artifacts.id"), nullable=True, index=True)
    user_focus = Column(Text, default="")
    content = Column(JSON, default=dict)
    pos_x = Column(Float, default=0.0)
    pos_y = Column(Float, default=0.0)
    created_at = Column(DateTime, default=utcnow)

    file = relationship("ChapterFile", back_populates="artifacts")
    children = relationship("MaterialArtifact", backref="parent", remote_side=[id])


class StandaloneQuiz(Base):
    """Quiz generated without a course context."""
    __tablename__ = "standalone_quizzes"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(255), default="Quiz")
    difficulty = Column(String(32), default="medium")
    questions = Column(JSON, default=list)
    history = Column(JSON, default=list)
    created_at = Column(DateTime, default=utcnow)
