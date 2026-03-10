import json
import traceback
from fastapi import FastAPI, HTTPException, Form, File, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from models import ChatRequest, ContentAnalysisRequest
import database as db
import ai_agent

app = FastAPI(title="Local AI Agent API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_db_client():
    print("Starting Local AI Agent API...")
    await db.connect_to_mongo()
    print("Startup complete.")

@app.on_event("shutdown")
async def shutdown_db_client():
    await db.close_mongo_connection()

@app.get("/")
def read_root():
    return {"status": "ok", "message": "Local AI Agent API is running"}

class RenameRequest(BaseModel):
    title: str

@app.post("/api/chat")
async def chat_endpoint(
    message: str = Form(...),
    session_id: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
):
    """Chat with the smart AI agent (auto-decides tools)."""
    # 0. Fetch conversation history
    history_str = ""
    if session_id:
        chat_data = await db.get_chat_session(session_id)
        if chat_data and "messages" in chat_data:
            recent_msgs = chat_data["messages"][-10:]
            for msg in recent_msgs:
                role_str = "User" if msg["role"] == "user" else "Assistant"
                history_str += f"{role_str}: {msg['content']}\n"

    # Include file indicator in saved message
    file_indicator = f" [Attached File: {file.filename}]" if file else ""
    full_user_message = message + file_indicator

    # 1. Save user message immediately
    if not session_id:
        db_session_id = await db.save_chat_message(session_id, "user", full_user_message, title="New Chat")
    else:
        db_session_id = await db.save_chat_message(session_id, "user", full_user_message)

    async def event_generator():
        # Always yield session_id first so the frontend can track it
        yield f'data: {json.dumps({"type": "session_id", "content": str(db_session_id)})}\n\n'

        # 2. Stream AI response
        try:
            generator = ai_agent.get_chat_response_stream(
                message,
                history=history_str,
                file=file,
                session_id=db_session_id,
            )
            final_ai_response = ""
            async for event in generator:
                yield f'data: {json.dumps(event)}\n\n'
                if event.get("type") == "content":
                    final_ai_response += event.get("content", "")

            # 3. Save AI response to DB
            await db.save_chat_message(db_session_id, "assistant", final_ai_response)

            # 4. Notify frontend when the title is ready (triggers sidebar refresh)
            # Only generate title for new sessions (where session_id was None)
            if not session_id:
                try:
                    new_title = await ai_agent.generate_chat_title(full_user_message)
                    if new_title:
                        await db.rename_chat(db_session_id, new_title)
                        yield f'data: {json.dumps({"type": "title_update", "content": new_title})}\n\n'
                except Exception as title_err:
                    print(f"Title generation failed: {title_err}")
                    pass

        except Exception as e:
            traceback_str = "".join(traceback.format_exc())
            print(f"Stream error: {e}\n{traceback_str}")
            yield f'data: {json.dumps({"type": "error", "content": str(e)})}\n\n'

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/api/chat/{session_id}")
async def get_chat_history(session_id: str):
    """Retrieve history of a chat session."""
    chat = await db.get_chat_session(session_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return chat

@app.get("/api/chats")
async def list_chats():
    """List all chat sessions."""
    chats = await db.get_all_chats()
    return chats

@app.delete("/api/chat/{session_id}")
async def delete_chat_endpoint(session_id: str):
    """Delete a chat session."""
    success = await db.delete_chat(session_id)
    if not success:
        raise HTTPException(status_code=404, detail="Chat not found or could not be deleted")
    return {"status": "success", "message": "Chat deleted"}

@app.put("/api/chat/{session_id}")
async def rename_chat_endpoint(session_id: str, request: RenameRequest):
    """Rename a chat session."""
    success = await db.rename_chat(session_id, request.title)
    if not success:
        raise HTTPException(status_code=404, detail="Chat not found or could not be renamed")
    return {"status": "success", "message": "Chat renamed", "title": request.title}

@app.post("/api/analyze")
async def analyze_endpoint(request: ContentAnalysisRequest):
    """Analyze provided content using local AI."""
    print(f"Received analysis request for {len(request.content)} characters")
    analysis_result = await ai_agent.analyze_content(request.content)
    saved_doc = await db.save_content_analysis(
        original_content=request.content,
        summary=analysis_result["summary"],
        key_points=analysis_result["key_points"],
        sentiment=analysis_result["sentiment"]
    )
    print(f"Analysis complete and saved: {saved_doc.get('id')}")
    return saved_doc

@app.get("/api/analyses")
async def list_analyses():
    """List all past content analyses."""
    analyses = await db.get_all_analyses()
    return analyses
