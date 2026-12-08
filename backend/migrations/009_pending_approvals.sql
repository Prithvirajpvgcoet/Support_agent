CREATE TABLE IF NOT EXISTS pending_approvals(
  id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL REFERENCES orders(id),
  customer_id TEXT NOT NULL REFERENCES customers(id),
  conversation_id TEXT NOT NULL REFERENCES conversations(id),
  amount NUMERIC NOT NULL,
  reason TEXT NOT NULL,
  rule_results TEXT NOT NULL,
  injection_detected INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
  decided_by TEXT REFERENCES customers(id),
  decided_notes TEXT,
  refund_request_id TEXT REFERENCES refund_requests(id),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  decided_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS pending_approvals_status ON pending_approvals(status, created_at);
CREATE INDEX IF NOT EXISTS pending_approvals_customer ON pending_approvals(customer_id, status, created_at);
PRAGMA user_version=9;
