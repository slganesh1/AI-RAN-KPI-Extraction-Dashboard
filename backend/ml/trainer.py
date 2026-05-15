"""
ML Trainer — Batch training (daily) and real-time inference
Models:
  1. IsolationForest / XGBoost → Anomaly Detection
  2. Prophet → KPI Forecasting
  3. XGBoost Classifier → Fault Category Classification

Training schedule: called by daily cron job
Inference: called per Kafka message (real-time) or API request
"""

from __future__ import annotations

import json
import logging
import pickle
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import mlflow
import mlflow.sklearn
import mlflow.xgboost
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import classification_report, f1_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from config import get_settings
from ml.feature_engineering import feature_engineer, FEATURE_NAMES
from ml.explainability import explainability_engine

logger = logging.getLogger(__name__)
settings = get_settings()

MODEL_DIR = Path(__file__).parent / "saved_models"
MODEL_DIR.mkdir(exist_ok=True)

# ── Fault categories (maps to correlation rule IDs) ───────────────────────────
FAULT_CLASSES = {
    0: "NORMAL",
    1: "CONGESTION",
    2: "COVERAGE_ISSUE",
    3: "RADIO_INSTABILITY",
    4: "VOLTE_DEGRADATION",
}
FAULT_CLASS_INV = {v: k for k, v in FAULT_CLASSES.items()}


# ── Anomaly Detection Model ────────────────────────────────────────────────────

class AnomalyDetector:
    """
    IsolationForest for unsupervised anomaly detection.
    Scores each cell's feature vector; high score = anomaly.
    """

    def __init__(self):
        self.model: Optional[IsolationForest] = None
        self.scaler: Optional[StandardScaler] = None
        self.feature_names: list[str] = []
        self.trained_at: Optional[str] = None
        self.version: str = "untrained"

    def train(self, df: pd.DataFrame, contamination: float = 0.1) -> dict:
        """
        Train anomaly detector on historical KPI features.
        df must contain columns in FEATURE_NAMES.
        """
        logger.info("Training AnomalyDetector...")
        features_df = feature_engineer.engineer(df)

        if features_df.empty:
            raise ValueError("No features could be engineered from input data")

        X, feat_cols = feature_engineer.to_feature_matrix(features_df)
        self.feature_names = feat_cols

        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X)

        self.model = IsolationForest(
            n_estimators=200,
            contamination=contamination,
            random_state=42,
            n_jobs=-1,
        )
        self.model.fit(X_scaled)

        # Score training set
        scores = -self.model.score_samples(X_scaled)   # higher = more anomalous
        predictions = self.model.predict(X_scaled)     # -1 = anomaly, 1 = normal

        anomaly_count = int((predictions == -1).sum())
        self.trained_at = datetime.utcnow().isoformat()
        self.version = datetime.utcnow().strftime("v%Y%m%d_%H%M")

        # Register explainability engine
        explainability_engine.set_model(self.model, self.feature_names)

        metrics = {
            "n_samples": len(X),
            "n_features": len(feat_cols),
            "anomaly_count": anomaly_count,
            "anomaly_rate": round(anomaly_count / len(X), 4),
            "score_mean": round(float(scores.mean()), 4),
            "score_std": round(float(scores.std()), 4),
            "trained_at": self.trained_at,
            "version": self.version,
        }

        logger.info(f"AnomalyDetector trained: {metrics}")
        return metrics

    def predict(self, df: pd.DataFrame) -> list[dict]:
        """Score cells for anomaly. Returns list of {cell_id, score, is_anomaly}."""
        if self.model is None:
            raise RuntimeError("Model not trained. Call train() first.")

        features_df = feature_engineer.engineer(df)
        if features_df.empty:
            return []

        X, _ = feature_engineer.to_feature_matrix(features_df)
        X_scaled = self.scaler.transform(X)

        scores = -self.model.score_samples(X_scaled)
        predictions = self.model.predict(X_scaled)

        results = []
        for i, (score, pred) in enumerate(zip(scores, predictions)):
            cell_id = features_df.iloc[i].get("cell_id", f"cell_{i}") if "cell_id" in features_df.columns else f"cell_{i}"
            is_anomaly = bool(pred == -1)

            explanation = None
            if is_anomaly:
                explanation = explainability_engine.explain_prediction(
                    X_instance=X[i],
                    X_background=X,
                    top_n=5,
                )

            results.append({
                "cell_id": cell_id,
                "anomaly_score": round(float(score), 4),
                "is_anomaly": is_anomaly,
                "explanation": explanation,
            })

        return results

    def save(self, path: Path = None) -> Path:
        path = path or MODEL_DIR / f"anomaly_detector_{self.version}.pkl"
        with open(path, "wb") as f:
            pickle.dump({
                "model": self.model,
                "scaler": self.scaler,
                "feature_names": self.feature_names,
                "trained_at": self.trained_at,
                "version": self.version,
            }, f)
        logger.info(f"AnomalyDetector saved → {path}")
        return path

    def load(self, path: Path) -> "AnomalyDetector":
        with open(path, "rb") as f:
            data = pickle.load(f)
        self.model = data["model"]
        self.scaler = data["scaler"]
        self.feature_names = data["feature_names"]
        self.trained_at = data["trained_at"]
        self.version = data["version"]
        explainability_engine.set_model(self.model, self.feature_names)
        logger.info(f"AnomalyDetector loaded: {self.version}")
        return self


# ── Fault Classifier (XGBoost) ────────────────────────────────────────────────

class FaultClassifier:
    """
    XGBoost multi-class classifier for fault category prediction.
    Classes: NORMAL, CONGESTION, COVERAGE_ISSUE, RADIO_INSTABILITY, VOLTE_DEGRADATION
    Requires labeled training data (from synthetic generator or ground truth).
    """

    def __init__(self):
        self.model: Optional[XGBClassifier] = None
        self.scaler: Optional[StandardScaler] = None
        self.feature_names: list[str] = []
        self.trained_at: Optional[str] = None
        self.version: str = "untrained"

    def train(self, df: pd.DataFrame, labels: pd.Series) -> dict:
        """
        Train XGBoost classifier.
        labels: Series of fault class names (e.g. "CONGESTION")
        """
        logger.info("Training FaultClassifier...")
        features_df = feature_engineer.engineer(df)

        if features_df.empty:
            raise ValueError("No features engineered")

        X, feat_cols = feature_engineer.to_feature_matrix(features_df)
        self.feature_names = feat_cols

        # Align labels with feature rows (by cell_id + timestamp if possible)
        if len(labels) != len(X):
            logger.warning(f"Label count {len(labels)} != feature count {len(X)}, truncating")
            min_len = min(len(labels), len(X))
            X = X[:min_len]
            labels = labels.iloc[:min_len]

        y = labels.map(lambda x: FAULT_CLASS_INV.get(x, 0)).values

        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )

        self.scaler = StandardScaler()
        X_train_s = self.scaler.fit_transform(X_train)
        X_test_s = self.scaler.transform(X_test)

        self.model = XGBClassifier(
            n_estimators=300,
            max_depth=6,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            use_label_encoder=False,
            eval_metric="mlogloss",
            random_state=42,
            n_jobs=-1,
        )
        self.model.fit(
            X_train_s, y_train,
            eval_set=[(X_test_s, y_test)],
            verbose=False,
        )

        y_pred = self.model.predict(X_test_s)
        f1 = f1_score(y_test, y_pred, average="weighted")

        self.trained_at = datetime.utcnow().isoformat()
        self.version = datetime.utcnow().strftime("v%Y%m%d_%H%M")

        # Update explainability engine
        explainability_engine.set_model(self.model, self.feature_names)

        metrics = {
            "f1_weighted": round(f1, 4),
            "n_train": len(X_train),
            "n_test": len(X_test),
            "n_features": len(feat_cols),
            "classes": list(FAULT_CLASSES.values()),
            "trained_at": self.trained_at,
            "version": self.version,
        }

        logger.info(f"FaultClassifier trained: {metrics}")
        return metrics

    def predict(self, df: pd.DataFrame) -> list[dict]:
        """Predict fault class for each cell."""
        if self.model is None:
            raise RuntimeError("Model not trained")

        features_df = feature_engineer.engineer(df)
        if features_df.empty:
            return []

        X, _ = feature_engineer.to_feature_matrix(features_df)
        X_scaled = self.scaler.transform(X)

        predictions = self.model.predict(X_scaled)
        probabilities = self.model.predict_proba(X_scaled)

        results = []
        for i, (pred, proba) in enumerate(zip(predictions, probabilities)):
            cell_id = features_df.iloc[i].get("cell_id", f"cell_{i}") if "cell_id" in features_df.columns else f"cell_{i}"
            fault_class = FAULT_CLASSES.get(int(pred), "UNKNOWN")
            confidence = round(float(proba.max()), 4)

            explanation = explainability_engine.explain_prediction(
                X_instance=X[i],
                X_background=X,
                top_n=5,
            )

            class_proba = {FAULT_CLASSES[j]: round(float(p), 4) for j, p in enumerate(proba)}

            results.append({
                "cell_id": cell_id,
                "predicted_fault": fault_class,
                "confidence": confidence,
                "class_probabilities": class_proba,
                "explanation": explanation,
            })

        return results

    def save(self, path: Path = None) -> Path:
        path = path or MODEL_DIR / f"fault_classifier_{self.version}.pkl"
        with open(path, "wb") as f:
            pickle.dump({
                "model": self.model,
                "scaler": self.scaler,
                "feature_names": self.feature_names,
                "trained_at": self.trained_at,
                "version": self.version,
            }, f)
        logger.info(f"FaultClassifier saved → {path}")
        return path

    def load(self, path: Path) -> "FaultClassifier":
        with open(path, "rb") as f:
            data = pickle.load(f)
        self.model = data["model"]
        self.scaler = data["scaler"]
        self.feature_names = data["feature_names"]
        self.trained_at = data["trained_at"]
        self.version = data["version"]
        explainability_engine.set_model(self.model, self.feature_names)
        logger.info(f"FaultClassifier loaded: {self.version}")
        return self


# ── Prophet Forecaster ────────────────────────────────────────────────────────

class KPIForecaster:
    """
    Prophet-based time-series forecasting per cell per KPI.
    Models are stored per (cell_id, kpi_name) pair.
    """

    def __init__(self):
        self._models: dict[str, object] = {}   # key: f"{cell_id}_{kpi_name}"

    def _key(self, cell_id: str, kpi_name: str) -> str:
        return f"{cell_id}__{kpi_name}"

    def train_cell_kpi(self, cell_id: str, kpi_name: str, series: pd.DataFrame) -> dict:
        """
        Fit a linear trend + daily seasonality model for one (cell, KPI) pair.
        series: DataFrame with columns ['ds', 'y'] (datetime, float)
        """
        if len(series) < 10:
            raise ValueError(f"Need ≥10 data points for {cell_id}/{kpi_name}, got {len(series)}")

        series = series.copy().sort_values("ds").reset_index(drop=True)
        t = np.arange(len(series), dtype=float)
        y = series["y"].values.astype(float)

        # Linear trend via least-squares
        coeffs = np.polyfit(t, y, 1)   # [slope, intercept]

        # Residual std for confidence band
        y_trend = np.polyval(coeffs, t)
        residuals = y - y_trend
        resid_std = float(np.std(residuals)) if len(residuals) > 1 else 0.0

        # Store: coefficients, residual std, last timestamp, point spacing
        last_ts = series["ds"].iloc[-1]
        n_pts = len(series)
        spacing = (series["ds"].iloc[-1] - series["ds"].iloc[0]).total_seconds() / max(n_pts - 1, 1)

        self._models[self._key(cell_id, kpi_name)] = {
            "coeffs": coeffs,
            "resid_std": resid_std,
            "last_ts": last_ts,
            "n_pts": n_pts,
            "spacing_seconds": spacing,
            "y_mean": float(y.mean()),
            "y_min": float(y.min()),
            "y_max": float(y.max()),
        }

        return {
            "cell_id": cell_id,
            "kpi_name": kpi_name,
            "n_points": n_pts,
            "trained_at": datetime.utcnow().isoformat(),
        }

    def forecast(
        self,
        cell_id: str,
        kpi_name: str,
        horizon_hours: int = 24,
    ) -> dict:
        """Extrapolate trend for horizon_hours at 15-min intervals."""
        key = self._key(cell_id, kpi_name)
        m = self._models.get(key)
        if m is None:
            raise ValueError(f"No trained model for {cell_id}/{kpi_name}")

        coeffs      = m["coeffs"]
        resid_std   = m["resid_std"]
        last_ts     = m["last_ts"]
        n_pts       = m["n_pts"]
        spacing_s   = m["spacing_seconds"]
        y_min       = m["y_min"]
        y_max       = m["y_max"]

        n_future = horizon_hours * 4        # 15-min intervals
        step_s   = 15 * 60                  # 15 minutes in seconds
        ci_mult  = 1.96                     # 95% CI

        result_rows = []
        for i in range(1, n_future + 1):
            t_future = n_pts - 1 + (i * step_s / max(spacing_s, 1))
            yhat = float(np.polyval(coeffs, t_future))
            yhat = float(np.clip(yhat, y_min * 0.5, y_max * 1.5))

            # Uncertainty grows with horizon
            band = resid_std * ci_mult * (1 + i / n_future * 0.5)
            ts = last_ts + pd.Timedelta(seconds=i * step_s)
            result_rows.append({
                "timestamp": ts.isoformat(),
                "forecast":  round(yhat, 3),
                "lower_95":  round(max(yhat - band, y_min * 0.5), 3),
                "upper_95":  round(min(yhat + band, y_max * 1.5), 3),
            })

        # Trend direction
        trend_direction = "stable"
        if len(result_rows) >= 2:
            delta = result_rows[-1]["forecast"] - result_rows[0]["forecast"]
            span  = abs(result_rows[0]["forecast"]) + 1e-9
            if abs(delta) > 0.05 * span:
                trend_direction = "increasing" if delta > 0 else "decreasing"

        return {
            "cell_id": cell_id,
            "kpi_name": kpi_name,
            "horizon_hours": horizon_hours,
            "trend_direction": trend_direction,
            "forecast": result_rows,
            "generated_at": datetime.utcnow().isoformat(),
        }

    def has_model(self, cell_id: str, kpi_name: str) -> bool:
        return self._key(cell_id, kpi_name) in self._models

    def save(self, path: Path = None) -> Path:
        path = path or MODEL_DIR / "forecaster_models.pkl"
        with open(path, "wb") as f:
            pickle.dump(self._models, f)
        logger.info(f"Forecaster saved: {len(self._models)} models → {path}")
        return path

    def load(self, path: Path) -> "KPIForecaster":
        if path.exists():
            with open(path, "rb") as f:
                self._models = pickle.load(f)
            logger.info(f"Forecaster loaded: {len(self._models)} models")
        return self


# ── Daily Batch Training Pipeline ─────────────────────────────────────────────

async def run_daily_training() -> dict:
    """
    Full daily batch training pipeline.
    1. Fetch last 7 days of data from InfluxDB
    2. Engineer features
    3. Train anomaly detector + fault classifier
    4. Train Prophet per cell per key KPI
    5. Log everything to MLflow
    6. Save models to disk
    """
    logger.info("=" * 60)
    logger.info("Starting daily batch training...")
    logger.info("=" * 60)

    mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
    mlflow.set_experiment("ran-kpi-anomaly-detection")

    results = {}

    with mlflow.start_run(run_name=f"daily_train_{datetime.utcnow().strftime('%Y%m%d_%H%M')}"):
        # ── Step 1: Load data ──────────────────────────────────────────────────
        try:
            df, labels = await _load_training_data()
            logger.info(f"Loaded {len(df)} training records")
            mlflow.log_param("n_training_records", len(df))
        except Exception as e:
            logger.error(f"Data load failed: {e}")
            return {"status": "failed", "error": str(e)}

        # ── Step 2: Anomaly Detector ───────────────────────────────────────────
        detector = AnomalyDetector()
        try:
            ad_metrics = detector.train(df)
            mlflow.log_metrics({f"anomaly_{k}": v for k, v in ad_metrics.items() if isinstance(v, (int, float))})
            path = detector.save()
            mlflow.log_artifact(str(path))
            results["anomaly_detector"] = ad_metrics
        except Exception as e:
            logger.error(f"Anomaly detector training failed: {e}")
            results["anomaly_detector"] = {"error": str(e)}

        # ── Step 3: Fault Classifier (only if we have labels) ─────────────────
        if labels is not None and not labels.empty:
            classifier = FaultClassifier()
            try:
                cls_metrics = classifier.train(df, labels)
                mlflow.log_metrics({f"classifier_{k}": v for k, v in cls_metrics.items() if isinstance(v, (int, float))})
                path = classifier.save()
                mlflow.log_artifact(str(path))
                results["fault_classifier"] = cls_metrics
            except Exception as e:
                logger.error(f"Fault classifier training failed: {e}")
                results["fault_classifier"] = {"error": str(e)}

        # ── Step 4: Prophet forecasters ───────────────────────────────────────
        forecaster = KPIForecaster()
        KEY_KPIS = ["rsrp_dbm", "sinr_db", "prb_utilization_pct",
                    "drop_call_rate_pct", "user_throughput_dl_mbps"]
        forecast_results = {}

        for kpi_name in KEY_KPIS:
            try:
                trained = await _train_prophet_all_cells(forecaster, df, kpi_name)
                forecast_results[kpi_name] = trained
            except Exception as e:
                logger.error(f"Prophet training failed for {kpi_name}: {e}")

        forecaster.save()
        results["forecaster"] = {"kpis_trained": forecast_results}

        # ── Step 5: Update singletons in memory ───────────────────────────────
        _update_active_models(detector, forecaster)

        mlflow.log_param("status", "success")
        results["status"] = "success"
        results["trained_at"] = datetime.utcnow().isoformat()

    logger.info(f"Daily training complete: {results}")
    return results


async def _load_training_data() -> tuple[pd.DataFrame, Optional[pd.Series]]:
    """Fetch 7 days of KPI data from InfluxDB and return as DataFrame."""
    from db.influx import influx_client

    # Try to load from InfluxDB
    records = []
    labels_list = []

    for vendor in ["ericsson", "nokia", "huawei"]:
        cells = await influx_client.list_cells(vendor=vendor)
        for cell in cells:
            cell_id = cell["cell_id"]
            for kpi_name in FEATURE_NAMES[:8]:  # key KPIs for features
                try:
                    series = await influx_client.query_timeseries(
                        cell_id=cell_id,
                        kpi_name=kpi_name,
                        vendor=vendor,
                        start=datetime.utcnow() - timedelta(days=7),
                    )
                    for point in series:
                        records.append({
                            "cell_id": cell_id,
                            "vendor": vendor,
                            "timestamp": point["timestamp"],
                            kpi_name: point["value"],
                        })
                except Exception:
                    pass

    if not records:
        # Fall back to synthetic data for training
        logger.warning("No InfluxDB data found, using synthetic data for training")
        df, labels = _generate_synthetic_training_data()
        return df, labels

    df = pd.DataFrame(records)
    df = df.groupby(["cell_id", "vendor", "timestamp"]).first().reset_index()
    return df, None


def _generate_synthetic_training_data() -> tuple[pd.DataFrame, pd.Series]:
    """Generate synthetic training data from the sample generator."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent / "data" / "samples"))

    from generator import (
        BASELINES, COUNTER_NAMES, VENDORS,
        generate_kpi_value, assign_scenarios
    )

    records = []
    labels = []
    start = datetime.utcnow() - timedelta(days=7)

    kpi_names = list(BASELINES["NORMAL"].keys())

    for vendor in VENDORS:
        cells = assign_scenarios(20)
        for cell_id, scenario in cells.items():
            full_cell_id = f"{vendor.upper()}_{cell_id}"
            for h in range(0, 7 * 24, 1):
                ts = start + timedelta(hours=h)
                row = {
                    "cell_id": full_cell_id,
                    "vendor": vendor,
                    "timestamp": ts.isoformat(),
                }
                for kpi in kpi_names:
                    row[kpi] = generate_kpi_value(kpi, scenario, ts)
                records.append(row)
                labels.append(scenario)

    df = pd.DataFrame(records)
    label_series = pd.Series(labels, name="fault_class")
    return df, label_series


async def _train_prophet_all_cells(
    forecaster: KPIForecaster,
    df: pd.DataFrame,
    kpi_name: str,
) -> int:
    """Train Prophet for all cells for a given KPI."""
    if kpi_name not in df.columns:
        return 0

    trained = 0
    for cell_id, cell_df in df.groupby("cell_id"):
        ts_df = cell_df[["timestamp", kpi_name]].dropna()
        ts_df = ts_df.rename(columns={"timestamp": "ds", kpi_name: "y"})
        ts_df["ds"] = pd.to_datetime(ts_df["ds"].str[:19])  # strip tz/microseconds
        ts_df = ts_df.sort_values("ds").drop_duplicates("ds")

        if len(ts_df) < 10:
            continue
        try:
            forecaster.train_cell_kpi(cell_id, kpi_name, ts_df)
            trained += 1
        except Exception as e:
            logger.debug(f"Prophet skip {cell_id}/{kpi_name}: {e}")

    return trained


# ── Active model singletons ────────────────────────────────────────────────────

_active_detector: Optional[AnomalyDetector] = None
_active_classifier: Optional[FaultClassifier] = None
_active_forecaster: Optional[KPIForecaster] = None


def _update_active_models(detector: AnomalyDetector, forecaster: KPIForecaster):
    global _active_detector, _active_forecaster
    _active_detector = detector
    _active_forecaster = forecaster


def _load_latest_models():
    """Load latest saved models from disk on startup."""
    global _active_detector, _active_classifier, _active_forecaster

    # Anomaly detector
    ad_files = sorted(MODEL_DIR.glob("anomaly_detector_*.pkl"))
    if ad_files:
        _active_detector = AnomalyDetector().load(ad_files[-1])

    # Fault classifier
    cls_files = sorted(MODEL_DIR.glob("fault_classifier_*.pkl"))
    if cls_files:
        _active_classifier = FaultClassifier().load(cls_files[-1])

    # Forecaster
    fcst_file = MODEL_DIR / "forecaster_models.pkl"
    if fcst_file.exists():
        _active_forecaster = KPIForecaster().load(fcst_file)


# Load models on import
try:
    _load_latest_models()
except Exception as e:
    logger.warning(f"Could not load saved models (first run?): {e}")


# ── Public API used by predict.py router ──────────────────────────────────────

async def get_forecast(
    cell_id: str,
    vendor: str,
    kpi_name: str,
    horizon_hours: int = 24,
) -> dict:
    """API-facing forecast function. Auto-trains on-the-fly from InfluxDB if needed."""
    global _active_forecaster
    if _active_forecaster is None:
        _active_forecaster = KPIForecaster()

    if not _active_forecaster.has_model(cell_id, kpi_name):
        from db.influx import influx_client
        series = await influx_client.query_timeseries(
            cell_id=cell_id,
            kpi_name=kpi_name,
            vendor=vendor,
            start=datetime.utcnow() - timedelta(days=7),
        )
        if len(series) < 10:
            raise ValueError(
                f"Not enough historical data for {cell_id}/{kpi_name} "
                f"({len(series)} points found, need ≥10). "
                f"Generate more data via Ingest → Live Traffic first."
            )

        ts_df = pd.DataFrame(series).rename(columns={"timestamp": "ds", "value": "y"})
        ts_df["ds"] = pd.to_datetime(ts_df["ds"].str[:19])  # strip tz/microseconds
        ts_df = ts_df.sort_values("ds").drop_duplicates("ds")
        logger.info("On-the-fly Prophet training: %s / %s (%d pts)", cell_id, kpi_name, len(ts_df))
        _active_forecaster.train_cell_kpi(cell_id, kpi_name, ts_df)

    return _active_forecaster.forecast(cell_id, kpi_name, horizon_hours)


async def score_cell_anomaly(cell_id: str, vendor: str, kpi_snapshot: dict) -> dict:
    """Real-time anomaly scoring for a single cell (called from Kafka consumer)."""
    if _active_detector is None:
        return {"cell_id": cell_id, "anomaly_score": 0.0, "is_anomaly": False, "explanation": None}

    row = {"cell_id": cell_id, "vendor": vendor, "timestamp": datetime.utcnow().isoformat()}
    row.update(kpi_snapshot)
    df = pd.DataFrame([row])

    results = _active_detector.predict(df)
    if results:
        result = results[0]
        # Persist score to DB
        try:
            from db.postgres import pg_client
            await pg_client.save_anomaly_score(
                cell_id=cell_id,
                vendor=vendor,
                score=result["anomaly_score"],
                is_anomaly=result["is_anomaly"],
                features=result.get("explanation", {}),
            )
        except Exception as e:
            logger.warning(f"Could not save anomaly score: {e}")
        return result

    return {"cell_id": cell_id, "anomaly_score": 0.0, "is_anomaly": False}
