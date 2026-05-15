"""
AI Copilot API

POST /api/v1/copilot/chat    — standard (non-streaming) response
POST /api/v1/copilot/stream  — SSE streaming with step events
POST /api/v1/copilot/clear   — clear conversation history
GET  /api/v1/copilot/tools   — list available tools (for UI discovery)

SSE event format:
  data: {"type":"thinking",   "content":"..."}
  data: {"type":"tool_call",  "tool":"fetch_kpi_snapshot", "args":{...}}
  data: {"type":"tool_result","tool":"...", "summary":"...", "elapsed":0.3}
  data: {"type":"response",   "content":"...", "done":false}
  data: {"type":"response",   "content":"",   "done":true, "session_id":"..."}
  data: [DONE]
"""

import uuid
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional

from api.auth import get_current_user, User
from agents.copilot_agent import stream_copilot, chat_copilot, clear_session, TOOLS

router = APIRouter()


class CopilotRequest(BaseModel):
    message:      str
    session_id:   Optional[str] = None
    kpi_context:  Optional[dict] = None   # e.g. {"cell_id": "CELL_001", "kpis": {...}}
    llm_provider: Optional[str] = None    # "claude" | "openai"


class ClearRequest(BaseModel):
    session_id: str


# ── Standard (non-streaming) ──────────────────────────────────────────────────

@router.post("/chat")
async def copilot_chat(
    request: CopilotRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Send a message to the AI Copilot. Returns after all tool calls complete.
    For real-time progress, use /stream instead.
    """
    session_id = request.session_id or str(uuid.uuid4())
    result = await chat_copilot(
        session_id=session_id,
        user_message=request.message,
        kpi_context=request.kpi_context,
        llm_provider=request.llm_provider,
    )
    return result


# ── Streaming (SSE) ───────────────────────────────────────────────────────────

@router.post("/stream")
async def copilot_stream(
    request: CopilotRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Stream Copilot response as Server-Sent Events.
    Each event is a JSON object on the `data:` field.

    Event types: thinking | tool_call | tool_result | response | error
    """
    session_id = request.session_id or str(uuid.uuid4())

    async def event_gen():
        try:
            async for chunk in stream_copilot(
                session_id=session_id,
                user_message=request.message,
                kpi_context=request.kpi_context,
                llm_provider=request.llm_provider,
            ):
                yield f"data: {chunk}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            import json
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control":  "no-cache",
            "X-Session-Id":   session_id,
            "X-Accel-Buffering": "no",   # disable nginx buffering
        },
    )


# ── Session management ────────────────────────────────────────────────────────

@router.post("/clear")
async def copilot_clear(
    request: ClearRequest,
    current_user: User = Depends(get_current_user),
):
    """Clear conversation history for a session."""
    clear_session(request.session_id)
    return {"status": "cleared", "session_id": request.session_id}


# ── Tool discovery ────────────────────────────────────────────────────────────

@router.get("/tools")
async def list_tools(current_user: User = Depends(get_current_user)):
    """Return the catalogue of tools available to the Copilot."""
    return {
        "tools": [
            {
                "name":        t["name"],
                "description": t["description"],
                "parameters":  list(t["parameters"].get("properties", {}).keys()),
            }
            for t in TOOLS
        ],
        "total": len(TOOLS),
    }
