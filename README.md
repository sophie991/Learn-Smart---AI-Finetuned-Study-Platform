# 🎓 AI Study OS - Intelligent Learning Platform

A Notion-style, AI-powered learning management system with course management, personalized study planning, AI tutoring, automated assessment, and material-based quiz generation.

## 🌟 Features

### 1. **Course Intelligence System**
- Automatic syllabus parsing
- Weekly course structuring
- Canvas-like course organization
- Course metadata management (credits, professor, etc.)

### 2. **AI Tutor (Chat System)**
- Context-aware conversational assistant (shared side panel)
- Course-linked Q&A with WebSocket streaming
- Concept explanations and topic summaries
- Chat history tracking

### 3. **Automated Assessment Engine**
- AI-generated quizzes (MCQ + fill-in-the-blank)
- Material-based quiz generation from uploaded documents
- Quiz evaluation, scoring, and mistake notebook
- Optional LoRA fine-tuning pipeline for quiz quality

### 4. **Smart Calendar System**
- Week/month/day viewing
- AI schedule optimization
- Study event management

## 🧱 System Architecture

```
React Web App (Vite + TypeScript)
        ↓
FastAPI Backend (/api/*)
        ↓
SQLite / PostgreSQL
        ↓
Ollama LLM (Local AI Generation)
```

## 📋 Tech Stack

### Frontend (`web/`)
- **React 18** + **TypeScript** + **Vite**
- **TailwindCSS** — Notion-inspired UI
- **Zustand** — State management

### Backend (`backend/`)
- **FastAPI** — REST + WebSocket API
- **SQLAlchemy** — Database ORM
- **Ollama** — Local LLM integration
- **JWT** — Authentication

## 🚀 Installation & Setup

See [WEB.md](WEB.md) for the full web setup guide.

### Prerequisites
- Python 3.10+
- Node.js 18+
- Ollama — https://ollama.ai

### Quick Start
```bash
# Terminal 1: Ollama
ollama serve
ollama pull llama3.2

# Terminal 2: Backend
cd backend && pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Terminal 3: Web frontend
cd web && npm install && npm run dev
```

Or use `./run_web.sh` to start backend + frontend together.

Open **http://localhost:5173**, register, and start learning.

## 📁 Project Structure

```
AIStudyPlanner/
├── backend/
│   ├── api/                 # Web API endpoints (web_*.py)
│   ├── models/              # SQLAlchemy models
│   ├── services/            # Business logic
│   ├── core/                # Configuration
│   ├── data/                # SQLite DB + local data
│   ├── uploads/             # Uploaded course materials
│   └── main.py              # FastAPI app
├── web/
│   ├── src/
│   │   ├── pages/           # Route pages
│   │   ├── components/      # UI components
│   │   └── services/        # API client
│   └── package.json
├── ml/                      # LoRA training & inference pipeline
├── tests/                   # Backend tests
├── run_web.sh
└── README.md
```

## 🔌 API Endpoints

All routes are under `/api/` and require JWT auth (except login/register).

- `/api/auth` — Login, register, user profile
- `/api/courses` — Course CRUD, syllabus parsing, weekly content
- `/api/quiz` — Quiz generation, submission, history
- `/api/materials` — File upload, artifacts, mind maps
- `/api/chat` — Tutor chat (REST + WebSocket)
- `/api/calendar` — Calendar events
- `/api/mistakes` — Mistake notebook
- `/api/quiz-lora` — LoRA feedback & training status

Interactive docs: http://localhost:8000/docs

## ⚙️ Configuration

**backend/.env**
```env
DATABASE_URL=sqlite:///./data/aistudyos.db
JWT_SECRET_KEY=your-secret-key
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
```

**web/.env**
```env
VITE_API_URL=http://localhost:8000/api
VITE_WS_URL=ws://localhost:8000/api/chat/ws
```

## 🐛 Troubleshooting

- **Backend won't start** — Check port 8000, install `pip install -r requirements.txt`
- **Frontend can't connect** — Verify backend is running and `VITE_API_URL` is correct
- **Ollama not responding** — Run `ollama serve` and pull a model: `ollama pull llama3.2`
- **Quiz/plan generation slow** — Try a smaller model like `mistral`

## 📄 License

Educational software. Modify and use as needed for learning purposes.

---

**Happy Learning! 🚀**
