# Basket Lane implementation review

## Findings and changes

| Severity | Finding and customer impact | Change | Remaining work |
| --- | --- | --- | --- |
| High | In-memory sessions and refund history vanished on restart. Customers could lose context and repeated refunds were harder to detect. | Persisted conversations, refund requests, decisions, refund alerts, and sessions. A unique idempotency key and SQLite write transaction serialize competing requests. | Back up the database and add recovery drills before deployment. |
| High | Browser demo showed fixed fixture records and a hardcoded account. Customers could not use their own order history. | Browser reads database rows through authenticated APIs. Registration, ownership filtering, and staff role checks are implemented. | Add verified account ownership, password reset, account lockout, and production identity integration. |
| High | Auto approval needed durable rule evidence. | Saved policy rule results, decision actor, and refund alert reference for each approved refund. | Connect an authorized payment provider and reconciliation worker when payment authority is available. No real money moves in this project. |
| Medium | Mixed conditional requests could route to tracking, creating a misleading reply. | Mixed refund/tracking and conditional refund requests route to support. | Extend the language evaluation corpus and review false escalations. |
| Medium | Model fallback quality was unmeasured. | Saved classifier choice, intent, trace, and selected tool calls per message. | Measure accuracy on a labeled multilingual set and review the escalation rate. |
| Medium | Browser and backend data were disconnected. | Live account, order, conversation, refund, staff, and operations views share the REST API. | Add virtualized rendering and load-test pagination for very large stores. |
| Medium | Existing model classification timeout differed from its tests. | Set the requested 15-second timeout and verified the grader suite. | Add provider telemetry and alerting. |

## Customer journey and response quality

The tested journey starts with login, tracks an order, checks eligibility without requesting money, approves one eligible refund and creates an alert, reloads history, checks status, and escalates exceptions. The support queue includes the conversation and workflow trace. The operations view counts refund alerts, escalations, and handled messages.

The agent still has a narrow classifier role. Rules recognize common English and Hinglish phrases. Unfamiliar wording relies on the configured model and may escalate if the provider fails. Eligibility and refund status replies use stored records. A wider labeled conversation set and usability testing would show where customers need clearer prompts or lower escalation friction.

## Operational limits

This is a local demonstration, not a deployed payment service. SQLite is the default database and PostgreSQL is supported through the optional pooled adapter. The OpenAPI JSON describes the routes, but no interactive Swagger UI is bundled. Tokens live in session storage, the server binds to loopback, and origin checks reject cross-origin POST requests. Production rollout requires HTTPS, deployment configuration, secret management, payment reconciliation, backups, monitoring, and a real identity provider. The current seed policy date is intentionally fixed, so generated eligibility does not track wall-clock time.

## Verification

The full suite reported 134 passed and 9 skipped. The API journey test passed against a temporary SQLite database and verified one refund alert under four concurrent requests, foreign account isolation, stored decisions, model event recording, and staff queue. The headless Edge journey passed tracking, eligibility, alert creation, history reload, refund status, exception escalation, and the staff dashboard.
