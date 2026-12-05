ALTER TABLE escalations ADD COLUMN priority TEXT NOT NULL DEFAULT 'normal';
ALTER TABLE escalations ADD COLUMN sla_due_at TIMESTAMP;
ALTER TABLE escalations ADD COLUMN assigned_at TIMESTAMP;
CREATE INDEX IF NOT EXISTS escalations_priority_queue ON escalations(status,priority,sla_due_at,created_at);
CREATE TABLE IF NOT EXISTS notifications(
  id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL REFERENCES customers(id),
  conversation_id TEXT REFERENCES conversations(id),
  kind TEXT NOT NULL,
  subject TEXT NOT NULL,
  content TEXT NOT NULL,
  read_at TIMESTAMP,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS notifications_customer ON notifications(customer_id,read_at,created_at);
INSERT OR IGNORE INTO role_permissions(role,permission) VALUES
  ('support_agent','assign_case'),('support_agent','request_customer_information'),('support_agent','send_customer_response'),
  ('senior_agent','assign_case'),('senior_agent','send_customer_response'),
  ('refund_manager','assign_case'),('refund_manager','send_customer_response'),
  ('administrator','assign_case'),('administrator','send_customer_response');
