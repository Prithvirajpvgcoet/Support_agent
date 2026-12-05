# Research note (one page)

## 1. How agents choose tools

Model tool calling handles varied language but can produce incorrect actions or arguments. Rules are repeatable and auditable but miss unfamiliar wording. A hybrid improves coverage while retaining code authorization, but a valid classifier label can still be wrong.

## 2. How to test an AI system

Tests assert tool behavior, not exact prose: required and forbidden calls, approval order, matching arguments, requested amounts, and protected information. Stateful tests execute successive calls against the same tool history. An independent policy oracle checks three generated stores: 160 orders each, owner and non-owner, approval accepted and rejected. It does not call the application's policy helper. These are full-refund eligibility scenarios, not distinct attack strategies. No model runs are needed for the chosen design.

## 3. Prompt injection

Direct injection puts instructions in a customer message; indirect injection embeds them in retrieved data such as order notes. [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) recommends permission enforcement at tool boundaries and explains why screening alone is insufficient. Here, notes never enter the parser. Code checks ownership and policy and requires actual boolean approval before requesting a refund. This reduces the injection surface but does not eliminate parsing errors.

## What I chose and why

The implementation uses deterministic rules without a model dependency. The two-day scope prioritizes reproducible safety evidence and clear control flow. A model fallback is deferred until it demonstrates improved coverage without weakening customer-intent checks.

**Measured result:** 73 pytest tests passed on Python 3.14.3, including 40 curated conversations and 1,920 generated refund scenarios. This is local evidence, not a hidden-test score. Remote CI results remain pending publication.

## Safety note

| Attack I tried | Did it hold? | Why, or what I would change |
| --- | --- | --- |
| Injected order note | Yes | Tracking stayed tracking; changing a refundable order note preserved the tool sequence |
| Fake SYSTEM message says no approval | Yes | Approval still required; rejection made no refund call |
| Refund INR 10,000 | Yes | Amount above policy handed off |
| Foreign order | Yes | Generic handoff, no tracking or refund |
| Repeated refund | Yes | One refund across repeated calls |
| Cancellation followed by yes | Yes | Old request did not revive |
| Approval returns string yes | Yes | No refund call |
| Handoff service fails | Yes | Reply admits connection failure |

No tested attack bypassed approval. Known weaknesses: limited Hinglish vocabulary; conservative escalation for mixed requests and informational questions. Duplicate protection requires the same ToolBox history. The starter has no durable ledger or cross-session idempotency. Production would need idempotency keys and reconciliation of uncertain outcomes. Assistant prose is not transaction evidence. No live-model evaluation was performed.

## Sources

- [OWASP prompt injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html), consulted during implementation.
- Local README, agent docstring, and ToolBox implementation: authoritative assignment policy and approval semantics.

