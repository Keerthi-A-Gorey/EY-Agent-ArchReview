# run.ps1 - Startup script for ArchGuard Unified Platform

param (
    [switch]$Docker
)

if ($Docker) {
    Write-Host "Starting system with Docker Compose..." -ForegroundColor Green
    docker-compose up --build
    exit
}

Write-Host "Starting system locally..." -ForegroundColor Green

# Verify virtual environment
if (-not (Test-Path -Path ".venv")) {
    Write-Host "Creating Python virtual environment..." -ForegroundColor Yellow
    python -m venv .venv
}

Write-Host "Activating virtual environment..." -ForegroundColor Yellow
. .venv\Scripts\Activate.ps1

Write-Host "Installing dependencies..." -ForegroundColor Yellow
pip install -r requirements.txt

# Set python path
$env:PYTHONPATH = (Get-Item .).FullName

# Start backend server in the background
Write-Host "Starting Backend API Server on http://localhost:8000..." -ForegroundColor Green
Start-Process python -ArgumentList "backend/server.py" -NoNewWindow -PassThru

# Start frontend streamlit app
Write-Host "Starting Frontend Streamlit App on http://localhost:8501..." -ForegroundColor Green
streamlit run frontend/app.py --server.port=8501 --server.address=0.0.0.0
