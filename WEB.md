# AI Study OS — Web Version

Modern React web app with JWT auth, SQLite/PostgreSQL database, and WebSocket chat.

## Quick Start (Development)

### 1. Backend
```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

### 2. Web Frontend
```bash
# Install Node.js 18+ first: sudo apt install npm
cd web
npm install
npm run dev
```

Open **http://localhost:5173** → Register → Add courses → Use dashboard!

### One-command start
```bash
./run_web.sh
```

## Architecture

| Layer | Tech |
|-------|------|
| Frontend | React 18 + TypeScript + Vite + TailwindCSS |
| Backend | FastAPI (`/api/*` routes) |
| Database | SQLite (default) or PostgreSQL via `DATABASE_URL` |
| Auth | JWT Bearer tokens |
| Chat | WebSocket at `/api/chat/ws/{courseId}?token=...` |

## Pages

- `/dashboard` — Course sidebar + calendar (all events)
- `/course/:id` — Weekly Canvas-style content
- `/quiz/:id` — Quiz with history sidebar + grading
- `/mistakes` — Mistake notebook

Chat is available via the shared side panel on all pages (not a separate route).

## Environment

**backend/.env**
```
DATABASE_URL=sqlite:///./data/aistudyos.db
JWT_SECRET_KEY=your-secret-key
OLLAMA_BASE_URL=http://localhost:11434
```

**web/.env**
```
VITE_API_URL=http://localhost:8000/api
VITE_WS_URL=ws://localhost:8000/api/chat/ws
```

## Docker
```bash
docker compose up --build
```
- Web: http://localhost:5173
- API: http://localhost:8000/docs
