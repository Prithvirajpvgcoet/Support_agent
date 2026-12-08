# Basket Lane Support Desk — Complete Setup Guide

## Recommended Docker startup

Prerequisites: Docker Desktop. Run from the repository root.

Set development credentials:

~~~powershell
$env:POSTGRES_PASSWORD = 'basket-local-development-password'
$env:BASKET_DEMO_PASSWORD = 'basket-demo-development-password'
$env:SUPPORT_LLM_ENABLED = '0'
docker compose up -d
docker compose ps
~~~

Open http://127.0.0.1:8000.

Check health:

~~~powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/healthz
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/readyz
~~~

Expected readiness response:

~~~json
{"status":"ok","service":"basket-lane","database":"ready"}
~~~

PostgreSQL runs in Docker and persists data in the basket-postgres volume.

## Demo accounts

The password is the value of BASKET_DEMO_PASSWORD.

Customer:

~~~text
Email: test.one@example.com
Password: basket-demo-development-password
~~~

Staff:

~~~text
Email: staff@example.com
Password: basket-demo-development-password
~~~

These credentials are for local demonstrations only.

## Customer walkthrough

Try these customer messages:

~~~text
Track BL-10002
Check refund eligibility BL-10001
Refund BL-10001 Rs 200
Refund status BL-10001
Refund BL-10002
Refund BL-10003
Refund BL-10004
Refund BL-10005
Talk to a human
~~~

Eligible requests create one policy decision and one refund alert. Repeated requests do not create duplicate alerts. Foreign, expired, undelivered, and over-limit requests escalate. No payment is executed.

## Staff walkthrough

Sign in as staff@example.com. The dashboard supports escalation filtering, priority, SLA dates, assignment, customer information requests, customer replies, resolution, refund alerts, policy activity, and AI investigation.

For a complete case journey, first raise an exception from the customer account (for example, `Refund BL-10002`). On the staff dashboard select **Review case and respond**, read the conversation and policy record, then select **Assign to me**. Use the response form to request missing information or send an update. If information is requested, the customer can answer in the same conversation. When the case has a documented outcome, enter a customer-facing resolution and select **Resolve case**. The customer sees the response in the conversation and a notification in **Support updates**. AI analysis is available from **Ask AI for case analysis** in the case workspace and cannot change the decision.

Open an escalation and select Open AI case review. Try:

~~~text
Why was this refund rejected?
What should I check before proceeding?
Draft a customer response.
Analyse the customer's previous interactions.
~~~

The assistant is read-only and cannot approve, reject, or execute refunds.

## Refund alert lifecycle

~~~text
created -> acknowledged -> submitted
                         -> failed -> created (retry)
                         -> uncertain
~~~

Useful endpoints:

~~~text
GET  /api/refund-alerts
POST /api/refund-alerts/{id}/acknowledge
POST /api/refund-alerts/{id}/submit
POST /api/refund-alerts/{id}/fail
POST /api/refund-alerts/{id}/retry
~~~

## API and OpenAPI

OpenAPI metadata:

~~~text
http://127.0.0.1:8000/openapi.json
~~~

Example:

~~~powershell
$login = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/login -ContentType application/json -Body '{"email":"test.one@example.com","password":"basket-demo-development-password"}'
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/orders -Headers @{ Authorization = "Bearer $($login.token)" }
~~~

## Tests

~~~powershell
python -m pytest -q
node --check frontend/app.js
node scripts/browser-test.mjs
~~~

The current local suite reports 121 passed and 22 skipped live-model tests.

## Local SQLite startup

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-langgraph.txt
$env:BASKET_DEMO_PASSWORD = 'basket-local-development-password'
python -m backend.server --seed
~~~

Open http://127.0.0.1:8000. The default database is basket.sqlite3.

## PostgreSQL outside Docker

~~~powershell
python -m pip install -r requirements-postgres.txt
$env:BASKET_DB = 'postgresql://basket:password@localhost:5432/basket_lane'
$env:BASKET_DEMO_PASSWORD = 'basket-local-development-password'
python -m backend.server --seed
~~~

Migrations apply automatically.

## Migrations

~~~text
001_store.sql                 Core customers, orders, conversations, refunds
002_staff_assistant.sql       Assistant sessions and reports
003_refund_alerts.sql         Alert-only refund lifecycle
004_rbac.sql                  Staff roles and permissions
005_phase1_indexes.sql        Query and queue indexes
006_alert_reliability.sql     Alert attempts and idempotency
007_staff_operations.sql      SLA, assignment, notifications
008_assistant_governance.sql  AI metadata and staff feedback
~~~

## Backups and load testing

~~~powershell
$env:BASKET_DB = 'basket.sqlite3'
$env:BASKET_BACKUP_DIR = 'backups'
python scripts/backup.py
python scripts/load_test.py http://127.0.0.1:8000/healthz 50
~~~

The load test makes read-only health requests.

## Stop and restart

~~~powershell
docker compose down
docker compose up -d
~~~

To delete the local PostgreSQL volume and all persisted history:

~~~powershell
docker compose down -v
~~~

Use the destructive command only when you intentionally want to reset the database.

## Troubleshooting

Missing environment variables:

~~~powershell
$env:POSTGRES_PASSWORD = 'basket-local-development-password'
$env:BASKET_DEMO_PASSWORD = 'basket-demo-development-password'
docker compose up -d
~~~

PostgreSQL:

~~~powershell
docker compose logs postgres
docker compose exec postgres pg_isready -U basket -d basket_lane
~~~

Application logs:

~~~powershell
docker compose logs --tail=100 app
~~~

Port 8000 already in use:

~~~powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen
~~~

Stop the conflicting process or change the Compose mapping from 8000:8000 to 8080:8000, then open http://127.0.0.1:8080.

Port 5432 already in use is normally harmless because PostgreSQL is not published to the host. The app connects to it internally through Docker.

## Production limitations

Before production deployment, add HTTPS, secure cookies, a real identity provider with MFA, secret management, backup restore drills, monitoring, rate limiting, queue workers, and payment-provider reconciliation.

Until payment authority is available, describe the outcome as:

~~~text
Approved by policy and submitted as a refund alert for operational processing.
~~~

Do not describe it as money refunded or payment completed.

