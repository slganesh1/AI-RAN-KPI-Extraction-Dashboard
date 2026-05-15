"""
Chat Agent — Natural Language Interface for RAN KPI queries
Supports: Claude (claude-sonnet-4-6) and OpenAI (gpt-4o)
Examples:
  "Why is cell ERICSSON_CELL_003 dropping calls?"
  "Show me congested cells in Nokia network"
  "What's the trend for SINR across Huawei cells?"
"""

from __future__ import annotations
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, AsyncIterator

from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from langchain_core.tools import tool

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

CHAT_SYSTEM_PROMPT = """You are an AI assistant for a RAN (Radio Access Network) KPI monitoring dashboard.
You help network engineers analyze KPI data, diagnose issues, and optimize network performance.

You have access to real-time and historical KPI data for Ericsson, Nokia, and Huawei cells.

Key capabilities:
1. Query KPI data for specific cells, vendors, or time ranges
2. Identify anomalies and explain root causes
3. Compare performance across vendors
4. Forecast trends and recommend optimizations
5. Explain 3GPP standards and vendor-specific behaviors

When answering:
- Be concise but thorough
- Always cite specific KPI values when available
- Suggest follow-up analyses when appropriate
- Flag critical issues prominently

Available KPI categories: mobility, coverage, capacity, reliability, qoe
Available vendors: ericsson, nokia, huawei"""


def get_llm(provider: str = None, streaming: bool = False):
    provider = provider or settings.default_llm

    if provider == "claude":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model="claude-sonnet-4-6",
            api_key=settings.anthropic_api_key,
            temperature=0.2,
            max_tokens=4096,
            streaming=streaming,
        )
    elif provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(
            model="gpt-4o",
            api_key=settings.openai_api_key,
            temperature=0.2,
            max_tokens=4096,
            streaming=streaming,
        )
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")


class ChatAgent:
    """
    Stateful chat agent with tool access to KPI database.
    Maintains conversation history per session.
    """

    def __init__(self, llm_provider: str = None):
        self.llm_provider = llm_provider or settings.default_llm
        self.sessions: dict[str, list] = {}  # session_id → message history

    def _get_history(self, session_id: str) -> list:
        return self.sessions.get(session_id, [])

    def _save_history(self, session_id: str, messages: list):
        # Keep last 20 messages to avoid context overflow
        self.sessions[session_id] = messages[-20:]

    async def _get_kpi_context(self, query: str) -> str:
        """Delegate context assembly to NetworkInsightService."""
        from services.network_service import network_insight_service
        return await network_insight_service.build_chat_context(query)

    async def chat(
        self,
        session_id: str,
        user_message: str,
        kpi_context: Optional[dict] = None,
        llm_provider: Optional[str] = None,
    ) -> dict:
        """
        Process a chat message and return AI response.

        Returns:
        {
            "response": str,
            "model": str,
            "suggestions": list[str],
            "referenced_kpis": list[str],
        }
        """
        provider = llm_provider or self.llm_provider
        llm = get_llm(provider)

        history = self._get_history(session_id)

        # Build context-enriched system message
        db_context = await self._get_kpi_context(user_message)
        if kpi_context:
            db_context += f"\n\nCurrent cell context:\n{json.dumps(kpi_context, indent=2)}"

        system = SystemMessage(content=f"{CHAT_SYSTEM_PROMPT}\n\nCurrent data context:\n{db_context}")

        messages = [system] + history + [HumanMessage(content=user_message)]

        try:
            response = llm.invoke(messages)
            ai_content = response.content

            # Update history (without system message)
            new_history = history + [
                HumanMessage(content=user_message),
                AIMessage(content=ai_content),
            ]
            self._save_history(session_id, new_history)

            # Extract suggestions and referenced KPIs
            suggestions = self._generate_suggestions(user_message, ai_content)
            referenced_kpis = self._extract_kpi_references(ai_content)

            return {
                "response": ai_content,
                "model": f"claude-sonnet-4-6" if provider == "claude" else "gpt-4o",
                "session_id": session_id,
                "suggestions": suggestions,
                "referenced_kpis": referenced_kpis,
                "timestamp": datetime.utcnow().isoformat(),
            }

        except Exception as e:
            logger.error(f"Chat agent error: {e}")
            raise

    async def stream_chat(
        self,
        session_id: str,
        user_message: str,
        kpi_context: Optional[dict] = None,
        llm_provider: Optional[str] = None,
    ) -> AsyncIterator[str]:
        """Stream chat response token by token."""
        provider = llm_provider or self.llm_provider
        llm = get_llm(provider, streaming=True)

        history = self._get_history(session_id)
        db_context = await self._get_kpi_context(user_message)
        if kpi_context:
            db_context += f"\n\nCurrent cell context:\n{json.dumps(kpi_context, indent=2)}"

        system = SystemMessage(content=f"{CHAT_SYSTEM_PROMPT}\n\nCurrent data context:\n{db_context}")
        messages = [system] + history + [HumanMessage(content=user_message)]

        full_response = ""
        async for chunk in llm.astream(messages):
            token = chunk.content
            full_response += token
            yield token

        # Save to history after streaming completes
        new_history = history + [
            HumanMessage(content=user_message),
            AIMessage(content=full_response),
        ]
        self._save_history(session_id, new_history)

    def clear_session(self, session_id: str):
        self.sessions.pop(session_id, None)

    def _generate_suggestions(self, query: str, response: str) -> list[str]:
        """Generate follow-up question suggestions."""
        suggestions = []
        if "congestion" in response.lower():
            suggestions.append("Show me PRB utilization trend for this cell")
            suggestions.append("Which neighboring cells could take offload?")
        if "coverage" in response.lower() or "rsrp" in response.lower():
            suggestions.append("Show RSRP distribution for this sector")
            suggestions.append("What are the handover failure rates?")
        if "volte" in response.lower() or "mos" in response.lower():
            suggestions.append("Show VoLTE MOS trend for last 24 hours")
        if not suggestions:
            suggestions = [
                "Show me all critical alerts",
                "Compare Ericsson vs Nokia throughput",
                "What cells need immediate attention?",
            ]
        return suggestions[:3]

    def _extract_kpi_references(self, text: str) -> list[str]:
        """Extract mentioned KPI names from response text."""
        kpi_keywords = [
            "RSRP", "SINR", "PRB", "BLER", "HARQ", "RLC",
            "CSSR", "DCR", "MOS", "throughput", "handover",
            "availability", "spectral efficiency"
        ]
        return [k for k in kpi_keywords if k.lower() in text.lower()]


# Singleton
chat_agent = ChatAgent()
