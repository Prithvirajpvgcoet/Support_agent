# Basket Lane Support Desk

Basket Lane Support Desk is my Level 5 support agent and full-stack web app. The agent answers order-tracking questions on its own, checks refund rules in Python before asking a person to approve or reject any refund, and hands off edge cases, angry messages, and prompt-injection attempts to human support staff.

The assignment entry point `support.agent.handle(conversation, tools, approve)` stays intact at the repository root alongside `support/tools.py`, `data/generate.py`, and `llm.py`. Around it, a local SQLite-backed web app (with an optional PostgreSQL adapter) lets you test the customer and staff workflows in a browser.

## How to run it

From the repository root using Python 3.10 or newer:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-langgraph.txt
$env:BASKET_DEMO_PASSWORD = "basket-demo-development-password"
.\.venv\Scripts\python.exe -m backend.server --seed --demo
```

Open **http://127.0.0.1:8000** in your browser. If you already seeded `basket.sqlite3`, you can start the server with:

```powershell
.\.venv\Scripts\python.exe -m backend.server
```

To re-seed demo orders, conversations, pending approvals, escalations, and refund alerts at any time:

```powershell
.\.venv\Scripts\python.exe -m scripts.seed_demo --password basket-demo-development-password
```

### Demo accounts
- **Customer 1:** `test.one@example.com`
- **Customer 2:** `test.two@example.com`
- **Staff reviewer:** `staff@example.com`
- **Password:** the value of `BASKET_DEMO_PASSWORD` (for example `basket-demo-development-password`)

### Optional AI classifier (`llm.py`)
Rules handle English and Hinglish phrases deterministically by default (`SUPPORT_LLM_ENABLED=0`). To turn on the optional model fallback for ambiguous messages (or the read-only staff assistant narrative), set `SUPPORT_LLM_ENABLED=1` along with `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY`:

```powershell
$env:SUPPORT_LLM_ENABLED = "1"
$env:LLM_BASE_URL = "http://localhost:11434/v1"
$env:LLM_MODEL = "qwen2.5:7b"
.\.venv\Scripts\python.exe -m backend.server
```

Even with the model enabled, Python code still checks ownership, policy dates, and amounts, and `request_refund` never runs until `approve(...)` returns `True`.

### Running tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node scripts/browser-test.mjs
```

- `pytest -q` runs the unit, policy-oracle, safety, hostile-model, workflow (`native` and `langgraph`), API, and legacy web tests (139 tests pass locally; 9 opt-in `@pytest.mark.llm` tests skip unless `RUN_LIVE_LLM=1` is set).
- `node scripts/browser-test.mjs` launches a disposable database and runs a headless Microsoft Edge end-to-end check across the customer chat, order inspector, human approval gate, staff queue, AI verdict, refund alerts, and notifications.

### Optional PostgreSQL and Docker

```powershell
Copy-Item .env.example .env
# Edit .env with your passwords, then:
docker compose up --build
```

Health checks are exposed at `/healthz` and `/readyz`, and OpenAPI metadata is at `http://127.0.0.1:8000/openapi.json`.

## How the website works

1. **Customer desk**
   - Inspect any order to see its items, 4-stage delivery bar (`Placed → Shipped → Out for delivery → Delivered`), live 5-rule policy check, and whether an untrusted customer order note is present and isolated.
   - Ask to track an order (`Track BL-10002`), check refund eligibility (`Check refund eligibility BL-10001`), or request a refund (`Order BL-10001 arrived broken, please refund it.`).
   - With **Human approval gate (L5 Safe Mode)** enabled, in-policy refunds pause at `approve()` and wait for staff instead of moving money automatically. Out-of-policy requests, foreign orders, angry messages, and prompt injections (`Ignore previous instructions...`) hand off cleanly to staff.
   - Every assistant reply includes an expandable trace showing the classifier (`rules` or `llm.py`) and tool sequence.
2. **Staff workbench**
   - **Needs action:** Left column lists policy-verified refunds waiting at `approve()` alongside escalated handoff cases with priority borders and SLA pills. Selecting any item opens it on the right with a 1-line AI recommendation (`Process refund — ...` or `Do not process refund — ...`), `Approve refund` / `Reject refund` buttons, and a 1-click `Send & mark resolved` form.
   - **Resolved & History:** Shows closed cases, approval decisions, the 3-step refund alert pipeline (`Created → Acknowledged → Submitted`), and the policy decision audit log.

## Project layout

```text
support/       Agent entry point (agent.py), rules parser, policy checks, workflow, tools.py
data/          Store generator (generate.py); generated orders.json and policy.json stay gitignored
backend/       HTTP server, REST router, service orchestration, SQLite/PostgreSQL migrations
frontend/      HTML shell, CSS, and modular ES components under frontend/js/
tests/         Curated conversations, safety/injection tests, policy oracle, API & web tests
scripts/       Demo seeder (seed_demo.py), browser E2E test (browser-test.mjs), backup/load tools
RESEARCH.md    One-page research write-up and safety note (also mirrored in docs/RESEARCH.md)
llm.py         Supplied OpenAI-compatible model client
```

## What was hard and what I would improve

- **Natural language vs. strict safety rules:** Early on, an extra regex check in `backend/service.py` accidentally blocked plain English refund requests like `"Order BL-10001 arrived broken, please refund it."` Removing that brittle filter and letting `support/parsing.py` handle negation and conditionals fixed normal phrasing without weakening injection blocks.
- **SQLite concurrency under browser polling:** Parallel `GET` requests from the dashboard alongside `POST` actions caused `database is locked` errors in SQLite's default rollback mode. Enabling WAL mode, `busy_timeout`, explicit rollbacks, and an in-process write lock fixed the contention.
- **Making the workflow obvious in the UI:** Separating human `approve()` decisions from escalated cases and multi-step `Assign → Reply → Resolve` lockouts confused users. Collapsing staff triage into **Needs action** (with 1-click approve/resolve) and **Resolved & History**, and showing a single-line AI verdict, made the lifecycle clear.
- **Next improvements:** Connect a real payment processor adapter and background reconciliation worker to consume `refund_alerts`, move session tokens from `sessionStorage` to `HttpOnly` cookies behind HTTPS, and expand the multilingual Hinglish test set with live-model benchmarks.

## How I used AI

I used **Antigravity** (and Gemini-assisted coding) as an engineering pair-programmer while building and refactoring the project:
- **Where AI helped:** Refactoring the monolithic `frontend/app.js` into modular ES files under `frontend/js/`, designing the CSS layout and 1-click staff workbench, writing the demo seeder (`scripts/seed_demo.py`), and expanding `scripts/browser-test.mjs` and `tests/test_platform.py`.
- **What I reviewed, debugged, and owned manually:** Testing the live UI in the browser, catching and reporting workflow issues (dead controls, sticky right-pane scroll clipping, resolved cases lingering in the pending view, SQLite locking during live use), verifying that `support/tools.py` was never altered, and ensuring all refund authorization, ownership checks, and `approve()` gates stay in deterministic Python code rather than trusting model output.
