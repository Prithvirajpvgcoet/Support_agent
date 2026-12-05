ALTER TABLE refund_investigation_reports ADD COLUMN IF NOT EXISTS model_name TEXT NOT NULL DEFAULT 'deterministic-policy-context';
ALTER TABLE refund_investigation_reports ADD COLUMN IF NOT EXISTS prompt_version TEXT NOT NULL DEFAULT 'staff-refund-v1';
ALTER TABLE refund_investigation_reports ADD COLUMN IF NOT EXISTS latency_ms INTEGER NOT NULL DEFAULT 0;
ALTER TABLE refund_investigation_reports ADD COLUMN IF NOT EXISTS confidence REAL NOT NULL DEFAULT 1.0;
ALTER TABLE refund_investigation_reports ADD COLUMN IF NOT EXISTS uncertainty TEXT NOT NULL DEFAULT '[]';
ALTER TABLE refund_investigation_reports ADD COLUMN IF NOT EXISTS citations TEXT NOT NULL DEFAULT '[]';
CREATE TABLE IF NOT EXISTS staff_feedback(
  id TEXT PRIMARY KEY,
  staff_id TEXT NOT NULL REFERENCES customers(id),
  session_id TEXT NOT NULL REFERENCES staff_assistant_sessions(id),
  report_id TEXT REFERENCES refund_investigation_reports(id),
  outcome TEXT NOT NULL CHECK(outcome IN ('accepted','modified','rejected')),
  notes TEXT,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS staff_feedback_session ON staff_feedback(session_id,created_at);
