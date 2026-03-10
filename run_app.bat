@echo off
echo Starting Local AI Agent...

echo Starting Backend API...
start cmd /k "cd backend && venv\Scripts\activate && uvicorn main:app --host 0.0.0.0 --port 8000 --reload"

echo Starting Frontend Dev Server...
start cmd /k "cd frontend && npm run dev"

echo Successfully launched processes. Frontend should be available at http://localhost:5173
pause
