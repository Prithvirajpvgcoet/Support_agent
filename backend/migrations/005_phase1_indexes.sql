CREATE INDEX IF NOT EXISTS customers_email_lookup ON customers(email);
CREATE INDEX IF NOT EXISTS orders_status_lookup ON orders(customer_id,status,id);
CREATE INDEX IF NOT EXISTS refund_customer_status ON refund_requests(customer_id,status,created_at);
CREATE INDEX IF NOT EXISTS refund_order_history ON refund_requests(order_id,created_at);
CREATE INDEX IF NOT EXISTS conversations_status_updated ON conversations(customer_id,status,updated_at);
CREATE INDEX IF NOT EXISTS escalations_queue ON escalations(status,assigned_staff,created_at);
CREATE INDEX IF NOT EXISTS messages_conversation_time ON messages(conversation_id,created_at,seq);
