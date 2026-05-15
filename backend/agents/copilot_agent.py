"""
AI Copilot Agent — tool-calling loop with streaming step events.

Architecture:
  1. User sends a natural-language message (e.g. "Why is CELL_007 degrading?")
  2. LLM reasons about which tools to call (ReAct-style think → act → observe loop)
  3. Each tool call emits a step event to the SSE stream so the UI shows progress
  4. After all tools complete, LLM synthesizes a grounded explanation using real data
  5. Conversation history is kept per session_id (in-memory, TTL via LRU eviction)

Tool catalogue:
  fetch_kpi_snapshot(cell_id, vendor)        → current KPI values
  run_rca_analysis(cell_id, vendor)          → KPI graph + rule + ML RCA
  run_topology_rca(cell_id, vendor)          → network cascade analysis
  list_active_alerts(cell_id?, vendor?)      → active alerts
  get_network_summary(vendor?)               → fleet-level KPI summary
  list_worst_cells(vendor?, limit?)          → ranked degraded cells
  get_kpi_timeseries(cell_id, kpi_name,
                     vendor, hours?)         → time-series for trending

Step event format (JSON lines over SSE):
  {"type": "thinking",   "content": "..."}
  {"type": "tool_call",  "tool": "...", "args": {...}}
  {"type": "tool_result","tool": "...", "summary": "..."}
  {"type": "response",   "content": "...", "done": false}
  {"type": "response",   "content": "",    "done": true}
  {"type": "error",      "message": "..."}
"""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from datetime import datetime
from typing import AsyncGenerator, Optional

from config import get_settings

settings = get_settings()

# ── Session memory (simple LRU, max 200 sessions) ────────────────────────────

_MAX_SESSIONS = 200
_sessions: OrderedDict[str, list[dict]] = OrderedDict()


def _get_history(session_id: str) -> list[dict]:
    if session_id in _sessions:
        _sessions.move_to_end(session_id, last=True)
    return _sessions.setdefault(session_id, [])


def _append_history(session_id: str, role: str, content: str) -> None:
    history = _get_history(session_id)
    history.append({"role": role, "content": content})
    # Keep last 20 turns per session
    if len(history) > 40:
        history[:] = history[-40:]
    if len(_sessions) > _MAX_SESSIONS:
        _sessions.popitem(last=False)


def clear_session(session_id: str) -> None:
    _sessions.pop(session_id, None)


# ── LLM factory ───────────────────────────────────────────────────────────────

def _get_llm(provider: str = None):
    provider = provider or settings.default_llm
    if provider == "claude":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model="claude-sonnet-4-6",
            api_key=settings.anthropic_api_key,
            temperature=0.1,
            max_tokens=2048,
        )
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model="gpt-4o",
        api_key=settings.openai_api_key,
        temperature=0.1,
        max_tokens=2048,
    )


# ── Tool definitions ──────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "fetch_kpi_snapshot",
        "description": (
            "Fetch the latest KPI snapshot for a specific cell. "
            "Returns rsrp_dbm, sinr_db, prb_utilization_pct, bler_pct, drop_call_rate_pct, "
            "cssr_pct, volte_mos_score, and other KPIs with their current values."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id": {"type": "string", "description": "Cell identifier, e.g. CELL_001"},
                "vendor":  {"type": "string", "enum": ["ericsson", "nokia", "huawei"],
                            "description": "Equipment vendor"},
            },
            "required": ["cell_id", "vendor"],
        },
    },
    {
        "name": "run_rca_analysis",
        "description": (
            "Run full Root Cause Analysis for a cell. Executes the hybrid engine "
            "(correlation rules + ML anomaly detection + KPI causal graph) and returns "
            "triggered alerts, root cause KPI, causal chain, and ML anomaly score. "
            "Use this when the user asks WHY a cell is degrading."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id": {"type": "string"},
                "vendor":  {"type": "string", "enum": ["ericsson", "nokia", "huawei"]},
            },
            "required": ["cell_id", "vendor"],
        },
    },
    {
        "name": "run_topology_rca",
        "description": (
            "Run topology-aware cascade RCA. Checks if the cell's degradation is "
            "isolated or shared across neighbors/transport/cluster. "
            "Use this to detect infrastructure-level failures affecting multiple cells."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id": {"type": "string"},
                "vendor":  {"type": "string", "enum": ["ericsson", "nokia", "huawei"]},
            },
            "required": ["cell_id", "vendor"],
        },
    },
    {
        "name": "list_active_alerts",
        "description": "List currently active alerts. Can filter by cell_id or vendor.",
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id":  {"type": "string", "description": "Filter by cell (optional)"},
                "vendor":   {"type": "string", "description": "Filter by vendor (optional)"},
                "severity": {"type": "string", "enum": ["critical", "major", "minor"],
                             "description": "Filter by severity (optional)"},
            },
            "required": [],
        },
    },
    {
        "name": "get_network_summary",
        "description": (
            "Get a fleet-level summary of KPI averages across all vendors. "
            "Use this for 'how is the network doing?' type questions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "vendor": {"type": "string", "description": "Filter by vendor (optional)"},
            },
            "required": [],
        },
    },
    {
        "name": "list_worst_cells",
        "description": (
            "Return the worst-performing cells ranked by anomaly score. "
            "Use this for 'which cells need attention?' questions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "vendor": {"type": "string", "description": "Filter by vendor (optional)"},
                "limit":  {"type": "integer", "default": 5, "description": "Number of cells to return"},
            },
            "required": [],
        },
    },
    {
        "name": "get_kpi_timeseries",
        "description": (
            "Fetch time-series data for a specific KPI on a cell over the past N hours. "
            "Use for trend analysis: 'is PRB utilization getting worse?'"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "cell_id":  {"type": "string"},
                "kpi_name": {"type": "string",
                             "description": "e.g. rsrp_dbm, sinr_db, prb_utilization_pct"},
                "vendor":   {"type": "string", "enum": ["ericsson", "nokia", "huawei"]},
                "hours":    {"type": "integer", "default": 24,
                             "description": "Look-back window in hours"},
            },
            "required": ["cell_id", "kpi_name", "vendor"],
        },
    },
]


# ── Tool execution ────────────────────────────────────────────────────────────

async def _execute_tool(name: str, args: dict) -> dict:
    """Dispatch a tool call to the appropriate service."""
    from services.kpi_service import kpi_service

    if name == "fetch_kpi_snapshot":
        snap = await kpi_service.get_snapshot(
            cell_id=args["cell_id"],
            vendor=args["vendor"],
        )
        return {"cell_id": args["cell_id"], "vendor": args["vendor"], "kpis": snap or {}}

    elif name == "run_rca_analysis":
        from correlation.hybrid_engine import hybrid_engine
        snap = await kpi_service.get_snapshot(
            cell_id=args["cell_id"],
            vendor=args["vendor"],
        )
        if not snap:
            return {"error": f"No KPI data for {args['cell_id']}"}
        result = hybrid_engine.evaluate_full(
            kpi_snapshot=snap,
            cell_id=args["cell_id"],
            vendor=args["vendor"],
        )
        return {
            "cell_id":             args["cell_id"],
            "alerts_triggered":    len(result.alerts),
            "overall_severity":    result.overall_severity,
            "overall_confidence":  result.overall_confidence,
            "root_cause_kpi":      result.root_cause_kpi,
            "root_cause_category": result.root_cause_category,
            "causal_chain":        result.causal_chain,
            "degraded_kpis":       result.graph.degraded_kpis,
            "ml_anomaly_score":    result.ml.anomaly_score if result.ml.available else None,
            "ml_fault_class":      result.ml.fault_class if result.ml.available else None,
            "top_alerts":          result.alerts[:3],
        }

    elif name == "run_topology_rca":
        from correlation.topology_rca import topology_rca_engine
        from correlation.network_graph import network_graph
        snap = await kpi_service.get_snapshot(
            cell_id=args["cell_id"],
            vendor=args["vendor"],
        )
        if not snap:
            return {"error": f"No KPI data for {args['cell_id']}"}
        if network_graph.node_count == 0:
            cells = await kpi_service.list_cells()
            if cells:
                network_graph.build_from_cells(cells)
        neighbors = network_graph.get_neighbors(args["cell_id"])
        nb_snaps = {}
        for nb in neighbors[:6]:
            nb_snap = await kpi_service.get_snapshot(cell_id=nb, vendor=args["vendor"])
            if nb_snap:
                nb_snaps[nb] = nb_snap
        result = topology_rca_engine.analyze(
            primary_cell=args["cell_id"],
            kpi_snapshot=snap,
            neighbor_snapshots=nb_snaps,
        )
        return {
            "topology_root":     result.topology_root,
            "root_node_type":    result.root_node_type,
            "cascade_score":     result.cascade_score,
            "is_infrastructure": result.is_infrastructure,
            "degraded_siblings": result.degraded_siblings,
            "explanation":       result.explanation,
            "recommendations":   result.recommendations,
        }

    elif name == "list_active_alerts":
        try:
            from db.postgres import pg_client
            alerts = await pg_client.get_active_alerts(
                vendor=args.get("vendor"),
                severity=args.get("severity"),
            )
            if args.get("cell_id"):
                alerts = [a for a in alerts if a.get("cell_id") == args["cell_id"]]
            return {"alerts": alerts[:20], "total": len(alerts)}
        except Exception as e:
            return {"error": str(e), "alerts": [], "total": 0}

    elif name == "get_network_summary":
        summary = await kpi_service.get_network_summary()
        vendor_filter = args.get("vendor")
        if vendor_filter and summary and "vendors" in summary:
            summary = {**summary, "vendors": {vendor_filter: summary["vendors"].get(vendor_filter, {})}}
        return summary or {}

    elif name == "list_worst_cells":
        limit = int(args.get("limit", 5))
        cells = await kpi_service.get_worst_cells(
            vendor=args.get("vendor"), limit=limit
        )
        return {"cells": cells, "total": len(cells)}

    elif name == "get_kpi_timeseries":
        series = await kpi_service.get_timeseries(
            cell_id=args["cell_id"],
            kpi_name=args["kpi_name"],
            vendor=args["vendor"],
            hours=int(args.get("hours", 24)),
        )
        trend = _compute_trend(series)
        return {
            "cell_id":   args["cell_id"],
            "kpi_name":  args["kpi_name"],
            "points":    len(series),
            "latest":    series[-1] if series else None,
            "earliest":  series[0] if series else None,
            "trend":     trend,
        }

    return {"error": f"Unknown tool: {name}"}


def _compute_trend(series: list[dict]) -> str:
    if len(series) < 2:
        return "insufficient_data"
    values = [p.get("value", 0) for p in series if p.get("value") is not None]
    if len(values) < 2:
        return "insufficient_data"
    delta = values[-1] - values[0]
    pct   = abs(delta) / (abs(values[0]) + 1e-9) * 100
    if pct < 2:
        return "stable"
    return "improving" if delta > 0 else "degrading"


# ── System prompt ─────────────────────────────────────────────────────────────

_COPILOT_SYSTEM = """You are an AI Copilot for a RAN (Radio Access Network) monitoring dashboard.

You have access to real-time network data through a set of tools. When a user asks about
network issues, KPI degradation, or cell performance, you MUST use the tools to fetch
actual data before answering — never guess or fabricate values.

Tool-calling strategy:
1. For "why is cell X degrading?" → call fetch_kpi_snapshot, run_rca_analysis, run_topology_rca
2. For "is this isolated or affecting neighbors?" → call run_topology_rca
3. For "what's wrong with the network?" → call get_network_summary, list_worst_cells
4. For "show trend for KPI Y on cell X" → call get_kpi_timeseries
5. For "what alerts are active?" → call list_active_alerts

After calling tools, synthesize a clear, concise explanation in plain English:
- Lead with the most critical finding
- Cite exact KPI values and thresholds (e.g. "SINR at 2.1 dB, below the 5 dB warning threshold")
- State whether the issue is cell-specific or infrastructure-level (topology RCA result)
- End with 2-3 prioritized actions

Be direct. No hedging, no disclaimers. If data is unavailable, say so briefly and move on."""


# ── Main copilot loop ─────────────────────────────────────────────────────────

async def stream_copilot(
    session_id: str,
    user_message: str,
    kpi_context: Optional[dict] = None,
    llm_provider: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Async generator that yields JSON-encoded step events for SSE streaming.
    Each yielded string is a complete JSON object (no newlines inside).
    """

    def _emit(event: dict) -> str:
        return json.dumps(event, default=str)

    history = _get_history(session_id)
    _append_history(session_id, "user", user_message)

    # Build context injection if caller passed a KPI context (e.g. from Cells tab)
    context_note = ""
    if kpi_context:
        context_note = f"\n\nDashboard context provided: {json.dumps(kpi_context, default=str)}"

    messages_for_llm = [
        {"role": "system", "content": _COPILOT_SYSTEM},
        *[{"role": m["role"], "content": m["content"]} for m in history[:-1]],
        {"role": "user", "content": user_message + context_note},
    ]

    try:
        llm = _get_llm(llm_provider)
    except Exception as e:
        yield _emit({"type": "error", "message": f"LLM unavailable: {e}"})
        return

    # Convert our tool defs to LangChain format
    from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage
    from langchain_core.utils.function_calling import convert_to_openai_tool

    lc_tools = [
        {
            "type": "function",
            "function": {
                "name":        t["name"],
                "description": t["description"],
                "parameters":  t["parameters"],
            },
        }
        for t in TOOLS
    ]
    llm_with_tools = llm.bind_tools(lc_tools) if hasattr(llm, "bind_tools") else llm

    # ── ReAct loop (max 5 tool calls to avoid runaway) ────────────────────────
    lc_messages = [SystemMessage(content=_COPILOT_SYSTEM)]
    for m in history[:-1]:
        if m["role"] == "user":
            lc_messages.append(HumanMessage(content=m["content"]))
        else:
            lc_messages.append(AIMessage(content=m["content"]))
    lc_messages.append(HumanMessage(content=user_message + context_note))

    tool_results_for_synthesis: list[dict] = []
    max_iters = 5

    for iteration in range(max_iters):
        try:
            ai_response = llm_with_tools.invoke(lc_messages)
        except Exception as e:
            yield _emit({"type": "error", "message": f"LLM call failed: {e}"})
            return

        tool_calls = getattr(ai_response, "tool_calls", None) or []

        if not tool_calls:
            # No more tools — produce final answer
            final_text = ai_response.content or ""
            _append_history(session_id, "assistant", final_text)

            # Stream the final response token by token (sentence chunks)
            sentences = _split_sentences(final_text)
            for chunk in sentences:
                yield _emit({"type": "response", "content": chunk, "done": False})
            yield _emit({
                "type":      "response",
                "content":   "",
                "done":      True,
                "session_id": session_id,
                "tool_calls_made": len(tool_results_for_synthesis),
                "timestamp":  datetime.utcnow().isoformat(),
            })
            return

        # Process tool calls
        lc_messages.append(ai_response)

        for tc in tool_calls:
            tool_name = tc.get("name") or (tc.get("function") or {}).get("name", "unknown")
            raw_args  = tc.get("args") or tc.get("arguments") or {}
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except Exception:
                    raw_args = {}

            yield _emit({
                "type": "tool_call",
                "tool": tool_name,
                "args": raw_args,
                "iteration": iteration + 1,
            })

            # Execute
            t0 = time.time()
            try:
                result = await _execute_tool(tool_name, raw_args)
            except Exception as e:
                result = {"error": str(e)}
            elapsed = round(time.time() - t0, 2)

            tool_results_for_synthesis.append({"tool": tool_name, "result": result})

            summary = _summarize_tool_result(tool_name, result)
            yield _emit({
                "type":    "tool_result",
                "tool":    tool_name,
                "summary": summary,
                "elapsed": elapsed,
            })

            # Add ToolMessage back into the conversation
            tool_call_id = tc.get("id", f"tool_{iteration}_{tool_name}")
            lc_messages.append(
                ToolMessage(
                    content=json.dumps(result, default=str)[:4000],
                    tool_call_id=tool_call_id,
                )
            )

    # Exceeded max iterations — synthesize from gathered data
    yield _emit({"type": "thinking", "content": "Synthesizing findings…"})
    try:
        synth_prompt = (
            f"Based on the tool results gathered, answer: {user_message}\n\n"
            f"Tool results: {json.dumps(tool_results_for_synthesis, default=str)[:3000]}"
        )
        synth_response = llm.invoke([
            SystemMessage(content=_COPILOT_SYSTEM),
            HumanMessage(content=synth_prompt),
        ])
        final_text = synth_response.content or "Analysis complete."
        _append_history(session_id, "assistant", final_text)
        for chunk in _split_sentences(final_text):
            yield _emit({"type": "response", "content": chunk, "done": False})
    except Exception as e:
        yield _emit({"type": "error", "message": str(e)})

    yield _emit({"type": "response", "content": "", "done": True,
                 "session_id": session_id, "timestamp": datetime.utcnow().isoformat()})


async def chat_copilot(
    session_id: str,
    user_message: str,
    kpi_context: Optional[dict] = None,
    llm_provider: Optional[str] = None,
) -> dict:
    """Non-streaming version — collects all step events and returns full result."""
    full_response = ""
    tool_calls: list[dict] = []
    tool_results: list[dict] = []

    async for raw in stream_copilot(session_id, user_message, kpi_context, llm_provider):
        try:
            event = json.loads(raw)
        except Exception:
            continue
        etype = event.get("type")
        if etype == "response":
            full_response += event.get("content", "")
        elif etype == "tool_call":
            tool_calls.append(event)
        elif etype == "tool_result":
            tool_results.append(event)

    return {
        "response":     full_response,
        "session_id":   session_id,
        "tool_calls":   tool_calls,
        "tool_results": tool_results,
        "timestamp":    datetime.utcnow().isoformat(),
    }


# ── Helpers ───────────────────────────────────────────────────────────────────

def _split_sentences(text: str) -> list[str]:
    """Split text into sentence-sized chunks for streaming."""
    import re
    parts = re.split(r'(?<=[.!?])\s+', text.strip())
    chunks = []
    buf = ""
    for part in parts:
        buf += part + " "
        if len(buf) >= 80:
            chunks.append(buf.strip())
            buf = ""
    if buf.strip():
        chunks.append(buf.strip())
    return chunks or [text]


def _summarize_tool_result(tool_name: str, result: dict) -> str:
    if "error" in result:
        return f"Error: {result['error']}"
    if tool_name == "fetch_kpi_snapshot":
        kpis = result.get("kpis", {})
        if not kpis:
            return "No KPI data available"
        sinr = kpis.get("sinr_db", "?")
        prb  = kpis.get("prb_utilization_pct", "?")
        rsrp = kpis.get("rsrp_dbm", "?")
        return f"KPIs: SINR={sinr} dB, PRB={prb}%, RSRP={rsrp} dBm"
    if tool_name == "run_rca_analysis":
        alerts = result.get("alerts_triggered", 0)
        rc     = result.get("root_cause_kpi", "unknown")
        sev    = result.get("overall_severity", "none")
        return f"{alerts} alert(s) triggered, root cause: {rc}, severity: {sev}"
    if tool_name == "run_topology_rca":
        if result.get("is_infrastructure"):
            return (
                f"Infrastructure cascade detected at {result.get('topology_root')} "
                f"(score={result.get('cascade_score', 0):.2f}), "
                f"{len(result.get('degraded_siblings', []))} sibling cells also degraded"
            )
        return "Cell-specific issue — no shared upstream failure detected"
    if tool_name == "list_active_alerts":
        return f"{result.get('total', 0)} active alert(s) found"
    if tool_name == "get_network_summary":
        return "Network summary retrieved"
    if tool_name == "list_worst_cells":
        return f"{len(result.get('cells', []))} worst cells returned"
    if tool_name == "get_kpi_timeseries":
        return f"{result.get('points', 0)} data points, trend: {result.get('trend', 'unknown')}"
    return "Tool completed"


# ── Module-level convenience functions used by api/copilot.py ─────────────────

__all__ = ["stream_copilot", "chat_copilot", "clear_session", "TOOLS"]
