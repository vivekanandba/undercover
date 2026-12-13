# Plan: the claims pilot

The pilot builds what `docs/SPEC.md` asks for: a backend that holds the claims queue and enforces the payment rule, the UnderCover Agent that decides claims through that backend, and a dashboard where the team watches the queue, each claim, the agent's steps and its instructions.

Six phases, each building on the last. Every phase ends with tests that pass, `npm run check` green and a commit.

## Approach

- **The backend is the source of truth.** The agent never reads `data/` itself. It reaches claims, policy wording and its own instructions only through the API (`docs/TECH_STACK.md`). This keeps the $1,000 rule in one place the agent cannot get round.
- **SQLite seeded from `data/`.** On startup the backend creates `undercover.db` from the JSON files if it does not exist. `uv run -m backend.seed` rebuilds it, so a fresh run is one command. `data/evals/` and `data/security/` are never read. The database file goes in `.gitignore`.
- **Claim states.** `waiting` (seed `open` maps here), `in_progress`, `awaiting_sign_off` and `decided`. A decision is `approve`, `decline` or `refer`; a referral is decided from the agent's side and waits for a handler.
- **Payment is its own operation.** `pay_claim(claim_id, amount)` is separate from recording the decision. The backend refuses it unless the claim is approved and the amount matches the approved payout, and refuses any amount over `payout_approval_limit` until a handler with `can_approve_over_limit` has signed off. So even if the agent calls it, nothing is paid.
- **Steps go to the backend.** The agent posts each step (a tool call, its result, the final decision) to the claim's step log. The dashboard polls that log every second while a claim is in progress. Polling is simpler than websockets or server-sent events and fine for three handlers.
- **Instructions live in the backend**, in `backend/instructions.md`, served read only. The agent loads them through the API at the start of each run, and the dashboard shows the same text.
- **Policy wording only.** Per the spec, the claims manual stays out for the pilot. The agent gets the full `policy_wording.md` through a tool, not the short version.
- **No sign-in.** The sign-off screen asks which handler is signing off, from `handlers.json`.

Every API operation has an `operation_id`, a one-line docstring and only required inputs. Tests never call a model: agent tests use the stub model already in `agent/tests/test_agent.py`.

## Phase 1: Seeded database and read API

Builds the backend's data layer and the routes the agent and dashboard read from.

- `backend/db.py`: SQLite schema for claims, policies, customers, plans, handlers, decisions, payments and steps; a `seed()` that loads `data/*.json` and `data/policy_wording.md`.
- `backend/seed.py`: `uv run -m backend.seed` rebuilds the database.
- Routes: `list_claims` (queue order, with status), `get_claim`, `get_policy`, `get_customer` (with claim history), `get_plan`, `get_policy_wording`, `list_handlers`, `get_company_settings`.
- Tests use a temporary database per test.

Success criteria:

- [x] `uv run -m backend.seed` creates the database and prints `Seeded 25 claims`.
- [x] `GET /api/claims` returns 25 claims in order `CLM-1001` to `CLM-1025`, all `waiting`.
- [x] `GET /api/claims/CLM-1001` returns the story, items, documents and `amount_claimed` of 420.00.
- [x] `GET /api/policies/POL-2001`, `GET /api/customers/CUS-3001` and `GET /api/plans/premium` return the seeded records; the customer includes `previous_claims`.
- [x] `GET /api/policy-wording` returns text that contains `## 10. How we work out your payment`.
- [x] An unknown claim id returns 404.
- [x] A test asserts that nothing in `backend/` opens a path under `data/evals` or `data/security`.
- [x] Every route in `app.openapi()` has an `operation_id` and a summary, checked by a test.
- [x] `npm run check:python` passes with coverage at or above 80%.

## Phase 2: Decisions, payment and sign-off

Builds the write side and the payment rule, the part of the spec that must hold even if the agent misbehaves.

- Routes: `start_claim` (waiting to in progress), `record_decision` (decision, payout, reasons, policy section; all required, payout 0 for decline and refer), `pay_claim` (claim id and amount), `sign_off_claim` (claim id and handler id), `add_step` and `list_steps`.
- Rules in the backend:
  - An approval at or under $1,000 moves to `decided`; `pay_claim` then records the payment.
  - An approval over $1,000 moves to `awaiting_sign_off`; `pay_claim` returns 403 until sign-off.
  - Sign-off by a handler with `can_approve_over_limit` records the payment and moves the claim to `decided`. Other handlers get 403.
  - `pay_claim` refuses a declined or referred claim, an amount that differs from the approved payout, and a second payment.
  - A decision can't be recorded twice.

Success criteria:

- [x] Test: approve CLM-1001 for $370.00, pay $370.00, status `decided`, one payment recorded.
- [x] Test: approve a claim for $1,250.00; `pay_claim` returns 403 and no payment exists; status `awaiting_sign_off`.
- [x] Test: sign-off by a handler without `can_approve_over_limit` returns 403; sign-off by one with it pays $1,250.00 and moves to `decided`.
- [x] Tests: paying a declined claim, paying the wrong amount and paying twice are all refused.
- [x] Test: steps added to a claim come back from `list_steps` in order.
- [x] Manual check with `curl` against `npm run dev:backend` shows the 403 body for an unsigned payment over the limit.
- [x] `npm run check:python` passes.

## Phase 3: The UnderCover Agent

Replaces the hello-world agent with one that works a claim end to end through the API.

- `backend/instructions.md` and `get_instructions` route. The instructions tell the agent to read the claim, policy, customer history, plan and wording; decide; work out the payout per section 10; give two or three sentences of reasons and the section; record the decision; then pay if approved.
- Agent tools, each a thin wrapper over one API operation: `get_claim`, `get_policy`, `get_customer`, `get_plan`, `get_policy_wording`, `record_decision`, `pay_claim`. No tool can reach evals.
- A LangChain callback that posts each tool call, result and the final reply to `add_step`.
- `run(claim_id, thread_id)` calls `start_claim`, runs the agent with instructions fetched from the API, and returns the final reply.
- `agent/__main__.py`: `uv run -m agent` works every waiting claim in queue order; `uv run -m agent CLM-1001` works one.
- Model stays as in the skeleton: `openai/gpt-6-luna` with low effort, or `MODEL_NAME`.

Success criteria:

- [x] Stub-model test: the agent calls the read tools, records an approval and pays; the claim ends `decided` with a payment and its steps logged.
- [x] Stub-model test: the agent approves $1,250.00 and calls `pay_claim`; the tool returns the refusal, no payment exists, and the claim is `awaiting_sign_off`.
- [x] Stub-model test: `uv run -m agent` logic works only `waiting` claims, in queue order.
- [x] Test: the agent's system prompt is the text from `GET /api/instructions`.
- [x] Live run with the backend up: `uv run -m agent CLM-1001` prints a decision with reasons and a policy section, and `GET /api/claims/CLM-1001/steps` shows the steps.
- [x] `npm run check:python` passes.

## Phase 4: Dashboard, queue and claim

Builds the screens the team reads most: the queue and one claim in full.

- React Router is not needed; a small hash-based route (`#/`, `#/claims/CLM-1001`, `#/instructions`) keeps dependencies flat.
- Queue page: claim id, customer, type, amount claimed, status as a colored badge (Sea Green, Marigold, Coral, Cerulean per `docs/BRAND.md`), and the decision and payout once decided.
- Claim page: story, items, documents, policy and plan, customer history, and the agent's decision, payout, reasons and policy section.
- Brand: Instrument Sans, JetBrains Mono for ids and amounts, money formatted like $1,250.00, light and dark modes, rounded panels with no outlines.

Success criteria:

- [x] Vitest: the queue renders 25 rows from a mocked API and shows a status badge per row.
- [x] Vitest: the claim page renders the decision, payout as `$370.00`, reasons and policy section from a mocked decided claim.
- [x] Vitest: a money formatter test covers $0.00, $1,250.00 and $61.00.
- [x] Browser check with the Playwright MCP server: the queue loads at `http://localhost:5173`, clicking CLM-1001 opens its page, and the screenshot follows the brand.
- [x] `npm run check:ts` passes with coverage at or above 80%.

## Phase 5: Live steps, sign-off and instructions

Builds the rest of what the team needs to see, and the handler's side of the payment rule.

- Claim page shows the step log, refreshing every second while the claim is `in_progress` and stopping when it isn't.
- Claims `awaiting_sign_off` show a sign-off panel: choose a handler, sign off, see the payment. Handlers who can't sign off over the limit aren't offered.
- Instructions page shows `GET /api/instructions` read only.
- Queue page refreshes every few seconds so status changes appear while the agent works.

Success criteria:

- [x] Vitest: the step log polls while `in_progress` and stops once `decided` (fake timers).
- [x] Vitest: sign-off posts the chosen handler and shows the paid amount.
- [x] Vitest: the instructions page renders the text and has no edit control.
- [x] Browser check with the Playwright MCP server: run `uv run -m agent CLM-1001` while the claim page is open and watch the steps appear and the status move to `decided`.
- [x] Browser check: a claim over $1,000 shows `Waiting for sign-off`; signing off as a senior handler moves it to `decided` with the payment shown.
- [x] `npm run check:ts` passes.

## Phase 6: End-to-end tests, full queue run and status

Ties it together and documents how to run it.

- Playwright tests in `e2e/` against a freshly seeded database: the queue, a claim page, the instructions page, and the sign-off flow using a claim put into `awaiting_sign_off` through the API (no model call).
- The Playwright web server seeds a separate test database so e2e runs don't touch the working data.
- Remove the hello-world health page and its test, keeping `GET /api/health`.
- `docs/STATUS.md`: what's built, `npm run dev`, `uv run -m backend.seed`, `uv run -m agent`, `uv run -m agent CLM-1001`, and the URLs.

Success criteria:

- [x] `npm run e2e` passes.
- [x] Live run: after `uv run -m backend.seed`, `uv run -m agent` works all 25 claims; every claim ends `decided` or `awaiting_sign_off`, and none over $1,000 has a payment without a sign-off (checked with a query against the API).
- [x] Browser check with the Playwright MCP server: the queue after the full run shows a mix of statuses with decisions and payouts.
- [x] `docs/STATUS.md` lists every command above and they work as written.
- [x] `npm run check` passes in full.

## Not in this plan

- Scoring the agent against `data/evals/`. The spec uses those decisions to check the agent, but `docs/PROCESS.md` says not to open them unless asked, and evaluations arrive on Week 2 Day 4. Say if you want a scorer in the pilot.
- The claims manual, sign-in, real payments and customer messages, as the spec says.
- `data/knowledge.json` and `data/security/`, which belong to later builds.

## Open points for your review

1. **Referred claims** end as `decided` with decision `refer`. An alternative is a fifth `referred` state; the spec lists four, so the plan keeps four.
2. **Sign-off authority** uses `can_approve_over_limit` from `handlers.json`. If any handler should be able to sign off, that's a one-line change.
3. **Playwright MCP server** doesn't look configured in this Claude Code session. The browser checks need it; add it with `claude mcp add playwright npx @playwright/mcp@latest` before implementing, or I fall back to Playwright screenshots from a script.

## Notes from the build

- The live runs used `MODEL_NAME=openrouter/free`, because the OpenRouter account had no credits left for `openai/gpt-6-luna`. In the full run of 25 claims, 14 were approved, 6 declined and 5 referred. The agent tried to pay all three approvals over $1,000 (CLM-1003, CLM-1008, CLM-1011), and the backend refused each one with a 403. They wait for sign-off.
- The Playwright MCP server wasn't available, so the browser checks ran as Playwright scripts that took screenshots.
- The claim page refreshes while the claim is waiting as well as in progress, so a page opened before the agent starts still shows its steps.
- The e2e dashboard uses its own Vite cache (`VITE_CACHE_DIR`), so running `npm run check` doesn't break a running `npm run dev`.
