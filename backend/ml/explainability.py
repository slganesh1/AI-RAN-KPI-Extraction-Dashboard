"""
Explainability Engine
- SHAP-based feature importance
- Rule contribution (which correlation rule triggered)
- KPI contribution % per anomaly
"""

from __future__ import annotations
import numpy as np
from typing import Optional
import logging

logger = logging.getLogger(__name__)

try:
    import shap
    SHAP_AVAILABLE = True
except ImportError:
    SHAP_AVAILABLE = False
    logger.warning("SHAP not installed — falling back to permutation importance")


class ExplainabilityEngine:
    """
    Provides SHAP-based explanations for model predictions.
    Works with XGBoost, scikit-learn, and IsolationForest models.
    """

    def __init__(self, model=None, feature_names: list[str] = None):
        self.model = model
        self.feature_names = feature_names or []
        self._explainer = None

    def set_model(self, model, feature_names: list[str]):
        self.model = model
        self.feature_names = feature_names
        self._explainer = None  # Reset cached explainer

    def _get_explainer(self, X_background: np.ndarray):
        if self._explainer is not None:
            return self._explainer

        if not SHAP_AVAILABLE:
            return None

        try:
            # XGBoost / tree models → TreeExplainer (fast)
            self._explainer = shap.TreeExplainer(self.model)
        except Exception:
            try:
                # Fallback to KernelExplainer
                background = shap.kmeans(X_background, min(50, len(X_background)))
                self._explainer = shap.KernelExplainer(self.model.predict, background)
            except Exception as e:
                logger.error(f"Could not create SHAP explainer: {e}")
                return None

        return self._explainer

    def explain_prediction(
        self,
        X_instance: np.ndarray,
        X_background: np.ndarray,
        top_n: int = 5,
    ) -> dict:
        """
        Explain a single prediction.

        Returns:
        {
            "feature_importance": [
                {"feature": "prb_trend", "contribution_pct": 34.2, "value": 2.5, "direction": "increases_risk"},
                ...
            ],
            "method": "shap" | "fallback",
        }
        """
        if SHAP_AVAILABLE and self.model is not None:
            return self._shap_explain(X_instance, X_background, top_n)
        else:
            return self._fallback_explain(X_instance, top_n)

    def _shap_explain(self, X_instance, X_background, top_n) -> dict:
        explainer = self._get_explainer(X_background)
        if explainer is None:
            return self._fallback_explain(X_instance, top_n)

        try:
            shap_values = explainer.shap_values(X_instance.reshape(1, -1))

            # Handle multi-output (binary classifiers return list)
            if isinstance(shap_values, list):
                shap_vals = shap_values[1][0]   # positive class
            else:
                shap_vals = shap_values[0]

            abs_vals = np.abs(shap_vals)
            total = abs_vals.sum() + 1e-9

            ranked_idx = np.argsort(abs_vals)[::-1][:top_n]
            features = []
            for i in ranked_idx:
                name = self.feature_names[i] if i < len(self.feature_names) else f"feature_{i}"
                features.append({
                    "feature": name,
                    "shap_value": round(float(shap_vals[i]), 4),
                    "contribution_pct": round(float(abs_vals[i] / total * 100), 1),
                    "value": round(float(X_instance[i]), 4) if i < len(X_instance) else None,
                    "direction": "increases_risk" if shap_vals[i] > 0 else "decreases_risk",
                })

            return {"feature_importance": features, "method": "shap"}

        except Exception as e:
            logger.warning(f"SHAP explain failed (using fallback): {e}")
            return self._fallback_explain(X_instance, top_n)

    def _fallback_explain(self, X_instance: np.ndarray, top_n: int) -> dict:
        """Simple magnitude-based importance when SHAP is unavailable."""
        normalized = np.abs(X_instance) / (np.abs(X_instance).sum() + 1e-9)
        ranked = np.argsort(normalized)[::-1][:top_n]

        features = []
        for i in ranked:
            name = self.feature_names[i] if i < len(self.feature_names) else f"feature_{i}"
            features.append({
                "feature": name,
                "shap_value": None,
                "contribution_pct": round(float(normalized[i] * 100), 1),
                "value": round(float(X_instance[i]), 4),
                "direction": "unknown",
            })

        return {"feature_importance": features, "method": "fallback"}

    def explain_correlation_trigger(
        self,
        rule: dict,
        kpi_values: dict,
    ) -> dict:
        """
        Explain which specific KPIs contributed to a correlation rule trigger.

        Args:
            rule: correlation rule dict (from kpi_mappings.json)
            kpi_values: {kpi_name: current_value}

        Returns:
            {
                "rule_id": ...,
                "rule_name": ...,
                "triggered": True,
                "kpi_contributions": [
                    {"kpi": "sinr_db", "value": 2.1, "threshold": 5, "contribution_pct": 55.0},
                    ...
                ]
            }
        """
        conditions = rule.get("conditions", {})
        contributions = []
        total_deviation = 0.0
        deviations = {}

        for kpi_name, cond in conditions.items():
            value = kpi_values.get(kpi_name)
            if value is None:
                continue

            threshold = cond["value"]
            deviation = abs(value - threshold) / (abs(threshold) + 1e-9)
            deviations[kpi_name] = deviation
            total_deviation += deviation

        for kpi_name, deviation in deviations.items():
            cond = conditions[kpi_name]
            value = kpi_values.get(kpi_name)
            pct = round(deviation / (total_deviation + 1e-9) * 100, 1)
            contributions.append({
                "kpi": kpi_name,
                "value": round(value, 3) if value is not None else None,
                "threshold": cond["value"],
                "operator": cond["operator"],
                "contribution_pct": pct,
                "breach_magnitude": round(deviation, 3),
            })

        contributions.sort(key=lambda x: x["contribution_pct"], reverse=True)

        return {
            "rule_id": rule.get("id"),
            "rule_name": rule.get("name"),
            "severity": rule.get("severity"),
            "kpi_contributions": contributions,
        }

    def batch_explain(
        self,
        X: np.ndarray,
        X_background: np.ndarray,
        top_n: int = 5,
    ) -> list[dict]:
        """Explain multiple predictions."""
        return [
            self.explain_prediction(X[i], X_background, top_n)
            for i in range(len(X))
        ]


# Singleton (model set after training)
explainability_engine = ExplainabilityEngine()
