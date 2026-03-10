import os
from motor.motor_asyncio import AsyncIOMotorClient
from datetime import datetime, timezone
from bson import ObjectId

# Using 127.0.0.1 for more reliable local connectivity
MONGO_URL = "mongodb://127.0.0.1:27017"
DB_NAME = "local_ai_agent_db"

client = None
db = None

async def connect_to_mongo():
    global client, db
    client = AsyncIOMotorClient(MONGO_URL)
    db = client[DB_NAME]
    
    # Ensure indexes for performance
    await db.chats.create_index([("updated_at", -1)])
    await db.contents.create_index([("created_at", -1)])
    
    print(f"Connected to MongoDB locally at {MONGO_URL}")

async def close_mongo_connection():
    global client
    if client:
        client.close()
        print("Closed MongoDB connection")

def get_db():
    return db

# Helper for parsing object ids
def parse_id(item):
    if item and "_id" in item:
        item["id"] = str(item.pop("_id"))
    return item

async def save_chat_message(session_id: str, role: str, content: str, title: str = None):
    """Appends a message to a chat session or creates a new one."""
    msg = {"role": role, "content": content, "timestamp": datetime.now(timezone.utc)}
    
    if session_id:
        # Append to existing
        await db.chats.update_one(
            {"_id": ObjectId(session_id)},
            {"$push": {"messages": msg}, "$set": {"updated_at": datetime.now(timezone.utc)}}
        )
        return session_id
    else:
        # Create new
        new_chat = {
            "title": title or "New Chat",
            "messages": [msg],
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc)
        }
        res = await db.chats.insert_one(new_chat)
        return str(res.inserted_id)

async def get_chat_session(session_id: str):
    try:
        chat = await db.chats.find_one({"_id": ObjectId(session_id)})
        return parse_id(chat) if chat else None
    except Exception as e:
        print(f"Error retrieving chat session {session_id}: {e}")
        return None

async def get_all_chats():
    chats = []
    cursor = db.chats.find({}).sort("updated_at", -1)
    async for doc in cursor:
        chats.append(parse_id(doc))
    return chats

async def delete_chat(session_id: str):
    result = await db.chats.delete_one({"_id": ObjectId(session_id)})
    return result.deleted_count > 0

async def rename_chat(session_id: str, new_title: str):
    result = await db.chats.update_one(
        {"_id": ObjectId(session_id)},
        {"$set": {"title": new_title, "updated_at": datetime.now(timezone.utc)}}
    )
    return result.modified_count > 0

import chromadb
from chromadb.config import Settings
import json

# Setup ChromaDB for Long-Term Memory
chroma_client = chromadb.PersistentClient(path="./chroma_db")
rag_collection = chroma_client.get_or_create_collection(name="agent_memory")

async def save_agent_state(state_id: str, state_data: dict):
    """Save or update agent state block."""
    try:
        if state_id:
            await db.agent_states.update_one(
                {"_id": ObjectId(state_id)},
                {"$set": {"state_data": json.dumps(state_data), "updated_at": datetime.now(timezone.utc)}},
                upsert=True
            )
            return state_id
        else:
            new_state = {
                "state_data": json.dumps(state_data),
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc)
            }
            res = await db.agent_states.insert_one(new_state)
            return str(res.inserted_id)
    except Exception as e:
        print(f"Error saving agent state: {e}")
        return None

async def load_agent_state(state_id: str):
    """Load agent state chunk."""
    try:
        doc = await db.agent_states.find_one({"_id": ObjectId(state_id)})
        if doc and "state_data" in doc:
            return json.loads(doc["state_data"])
        return None
    except Exception as e:
        print(f"Error loading agent state {state_id}: {e}")
        return None

async def save_content_analysis(original_content, summary, key_points, sentiment):
    doc = {
        "original_content": original_content,
        "summary": summary,
        "key_points": key_points,
        "sentiment": sentiment,
        "created_at": datetime.now(timezone.utc)
    }
    res = await db.contents.insert_one(doc)
    doc["_id"] = res.inserted_id
    return parse_id(doc)

async def get_all_analyses():
    analyses = []
    cursor = db.contents.find({}).sort("created_at", -1)
    async for doc in cursor:
        analyses.append(parse_id(doc))
    return analyses
