"""
Agent Orchestrator — LangGraph-style router for multi-agent RAN KPI analysis.

Flow:
  user_message
      │
  classify_intent  (LLM: intent + param extraction)
      │
      ├─► rca_node        → synthesize → END
      ├─► prediction_node → synthesize → END
      ├─► kpi_query_node  → synthesize → END
      └─► chat_node                   → END   (already conversational)

Intent labels:
  rca          — "why is CELL_003 dropping calls?", "diagnose", "root cause"
  prediction   — "forecast PRB for next 24h", "trend", "when will X breach threshold?"
  kpi_query    — "show me top congested cells", "what's the SINR for Nokia cells?"
  general_chat — everything else (3GPP questions, vendor comparisons, open-ended)
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Annotated, Optional, TypedDict

from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


# ── State ──────────────────────────────────────────────────────────────────────

class OrchestratorState(TypedDict):
    session_id: str
    user_message: str
    kpi_context: Optional[dict]
    llm_provider: Optional[str]

    # Set by classify_intent
    intent: Optional[str]        # "rca" | "prediction" | "kpi_query" | "general_chat"
    extracted: Optional[dict]    # cell_id, vendor, kpi_name, horizon_hours, ...

    # Set by specialist nodes
    agent_result: Optional[dict]

    # Set by synthesize or chat_node
    final_response: Optional[str]
    suggestions: list[str]
    referenced_kpis: list[str]

    messages: Annotated[list, add_messages]
    error: Optional[str]


# ── LLM factory ───────────────────────────────────────────────────────────────

def _get_llm(provider: str = None, max_tokens: int = 512):
    provider = provider or settings.default_llm
    if provider == "claude":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model="claude-sonnet-4-6",
            api_key=settings.anthropic_api_key,
            temperature=0.0,
            max_tokens=max_tokens,
        )
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model="gpt-4o",
        api_key=settings.openai_api_key,
        temperature=0.0,
        max_tokens=max_tokens,
    )


# ── Intent classification ─────────────────────────────────────────────────────

_CLASSIFY_SYSTEM = """You are an intent classifier for a RAN (Radio Access Network) monitoring assistant.

Classify the user message into exactly one intent:
- "rca"          : root cause analysis, fault diagnosis, why a cell is failing, investigate degradation
- "prediction"   : forecast, trend analysis, capacity planning, when will X happen
- "kpi_query"    : retrieve current KPI data, list cells, compare vendors, show metrics
- "general_chat" : 3GPP questions, explanations, comparisons without specific data need, greetings

Also extract any parameters present in the message (leave null if absent):
- cell_id      : e.g. "CELL_003", "ERICSSON_CELL_001"
- vendor       : "ericsson" | "nokia" | "huawei"
- kpi_name     : canonical KPI field name (e.g. "prb_utilization_pct", "sinr_db", "rsrp_dbm")
- horizon_hours: integer forecast horizon (default 24 if prediction intent)

Respond with ONLY valid JSON, no markdown:
{"intent": "...", "cell_id": null, "vendor": null, "kpi_name": null, "horizon_hours": null}"""


async def classify_intent_node(state: OrchestratorState) -> OrchestratorState:
    """Classify the user's intent and extract entity parameters."""
    try:
        llm = _get_llm(state.get("llm_provider"), max_tokens=256)
        response = llm.invoke([
            SystemMessage(content=_CLASSIFY_SYSTEM),
            HumanMessage(content=state["user_message"]),
        ])
        raw = response.content.strip()
        if "```" in raw:
            raw = raw.split("```")[1].split("```")[0].strip()
            if raw.startswith("json"):
                raw = raw[4:].strip()

        parsed = json.loads(raw)
        state["intent"] = parsed.get("intent", "general_chat")
        state["extracted"] = {
            "cell_id":      parsed.get("cell_id"),
            "vendor":       parsed.get("vendor"),
            "kpi_name":     parsed.get("kpi_name"),
            "horizon_hours": parsed.get("horizon_hours") or 24,
        }
        logger.info(
            "Orchestrator intent=%s extracted=%s for: %s",
            state["intent"], state["extracted"], state["user_message"][:60],
        )
    except Exception as e:
        logger.warning("Intent classification failed (%s) — defaulting to general_chat", e)
        state["intent"] = "general_chat"
        state["extracted"] = {"cell_id": None, "vendor": None, "kpi_name": None, "horizon_hours": 24}

    return state


def _route_intent(state: OrchestratorState) -> str:
    return state.get("intent", "general_chat")


# ── Specialist nodes ───────────────────────────────────────────────────────────

async def rca_node(state: OrchestratorState) -> OrchestratorState:
    """Invoke the RCA agent when the user wants fault diagnosis."""
    from agents.rca_agent import run_rca
    from services.kpi_service import kpi_service

    ex = state.get("extracted", {})
    cell_id = ex.get("cell_id") or "UNKNOWN"
    vendor  = ex.get("vendor")  or "ericsson"

    # Try to fetch latest snapshot if not supplied in context
    kpi_snapshot = (state.get("kpi_context") or {}).get("kpis")
    if not kpi_snapshot:
        try:
            kpi_snapshot = await kpi_service.get_snapshot(cell_id=cell_id, vendor=vendor)
        except Exception as e:
            logger.warning("Could not fetch snapshot for RCA: %s", e)

    if not kpi_snapshot:
        state["agent_result"] = {
            "error": f"No KPI data found for cell {cell_id}. "
                     "Please specify a valid cell ID or provide a KPI snapshot.",
        }
        return state

    try:
        report = await run_rca(
            cell_id=cell_id,
            vendor=vendor,
            kpi_snapshot=kpi_snapshot,
            llm_provider=state.get("llm_provider"),
        )
        state["agent_result"] = report
    except Exception as e:
        logger.error("RCA agent failed: %s", e)
        state["agent_result"] = {"error": str(e)}

    return state


async def prediction_node(state: OrchestratorState) -> OrchestratorState:
    """Invoke the Prediction agent for trend/forecast queries."""
    from agents.prediction_agent import run_prediction

    ex = state.get("extracted", {})
    cell_id      = ex.get("cell_id")   or "UNKNOWN"
    vendor       = ex.get("vendor")    or "ericsson"
    kpi_name     = ex.get("kpi_name")  or "prb_utilization_pct"
    horizon_hours = int(ex.get("horizon_hours") or 24)

    try:
        report = await run_prediction(
            cell_id=cell_id,
            vendor=vendor,
            kpi_name=kpi_name,
            horizon_hours=horizon_hours,
            llm_provider=state.get("llm_provider"),
        )
        state["agent_result"] = report
    except Exception as e:
        logger.error("Prediction agent failed: %s", e)
        state["agent_result"] = {"error": str(e)}

    return state


async def kpi_query_node(state: OrchestratorState) -> OrchestratorState:
    """Answer KPI data queries via the KPI service."""
    from services.kpi_service import kpi_service
    from services.network_service import network_insight_service

    ex = state.get("extracted", {})
    cell_id = ex.get("cell_id")
    vendor  = ex.get("vendor")

    try:
        if cell_id:
            snapshot = await kpi_service.get_snapshot(
                cell_id=cell_id,
                vendor=vendor or "ericsson",
            )
            state["agent_result"] = {
                "type": "cell_snapshot",
                "cell_id": cell_id,
                "vendor": vendor,
                "kpis": snapshot or {},
            }
        else:
            summary = await kpi_service.get_network_summary(vendor=vendor)
            worst   = await kpi_service.get_worst_cells(vendor=vendor, limit=5)
            capacity = await kpi_service.get_capacity_risk_cells(vendor=vendor)
            state["agent_result"] = {
                "type": "network_summary",
                "summary": summary,
                "worst_cells": worst,
                "capacity_risk": capacity,
            }
    except Exception as e:
        logger.error("KPI query node failed: %s", e)
        state["agent_result"] = {"error": str(e)}

    return state


async def chat_node(state: OrchestratorState) -> OrchestratorState:
    """Fall through to the general chat agent for open-ended questions."""
    from agents.chat_agent import chat_agent

    try:
        result = await chat_agent.chat(
            session_id=state["session_id"],
            user_message=state["user_message"],
            kpi_context=state.get("kpi_context"),
            llm_provider=state.get("llm_provider"),
        )
        state["final_response"] = result["response"]
        state["suggestions"]    = result.get("suggestions", [])
        state["referenced_kpis"] = result.get("referenced_kpis", [])
    except Exception as e:
        logger.error("Chat node failed: %s", e)
        state["final_response"] = f"I encountered an error: {e}"
        state["suggestions"]    = []
        state["referenced_kpis"] = []

    return state


# ── Synthesis ──────────────────────────────────────────────────────────────────

_SYNTHESIZE_SYSTEM = """You are a RAN network assistant. You have just run a specialized analysis.
Convert the structured result into a clear, concise conversational response for a network engineer.
Highlight the most important findings first. Cite specific KPI values. Be direct.
Do NOT output JSON — respond in plain prose."""


async def synthesize_node(state: OrchestratorState) -> OrchestratorState:
    """Turn the specialist agent's structured result into a conversational reply."""
    agent_result = state.get("agent_result", {})

    if "error" in agent_result:
        state["final_response"] = f"Analysis error: {agent_result['error']}"
        state["suggestions"]    = ["Try specifying a valid cell ID", "Check available cells", "Show network summary"]
        state["referenced_kpis"] = []
        return state

    try:
        llm = _get_llm(state.get("llm_provider"), max_tokens=1024)

        prompt = f"""User asked: {state['user_message']}

Specialist agent ({state.get('intent', 'unknown')}) returned:
{json.dumps(agent_result, indent=2, default=str)[:3000]}

Write a concise, structured response in plain text (no JSON). Lead with the key finding."""

        response = llm.invoke([
            SystemMessage(content=_SYNTHESIZE_SYSTEM),
            HumanMessage(content=prompt),
        ])
        state["final_response"]  = response.content
        state["suggestions"]     = _derive_suggestions(state.get("intent"), agent_result)
        state["referenced_kpis"] = _extract_kpis(response.content)

    except Exception as e:
        logger.error("Synthesize node failed: %s", e)
        # Fallback: pretty-print the raw result
        state["final_response"]  = json.dumps(agent_result, indent=2, default=str)
        state["suggestions"]     = []
        state["referenced_kpis"] = []

    return state


# ── Graph construction ─────────────────────────────────────────────────────────

def build_orchestrator_graph() -> StateGraph:
    builder = StateGraph(OrchestratorState)

    builder.add_node("classify_intent", classify_intent_node)
    builder.add_node("rca",             rca_node)
    builder.add_node("prediction",      prediction_node)
    builder.add_node("kpi_query",       kpi_query_node)
    builder.add_node("chat",            chat_node)
    builder.add_node("synthesize",      synthesize_node)

    builder.set_entry_point("classify_intent")

    builder.add_conditional_edges(
        "classify_intent",
        _route_intent,
        {
            "rca":          "rca",
            "prediction":   "prediction",
            "kpi_query":    "kpi_query",
            "general_chat": "chat",
        },
    )

    # Specialist nodes always feed into synthesize
    builder.add_edge("rca",       "synthesize")
    builder.add_edge("prediction","synthesize")
    builder.add_edge("kpi_query", "synthesize")

    # Chat node already produces final_response — go directly to END
    builder.add_edge("chat",      END)
    builder.add_edge("synthesize", END)

    return builder.compile()


# Compiled graph singleton (module-level, built once)
_orchestrator_graph = None


def get_orchestrator_graph():
    global _orchestrator_graph
    if _orchestrator_graph is None:
        _orchestrator_graph = build_orchestrator_graph()
    return _orchestrator_graph


# ── Public entry point ─────────────────────────────────────────────────────────

async def orchestrate(
    session_id: str,
    user_message: str,
    kpi_context: Optional[dict] = None,
    llm_provider: Optional[str] = None,
) -> dict:
    """
    Route a user message through the appropriate specialist agent and return
    a unified response dict compatible with the existing chat API contract:
    {
        "response":        str,
        "model":           str,
        "session_id":      str,
        "intent":          str,
        "suggestions":     list[str],
        "referenced_kpis": list[str],
        "agent_result":    dict | None,
        "timestamp":       str,
    }
    """
    graph = get_orchestrator_graph()

    initial: OrchestratorState = {
        "session_id":    session_id,
        "user_message":  user_message,
        "kpi_context":   kpi_context,
        "llm_provider":  llm_provider,
        "intent":        None,
        "extracted":     None,
        "agent_result":  None,
        "final_response": None,
        "suggestions":   [],
        "referenced_kpis": [],
        "messages":      [],
        "error":         None,
    }

    final = await graph.ainvoke(initial)

    provider = llm_provider or settings.default_llm
    model    = "claude-sonnet-4-6" if provider == "claude" else "gpt-4o"

    return {
        "response":        final.get("final_response", ""),
        "model":           model,
        "session_id":      session_id,
        "intent":          final.get("intent", "general_chat"),
        "suggestions":     final.get("suggestions", []),
        "referenced_kpis": final.get("referenced_kpis", []),
        "agent_result":    final.get("agent_result"),
        "timestamp":       datetime.utcnow().isoformat(),
    }


# ── Helpers ────────────────────────────────────────────────────────────────────

def _derive_suggestions(intent: Optional[str], result: dict) -> list[str]:
    if intent == "rca":
        category = result.get("root_cause_category", "")
        if category == "CONGESTION":
            return ["Forecast PRB utilization for this cell", "Find neighboring cells for offload", "Show capacity risk cells"]
        if category == "COVERAGE":
            return ["Show RSRP distribution", "Check handover failure rates", "Compare SINR across sector"]
        return ["Run prediction for PRB trend", "Show all active alerts", "Compare with similar vendor cells"]
    if intent == "prediction":
        return ["Run RCA on this cell", "Show current KPI snapshot", "Compare vendor throughput"]
    if intent == "kpi_query":
        return ["Run RCA on worst cell", "Forecast congestion trend", "Show all critical alerts"]
    return ["Show me all critical alerts", "Compare Ericsson vs Nokia throughput", "What cells need immediate attention?"]


_KPI_KEYWORDS = [
    "RSRP", "SINR", "PRB", "BLER", "HARQ", "RLC",
    "CSSR", "DCR", "MOS", "throughput", "handover",
    "availability", "spectral efficiency",
]


def _extract_kpis(text: str) -> list[str]:
    return [k for k in _KPI_KEYWORDS if k.lower() in text.lower()]
