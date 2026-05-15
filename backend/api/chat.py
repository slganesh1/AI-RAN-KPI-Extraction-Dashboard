"""
Chat Interface API — SSE streaming + standard response

/message routes through the multi-agent orchestrator, which classifies intent
and dispatches to RCA, Prediction, KPI Query, or general chat as appropriate.
/stream uses the chat agent directly (streaming not yet wired through the graph).
"""

import uuid
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional

from api.auth import get_current_user, User
from agents.chat_agent import chat_agent
from agents.orchestrator import orchestrate

router = APIRouter()


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    kpi_context: Optional[dict] = None
    llm_provider: Optional[str] = None  # "claude" | "openai"


class ChatClearRequest(BaseModel):
    session_id: str


@router.post("/message")
async def chat_message(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
):
    """Send a chat message — routed through the multi-agent orchestrator."""
    session_id = request.session_id or str(uuid.uuid4())
    try:
        response = await orchestrate(
            session_id=session_id,
            user_message=request.message,
            kpi_context=request.kpi_context,
            llm_provider=request.llm_provider,
        )
        return response
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
):
    """Stream chat response as Server-Sent Events."""
    session_id = request.session_id or str(uuid.uuid4())

    async def event_generator():
        try:
            async for token in chat_agent.stream_chat(
                session_id=session_id,
                user_message=request.message,
                kpi_context=request.kpi_context,
                llm_provider=request.llm_provider,
            ):
                yield f"data: {token}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: [ERROR] {str(e)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Session-Id": session_id,
        },
    )


@router.post("/clear")
async def clear_session(
    request: ChatClearRequest,
    current_user: User = Depends(get_current_user),
):
    """Clear chat session history."""
    chat_agent.clear_session(request.session_id)
    return {"status": "cleared", "session_id": request.session_id}
