# 🎓 AI Study OS - Intelligent Learning Platform

An AI-powered learning management system with course management, AI tutoring, automated assessment, and material-based quiz generation.

## 🌟 Features

### 1. **Course Intelligence System**
- Automatic syllabus parsing
- Canvas-like course organization

### 2. **AI Tutor (Chat System)**
- Context-aware conversational assistant 
- Chat history tracking

### 3. **Automated Assessment Engine**
- AI-generated quizzes (MCQ + fill-in-the-blank)
- Material-based quiz generation from uploaded documents
- Quiz evaluation, scoring, and mistake notebook
- LoRA fine-tuning pipeline for quiz quality

### 4. **Smart Calendar System**
- Study event detection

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

# Terminal 2: Backend
./run_web.sh

# Terminal 3: Web frontend
cd web && npm install && npm run dev
```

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

## 📄 License

Educational software. Modify and use as needed for learning purposes.

---

**Happy Learning! 🚀**
