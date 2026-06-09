# 🚀 Quick Start Guide - AI Study OS

## Prerequisites

1. **Python 3.10+** — https://www.python.org/
2. **Node.js 18+** — for the web frontend
3. **Ollama** — https://ollama.ai (local LLM)

## ⚡ Quick Setup (5 minutes)

### Step 1: Install Ollama and Pull a Model

```bash
ollama pull llama3.2
ollama serve
```

> Keep the `ollama serve` terminal open while using the application.

### Step 2: Start Backend + Web

```bash
# One command (recommended)
chmod +x run_web.sh
./run_web.sh
```

Or manually:

```bash
# Terminal A — Backend
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000

# Terminal B — Web frontend
cd web
npm install
npm run dev
```

Open **http://localhost:5173** and register an account.

## 🎯 First Steps

### 1. Create Your First Course
- Go to **Dashboard**
- Click **+ Add Course**
- Fill in title, professor, credits, and syllabus
- Save

### 2. Chat with the AI Tutor
- Use the **chat panel** on the right side of any page
- Select a course context and ask questions

### 3. Take a Quiz
- Open a course → generate or open a quiz
- Submit answers and review your score

## 🔗 Important URLs

- **Web App**: http://localhost:5173
- **Backend API**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs
- **Ollama**: http://localhost:11434

## 🛠️ Troubleshooting

### Backend unavailable
- Ensure backend is running on port 8000
- Check `VITE_API_URL` in `web/.env`

### Ollama connection error
- Run `ollama serve`
- Pull a model: `ollama pull llama3.2`

### Quiz/plan generation fails
- Wait if Ollama is busy with another request
- Check backend logs for details

## 📊 Health Checks

1. **Backend**: http://localhost:8000/health
2. **Ollama**: http://localhost:8000/health/ollama
3. **API Docs**: http://localhost:8000/docs

## 💡 Tips

- Use the shared chat panel for course-specific Q&A
- Upload materials to generate quizzes from your documents
- Review mistakes in the **Mistake Notebook** after quizzes

---

For more detail, see [WEB.md](WEB.md) and [README.md](README.md).
