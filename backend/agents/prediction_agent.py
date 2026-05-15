"""
Prediction Agent — LangGraph-based KPI trend analysis and capacity planning.

Flow:
  1. ForecastNode      → run Prophet for requested KPI
  2. TrendAnalysisNode → compute trend severity, compare against thresholds
  3. CapacityRiskNode  → identify saturation risk timeline
  4. LLM InsightNode   → generate natural-language insight + action plan
  5. ReportNode        → assemble final prediction report

Supports Claude and OpenAI.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import TypedDict, Annotated, Optional

from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


# ── State ──────────────────────────────────────────────────────────────────────

class PredictionState(TypedDict):
    cell_id: str
    vendor: str
    kpi_name: str
    horizon_hours: int
    llm_provider: Optional[str]

    # Intermediate results
    forecast_result: Optional[dict]
    trend_analysis: Optional[dict]
    capacity_risk: Optional[dict]
    llm_insight: Optional[str]
    final_report: Optional[dict]

    messages: Annotated[list, add_messages]
    error: Optional[str]


# ── LLM Factory ───────────────────────────────────────────────────────────────

def get_llm(provider: str = None):
    provider = provider or settings.default_llm
    if provider == "claude":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model="claude-sonnet-4-6",
            api_key=settings.anthropic_api_key,
            temperature=0.1,
            max_tokens=1024,
        )
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model="gpt-4o",
        api_key=settings.openai_api_key,
        temperature=0.1,
        max_tokens=1024,
    )


PREDICTION_SYSTEM_PROMPT = """You are an expert RAN capacity planner and performance analyst.
Your role is to interpret KPI forecasts and provide actionable network planning insights.

When analyzing trends:
1. Identify if thresholds will be breached and when
2. Assess subscriber impact if the trend continues
3. Recommend proactive actions before degradation occurs
4. Consider time-of-day and busy-hour patterns
5. Suggest vendor-specific parameter tuning where relevant

Be concise and precise. Focus on actionable recommendations."""


# ── Nodes ──────────────────────────────────────────────────────────────────────

async def forecast_node(state: PredictionState) -> PredictionState:
    """Run Prophet forecast for the requested KPI."""
    try:
        from ml.trainer import get_forecast
        result = await get_forecast(
            cell_id=state["cell_id"],
            vendor=state["vendor"],
            kpi_name=state["kpi_name"],
            horizon_hours=state["horizon_hours"],
        )
        state["forecast_result"] = result
        logger.info(f"Forecast complete: {state['cell_id']}/{state['kpi_name']} trend={result.get('trend_direction')}")
    except Exception as e:
        logger.error(f"Forecast node failed: {e}")
        state["error"] = str(e)
        state["forecast_result"] = None
    return state


def trend_analysis_node(state: PredictionState) -> PredictionState:
    """Analyse forecast trend against KPI thresholds."""
    if not state.get("forecast_result"):
        state["trend_analysis"] = {"error": "No forecast available"}
        return state

    from normalization.vendor_mapper import vendor_mapper
    forecast = state["forecast_result"]
    kpi_name = state["kpi_name"]
    meta = vendor_mapper.get_thresholds(kpi_name)
    direction = meta.get("direction", "lower_is_better")
    warn_threshold = meta.get("warning")
    crit_threshold = meta.get("critical")

    points = forecast.get("forecast", [])
    if not points:
        state["trend_analysis"] = {"status": "no_data"}
        return state

    values = [p["forecast"] for p in points]
    current = values[0] if values else 0
    end_value = values[-1] if values else 0

    # Find first breach
    warn_breach_at = None
    crit_breach_at = None

    for pt in points:
        v = pt["forecast"]
        ts = pt["timestamp"]
        if direction == "lower_is_better":
            if crit_threshold and v >= crit_threshold and not crit_breach_at:
                crit_breach_at = ts
            elif warn_threshold and v >= warn_threshold and not warn_breach_at:
                warn_breach_at = ts
        else:
            if crit_threshold and v <= crit_threshold and not crit_breach_at:
                crit_breach_at = ts
            elif warn_threshold and v <= warn_threshold and not warn_breach_at:
                warn_breach_at = ts

    pct_change = ((end_value - current) / (abs(current) + 1e-9)) * 100

    state["trend_analysis"] = {
        "kpi_name": kpi_name,
        "current_value": round(current, 3),
        "forecast_end_value": round(end_value, 3),
        "pct_change": round(pct_change, 2),
        "trend_direction": forecast.get("trend_direction", "stable"),
        "warning_threshold": warn_threshold,
        "critical_threshold": crit_threshold,
        "warning_breach_at": warn_breach_at,
        "critical_breach_at": crit_breach_at,
        "severity": (
            "critical" if crit_breach_at else
            "warning"  if warn_breach_at else
            "normal"
        ),
        "unit": meta.get("unit", ""),
    }
    return state


def capacity_risk_node(state: PredictionState) -> PredictionState:
    """Compute capacity saturation risk and time-to-saturation estimate."""
    trend = state.get("trend_analysis", {})
    forecast = state.get("forecast_result", {})

    # Only meaningful for PRB utilization and throughput
    capacity_kpis = ["prb_utilization_pct", "user_throughput_dl_mbps", "spectral_efficiency_bps_hz"]
    kpi_name = state["kpi_name"]

    if kpi_name not in capacity_kpis:
        state["capacity_risk"] = {"applicable": False}
        return state

    pct_change = trend.get("pct_change", 0)
    current = trend.get("current_value", 0)
    crit = trend.get("critical_threshold")

    if kpi_name == "prb_utilization_pct" and crit:
        headroom = max(0, crit - current)
        if pct_change > 0 and headroom > 0:
            # Linear extrapolation: hours to reach critical
            change_per_hour = (pct_change / 100 * current) / state["horizon_hours"]
            hours_to_saturation = headroom / (change_per_hour + 1e-9)
        else:
            hours_to_saturation = None

        risk_level = (
            "critical" if current >= (crit or 85) else
            "high"     if current >= (crit or 85) * 0.9 else
            "medium"   if current >= (crit or 85) * 0.75 else
            "low"
        )

        state["capacity_risk"] = {
            "applicable": True,
            "kpi_name": kpi_name,
            "current_utilization": current,
            "critical_threshold": crit,
            "headroom": round(headroom, 1),
            "hours_to_saturation": round(hours_to_saturation, 1) if hours_to_saturation else None,
            "risk_level": risk_level,
            "recommendation": (
                "Immediate intervention required" if risk_level == "critical" else
                "Plan capacity expansion within 24h" if risk_level == "high" else
                "Monitor closely and prepare contingency" if risk_level == "medium" else
                "No immediate action required"
            ),
        }
    else:
        state["capacity_risk"] = {"applicable": False}

    return state


async def llm_insight_node(state: PredictionState) -> PredictionState:
    """Generate natural-language insight using LLM."""
    try:
        llm = get_llm(state.get("llm_provider"))

        trend = state.get("trend_analysis", {})
        capacity = state.get("capacity_risk", {})
        forecast = state.get("forecast_result", {})

        prompt = f"""Analyze this KPI forecast and provide actionable insights.

Cell: {state['cell_id']} ({state['vendor']})
KPI: {state['kpi_name']}
Horizon: {state['horizon_hours']} hours

Trend Analysis:
{json.dumps(trend, indent=2)}

Capacity Risk:
{json.dumps(capacity, indent=2)}

Forecast Summary:
- Direction: {forecast.get('trend_direction', 'unknown')}
- Points: {len(forecast.get('forecast', []))} intervals

Provide a concise JSON response:
{{
  "summary": "1-2 sentence summary of the situation",
  "risk_level": "critical|high|medium|low",
  "time_to_action": "immediate|24h|this_week|monitor",
  "recommendations": [
    {{"action": "specific action", "priority": 1, "vendor_hint": "optional vendor-specific detail"}}
  ],
  "subscriber_impact": "description of potential user impact if no action taken"
}}"""

        response = llm.invoke([
            SystemMessage(content=PREDICTION_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])

        content = response.content.strip()
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        state["llm_insight"] = content
        state["messages"] = [AIMessage(content=response.content)]

    except Exception as e:
        logger.error(f"LLM insight node failed: {e}")
        # Fallback to rule-based insight
        trend = state.get("trend_analysis", {})
        state["llm_insight"] = json.dumps({
            "summary": f"KPI {state['kpi_name']} is {trend.get('trend_direction', 'stable')} "
                       f"with {trend.get('pct_change', 0):.1f}% change over {state['horizon_hours']}h.",
            "risk_level": trend.get("severity", "normal"),
            "time_to_action": "monitor",
            "recommendations": [],
            "subscriber_impact": "Unable to assess — LLM unavailable.",
        })

    return state


def report_node(state: PredictionState) -> PredictionState:
    """Assemble the final prediction report."""
    insight_data = {}
    if state.get("llm_insight"):
        try:
            insight_data = json.loads(state["llm_insight"])
        except Exception:
            insight_data = {"summary": state.get("llm_insight", "")}

    state["final_report"] = {
        "report_id": f"PRED_{state['cell_id']}_{state['kpi_name']}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
        "generated_at": datetime.utcnow().isoformat(),
        "cell_id": state["cell_id"],
        "vendor": state["vendor"],
        "kpi_name": state["kpi_name"],
        "horizon_hours": state["horizon_hours"],
        "forecast": state.get("forecast_result", {}).get("forecast", []),
        "trend_direction": state.get("forecast_result", {}).get("trend_direction", "stable"),
        "trend_analysis": state.get("trend_analysis", {}),
        "capacity_risk": state.get("capacity_risk", {}),
        "summary": insight_data.get("summary", ""),
        "risk_level": insight_data.get("risk_level", "low"),
        "time_to_action": insight_data.get("time_to_action", "monitor"),
        "recommendations": insight_data.get("recommendations", []),
        "subscriber_impact": insight_data.get("subscriber_impact", ""),
    }
    return state


# ── Graph ──────────────────────────────────────────────────────────────────────

def build_prediction_graph() -> StateGraph:
    builder = StateGraph(PredictionState)

    builder.add_node("forecast",       forecast_node)
    builder.add_node("trend_analysis", trend_analysis_node)
    builder.add_node("capacity_risk",  capacity_risk_node)
    builder.add_node("llm_insight",    llm_insight_node)
    builder.add_node("report",         report_node)

    builder.set_entry_point("forecast")
    builder.add_edge("forecast",       "trend_analysis")
    builder.add_edge("trend_analysis", "capacity_risk")
    builder.add_edge("capacity_risk",  "llm_insight")
    builder.add_edge("llm_insight",    "report")
    builder.add_edge("report",         END)

    return builder.compile()


async def run_prediction(
    cell_id: str,
    vendor: str,
    kpi_name: str,
    horizon_hours: int = 24,
    llm_provider: str = None,
) -> dict:
    """
    Run the full prediction pipeline.
    Returns the final_report dict.
    """
    # Check Redis cache first
    try:
        from db.redis_client import redis_cache
        cached = await redis_cache.get_forecast(cell_id, kpi_name)
        if cached and cached.get("horizon_hours") == horizon_hours:
            logger.info(f"Prediction cache hit: {cell_id}/{kpi_name}")
            return cached
    except Exception:
        pass

    graph = build_prediction_graph()

    initial: PredictionState = {
        "cell_id": cell_id,
        "vendor": vendor,
        "kpi_name": kpi_name,
        "horizon_hours": horizon_hours,
        "llm_provider": llm_provider,
        "forecast_result": None,
        "trend_analysis": None,
        "capacity_risk": None,
        "llm_insight": None,
        "final_report": None,
        "messages": [],
        "error": None,
    }

    final = await graph.ainvoke(initial)
    report = final.get("final_report", {})

    # Cache result for 15 min
    try:
        from db.redis_client import redis_cache
        await redis_cache.set_forecast(cell_id, kpi_name, report)
    except Exception:
        pass

    return report
