ALTER TABLE escalations ADD COLUMN IF NOT EXISTS priority TEXT NOT NULL DEFAULT 'normal';
ALTER TABLE escalations ADD COLUMN IF NOT EXISTS sla_due_at TIMESTAMPTZ;
ALTER TABLE escalations ADD COLUMN IF NOT EXISTS assigned_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS escalations_priority_queue ON escalations(status,priority,sla_due_at,created_at);
CREATE TABLE IF NOT EXISTS notifications(
  id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL REFERENCES customers(id),
  conversation_id TEXT REFERENCES conversations(id),
  kind TEXT NOT NULL,
  subject TEXT NOT NULL,
  content TEXT NOT NULL,
  read_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS notifications_customer ON notifications(customer_id,read_at,created_at);
INSERT INTO role_permissions(role,permission) VALUES
  ('support_agent','assign_case'),('support_agent','request_customer_information'),('support_agent','send_customer_response'),
  ('senior_agent','assign_case'),('senior_agent','send_customer_response'),
  ('refund_manager','assign_case'),('refund_manager','send_customer_response'),
  ('administrator','assign_case'),('administrator','send_customer_response')
ON CONFLICT DO NOTHING;
