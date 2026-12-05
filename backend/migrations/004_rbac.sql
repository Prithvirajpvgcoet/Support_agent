CREATE TABLE IF NOT EXISTS staff_roles(
  staff_id TEXT NOT NULL REFERENCES customers(id),
  role TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(staff_id, role)
);
CREATE TABLE IF NOT EXISTS role_permissions(
  role TEXT NOT NULL,
  permission TEXT NOT NULL,
  PRIMARY KEY(role, permission)
);
CREATE INDEX IF NOT EXISTS staff_roles_lookup ON staff_roles(staff_id);
CREATE INDEX IF NOT EXISTS role_permissions_lookup ON role_permissions(role);

INSERT OR IGNORE INTO role_permissions(role, permission) VALUES
  ('support_agent', 'view_staff_queue'),
  ('support_agent', 'view_operations'),
  ('support_agent', 'use_staff_assistant'),
  ('support_agent', 'resolve_escalation'),
  ('senior_agent', 'view_staff_queue'),
  ('senior_agent', 'view_operations'),
  ('senior_agent', 'use_staff_assistant'),
  ('senior_agent', 'resolve_escalation'),
  ('senior_agent', 'request_customer_information'),
  ('refund_manager', 'view_staff_queue'),
  ('refund_manager', 'view_operations'),
  ('refund_manager', 'use_staff_assistant'),
  ('refund_manager', 'resolve_escalation'),
  ('refund_manager', 'review_refund_override'),
  ('administrator', 'view_staff_queue'),
  ('administrator', 'view_operations'),
  ('administrator', 'use_staff_assistant'),
  ('administrator', 'resolve_escalation'),
  ('administrator', 'manage_staff');

INSERT OR IGNORE INTO staff_roles(staff_id, role)
  SELECT id, 'support_agent' FROM customers WHERE role='staff';

PRAGMA user_version=4;
