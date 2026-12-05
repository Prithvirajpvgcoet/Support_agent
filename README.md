# Basket Lane Support Desk

A local customer support platform with persisted order data, conversation history, automatic policy decisions for eligible simulated refunds, and a staff escalation queue. The browser uses the same database as the API. The assignment entry point `support.agent.handle(conversation, tools, approve)` is still available.

## Project layout

```text
frontend/                  Current website (index.html, app.js, style.css)
backend/                   Application server and database API
  server.py                Local server entry point
  http.py                  Authentication, REST routes, and static assets
  service.py               Conversation and refund orchestration
  database.py              SQLite access and seed data
  migrations/              Versioned schema
support/                   Shared agent, rules, policy, and assignment interface
data/                      Assignment's synthetic store generator
tests/                     Agent, API, and database tests
evals/                     Evaluation runner and report
scripts/                   Browser journey and case-building tools
docs/                      Audit, research, design reference, and prior notes
web.py                     Compatibility launcher and legacy test imports
chat.py                    Terminal demonstration
llm.py                     Supplied model client
```

The `support/`, `data/`, and `llm.py` paths stay at the repository root because the assignment and tests import them directly. The current browser code is entirely under `frontend/`, and its HTTP and persistence code lives under `backend/`.

## Start the website on Windows

From the repository root, using Python 3.10 or newer:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-langgraph.txt
$env:BASKET_DEMO_PASSWORD = 'choose-a-long-demo-password'
.\.venv\Scripts\python.exe -m backend.server --seed
```

Open http://127.0.0.1:8000. Sign in as `test.one@example.com` with the password you chose. The staff account is `staff@example.com` with the same password. Stop the server with Ctrl+C. Restart with `.\.venv\Scripts\python.exe -m backend.server` to retain conversations and refunds. The default database is `basket.sqlite3` in the repository root. Pass `--db path/to/store.sqlite3` to choose another location. `web.py` remains a compatible launcher.

For macOS or Linux, use `python3 -m venv .venv`, `.venv/bin/python`, and the equivalent shell environment variable syntax. The server and frontend share one local address, so there is no separate frontend build or development server.

### PostgreSQL option

Payment-provider access is not required for PostgreSQL. PostgreSQL stores the
application's customers, orders, conversations, refund decisions, refund alerts,
staff investigations, and audit records. The payment authority can consume an
approved alert later.

Install the optional PostgreSQL dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-postgres.txt
```

Set a PostgreSQL connection URL and start the same server:

```powershell
$env:BASKET_DB = 'postgresql://basket_user:password@localhost:5432/basket_lane'
$env:BASKET_DEMO_PASSWORD = 'choose-a-long-demo-password'
.\.venv\Scripts\python.exe -m backend.server --seed
```

The PostgreSQL adapter uses a connection pool and versioned PostgreSQL migration
files. The local SQLite path remains available for demos and tests. The current
refund lifecycle creates a database alert. A payment adapter can be connected to
that alert workflow when payment authority becomes available.

### Container deployment

Copy `.env.example` to `.env`, replace both passwords with secret values, and
start the PostgreSQL-backed application:

```powershell
docker compose up --build
```

The application exposes `/healthz` for process health and `/readyz` for database
readiness. Set `BASKET_ALLOWED_HOSTS` and `BASKET_ALLOWED_ORIGINS` to the public
host and HTTPS origin when deploying behind a reverse proxy. Create a backup
with `python scripts/backup.py`; SQLite backups are copied consistently and
PostgreSQL backups use `pg_dump`. No payment provider is contacted by this
deployment.

## Demonstration

The seed includes 160 generated orders and five guided demo orders. Create a new conversation for each exception because escalated conversations are closed to new messages.

| Action | Expected result |
| --- | --- |
| `Track BL-10002` | Shows the shipped order status |
| `Track my order` in the same conversation | Uses saved context |
| `Check refund eligibility BL-10001` | Checks policy without creating a refund |
| `Refund BL-10001 Rs 200` | Records approval by the policy engine and creates one refund alert; no money moves |
| `Refund status BL-10001` | Returns the stored refund request and alert status |
| Repeat the refund request | Shows the existing status without a second alert |
| `Refund BL-10002` | Escalates an undelivered order |
| `Refund BL-10003` | Denies access to another customer's order |
| `Refund BL-10004` | Escalates an order outside the refund window |
| `Refund BL-10005` | Escalates an over-limit request |
| `Track BL-99999` | Escalates an unknown order |
| `Talk to a human` | Opens a staff escalation |

Refresh the page to verify that history is persisted. Sign in as staff to inspect the queue, rule traces, operations counts, and alert lifecycle. The database tables `refund_requests`, `refund_decisions`, `refund_alerts`, `refund_alert_attempts`, `agent_events`, and `escalations` retain the audit records. The API specification is at http://127.0.0.1:8000/openapi.json.

### Staff AI Assistant

From the staff review desk, select `Open AI case review` on an escalation. The assistant loads the linked customer, order, refund request, policy checks, prior refund records, and conversation history. It presents a case overview, each policy condition, missing or conflicting information, recommended next actions, and a customer response draft. Ask questions such as `Why was this rejected?`, `What should I check before proceeding?`, or `Draft a customer response.` The assistant has read-only investigation access. It cannot approve, reject, or execute a refund. Assistant sessions, reports, messages, and staff actions are stored in `staff_assistant_sessions`, `staff_assistant_messages`, `refund_investigation_reports`, and `staff_actions`.

## API example

```powershell
$login = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/login -ContentType application/json -Body '{"email":"test.one@example.com","password":"choose-a-long-demo-password"}'
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/orders -Headers @{ Authorization = "Bearer $($login.token)" }
```

Customers can access only their own orders, conversations, and refunds. Staff accounts can read the escalation queue and operations data. The database schema enforces foreign keys and unique idempotency keys for refunds and refund alerts. The classifier is an optional fallback for unfamiliar phrasing. Refund decisions use deterministic policy checks. Staff can acknowledge, submit, fail, and retry operational alerts; these actions do not move money.

## Tests and supporting documents

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node scripts/browser-test.mjs
```

The browser test uses Node.js and Microsoft Edge. Set `BASKET_BROWSER` or `BASKET_PYTHON` if their executables are elsewhere. It writes a disposable database under `.test-data/`. The last full suite before this file reorganization passed 134 tests with 9 live-model tests skipped.

Read [the implementation audit](docs/AUDIT.md) and [agent research](docs/RESEARCH.md). The local server uses SQLite and the supplied simulated refund tool. A payment provider, reconciliation, deployment security controls, and PostgreSQL adapter are needed for a production payment service.
