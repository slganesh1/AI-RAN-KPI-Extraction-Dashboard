"""
RCA (Root Cause Analysis) Agent — LangGraph-based
Flow: Data Fetch → Correlation Check → RCA → Recommendation → Report
Supports both Claude and OpenAI models.
"""

from __future__ import annotations
import json
import logging
from typing import TypedDict, Annotated, Optional
from datetime import datetime

from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


# ── State ─────────────────────────────────────────────────────────────────────

class RCAState(TypedDict):
    cell_id: str
    vendor: str
    kpi_snapshot: dict
    alert: Optional[dict]
    correlation_results: list[dict]
    feature_explanation: Optional[dict]
    rca_analysis: Optional[str]
    recommendations: list[str]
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
            max_tokens=4096,
        )
    elif provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(
            model="gpt-4o",
            api_key=settings.openai_api_key,
            temperature=0.1,
            max_tokens=4096,
        )
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")


# ── System Prompt ─────────────────────────────────────────────────────────────

RCA_SYSTEM_PROMPT = """You are an expert RAN (Radio Access Network) engineer specializing in
multi-vendor network performance analysis. You have deep knowledge of:
- Ericsson, Nokia, and Huawei LTE/5G RAN systems
- KPI analysis: RSRP, SINR, PRB, BLER, HARQ, RLC, HO metrics
- Root cause analysis methodologies
- 3GPP standards and vendor-specific implementations

When analyzing network issues:
1. Be precise and cite specific KPI values and thresholds
2. Identify the root cause chain (not just symptoms)
3. Distinguish between congestion, coverage, interference, and configuration issues
4. Provide actionable recommendations with vendor-specific context
5. Rate confidence in your analysis (High/Medium/Low)

Format your response as structured JSON."""


# ── Agent Nodes ────────────────────────────────────────────────────────────────

def correlation_check_node(state: RCAState) -> RCAState:
    """Run hybrid correlation engine (rules + ML + graph) against the KPI snapshot."""
    from correlation.hybrid_engine import hybrid_engine

    try:
        result = hybrid_engine.evaluate_full(
            kpi_snapshot=state["kpi_snapshot"],
            cell_id=state["cell_id"],
            vendor=state["vendor"],
        )
        state["correlation_results"] = result.alerts

        # Seed the RCA state with graph findings so the LLM node can use them
        if result.graph.primary_root_cause:
            state.setdefault("alert", {})
            if state["alert"] is None:
                state["alert"] = {}
            state["alert"]["graph_root_cause"] = result.graph.primary_root_cause
            state["alert"]["graph_category"] = result.graph.primary_category
            state["alert"]["causal_chain"] = result.graph.causal_paths[0].chain if result.graph.causal_paths else []

        logger.info(
            "Hybrid correlation: %d alerts, graph root_cause=%s, ML anomaly=%s for %s",
            len(result.alerts),
            result.graph.primary_root_cause,
            result.ml.is_anomaly,
            state["cell_id"],
        )
    except Exception as e:
        logger.error(f"Correlation check failed: {e}")
        state["error"] = str(e)
        state["correlation_results"] = []

    return state


def explain_features_node(state: RCAState) -> RCAState:
    """Get SHAP-based feature importance for the anomaly."""
    try:
        from ml.explainability import explainability_engine
        from ml.feature_engineering import feature_engineer
        import pandas as pd

        # Build a single-row DataFrame for feature engineering
        kpis = state["kpi_snapshot"].copy()
        kpis["timestamp"] = datetime.utcnow().isoformat()
        kpis["cell_id"] = state["cell_id"]
        kpis["vendor"] = state["vendor"]

        df = pd.DataFrame([kpis])
        features_df = feature_engineer.engineer(df)

        if not features_df.empty and explainability_engine.model is not None:
            X, feat_cols = feature_engineer.to_feature_matrix(features_df)
            # Use first row (our cell)
            explanation = explainability_engine.explain_prediction(
                X_instance=X[0],
                X_background=X,
                top_n=5,
            )
            state["feature_explanation"] = explanation
        else:
            # Provide rule-based explanation if model not yet trained
            state["feature_explanation"] = {
                "method": "rule_based",
                "feature_importance": _rule_based_importance(state["kpi_snapshot"]),
            }

    except Exception as e:
        logger.error(f"Feature explanation failed: {e}")
        state["feature_explanation"] = {"method": "unavailable", "error": str(e)}

    return state


def rca_llm_node(state: RCAState, llm_provider: str = None) -> RCAState:
    """Use LLM to generate root cause analysis."""
    try:
        llm = get_llm(llm_provider)

        kpi_summary = json.dumps(state["kpi_snapshot"], indent=2)
        correlation_summary = json.dumps(
            [{"rule": r["rule_name"], "severity": r["severity"], "diagnosis": r["diagnosis"]}
             for r in state["correlation_results"]],
            indent=2
        )
        feature_summary = json.dumps(
            state.get("feature_explanation", {}), indent=2
        )

        # Include graph-based RCA context if available
        graph_summary = ""
        if state.get("alert") and state["alert"].get("causal_chain"):
            chain = state["alert"].get("causal_chain", [])
            rc = state["alert"].get("graph_root_cause", "unknown")
            cat = state["alert"].get("graph_category", "UNKNOWN")
            graph_summary = f"""
Causal Graph Analysis:
  Primary root cause KPI: {rc}
  Root cause category: {cat}
  Causal chain: {' → '.join(chain)}
"""

        prompt = f"""Analyze the following RAN cell performance data and provide root cause analysis.

Cell: {state['cell_id']}
Vendor: {state['vendor']}
Timestamp: {datetime.utcnow().isoformat()}

Current KPI Values:
{kpi_summary}

Correlation Rules Triggered (Rule + ML + Graph):
{correlation_summary}

Feature Importance (ML explanation):
{feature_summary}
{graph_summary}

Provide your analysis as JSON with this structure:
{{
  "root_cause": "primary root cause description",
  "root_cause_category": "CONGESTION | COVERAGE | INTERFERENCE | CONFIGURATION | HARDWARE",
  "confidence": "HIGH | MEDIUM | LOW",
  "evidence": ["evidence point 1", "evidence point 2"],
  "impact_assessment": "description of subscriber/service impact",
  "cause_chain": ["Step 1", "Step 2", "Step 3"],
  "kpi_correlation_explanation": "how the KPIs relate to each other in this scenario"
}}"""

        messages = [
            SystemMessage(content=RCA_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ]

        response = llm.invoke(messages)
        content = response.content.strip()

        # Extract JSON from response
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        state["rca_analysis"] = content
        state["messages"] = messages + [AIMessage(content=response.content)]

    except Exception as e:
        logger.error(f"RCA LLM node failed: {e}")
        state["rca_analysis"] = json.dumps({
            "root_cause": "Analysis unavailable",
            "error": str(e),
            "confidence": "LOW",
        })

    return state


def recommendation_node(state: RCAState, llm_provider: str = None) -> RCAState:
    """Generate actionable recommendations from the RCA analysis."""
    try:
        # Collect recommendations from triggered correlation rules first
        rule_recommendations = []
        for rule in state["correlation_results"]:
            rule_recommendations.extend(rule.get("recommendations", []))

        # Enhance with LLM if RCA analysis is available
        if state.get("rca_analysis") and settings.anthropic_api_key:
            llm = get_llm(llm_provider)

            prompt = f"""Based on this RCA for cell {state['cell_id']} ({state['vendor']}):

RCA: {state['rca_analysis']}

Provide exactly 3 prioritized, actionable recommendations. Be concise.

Return ONLY a valid JSON array (no markdown, no extra text):
[
  {{"priority": 1, "action": "specific action to take", "expected_impact": "what improves", "timeframe": "immediate"}},
  {{"priority": 2, "action": "second action", "expected_impact": "what improves", "timeframe": "short-term"}},
  {{"priority": 3, "action": "third action", "expected_impact": "what improves", "timeframe": "long-term"}}
]"""

            response = llm.invoke([HumanMessage(content=prompt)])
            content = response.content.strip()
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()

            state["recommendations"] = json.loads(content)
        else:
            state["recommendations"] = [
                {"priority": i + 1, "action": rec, "timeframe": "short-term"}
                for i, rec in enumerate(rule_recommendations)
            ]

    except Exception as e:
        logger.error(f"Recommendation node failed: {e}")
        state["recommendations"] = rule_recommendations

    return state


def report_node(state: RCAState) -> RCAState:
    """Assemble the final RCA report."""
    try:
        rca_data = {}
        if state.get("rca_analysis"):
            try:
                rca_data = json.loads(state["rca_analysis"])
            except Exception:
                rca_data = {"root_cause": state["rca_analysis"]}

        state["final_report"] = {
            "report_id": f"RCA_{state['cell_id']}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
            "generated_at": datetime.utcnow().isoformat(),
            "cell_id": state["cell_id"],
            "vendor": state["vendor"],
            "kpi_snapshot": state["kpi_snapshot"],
            "correlation_alerts": [
                {
                    "rule": r["rule_name"],
                    "severity": r["severity"],
                    "diagnosis": r["diagnosis"],
                }
                for r in state["correlation_results"]
            ],
            "feature_importance": state.get("feature_explanation", {}).get("feature_importance", []),
            "root_cause": rca_data.get("root_cause", "Unknown"),
            "root_cause_category": rca_data.get("root_cause_category", "UNKNOWN"),
            "confidence": rca_data.get("confidence", "LOW"),
            "evidence": rca_data.get("evidence", []),
            "cause_chain": rca_data.get("cause_chain", []),
            "impact_assessment": rca_data.get("impact_assessment", ""),
            "recommendations": state.get("recommendations", []),
        }

    except Exception as e:
        logger.error(f"Report node failed: {e}")
        state["error"] = str(e)

    return state


# ── Graph Construction ─────────────────────────────────────────────────────────

def build_rca_graph(llm_provider: str = None) -> StateGraph:
    builder = StateGraph(RCAState)

    builder.add_node("correlation_check", correlation_check_node)
    builder.add_node("explain_features", explain_features_node)
    builder.add_node(
        "rca_llm",
        lambda s: rca_llm_node(s, llm_provider=llm_provider)
    )
    builder.add_node(
        "recommendation",
        lambda s: recommendation_node(s, llm_provider=llm_provider)
    )
    builder.add_node("report", report_node)

    builder.set_entry_point("correlation_check")
    builder.add_edge("correlation_check", "explain_features")
    builder.add_edge("explain_features", "rca_llm")
    builder.add_edge("rca_llm", "recommendation")
    builder.add_edge("recommendation", "report")
    builder.add_edge("report", END)

    return builder.compile()


async def run_rca(
    cell_id: str,
    vendor: str,
    kpi_snapshot: dict,
    alert: dict = None,
    llm_provider: str = None,
) -> dict:
    """
    Run the full RCA pipeline for a cell.
    Returns the final report dict.
    """
    graph = build_rca_graph(llm_provider=llm_provider)

    initial_state: RCAState = {
        "cell_id": cell_id,
        "vendor": vendor,
        "kpi_snapshot": kpi_snapshot,
        "alert": alert,
        "correlation_results": [],
        "feature_explanation": None,
        "rca_analysis": None,
        "recommendations": [],
        "final_report": None,
        "messages": [],
        "error": None,
    }

    final_state = await graph.ainvoke(initial_state)
    return final_state.get("final_report", {})


# ── Helpers ────────────────────────────────────────────────────────────────────

def _rule_based_importance(kpi_snapshot: dict) -> list[dict]:
    """Simple threshold-based importance when ML model is unavailable."""
    WEIGHTS = {
        "sinr_db":               ("higher_is_better", 5),
        "prb_utilization_pct":   ("lower_is_better",  80),
        "bler_pct":              ("lower_is_better",  10),
        "rlc_retx_rate_pct":     ("lower_is_better",  1.0),
        "handover_failure_rate": ("lower_is_better",  5),
        "rsrp_dbm":              ("higher_is_better", -110),
        "harq_retx_rate_pct":    ("lower_is_better",  15),
    }

    importance = []
    for kpi, (direction, threshold) in WEIGHTS.items():
        value = kpi_snapshot.get(kpi)
        if value is None:
            continue
        if direction == "lower_is_better":
            deviation = max(0, value - threshold) / (abs(threshold) + 1e-9)
        else:
            deviation = max(0, threshold - value) / (abs(threshold) + 1e-9)
        importance.append({"feature": kpi, "contribution_pct": round(deviation * 100, 1), "value": value})

    total = sum(i["contribution_pct"] for i in importance) or 1
    for i in importance:
        i["contribution_pct"] = round(i["contribution_pct"] / total * 100, 1)

    return sorted(importance, key=lambda x: x["contribution_pct"], reverse=True)[:5]
