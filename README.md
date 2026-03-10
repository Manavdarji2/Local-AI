# Local AI Agent Application

A fully local AI assistant and text & image analysis agent.

## Prerequisites

1.  **MongoDB**: Make sure you have MongoDB installed and running locally on port 27017.
2.  **Ollama**: Install [Ollama](https://ollama.com/) and download your preferred model.
    ```bash
    ollama run gemma3:4b
    ```
    *(Note: This application defaults to `gemma3:4b`. If you want to use another model, change `OLLAMA_MODEL` in `backend/ai_agent.py`)*
3.  **Node.js**: Ensure Node.js is installed for the frontend framework.
4.  **Python**: Ensure Python 3.9+ is installed.

## Setup and Running

For ease of use, you can double click the `run_app.bat` script located in this folder to start both the Python Backend and the Vite React Frontend simultaneously in two different command windows.

Alternatively, to run manually:

### 1. Backend
```bash
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```

The application will be available at `http://localhost:5173`.
