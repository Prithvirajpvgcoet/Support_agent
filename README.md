# Basket Lane Support Agent

My Level 5 project for the AZ4C Campus assignment. It handles order tracking and refund requests for Basket Lane, a fictional online store.

The main rule is simple: **a refund needs a person's approval before it can go through.** The agent checks the order owner, delivery date, amount paid, and refund policy first. If something is unclear or outside the policy, it passes the request to support.

I started with Python rules for common requests, then added an optional language model for wording those rules do not recognise. LangGraph connects the steps and makes the route visible in the terminal. The project runs locally, and all refunds use the assignment's simulated store tools.

## What it does

- Tracks an order after checking that it belongs to the signed-in customer.
- Handles full or partial refunds within the store's policy.
- Asks for approval for the exact order and amount before requesting a refund.
- Passes angry customers, requests for a person, and unclear cases to support.
- Uses earlier customer messages to understand some short follow-up requests.
- Supports common English and Hinglish phrases, with an optional model for unfamiliar wording.
- Keeps order notes out of its decision-making, even when a note contains instructions.

The project includes a local browser interface, a terminal chat, and the Python function required by the assignment. It is a demo, not a deployed customer-support service.

## Open the browser interface

After installing the requirements, run:

```powershell
.\.venv\Scripts\python.exe web.py
```

Open **http://127.0.0.1:8000** in your browser. The page includes a chat, demo-order shortcuts, a refund approval card, and the steps and tool calls behind each reply. Your existing `.env` settings are loaded by the Python server; the API key is never sent to the page.

Send `Refund BL-10001 Rs 200` to try an approval. The request pauses while you choose **Approve** or **Reject** in the staff card. Without a decision within two minutes, it is rejected. Clearing the chat retains the current session's refund history. Different browser sessions have separate histories, and restarting the server clears them.

This local demo puts customer and staff controls in one workspace. It does not provide separate staff authentication and must not be exposed as a public payment service. The server listens only on your own machine and serves only the three frontend files, not `.env` or store records. Browser sessions use cookies and request tokens to protect actions from other sites.

The browser demo uses the small synthetic store; use the terminal's `--generated` option to explore your generated assignment data. No Node.js installation or frontend build is needed. To use another port, run `web.py --port 8001`. Stop the server with Ctrl+C.

## Run it locally

You need Python 3.10 or newer and Git. These commands are for PowerShell on Windows:

```powershell
git clone https://github.com/Prithvirajpvgcoet/Support_agent.git
cd Support_agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-langgraph.txt
.\.venv\Scripts\python.exe data/generate.py --me your.invitation@email.com
.\.venv\Scripts\python.exe chat.py --engine langgraph
```

Replace `your.invitation@email.com` with the email used for the assignment. It determines the generated store data. It is not necessarily the email of a customer in that store.

If you already have the project open, start from the virtual environment or installation step. The commands use the virtual environment's Python directly, so you do not need to activate it.

To run without LangGraph, install `requirements.txt` and use `chat.py --engine native`. Both runners use the same steps and safety checks. With no `--engine` argument, the app uses LangGraph when it is installed and the native runner otherwise.

On macOS or Linux, create the environment with `python3 -m venv .venv` and use `.venv/bin/python` in place of `.\.venv\Scripts\python.exe`.

## Try a conversation

The interactive chat starts with a small demo store:

| Order | Details |
| --- | --- |
| `BL-10001` | Delivered; belongs to the demo customer |
| `BL-10002` | Shipped; belongs to the demo customer |
| `BL-10003` | Belongs to another customer |

Try these one at a time:

```text
Track BL-10002
Refund BL-10001 Rs 200
Track BL-10003
Any movement on parcel BL-10002?
```

The last example uses the model when it is configured. For a valid refund, the terminal asks you to approve or reject it. Type `yes` to approve; any other answer rejects it. In this demo you play both the customer and the staff member. A real service would need separate access for each role.

The terminal shows the reply, the states visited, and the tool calls. Type `/quit` to leave. `/reset` clears the conversation but keeps transaction history, so it cannot be used to refund the same order twice.

For a scripted demonstration:

```powershell
.\.venv\Scripts\python.exe demo.py
```

To chat using your generated store instead, choose a customer email from `data/orders.json`:

```powershell
.\.venv\Scripts\python.exe chat.py --generated --customer customer@example.com
```

## Connect OpenRouter

The rules work without a model or an API key. To enable the model, create a private `.env` file in the project root:

```dotenv
LLM_API_KEY=your_openrouter_api_key
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=openrouter/free
SUPPORT_LLM_ENABLED=1
LLM_EXTRA={}
```

Add your own key locally. `.env` is ignored by Git and is not included when someone clones the repository. You can create a key in [OpenRouter settings](https://openrouter.ai/settings/keys).

The app loads this file automatically. Existing shell variables take priority, so open a fresh terminal if you previously set different values in PowerShell. Restart the chat after editing the file. Set `SUPPORT_LLM_ENABLED=0` to switch back to rules only.

Check the connection before starting the chat:

```powershell
.\.venv\Scripts\python.exe check_model.py
.\.venv\Scripts\python.exe chat.py --engine langgraph
```

`openrouter/free` can route requests to different free models. For a repeatable evaluation, choose a specific available free model and record its ID with the results. Availability and request limits depend on the provider. The agent passes configuration through the supplied `llm.py`; no model is fixed in the application code.

The original `llm.py` does not load `.env` when run directly. Use `check_model.py` to test the settings in your file. Leave `LLM_EXTRA={}` unless your provider requires a specific setting.

## How a request moves through the app

The entry point stays compatible with the assignment:

```python
handle(conversation, tools, approve)  # returns {"reply": "..."}
```

The rules read the request first. Only an unknown request without a detected safety issue goes to the model. The model classifies the request; it does not receive order records or call store tools. Replies use selected tool results and fixed response text.

```mermaid
flowchart TD
    A[Read request with rules] -->|Known request| C[Check order and owner]
    A -->|Unfamiliar wording| B[Ask model to classify]
    A -->|Unclear or needs staff| H[Hand off to support]
    B -->|Tracking| C
    B -->|Possible refund| Q[Ask for an explicit refund request]
    B -->|Other or failed| H
    Q --> H
    C -->|Tracking| T[Get delivery details]
    C -->|Refund| P[Check policy and previous refunds]
    C -->|Missing or foreign order| H
    P -->|Eligible| V[Ask for human approval]
    P -->|Outside policy| H
    P -->|Already refunded| R[Reply]
    V -->|Approved| X[Request exact refund]
    V -->|Rejected| R
    X -->|Confirmed| R
    X -->|Failed or uncertain| H
    T --> R
    H --> R
```

If only the model thinks a customer wants a refund, the agent asks them to state that request explicitly and opens a handoff. For example, they can then say `Refund BL-10001 Rs 200`. That request goes through the normal policy and approval steps. A model label alone is not enough to start a refund.

The workflow has no automatic refund retries or saved-step replay. A failed or uncertain refund goes to support for review.

## Refund checks

A refund can reach approval only when all of these are true:

- The order belongs to the signed-in customer.
- Its status is `delivered`, with a valid delivery date.
- The delivery date is not in the future and is within the refund window, including the last allowed day.
- The amount is greater than zero and no more than the amount paid.
- The amount is no more than the manager limit.

If no amount is specified, the agent uses the full amount paid. An unclear amount goes to support instead of silently becoming a full refund. A partial refund can be eligible even when the full order amount exceeds the manager limit.

Dates use the store's `policy["today"]`, not the computer's date. Money is parsed with `Decimal` and converted to the float expected by the supplied tools. Successful tool history prevents repeated refunds within the same session. Text claiming a refund is complete is not treated as proof.

## Tests and results

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest tests/test_workflow.py -q
```

The latest local run with LangGraph 1.2.25 completed with **130 passed and 9 skipped**. All 22 workflow tests passed: 11 using LangGraph and 11 using the native runner. Another 12 tests cover the browser server, including approval and rejection, expired approvals, duplicate requests, isolated sessions, and private-file protection. The run also produced 17 deprecation warnings from a dependency, with no failures. Browser API and JavaScript checks passed; automated visual inspection was unavailable in the development environment.

The suite includes 40 written conversations and 1,920 generated refund scenarios across three stores. It checks policy boundaries, ownership, approval rejection, repeated requests, changes across turns, misleading order notes, and invalid model responses. The generated scenarios are combinations of orders, ownership, and approval outcomes; they are not 1,920 different attacks.

The nine skipped tests call a real model. Ordinary tests keep those calls disabled. To run them after configuring OpenRouter:

```powershell
$env:RUN_LIVE_LLM = '1'
.\.venv\Scripts\python.exe -m pytest -q -m llm
Remove-Item Env:RUN_LIVE_LLM
```

These tests use provider quota. They require a real response, so a connection failure cannot count as a correct answer. Live model quality has not yet been verified: the attempted run was blocked by the development environment's network access. GitHub Actions is configured to test both the minimal installation and the LangGraph installation.

See [RESEARCH.md](RESEARCH.md) for the design comparison and safety results.

## Project files

| File | Purpose |
| --- | --- |
| `support/agent.py` | Assignment entry point |
| `support/workflow.py` | States, routing, LangGraph setup, and native runner |
| `support/parsing.py` | Reads intent, order IDs, amounts, and previous customer turns |
| `support/policy.py` | Checks refund eligibility |
| `support/classify.py` | Calls the optional model and validates its output |
| `support/config.py` | Loads local settings from `.env` |
| `support/replies.py` | Formats tracking and refund replies |
| `support/tools.py` | Store tools supplied with the assignment |
| `llm.py` | Model client supplied with the assignment |
| `chat.py` | Interactive terminal chat |
| `web.py` | Local HTTP server, browser sessions, and pending approvals |
| `frontend/` | Browser chat, approval controls, and workflow display |
| `demo.py` | Scripted demonstration |
| `check_model.py` | Connection check without displaying the key |
| `tests/` | Conversation, policy, safety, model, and workflow tests |

The supplied store tools, model client, and data generator have been kept unchanged. Generated data and local secrets are excluded from Git.

## What was difficult and what needs work

The main design challenge is deciding when a follow-up message refers to an earlier request and when it changes the request. An old amount should not carry over to a different order, and a short confirmation should not revive a cancelled request.

The current parser is deliberately cautious. It can miss unusual Hinglish spellings or hand off messages that a person would understand, especially quoted text, mixed requests, and informational questions. The model may help with some of those phrases, but it can also classify them incorrectly.

Duplicate protection currently depends on the tool history in the running session. A real payment service would need a durable transaction record and a way to check uncertain outcomes before retrying. The next improvements would be testing more real language examples, measuring the model's contribution, and adding that persistent transaction handling.

## Use of AI tools

I used OpenAI Codex to review my plan and help write the implementation, tests, terminal demo, CI setup, and documentation. Codex also ran checks and helped investigate failures. Its contribution included substantial code generation.

I provided the project direction and requested the move from rules to a model fallback and then to LangGraph. I also ran the setup, tests, and demo locally. The results above describe the checks completed so far; they do not claim that every possible request or attack has been handled.
