from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timezone

class Message(BaseModel):
    role: str # "user" or "assistant"
    content: str
    timestamp: Optional[datetime] = None

class ChatSession(BaseModel):
    id: Optional[str] = None
    title: str = "New Chat"
    messages: List[Message] = []
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str

class ContentAnalysisRequest(BaseModel):
    content: str

class ContentAnalysisResult(BaseModel):
    id: Optional[str] = None
    original_content: str
    summary: str
    key_points: List[str]
    sentiment: str
    created_at: Optional[datetime] = None
