-- AI-RAN KPI Dashboard — PostgreSQL Schema

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ── Cells registry ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS cells (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    cell_id     VARCHAR(64) NOT NULL,
    vendor      VARCHAR(20) NOT NULL CHECK (vendor IN ('ericsson', 'nokia', 'huawei')),
    enodeb_id   VARCHAR(64),
    site_name   VARCHAR(128),
    latitude    DOUBLE PRECISION,
    longitude   DOUBLE PRECISION,
    band        VARCHAR(20),
    technology  VARCHAR(10) DEFAULT 'LTE',
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(cell_id, vendor)
);

-- ── Alerts ────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS alerts (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    alert_id        VARCHAR(128) UNIQUE NOT NULL,
    rule_id         VARCHAR(64) NOT NULL,
    rule_name       VARCHAR(128),
    cell_id         VARCHAR(64) NOT NULL,
    vendor          VARCHAR(20) NOT NULL,
    severity        VARCHAR(20) NOT NULL CHECK (severity IN ('critical', 'major', 'minor', 'warning')),
    diagnosis       TEXT,
    recommendations JSONB,
    kpi_values      JSONB,
    matched_conditions JSONB,
    triggered_at    TIMESTAMPTZ NOT NULL,
    acknowledged_at TIMESTAMPTZ,
    acknowledged_by VARCHAR(64),
    resolved_at     TIMESTAMPTZ,
    status          VARCHAR(20) DEFAULT 'active' CHECK (status IN ('active', 'acknowledged', 'resolved')),
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_alerts_cell_id     ON alerts(cell_id);
CREATE INDEX IF NOT EXISTS idx_alerts_severity    ON alerts(severity);
CREATE INDEX IF NOT EXISTS idx_alerts_status      ON alerts(status);
CREATE INDEX IF NOT EXISTS idx_alerts_triggered   ON alerts(triggered_at DESC);

-- ── RCA Reports ───────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS rca_reports (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    report_id           VARCHAR(128) UNIQUE NOT NULL,
    cell_id             VARCHAR(64) NOT NULL,
    vendor              VARCHAR(20) NOT NULL,
    root_cause          TEXT,
    root_cause_category VARCHAR(64),
    confidence          VARCHAR(20),
    evidence            JSONB,
    cause_chain         JSONB,
    impact_assessment   TEXT,
    recommendations     JSONB,
    feature_importance  JSONB,
    kpi_snapshot        JSONB,
    llm_provider        VARCHAR(20),
    generated_at        TIMESTAMPTZ NOT NULL,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_rca_cell_id ON rca_reports(cell_id);
CREATE INDEX IF NOT EXISTS idx_rca_generated ON rca_reports(generated_at DESC);

-- ── Anomaly scores ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS anomaly_scores (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    cell_id     VARCHAR(64) NOT NULL,
    vendor      VARCHAR(20) NOT NULL,
    score       DOUBLE PRECISION NOT NULL,
    is_anomaly  BOOLEAN NOT NULL DEFAULT FALSE,
    features    JSONB,
    model_version VARCHAR(32),
    scored_at   TIMESTAMPTZ NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_anomaly_cell   ON anomaly_scores(cell_id);
CREATE INDEX IF NOT EXISTS idx_anomaly_scored ON anomaly_scores(scored_at DESC);

-- ── ML Model registry ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ml_models (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    model_name      VARCHAR(64) NOT NULL,
    model_type      VARCHAR(32) NOT NULL,  -- 'anomaly_detection' | 'forecast' | 'classification'
    version         VARCHAR(32) NOT NULL,
    mlflow_run_id   VARCHAR(64),
    metrics         JSONB,
    feature_names   JSONB,
    is_active       BOOLEAN DEFAULT FALSE,
    trained_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ── Chat sessions ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS chat_sessions (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id  VARCHAR(64) UNIQUE NOT NULL,
    username    VARCHAR(64) NOT NULL,
    messages    JSONB DEFAULT '[]',
    llm_provider VARCHAR(20),
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

-- ── Seed default admin user reference ────────────────────────────────────────
INSERT INTO cells (cell_id, vendor, site_name, technology)
VALUES
    ('ERICSSON_CELL_001', 'ericsson', 'Site-ERB-001', 'LTE'),
    ('NOKIA_CELL_001',    'nokia',    'Site-NKA-001', 'LTE'),
    ('HUAWEI_CELL_001',   'huawei',   'Site-HWI-001', 'LTE')
ON CONFLICT DO NOTHING;
