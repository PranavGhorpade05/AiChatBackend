from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from datetime import datetime
import traceback
import logging
from app.database import get_db
from app.models import User, Chat, Message
from app.schemas import ChatSchema, MessageCreateSchema, ChatResponseSchema, MessageSchema, ChatRenameSchema, ChatCreateSchema
from app.services import gemini_service
from typing import List, Optional
import uuid

# Setup logging
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chats"])


@router.post("/chats")
async def create_chat(
    request: ChatCreateSchema,
    x_user_email: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """
    Create a new chat session
    """
    try:
        user_email = x_user_email
        if not user_email:
            raise HTTPException(status_code=401, detail="User email required in X-User-Email header")
        
        # Get or create user
        user = db.query(User).filter(User.email == user_email).first()
        if not user:
            user = User(
                id=f"user_{uuid.uuid4().hex[:12]}",
                email=user_email,
                name=user_email.split("@")[0]
            )
            db.add(user)
            db.commit()

        # Create new chat
        chat = Chat(
            id=f"chat_{uuid.uuid4().hex[:12]}",
            user_id=user.id,
            title=request.title if request.title else "New Chat"
        )
        db.add(chat)
        db.commit()

        logger.info(f"Created new chat: {chat.id} for user: {user_email}")
        
        return ChatSchema(
            id=chat.id,
            title=chat.title,
            createdAt=chat.created_at,
            messages=[]
        )

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        logger.error(f"Error creating chat: {str(e)}")
        logger.error(traceback.format_exc())
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")


@router.post("/chats/{chat_id}/messages")
async def send_message(
    chat_id: str,
    request: MessageCreateSchema,
    x_user_email: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """
    Send a message in a chat: save message, get AI response from Gemini, save response
    """
    try:
        user_email = x_user_email
        if not user_email:
            raise HTTPException(status_code=401, detail="User email required in X-User-Email header")
        
        # Get user
        user = db.query(User).filter(User.email == user_email).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        # Get or create chat
        chat = db.query(Chat).filter(Chat.id == chat_id).first()
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")

        # Save user message
        user_message = Message(
            id=f"msg_{uuid.uuid4().hex[:12]}",
            chat_id=chat.id,
            role="user",
            content=request.message
        )
        db.add(user_message)
        db.commit()

        # Prepare history for Gemini
        history = []
        if request.history:
            for msg in request.history:
                history.append({
                    "role": msg.get("role"),
                    "content": msg.get("content")
                })

        # Get response from Gemini
        ai_response = gemini_service.generate_response(request.message, history)

        # Save AI response
        ai_message = Message(
            id=f"msg_{uuid.uuid4().hex[:12]}",
            chat_id=chat.id,
            role="assistant",
            content=ai_response
        )
        db.add(ai_message)
        db.commit()

        logger.info(f"Sent message in chat: {chat_id}")
        return ChatResponseSchema(response=ai_response)

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        logger.error(f"Error sending message: {str(e)}")
        logger.error(traceback.format_exc())
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")


@router.get("/chats/{chat_id}/messages", response_model=List[MessageSchema])
async def get_messages(
    chat_id: str,
    x_user_email: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """
    Get all messages in a chat
    """
    try:
        user_email = x_user_email
        if not user_email:
            raise HTTPException(status_code=401, detail="User email required in X-User-Email header")
        
        # Verify chat exists
        chat = db.query(Chat).filter(Chat.id == chat_id).first()
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")

        # Get messages for the chat
        messages = db.query(Message).filter(Message.chat_id == chat_id).all()
        
        return [
            MessageSchema(
                id=msg.id,
                role=msg.role,
                content=msg.content,
                timestamp=msg.created_at
            ) for msg in messages
        ]

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting messages for chat {chat_id}: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")


@router.get("/chats", response_model=List[ChatSchema])
async def get_chats(
    x_user_email: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """
    Get all chats for a user
    """
    try:
        user_email = x_user_email
        user = db.query(User).filter(User.email == user_email).first()
        if not user:
            return []

        chats = db.query(Chat).filter(Chat.user_id == user.id).all()
        
        result = []
        for chat in chats:
            messages = db.query(Message).filter(Message.chat_id == chat.id).all()
            result.append(ChatSchema(
                id=chat.id,
                title=chat.title,
                createdAt=chat.created_at,
                messages=[
                    MessageSchema(
                        id=msg.id,
                        role=msg.role,
                        content=msg.content,
                        timestamp=msg.created_at
                    ) for msg in messages
                ]
            ))
        
        return result
    except Exception as e:
        logger.error(f"Error in get_chats endpoint: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")

@router.get("/chats/{chat_id}", response_model=ChatSchema)
async def get_chat(
    chat_id: str,
    x_user_email: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """
    Get a specific chat with all its messages
    """
    try:
        chat = db.query(Chat).filter(Chat.id == chat_id).first()
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")

        messages = db.query(Message).filter(Message.chat_id == chat_id).all()
        
        return ChatSchema(
            id=chat.id,
            title=chat.title,
            createdAt=chat.created_at,
            messages=[
                MessageSchema(
                    id=msg.id,
                    role=msg.role,
                    content=msg.content,
                    timestamp=msg.created_at
                ) for msg in messages
            ]
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in get_chat endpoint for chat_id {chat_id}: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")

@router.delete("/chats/{chat_id}")
async def delete_chat(
    chat_id: str,
    x_user_email: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """
    Delete a chat and all its messages
    """
    try:
        logger.info(f"Attempting to delete chat: {chat_id} for user: {x_user_email}")
        
        chat = db.query(Chat).filter(Chat.id == chat_id).first()
        if not chat:
            logger.warning(f"Chat not found: {chat_id}")
            raise HTTPException(status_code=404, detail=f"Chat with id {chat_id} not found")

        # Delete the chat (cascades to messages)
        db.delete(chat)
        db.commit()
        
        logger.info(f"Successfully deleted chat: {chat_id}")
        return {"message": "Chat deleted successfully", "chatId": chat_id}
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        logger.error(f"Error deleting chat {chat_id}: {str(e)}")
        logger.error(traceback.format_exc())
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete chat: {str(e)}")

@router.put("/chats/{chat_id}")
async def rename_chat(
    chat_id: str,
    request: ChatRenameSchema,
    x_user_email: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """
    Rename a chat (update its title)
    """
    try:
        logger.info(f"Attempting to rename chat: {chat_id} for user: {x_user_email}")
        
        chat = db.query(Chat).filter(Chat.id == chat_id).first()
        if not chat:
            logger.warning(f"Chat not found: {chat_id}")
            raise HTTPException(status_code=404, detail=f"Chat with id {chat_id} not found")

        new_title = request.title
        if not new_title:
            raise HTTPException(status_code=400, detail="Title is required")

        # Update the chat title
        chat.title = new_title
        chat.updated_at = datetime.utcnow()
        db.commit()
        
        logger.info(f"Successfully renamed chat: {chat_id} to: {new_title}")
        return {"message": "Chat renamed successfully", "chatId": chat_id, "title": new_title}
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        logger.error(f"Error renaming chat {chat_id}: {str(e)}")
        logger.error(traceback.format_exc())
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to rename chat: {str(e)}")