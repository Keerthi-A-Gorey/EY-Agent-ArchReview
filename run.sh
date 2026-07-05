#!/bin/bash
# run.sh - Startup script for ArchGuard Unified Platform

if [ "$1" == "--docker" ]; then
    echo "Starting system with Docker Compose..."
    docker-compose up --build
    exit 0
fi

echo "Starting system locally..."

if [ ! -d ".venv" ]; then
    echo "Creating Python virtual environment..."
    python3 -m venv .venv
fi

echo "Activating virtual environment..."
source .venv/bin/activate

echo "Installing dependencies..."
pip install -r requirements.txt

echo "Starting Backend API Server on http://localhost:8000..."
export PYTHONPATH=$(pwd)
python3 backend/server.py &

echo "Starting Frontend Streamlit App on http://localhost:8501..."
streamlit run frontend/app.py --server.port=8501 --server.address=0.0.0.0
