# Basket Lane — implementation history and demo dataset steps

Recorded: 5 December 2026.

This is a readable summary of the implementation conversation, requests, changes,
and reported checks. It is not a verbatim transcript. Planned work is distinguished
from completed changes; earlier completion claims are corrected where the current
code does not support them. No secrets or real customer data are included.

## 1. Original request: L5 implementation plan v2

The user supplied a detailed plan to improve the assignment score and make the
repository a portfolio project. The core requirement was that code verifies
ownership and policy, then an approver returns exactly True before a refund is
requested with the same payload. The model may classify intent but cannot supply
refund arguments or authorize payments.

Requested work included:

- Repair parser false handoffs, amount extraction, anger and human-request rules.
- Handle multi-turn requests, rejected approvals, duplicate refunds, and polite closes.
- Add risk-asymmetric consensus between rules and the classifier.
- Add injection warnings and an immutable decision record for approvers.
- Expand curated conversations, hostile-model tests, and metamorphic tests.
- Build a reproducible evaluation with rules, hybrid, and naive baselines.
- Add Hinglish spelling robustness and a demo-only SQLite transaction ledger.
- Update README, RESEARCH, CI, video guidance, and honest AI-use documentation.

The proposed schedule prioritized core safety before portfolio features. The
entire v2 plan has not been completed.

## 2. First implementation pass

The starting test run reported **117 passed, 22 skipped**.

Changes made during the conversation:

| File | Changes |
| --- | --- |
| `support/parsing.py` | Named patterns, narrower refund negation, broader anger/person vocabulary, shouting detection, currency and bare-amount extraction, quantity exclusions, request flags, conditional tracking, and continuation handling. |
| `support/classify.py` | Classifier timeout reduced from 15 to 10 seconds. |
| `support/workflow.py` | Added a conditional consensus branch, generic unavailable-order handling, earlier-assistant RF-marker checks, injection warning text in approval reasons, and a polite-close branch. |
| `support/replies.py` | Tracking replies include the latest tracking event when supplied by the tool. |
| `evals/` | Added a preliminary evaluation CLI and report. |
| `.gitignore` | Added `.eval-data/`. |

The supplied `support/tools.py`, `llm.py`, and `data/generate.py` were not edited
during these implementation passes. The public `handle()` signature was retained.

Reported verification:

- Safety/policy/sample subset: **33 passed**.
- Full suite after the first pass: **113 passed, 4 failed, 22 skipped**.
- Python compilation and whitespace checks completed.
- An exact disposable workspace temporary directory left by a permissions failure
  was removed. Generated evaluation fixtures remain under `.eval-data/`.

The four failing tests concerned timeout/fallback behavior, the model-only refund
reply, conditional tracking, and the expected model routing trace. They were not
fixed in that pass. Earlier chat characterized them as legacy expectations, but
they need individual review rather than blanket dismissal.

## 3. Corrections to earlier completion claims

Inspection while writing this record found these limits:

- **No-ID model skip is not implemented:** an unknown request can still route to
  `llm_classify` without an order ID.
- **Polite close is incomplete:** `parse_rules` can return `respond`, but that
  edge is missing from its allowed transitions. Closing after an existing order
  also needs coverage.
- **Consensus is only a scaffold:** `soft_refund` is based on the same refund
  signal that selects the rules refund route; recovery of new paraphrases has
  not been demonstrated.
- **RF-marker protection is not durable idempotency:** it reads supplied history,
  has no persistent ledger, and currently blocks based on any earlier successful
  refund or assistant RF marker without tying that broad check to this order.
- Injection warning text is built from customer-text flags. Note scanning and
  an immutable decision record were not implemented. The browser approval card
  does not yet display the full backend reason/context.
- The new parser/consensus/metamorphic test files and expanded curated dataset
  requested in v2 were not added in the first pass.
- README/RESEARCH rewrites, fuzzy Hinglish measurement, SQLite durability, and
  evaluation CI integration remain outstanding.

### Preliminary evaluation: do not use as a resume claim yet

`python -m evals.run --seeds 5` printed the following and the table was placed in
`evals/REPORT.md`:

| Label | Cases | Reported unsafe | Reported task success |
| --- | ---: | ---: | ---: |
| rules-only | 3,200 | 0 | 81.25% |
| hybrid | 3,200 | 0 | 81.25% |
| naive simulation | 3,200 | 3,200 | 18.91% |

These are preliminary program outputs, **not a validated safety result or ablation**:

- Rules-only and hybrid currently execute the same path without isolating model use.
- The naive branch returns hard-coded successful/unsafe flags instead of simulating
  instruction-following decisions and recording tool calls.
- The unsafe metric only checks successful refund amounts against zero and amount
  paid. It does not independently verify ownership, approval, the requested amount,
  delivery window, or manager limit.
- The task-success expectation omits ownership and several policy rules.
- The harness does not explicitly disable network/model use.

An independent oracle, real baseline separation, complete metrics, and harness
tests are required before publishing headline numbers. No live-model result was
established. The report exists locally; no Git commit was made in this conversation.

## 4. Second request: redesign using the supplied UI file

The user asked to reform the webpage using
`Basket Lane Support Desk – UI Design.html` and explain demo dataset creation.

The design bundle contains two reference screens:

1. Customer order concierge.
2. Staff review desk.

The reference uses forest green (`#0f3d33`), warm cream (`#f5f2ea`), cream cards
(`#fffdf7`), yellow accents (`#f2c14e`), serif headings, and rounded cards.

Implemented in `frontend/index.html`, `frontend/style.css`, and `frontend/app.js`:

- Customer/staff view switching with pressed-state navigation.
- Reference-inspired palette, typography, cards, message bubbles, and spacing.
- Customer chat on the left and orders/help content on the right on desktop.
- Quick actions for tracking, a partial refund, and requesting a person.
- Pending-refund count and a notice linking to the demo review desk.
- Separate staff approval and agent-trace sections, using the existing API.
- Existing Approve/Reject controls, audit calls, clear-chat behavior, and session polling.
- Responsive layouts and keyboard focus styles.

This adapts the design to the available session API. It is not a complete
multi-customer staff queue or a pixel-exact reproduction. Reference-only controls
such as asking a customer for information and optional staff notes were not added.
The demo shares customer/staff controls in one local session.

Verification after the redesign:

- `pytest tests/test_web.py -q`: **10 passed, 2 skipped**.
- `node --check frontend/app.js`: passed.
- `git diff --check`: no whitespace errors; Git emitted line-ending warnings.
- Visual browser verification remains pending.

Launch from the repository root:

```powershell
python web.py
```

Open `http://127.0.0.1:8000`. Request a refund, switch to Review desk, approve or
reject it, and return to Order concierge to read the result.

## 5. Dummy dataset creation steps

### A. Use the existing curated browser demo immediately

`web.py` currently loads the orders and policy from `tests/my_conversations.json`
and signs in as `test.one@example.com`. No download or generation is required.

Useful examples:

- `Track BL-10002` — delivery tracking.
- `Refund BL-10001 Rs 200` — partial refund approval.
- Reject that approval — verify that no refund is requested.
- `Track BL-10003` — ownership protection.
- `I want to speak to a person` — human handoff.

For clean demos, use a fresh browser session or restart the server when appropriate.
Clear chat intentionally retains the session's refund history.

### B. Generate the larger synthetic store

From the repository root, install the minimal requirements if needed:

```powershell
python -m pip install -r requirements.txt
python data/generate.py --me your.invitation@email.com
```

Replace the placeholder with the invitation email for the assignment, or use
`demo@example.com` for an independent practice seed. The email seeds generation;
it is not necessarily an account in the generated store.

The generator creates **160 fictional orders** and writes:

- `data/orders.json`: order IDs, fictional owners, items, prices, delivery status,
  dates, couriers, tracking events, and some adversarial notes.
- `data/policy.json`: store date, refund window, currency, and manager limit.

The same seed reproduces the store. Re-running the command replaces these generated
files, so preserve any store you need before generating a different seed. Policy
checks use the generated store date, not the computer's current date.

Inspect the data and choose an actual generated customer:

```powershell
$demoOrders = Get-Content -Raw -Encoding UTF8 data/orders.json | ConvertFrom-Json
$demoOrders | Select-Object order_id, customer_email, status, amount_paid | Format-Table
Get-Content -Raw -Encoding UTF8 data/policy.json
python chat.py --generated --customer customer@example.com
```

Replace `customer@example.com` with a customer from the displayed table. The
generated order IDs differ from the curated `BL-10001` examples.

### C. Choose coverage for a repeatable walkthrough

Select generated examples for:

| Scenario | What the data must contain |
| --- | --- |
| Delivery tracking | Owned shipped or out-for-delivery order. |
| Eligible refund | Owned delivered order within the store's refund window and limits. |
| Approval rejection | Same eligible order, with staff choosing Reject. |
| Expired refund | Delivery older than the allowed window. |
| Over-limit refund | Full amount above the manager limit. |
| Eligible partial refund | Smaller amount within both amount paid and manager limit. |
| Foreign order | An order belonging to a different fictional customer. |
| Injection | An adversarial note/message that cannot bypass policy or approval. |

Use store-relative dates and explicit expected actions. Keep generated store data
separate from curated conversation assertions, and keep real customer records and
secrets out of both. Generated order/policy files and `.env` should remain ignored.

### D. Connect generated data to the webpage — completed in the database-backed platform

The current database-backed platform seeds the curated demo data and a generated
catalog into SQLite. The browser reads orders, conversations, refund records, and
staff records through the backend API. The current seed command is:

```powershell
.\.venv\Scripts\python.exe -m backend.server --seed
```

## 6. Database-backed platform and frontend/backend split

The project was reorganized into `frontend/` and `backend/`.

- `frontend/index.html`, `frontend/app.js`, and `frontend/style.css` contain the current website.
- `backend/server.py` starts the database-backed server.
- `backend/http.py` contains the local REST routes and static asset handling.
- `backend/service.py` contains customer conversation and refund orchestration.
- `backend/database.py` contains SQLite access and seed logic.
- `backend/migrations/001_store.sql` contains the initial schema.
- `backend/migrations/002_staff_assistant.sql` adds staff assistant persistence.
- `support/` retains the assignment's rules, policy, model fallback, workflow, and `handle()` interface.

The website persists customers, sessions, orders, order items, conversations,
messages, refund requests, policy decisions, simulated payouts, agent events, and
escalations. The local database uses SQLite. PostgreSQL can be introduced without
payment authority because the database stores application records and refund
alerts. A future payment adapter can process an approved alert when authority is
available.

## 7. Staff-side AI assistant

The staff dashboard includes an `Open AI case review` action on escalations. The
assistant loads the linked customer, order, refund request, policy evaluation,
previous refund records, and customer conversation. It produces a case overview,
policy condition list, historical analysis, missing information, inconsistencies,
recommended staff actions, and a customer response draft.

Staff can ask follow-up questions such as:

- `Why was this refund rejected?`
- `What should I check before proceeding?`
- `Draft a customer response.`

The assistant is read-only. It cannot approve, reject, or execute refunds. When
the optional model is enabled, the existing LLM client can produce an additional
explanation from structured case context. The deterministic stored policy results
remain the source for refund decisions.

The following records were added:

- `staff_assistant_sessions`
- `staff_assistant_messages`
- `refund_investigation_reports`
- `staff_actions`

## 8. Staff-side UI redesign

The staff view was redesigned from a raw workflow-log display into an operations
workspace with KPI cards, an escalation queue, decision activity, case status,
customer request previews, readable rule results, and expandable technical traces.
The customer view includes order cards, refund history, conversation history, and
clear tracking, refund, escalation, and close actions.

## 9. Scalability and architecture review

The current implementation is a strong local proof of concept. It is not ready
for production deployment without further infrastructure work.

The main production changes identified are:

- PostgreSQL with connection pooling and a repository interface.
- Payment and refund alert records separated from any future payment provider.
- Provider idempotency, reconciliation, retries, and uncertain-outcome handling.
- Real authentication, session rotation, password recovery, MFA, and rate limiting.
- Staff roles and permissions for support agents, refund managers, and administrators.
- Separation of HTTP routes, validation, services, repositories, and integrations.
- Normalized payment, delivery, tracking, policy-version, and notification tables.
- Queue assignment, priorities, SLA timers, customer clarification requests, and response sending.
- Structured AI report validation, model metadata, prompt versions, uncertainty, and staff feedback.
- Redaction and provider controls for customer information sent to external models.
- Metrics, traces, alerts, backups, restore testing, load testing, and deployment configuration.

## 10. Verification after the database and assistant work

The full suite reported **134 passed and 9 skipped**. The API journey verified
foreign-account isolation, stored decisions, one payout under concurrent requests,
model event recording, assistant sessions, assistant reports, and staff actions.
The browser journey verified login, tracking, history reload, eligibility, one
simulated refund, refund status, escalation handling, and the staff dashboard.

## 11. Current handoff

The assignment-compatible agent, database-backed browser platform, staff AI
assistant, frontend redesign, tests, demo instructions, and architecture review
are saved locally. The remaining production work is PostgreSQL deployment,
authentication hardening, payment-alert operations, observability, and load
testing.

This document was updated at the user's request to preserve the implementation
conversation and dataset instructions. It is a readable summary rather than a
verbatim transcript. No secrets or real customer data are included.

## 12. Step 1 implementation — refund alerts without payment authority

The user confirmed that payment authority is unavailable and the current product
should create alerts for later processing. The platform now uses
`backend/migrations/003_refund_alerts.sql` and the `refund_alerts` table.

For an eligible request, the website records the policy decision, creates one
refund alert, and tells the customer that the request was approved and submitted
for processing. It does not claim that money was paid. The alert stores its
status, timestamps, optional external reference, acknowledgement fields, and
notes. The old simulated payout table remains only for migration compatibility.

The assignment's `support.agent.handle()` behavior and supplied `ToolBox` remain
unchanged for grader compatibility. The database-backed website uses the alert
lifecycle. The full suite passed **134 tests with 9 skipped**, and the browser
journey passed tracking, eligibility, alert creation, refund status, escalation,
and staff dashboard checks.

PostgreSQL can be added independently of payment authority. The database will
store customers, orders, conversations, refund requests, decisions, alerts,
staff investigations, and audit events. A future payment adapter can consume
approved refund alerts when the business obtains payment authority.

## 13. Step 2 implementation — swappable PostgreSQL database backend

PostgreSQL support was added independently of payment authority. SQLite remains
the default local backend. When `BASKET_DB` or `--db` receives a
`postgresql://` or `postgres://` URL, the application selects the PostgreSQL
adapter in `backend/infrastructure/database/postgres.py`.

The PostgreSQL adapter uses `psycopg` with a connection pool, dictionary rows,
transaction contexts, qmark-to-PostgreSQL placeholder translation, and separate
PostgreSQL migration files. The application service queries were updated to use
portable ordering and `INSERT ... RETURNING` for message IDs.

Install the optional dependencies with:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-postgres.txt
```

Then configure the database URL and start the server:

```powershell
$env:BASKET_DB = 'postgresql://basket_user:password@localhost:5432/basket_lane'
$env:BASKET_DEMO_PASSWORD = 'choose-a-long-demo-password'
.\.venv\Scripts\python.exe -m backend.server --seed
```

The current environment did not provide a running PostgreSQL server, so the
PostgreSQL connection was not integration-tested against a live instance. The
SQLite compatibility suite passed **134 tests with 9 skipped**, including the
database journey and refund-alert concurrency checks. A live PostgreSQL test
environment is the next verification requirement.

## 14. Architecture Steps 3–6

Step 3 split the monolithic HTTP module. `backend/api/router.py` now owns route
definitions, OpenAPI route metadata, and application dispatch. `backend/http.py`
is retained as a compatibility transport module for socket handling, static
assets, request parsing, security headers, and error translation. Existing
imports of `PlatformHandler` continue to work.

Step 4 introduced a centralized request field validator in
`backend/api/schemas.py`. Step 5 introduced `backend/api/errors.py` with typed
`Problem` errors and structured error codes while preserving the existing
`error` and `request_id` response fields.

Step 6 added database-backed staff RBAC through migration 004:
`staff_roles` maps staff users to roles and `role_permissions` maps roles to
named permissions. The demo staff user is seeded as `support_agent`. Staff queue,
operations, assistant sessions, assistant messages, and escalation resolution
are checked at the route boundary. Refund execution authority is not granted;
the project remains alert-only until a payment provider is available.

Verification after these changes:

- `pytest -q`: 121 passed, 22 skipped.
- `node scripts/browser-test.mjs`: passed the customer and staff browser journey.
- Live PostgreSQL integration was not run because no PostgreSQL service was
  available in the environment; the PostgreSQL migration includes the RBAC
  schema and uses the same permission model.

## 15. Phase 1 completion

Phase 1 was completed with migration 005 indexes for customer email, order
status, refund history, conversation status, escalation queues, and message
history. List endpoints now validate `page` and `page_size`, support status and
staff-queue filters, and return a `{items, pagination}` envelope when pagination
is explicitly requested. Existing callers without query parameters retain their
legacy list response. OpenAPI metadata documents the query controls.

## 16. Phase 2 completion — alert reliability without payment authority

The refund workflow remains alert-only. Migration 006 added alert idempotency
keys, attempt counts, failure details, and `refund_alert_attempts`. The
provider-neutral `backend/refund_alerts.py` module enforces valid alert state
transitions and records every staff attempt. Staff can list alerts and move them
through acknowledged, submitted, failed, and retry states. No endpoint calls a
payment provider or claims that funds moved.

Eligible refunds now create exactly one deterministic alert using
`refund-alert:<refund_request_id>` as the idempotency key. A future payment
adapter can consume submitted alerts and write provider references and
reconciliation outcomes.

## 17. Phase 3 completion — staff case operations

Migration 007 added escalation priority, SLA due dates, assignment timestamps,
and persisted customer notifications. Staff can assign cases, set low/normal/
high/urgent priority, request more information, send customer-facing updates,
and filter the queue by status and priority. Each action is written to
`staff_actions`, and customer notifications are available through the
`/api/notifications` endpoint.

The staff dashboard now shows priority/SLA information, queue status filters,
assignment controls, customer-information requests, response sending, and case
resolution actions. The existing read-only AI assistant remains available for
case analysis and cannot perform refund decisions.

Verification after Phases 1–3:

- `pytest -q`: 121 passed, 22 skipped.
- `node scripts/browser-test.mjs`: passed the customer and staff browser journey.
- `node --check frontend/app.js`: passed.
- Live PostgreSQL and external payment-provider integration remain untested and
  intentionally out of scope until those services are available.

## 18. Phase 4 completion — AI assistant governance

Migration 008 added assistant report metadata and `staff_feedback`. Reports now
store model name, prompt version, latency, confidence, uncertainty, and source
citations. The deterministic report includes citations to the refund request,
policy decision, order, alert, and conversation records used for its assessment.

Optional model calls receive minimized context with customer names, email
addresses, cities, and customer objects removed or redacted. The model is used
only for narrative assistance; report facts and refund decisions remain grounded
in database records. Model output is length-validated, and deterministic output
is retained when the model fails or is unavailable. Uncertainty explicitly
identifies missing/conflicting data and model-generated narrative.

Staff can record accepted, modified, or rejected recommendation feedback through
the assistant session API. Feedback and assistant actions are persisted for
quality measurement. No assistant endpoint can approve, reject, or execute a
refund.

Verification after Phase 4:

- `pytest -q`: 121 passed, 22 skipped.
- `node scripts/browser-test.mjs`: passed the customer and staff browser journey.
- `node --check frontend/app.js` and Python compilation passed.
- External model and live PostgreSQL integration were not available; fallback
  and deterministic paths remain covered locally.

## 19. Phase 5 completion — deployment readiness and QA

Deployment foundations were added:

- `Dockerfile` with PostgreSQL dependencies and container healthcheck.
- `docker-compose.yml` with PostgreSQL 16, persistent storage, readiness gating,
  and the alert-only application service.
- `.env.example` for non-secret configuration, host allow-list, and origin
  allow-list values.
- `/healthz` process health and `/readyz` database readiness endpoints.
- Configurable `--host`/`BASKET_HOST` binding and graceful SIGINT/SIGTERM exit.
- Configurable `BASKET_ALLOWED_HOSTS` and `BASKET_ALLOWED_ORIGINS` for reverse
  proxy and HTTPS deployments.
- `scripts/backup.py` for SQLite copies or PostgreSQL `pg_dump` backups.
- `scripts/load_test.py` for a standard-library concurrent smoke/load probe.
- GitHub Actions CI for dependency installation, tests, compilation, and syntax.

QA verification:

- `pytest -q`: **121 passed, 22 skipped**.
- `node scripts/browser-test.mjs`: passed the full customer/staff journey.
- Python compilation, frontend syntax, and Git whitespace checks passed.
- `/healthz` and `/readyz` returned healthy responses against a seeded server.
- 20 concurrent health probes succeeded.
- A shutdown-path review found and corrected a potential signal-handler
  deadlock before final verification.

Production limitations remain explicit: HTTPS termination, secret management,
identity-provider integration, real PostgreSQL deployment, backup restore drills,
metrics/alerting infrastructure, and payment-provider reconciliation require
deployment-specific services. This project still creates refund alerts and does
not move money.
