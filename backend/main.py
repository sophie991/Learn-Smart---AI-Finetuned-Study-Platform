from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.auth import router as auth_router
from api.web_course import router as web_course_router
from api.web_quiz import router as web_quiz_router
from api.web_calendar import router as web_calendar_router
from api.web_chat import router as web_chat_router
from api.web_quiz_lora import router as web_quiz_lora_router
from api.web_mistake_notebook import router as web_mistake_notebook_router
from api.web_material import router as web_material_router
from core.config import API_TITLE, API_VERSION
from database import init_db
from services.ollama_service import ollama_service

WEB_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if __import__("os").getenv("QUIZ_LORA_ENABLED", "true").lower() in ("1", "true", "yes"):
        try:
            from ml.inference.lora_warmup import schedule_lora_warmup
            schedule_lora_warmup()
        except Exception:
            pass
    yield


app = FastAPI(
    title=API_TITLE,
    version=API_VERSION,
    description="AI-powered learning management and study planning system",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=WEB_ORIGINS + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(web_course_router)
app.include_router(web_quiz_router)
app.include_router(web_calendar_router)
app.include_router(web_chat_router)
app.include_router(web_quiz_lora_router)
app.include_router(web_mistake_notebook_router)
app.include_router(web_material_router)


@app.get("/")
def root():
    return {
        "message": "AI Study OS Running",
        "version": API_VERSION,
        "web_api": "/api/auth/login",
        "docs": "/docs",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/health/ollama")
def ollama_health():
    status = ollama_service.health_status()
    return {
        "status": "healthy" if status["available"] and status["model_ready"] else "degraded",
        **status,
    }
