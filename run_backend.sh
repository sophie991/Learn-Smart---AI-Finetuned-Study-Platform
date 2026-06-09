#!/bin/bash
# Startup script for AI Study OS Backend

echo "🚀 AI Study OS - Backend Startup"
echo "=================================="

# Check if Python is available
if ! command -v python &> /dev/null; then
    echo "❌ Python is not installed"
    exit 1
fi

# Navigate to backend directory
cd "$(dirname "$0")/backend"

echo "📦 Installing dependencies..."
pip install -q -r requirements.txt

echo "✅ Starting FastAPI server..."
echo "📝 Backend will be available at: http://localhost:8000"
echo "📚 API Documentation: http://localhost:8000/docs"
echo ""
echo "Press Ctrl+C to stop the server"
echo ""

python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
