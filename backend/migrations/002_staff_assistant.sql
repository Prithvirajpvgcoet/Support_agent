CREATE TABLE IF NOT EXISTS staff_assistant_sessions(
  id TEXT PRIMARY KEY,
  staff_id TEXT NOT NULL REFERENCES customers(id),
  escalation_id TEXT REFERENCES escalations(id),
  refund_request_id TEXT REFERENCES refund_requests(id),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS assistant_sessions_staff ON staff_assistant_sessions(staff_id, updated_at);
CREATE TABLE IF NOT EXISTS staff_assistant_messages(
  id INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES staff_assistant_sessions(id),
  role TEXT NOT NULL CHECK(role IN ('staff','assistant')),
  content TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS assistant_messages_session ON staff_assistant_messages(session_id, id);
CREATE TABLE IF NOT EXISTS refund_investigation_reports(
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES staff_assistant_sessions(id),
  refund_request_id TEXT REFERENCES refund_requests(id),
  report TEXT NOT NULL,
  source TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS investigation_reports_request ON refund_investigation_reports(refund_request_id, created_at);
CREATE TABLE IF NOT EXISTS staff_actions(
  id TEXT PRIMARY KEY,
  staff_id TEXT NOT NULL REFERENCES customers(id),
  session_id TEXT REFERENCES staff_assistant_sessions(id),
  escalation_id TEXT REFERENCES escalations(id),
  action TEXT NOT NULL,
  reason TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
PRAGMA user_version=2;
