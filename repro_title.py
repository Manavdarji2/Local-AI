import asyncio
import sys
import os

# Add backend to path
sys.path.append(os.path.join(os.getcwd(), 'backend'))

import database as db
import ai_agent

async def test_flow():
    await db.connect_to_mongo()
    try:
        message = "Tell me about the latest AI news in 3 words."
        print(f"Testing title generation for message: {message}")
        
        # 1. Test title generation
        title = await ai_agent.generate_chat_title(message)
        print(f"Generated title: {title}")
        
        # 2. Test saving and renaming
        session_id = await db.save_chat_message(None, "user", message, title="New Chat")
        print(f"Created session: {session_id}")
        
        await db.rename_chat(session_id, title)
        print("Renamed session.")
        
        # 3. Verify in DB
        chat = await db.get_chat_session(session_id)
        print(f"Verified title in DB: {chat['title']}")
        
        # Clean up
        await db.delete_chat(session_id)
        print("Deleted test session.")
        
    finally:
        await db.close_mongo_connection()

if __name__ == "__main__":
    asyncio.run(test_flow())
