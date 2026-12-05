CREATE TABLE IF NOT EXISTS refund_alerts(
  id TEXT PRIMARY KEY,
  refund_request_id TEXT UNIQUE NOT NULL REFERENCES refund_requests(id),
  alert_type TEXT NOT NULL DEFAULT 'refund_approved',
  status TEXT NOT NULL DEFAULT 'created',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  acknowledged_by TEXT REFERENCES customers(id),
  acknowledged_at TIMESTAMP,
  submitted_at TIMESTAMP,
  completed_at TIMESTAMP,
  external_reference TEXT,
  notes TEXT
);
CREATE INDEX IF NOT EXISTS refund_alert_status ON refund_alerts(status, created_at);
INSERT OR IGNORE INTO refund_alerts(id,refund_request_id,alert_type,status,created_at,external_reference,notes)
  SELECT 'legacy-alert-' || request_id,request_id,'refund_approved','legacy_recorded',created_at,reference,
         'Migrated from the local simulated payout ledger.' FROM payouts;
PRAGMA user_version=3;
