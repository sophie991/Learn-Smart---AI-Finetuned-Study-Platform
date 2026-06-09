#!/bin/bash
# Start AI Study OS Web Version (backend + Vite frontend)

echo "🌐 AI Study OS — Web Version"
echo "=============================="

ROOT="$(cd "$(dirname "$0")" && pwd)"
WEB_DIR="$ROOT/web"
BACKEND_DIR="$ROOT/backend"

if [ ! -f "$WEB_DIR/package.json" ]; then
  echo "❌ Frontend not found: $WEB_DIR/package.json"
  echo "   Expected directory: $WEB_DIR"
  exit 1
fi

if [ ! -f "$BACKEND_DIR/main.py" ]; then
  echo "❌ Backend not found: $BACKEND_DIR/main.py"
  exit 1
fi

# Backend
echo "Starting backend on :8000..."
cd "$BACKEND_DIR"
pip install -q -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload &
BACKEND_PID=$!

# Frontend
if ! command -v npm &> /dev/null; then
  echo "❌ npm not found. Install Node.js first:"
  echo "   sudo apt install npm"
  echo "   OR: conda install -c conda-forge nodejs=20"
  kill $BACKEND_PID 2>/dev/null
  exit 1
fi

echo "Starting web frontend on :5173..."
cd "$WEB_DIR"
if [ ! -d node_modules ]; then
  echo "📦 Installing npm packages (first run)..."
  npm install
fi
npm run dev -- --host 0.0.0.0 --port 5173 &
WEB_PID=$!

echo ""
echo "✅ Backend:  http://localhost:8000/docs"
echo "✅ Web App:  http://localhost:5173"
echo "   Register an account, then add courses!"
echo ""
echo "Press Ctrl+C to stop both servers"

trap "kill $BACKEND_PID $WEB_PID 2>/dev/null" EXIT
wait
