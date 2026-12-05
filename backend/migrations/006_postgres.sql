ALTER TABLE refund_alerts ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE refund_alerts ADD COLUMN IF NOT EXISTS attempt_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE refund_alerts ADD COLUMN IF NOT EXISTS last_error TEXT;
UPDATE refund_alerts SET idempotency_key='refund-alert:' || refund_request_id WHERE idempotency_key IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS refund_alert_idempotency ON refund_alerts(idempotency_key);
CREATE TABLE IF NOT EXISTS refund_alert_attempts(
  id TEXT PRIMARY KEY,
  alert_id TEXT NOT NULL REFERENCES refund_alerts(id),
  idempotency_key TEXT NOT NULL,
  outcome TEXT NOT NULL,
  external_reference TEXT,
  error TEXT,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS refund_alert_attempt_history ON refund_alert_attempts(alert_id,created_at);
