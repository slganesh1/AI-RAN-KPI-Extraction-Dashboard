"""
Feature Engineering Layer
Raw KPIs → ML-ready feature vectors for anomaly detection & prediction.
"""

import math
from typing import Optional
import pandas as pd
import numpy as np


# ── Feature definitions ────────────────────────────────────────────────────────

FEATURE_NAMES = [
    "rolling_avg_rsrp",
    "sinr_variance",
    "prb_trend",
    "ho_failure_rate",
    "time_of_day",
    "bler_rate",
    "harq_retx_count",
    "rlc_retx_rate",
    "cell_load_pct",
    "throughput_p50",
    "sinr_rsrp_ratio",
    "consecutive_degraded_intervals",
]


class FeatureEngineer:
    """
    Transforms a time-series DataFrame of normalized KPIs into
    ML feature vectors.

    Expected input columns (subset):
        timestamp, cell_id, vendor, rsrp_dbm, sinr_db,
        prb_utilization_pct, bler_pct, harq_retx_rate_pct,
        rlc_retx_rate_pct, handover_failure_rate,
        user_throughput_dl_mbps, cell_availability_pct
    """

    ROLLING_WINDOW = 4   # 4 × 15 min = 1h
    TREND_WINDOW   = 8   # 8 × 15 min = 2h

    def __init__(self):
        self.thresholds = {
            "sinr_db":            {"warning": 5,   "critical": 0},
            "rsrp_dbm":           {"warning": -100,"critical": -110},
            "prb_utilization_pct":{"warning": 70,  "critical": 85},
            "bler_pct":           {"warning": 10,  "critical": 20},
        }

    def engineer(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Main entry point. Returns a feature DataFrame indexed by
        (timestamp, cell_id).
        """
        df = df.copy()
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        df = df.sort_values(["cell_id", "timestamp"])

        results = []
        for cell_id, cell_df in df.groupby("cell_id"):
            cell_df = cell_df.set_index("timestamp").sort_index()
            features = self._compute_cell_features(cell_df)
            features["cell_id"] = cell_id
            results.append(features)

        if not results:
            return pd.DataFrame()

        out = pd.concat(results, ignore_index=True)
        return out

    def _compute_cell_features(self, df: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame(index=df.index)

        # 1. Rolling average RSRP (1h window)
        if "rsrp_dbm" in df.columns:
            out["rolling_avg_rsrp"] = (
                df["rsrp_dbm"].rolling(self.ROLLING_WINDOW, min_periods=1).mean()
            )
        else:
            out["rolling_avg_rsrp"] = np.nan

        # 2. SINR variance (instability indicator)
        if "sinr_db" in df.columns:
            out["sinr_variance"] = (
                df["sinr_db"].rolling(self.ROLLING_WINDOW, min_periods=1).var().fillna(0)
            )
        else:
            out["sinr_variance"] = np.nan

        # 3. PRB utilization trend (slope over 2h)
        if "prb_utilization_pct" in df.columns:
            out["prb_trend"] = (
                df["prb_utilization_pct"]
                .rolling(self.TREND_WINDOW, min_periods=2)
                .apply(self._linear_slope, raw=True)
                .fillna(0)
            )
            out["cell_load_pct"] = df["prb_utilization_pct"]
        else:
            out["prb_trend"] = 0
            out["cell_load_pct"] = np.nan

        # 4. HO failure rate (raw)
        out["ho_failure_rate"] = df.get("handover_failure_rate", pd.Series(np.nan, index=df.index))

        # 5. Time of day (cyclic encoding — sine)
        out["time_of_day"] = df.index.hour.map(
            lambda h: math.sin(2 * math.pi * h / 24)
        )

        # 6. BLER rate
        out["bler_rate"] = df.get("bler_pct", pd.Series(np.nan, index=df.index))

        # 7. HARQ retransmission rate
        out["harq_retx_count"] = df.get("harq_retx_rate_pct", pd.Series(np.nan, index=df.index))

        # 8. RLC retransmission rate
        out["rlc_retx_rate"] = df.get("rlc_retx_rate_pct", pd.Series(np.nan, index=df.index))

        # 9. Median throughput (P50 approximation via rolling median)
        if "user_throughput_dl_mbps" in df.columns:
            out["throughput_p50"] = (
                df["user_throughput_dl_mbps"]
                .rolling(self.ROLLING_WINDOW, min_periods=1)
                .median()
            )
        else:
            out["throughput_p50"] = np.nan

        # 10. SINR/RSRP ratio (coverage quality composite)
        if "sinr_db" in df.columns and "rsrp_dbm" in df.columns:
            out["sinr_rsrp_ratio"] = (df["sinr_db"] / (df["rsrp_dbm"].abs() + 1e-6))
        else:
            out["sinr_rsrp_ratio"] = np.nan

        # 11. Consecutive degraded intervals (SINR < warning threshold)
        if "sinr_db" in df.columns:
            degraded = (df["sinr_db"] < self.thresholds["sinr_db"]["warning"]).astype(int)
            # cumulative count reset at each 0
            out["consecutive_degraded_intervals"] = (
                degraded * (degraded.groupby((degraded != degraded.shift()).cumsum()).cumcount() + 1)
            )
        else:
            out["consecutive_degraded_intervals"] = 0

        out.reset_index(inplace=True)
        out.rename(columns={"timestamp": "timestamp"}, inplace=True)
        return out

    @staticmethod
    def _linear_slope(values: np.ndarray) -> float:
        """Return slope of a linear fit (trend indicator)."""
        if len(values) < 2:
            return 0.0
        x = np.arange(len(values))
        try:
            coeffs = np.polyfit(x, values, 1)
            return float(coeffs[0])
        except Exception:
            return 0.0

    def to_feature_matrix(self, df: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
        """
        Return (X, feature_cols) where X is a float32 array with
        NaN filled to column medians.
        """
        feature_cols = [c for c in FEATURE_NAMES if c in df.columns]
        X = df[feature_cols].copy()
        X = X.fillna(X.median())
        return X.values.astype(np.float32), feature_cols


# Singleton
feature_engineer = FeatureEngineer()
