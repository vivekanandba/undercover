# Plan: the harness

This plan builds the brief in `HARNESS.md` on top of the finished pilot, in six phases. Each phase leaves `npm run check` green and is committed before the next one starts. `PLAN.md` stays as it is.

When it's done, one command works the queue. A queue agent plans the run as a to-do list that the dashboard shows, and hands each claim to a fresh claim agent. The claim agent looks up the sections of the wording and the manual it needs and reports back in one line. A claim that fails goes back in the queue, and after a second failure it is left for a handler. The run can be capped, and it ends with a summary for the handlers.

## Why this shape

Lab 2 showed the pieces in Deep Agents: a to-do list, a `task` tool that hands work to a subagent, and file tools for reading documents. The brief asks for the same pieces built into our own agent, on the stack we have. LangChain's `create_agent` already takes middleware, and `langchain` 1.4.2 has the two we need: `ModelRetryMiddleware` for timeouts and provider errors, and `ModelCallLimitMiddleware` to stop a runaway loop. We add no other framework.

The split of work between the model and our code:

| The model decides | Our code guarantees |
| --- | --- |
| The order to work the claims in | The cap: no more than N different claims started in one run |
| What goes on the to-do list and when it changes | Every to-do list is stored by the backend, so the dashboard can show it |
| Which sections of the wording and the manual to read | A failed claim is released, never left in progress |
| The decision, the payout and the reason | A claim is decided once and paid once (the backend already refuses a second time) |
| The summary for the handlers | Before the run ends, no waiting claim within the cap is missed |

The rules that must always hold are in code and the backend. The judgment is left to the model. A rule that's only in a prompt can be skipped by the model.

## Design

### Claim states

One new state joins the four from the pilot:

| State | Meaning | Label on screen | Color |
| --- | --- | --- | --- |
| `left_for_handler` | Failed twice before it was decided, so a person takes it from here | Left for a handler | Raspberry |

A claim now moves `waiting` → `in_progress` → `decided` or `waiting_for_sign_off`, as before. A claim that fails before it is decided moves `in_progress` → `waiting` on its first failure and `in_progress` → `left_for_handler` on its second. The claims table gets an `attempts` column, starting at 0. Two attempts is a constant in the backend, `MAX_ATTEMPTS = 2`.

### Runs and the to-do list

New tables:

- `runs`: `run_id`, `cap`, `started_at`, `finished_at` (null while running), `summary` (null while running).
- `todos`: `run_id`, `position`, `claim_id`, `content`, `status`. The status is `to_do`, `in_progress`, `done` or `left_for_handler`, the four the brief names.

The agent sends its whole list each time it changes, the way Deep Agents' `write_todos` does, and the backend replaces the run's list. This is simpler than editing single items, and the stored list is always the agent's latest plan.

### API

New operations. Each has an `operation_id`, a one-line docstring and no optional inputs.

| Operation | Route | What it does |
| --- | --- | --- |
| `start_run` | `POST /api/runs` | Body `{cap}`, a whole number of at least 1. Starts a run and returns it |
| `get_current_run` | `GET /api/runs/current` | The latest run with its to-do list. 404 before the first run |
| `write_todos` | `PUT /api/runs/{run_id}/todos` | Body `{todos: [{claim_id, content, status}]}`. Replaces the run's to-do list |
| `finish_run` | `POST /api/runs/{run_id}/finish` | Body `{summary}`. Ends the run. 409 if it has already ended |
| `release_claim` | `POST /api/claims/{claim_id}/release` | Body `{reason}`. Puts a failed claim back in the queue, or leaves it for a handler |
| `list_sections` | `GET /api/documents/{document}/sections` | The numbered sections of `policy_wording` or `claims_manual`: number and title |
| `read_section` | `GET /api/documents/{document}/sections/{number}` | One section in full |
| `search_documents` | `GET /api/search?query=...` | The sections of either document that contain every word of the query, with the lines that match |

Changed operations:

- `get_instructions` returns `{queue, claim}`: the two sets of instructions, and no longer the policy wording.

Rules the backend enforces:

- `release_claim` needs a claim in progress with no decision (409 otherwise). It adds one to `attempts`. The claim goes back to `waiting`, or to `left_for_handler` once `attempts` reaches `MAX_ATTEMPTS`. It records an `error` step on the claim with the reason and what happened next. A claim that already has a decision can never be released, so it can't be decided a second time.
- `start_run` first ends any run that never finished, with the summary "Stopped before it finished". It then releases every claim still in progress without a decision, each with the reason "The last run stopped while working this claim". So a run that crashed or was killed leaves nothing stuck.
- `write_todos` and `finish_run` need a known run (404). `write_todos` on a finished run returns 409. A to-do status outside the four returns 422.
- `list_sections`, `read_section` and `search_documents` return 404 for an unknown document or section. An empty query returns 422.

### The documents in sections

Seeding reads `policy_wording.md` and `claims_manual.md` into a `sections` table (`document`, `number`, `title`, `text`), splitting each file at its `## N. Title` headings. The `policy_wording` column of `settings` goes away, since nothing serves the whole wording any more. Seeding still never reads `data/evals/`.

Search matches whole sections. In section 7 of the manual, a search for "wild animal" returns section 7 and the line about wild animals. The agent then reads all of section 7, which holds every interpretation note.

### Agent

The agent becomes two agents built with `create_agent`. They share the model and the retry and limit middleware.

**The claim agent** (`agent/claim.py`) works one claim from a clean start:

- `work_claim(claim_id, llm)` starts the claim with a new thread id, builds a fresh agent with its own in-memory checkpointer and runs it with the claim instructions. It records every step on the claim, as the pilot does.
- Tools: `get_claim`, `get_policy`, `get_claim_history`, `list_sections`, `read_section`, `search_documents`, `record_decision`, `pay_claim`. The agent no longer gets the whole wording in its prompt. It looks up what it needs.
- Each `read_section` result is also recorded as a step of a new kind, `read`, such as `Claims manual, section 9: Repeat claims`. The claim page lists these steps as what the agent read.
- It returns one line: `CLM-1001  approve  $420.00`, with `(waiting for sign-off)` added when the payout is held. If the run raises an error, or ends with no decision, it calls `release_claim` with the error and returns `CLM-1001  failed: <reason>, back in the queue` or `..., left for a handler`. It never raises, so one bad claim can't stop the queue.

**The queue agent** (`agent/queue.py`) runs the queue:

- `work_queue(cap, llm)` calls `start_run`, then runs the queue agent with the queue instructions.
- Tools, each bound to the run: `list_claims` (only the waiting claims, with id, type, summary and amount), `write_todos`, and `work_claim`, which hands a claim to a fresh claim agent and returns its one line. The queue agent only ever sees that line, so its context grows by one line per claim, not by every step.
- `work_claim` enforces the cap. It keeps the set of claims started in this run, and once that set holds `cap` claims it refuses a new claim with "This run is capped at N claims". Trying a released claim again doesn't count against the cap.
- The check for missed claims: when the queue agent gives its final reply, our code lists the waiting claims. If any are left and the run has started fewer than `cap` claims, it sends the agent a message naming them, and the agent carries on. It does this at most twice. This guard is code because it is a guarantee. The queue instructions also tell the agent to check `list_claims` before it writes its summary.
- The agent's final reply is the summary. `finish_run` stores it, and `finish_run` is also called in a `finally` block with `The run stopped: <error>` if the queue agent itself fails.

**Retries.** `ModelRetryMiddleware` retries a failed model call twice with backoff, which covers timeouts and provider errors within a step. A claim that still fails is released by `work_claim`. It goes back to `waiting`, the queue agent's to-do item stays open, and the agent tries it again later in the run. The guard for missed claims catches it if the agent forgets. `ModelCallLimitMiddleware` stops a claim agent after 30 model calls and the queue agent after 200, and a claim stopped this way counts as a failure.

**The model.** `DEFAULT_MODEL` becomes `deepseek/deepseek-v4.1-flash` on OpenRouter with low reasoning effort. `MODEL_NAME` still overrides it.

**The command line:**

- `uv run -m agent` works every waiting claim. The cap is the number of claims waiting at the start.
- `uv run -m agent --cap 5` works at most five claims and leaves the rest waiting.
- `uv run -m agent CLM-1001` hands one named claim straight to a claim agent and prints its line. It starts no run and has no to-do list, because a queue agent would only add cost to one claim.

A queue run prints each claim's line as it comes back, then the summary.

### Instructions

`backend/instructions.md` splits into `backend/instructions/queue.md` and `backend/instructions/claim.md`. I'll write both from the policy wording and the manual alone, never from `data/evals/`.

- **Queue:** list the waiting claims, write a to-do list with one item per claim, choose an order, and keep the list up to date as each claim moves through to do, in progress, done or left for a handler. Hand each claim to `work_claim`. Try again a claim that comes back "back in the queue". Mark one that comes back "left for a handler". Respect the cap. Check `list_claims` before finishing. Finish with a short summary for the handlers: the decisions, the payouts held for sign-off, and the claims left for a handler and why.
- **Claim:** the steps from the pilot's instructions, with the policy wording replaced by look-ups. Read the claim, the policy and the history. Use `list_sections` and `search_documents` to find the benefit, its conditions, the general exclusions and section 10 of the wording. Then find what the manual says: the three decisions and when to refer, repeat claims, interpretation notes, documents, and meals without receipts. Read each section you rely on with `read_section`. Name the wording or manual section in the decision.

### Dashboard

- **Queue page:** a "Current run" panel above the table. It shows when the run started, its cap, how many claims it has worked, and the to-do list with a chip for each item's status. When the run has finished, it also shows the summary. Before the first run it says "No runs yet". It refreshes every two seconds like the rest of the page. A fifth tile counts claims left for a handler.
- **Claim page:** a "What the agent read" panel that lists the claim's `read` steps. `error` steps appear in the step list in Raspberry.
- **Instructions page:** two sections, "Running the queue" and "Working a claim", still read only.
- Chip colors: Left for a handler in Raspberry with white text. To-do statuses use the claim colors: To do in Cerulean, In progress in Marigold, Done in Sea Green, Left for a handler in Raspberry.

### Tests

Tests never call a model. The agent tests reuse the pilot's `StubModel`, scripted with the queue agent's and the claim agent's replies. Each behavior the brief lists gets its own test:

| Behavior | Test |
| --- | --- |
| The to-do list is stored and shown | pytest on `write_todos` and `get_current_run`. A stub queue run whose list ends up stored. vitest and e2e for the panel |
| The cap on a run | A stub queue agent asks for a sixth claim on a run capped at 5. `work_claim` refuses, and five claims are worked while the rest stay waiting |
| A failed claim does not stop the run | A claim agent raises on one claim. The run carries on and decides the others |
| A failed claim goes back in the queue and is tried again | The first attempt raises and the second decides. The claim ends decided, with `attempts` 1 and an `error` step |
| A claim that fails twice is left for a handler | Both attempts raise. The claim is `left_for_handler`, and its to-do item can be marked so |
| The check for missed claims | The stub queue agent finishes with a claim still waiting within the cap. The guard sends a message, and the agent works that claim |
| No claim decided or paid twice | `release_claim` on a decided claim returns 409. The existing tests for a second decision and payment still pass |

### How the criteria are checked

As in the pilot: API calls run against `npm run dev` on a freshly seeded database, and pages are checked with the Playwright MCP server at `http://localhost:5173`. Only the criteria marked "Live" use the real model, always after `uv run -m backend.seed` and always with `--cap 5` or a single claim.

## Phase 1: Runs, the to-do list and releasing a failed claim

Add the `runs` and `todos` tables, the `attempts` column and the `left_for_handler` state. Add `start_run`, `get_current_run`, `write_todos`, `finish_run` and `release_claim`, with the rules above, and the `error` step kind.

- [x] pytest covers every rule above for these five operations, including each 404, 409 and 422
- [x] `curl -s -o /dev/null -w '%{http_code}' localhost:8000/api/runs/current` prints `404` on a fresh database
- [x] `start_run` with `{"cap": 5}` returns a run with cap 5, no `finished_at` and an empty to-do list. `get_current_run` returns the same run
- [x] `write_todos` with three items, then `get_current_run`, returns the three items in order. A second `write_todos` with two items replaces them. A status of `maybe` returns 422
- [x] `finish_run` stores the summary and `finished_at`. A second `finish_run` returns 409, and `write_todos` on the finished run returns 409
- [x] Walked through with curl: start `CLM-1001` and release it. It's `waiting` with `attempts` 1 and an `error` step. Start and release it again. It's `left_for_handler` with `attempts` 2, and `start_claim` on it returns 409
- [x] `release_claim` on a waiting claim returns 409. On a claim with a decision it returns 409, and the decision is unchanged
- [x] Start `CLM-1002`, then `start_run` again. The earlier run is finished with "Stopped before it finished", and `CLM-1002` is `waiting` with `attempts` 1
- [x] `list_claims` and `get_claim` include `attempts`
- [x] The OpenAPI test from the pilot passes with the new operations
- [x] `npm run check` passes

## Phase 2: The documents in sections, and two sets of instructions

Seed the wording and the manual into `sections`, and drop `settings.policy_wording`. Add `list_sections`, `read_section` and `search_documents`. Split the instructions into `queue.md` and `claim.md`, written from the wording and the manual, and change `get_instructions`. Update `docs/SPEC.md` so that the claims manual is part of the product, not "Not for now".

- [x] `uv run -m backend.seed` still prints `Seeded 25 claims, 50 policies, 49 customers and 3 handlers into undercover.db`
- [x] `curl -s localhost:8000/api/documents/policy_wording/sections` returns 12 sections, the first `1. Your plan` and the last `12. Definitions`. `claims_manual` returns 14, including `9. Repeat claims` and `10. Meals without receipts`
- [x] `read_section` for `claims_manual` section 9 returns its title and its full text, which begins "Before deciding any claim, check the customer's claim history"
- [x] `curl -s 'localhost:8000/api/search?query=wild%20animal'` returns `claims_manual` section 7 with the line about wild animals. `query=receipts%20meals` includes `claims_manual` section 10
- [x] An unknown document, an unknown section number and an empty query return 404, 404 and 422
- [x] pytest: the sections of each document, joined back together, contain every line of the file under its headings
- [x] `curl -s localhost:8000/api/instructions` returns `queue` and `claim`. Neither contains `## 10. How we work out your payment`, so the wording is no longer pasted in
- [x] `grep -rn evals backend agent dashboard/src` finds nothing
- [x] `docs/SPEC.md` describes the claims manual as part of the product, and "Not for now" no longer lists it
- [x] `npm run check` passes (the instructions page moved to its two-part design here, ahead of phase 5, since it had to read the new shape)

## Phase 3: The claim agent

Move the work on one claim into `agent/claim.py` as `work_claim`. It uses a fresh agent per claim, the look-up tools, `read` steps, the one-line report, release on failure, retry and limit middleware, and the new default model. `uv run -m agent CLM-1001` uses it.

- [x] A pytest test checks that the claim agent's tools are exactly the eight above, each named after a backend operation
- [x] A stub model test checks that the system prompt is the `claim` text from `get_instructions`, and that it doesn't contain the policy wording
- [x] Stub model test: the stub reads the claim, policy and history, calls `search_documents` and `read_section` (manual section 9), approves 420.00 and pays. `work_claim` returns `CLM-1001  approve  $420.00`. The claim is decided and paid, and its steps include a `read` step `Claims manual, section 9: Repeat claims`
- [x] Stub model test: an approval of 1,350.00 returns a line ending `(waiting for sign-off)`
- [x] Stub model test: a stub that raises a provider error makes `work_claim` return `... failed: ..., back in the queue`. The claim is `waiting` with `attempts` 1. A second failure returns `..., left for a handler`
- [x] Stub model test: a stub that replies without recording a decision counts as a failure and releases the claim
- [x] Stub model test: `ModelRetryMiddleware` retries a model call that fails once, and the claim is decided on that attempt with `attempts` 0
- [x] Two claims worked one after the other: the second agent's first prompt holds only the system prompt and its own claim id, nothing from the first
- [x] `model()` uses its default model with low reasoning effort when `MODEL_NAME` is unset, and the named model otherwise. Changed after the build: the default is `gpt-6-luna` on OpenAI, not `deepseek/deepseek-v4.1-flash` on OpenRouter, because the OpenRouter account has no credit
- [x] Live: on a fresh database with `npm run dev` running, `uv run -m agent CLM-1001` prints one line, and `curl -s localhost:8000/api/claims/CLM-1001/steps` shows at least one `read_section` call and its `read` step
- [x] `npm run check` passes

## Phase 4: The queue agent

Build `agent/queue.py` with `work_queue(cap)`. The queue agent gets `list_claims`, `write_todos` and `work_claim`, plus the cap, the guard for missed claims, the summary and `finish_run`. Add `--cap` to the command line.

- [x] A pytest test checks that the queue agent's tools are exactly `list_claims`, `write_todos` and `work_claim`, and that its system prompt is the `queue` text
- [x] Stub test, to-do list: the stub writes a list of three items, works each claim, ticks them off and replies with a summary. `get_current_run` shows the three items `done` and the summary, and `finished_at` is set
- [x] Stub test, cap: on a run capped at 5 with more waiting claims, the stub's sixth `work_claim` is refused with "This run is capped at 5 claims". Five claims are decided and the rest stay `waiting`
- [x] Stub test, a failed claim does not stop the run: one claim agent raises, and the run goes on to decide the other claims
- [x] Stub test, tried again: a claim fails once and is decided on its second `work_claim`, and the run's started set counts it once
- [x] Stub test, failed twice: the claim ends `left_for_handler`, the stub marks its to-do item `left_for_handler`, and the run finishes
- [x] Stub test, missed claims: the stub replies with a summary while a claim within the cap is still waiting. The guard's message names that claim, the stub works it, and the run finishes with nothing missed
- [x] Stub test: if the queue agent raises, the run is finished with "The run stopped: ..." and no claim is left `in_progress`
- [x] `uv run -m agent --help` lists `--cap` and the optional claim id
- [x] Live: on a fresh database with `npm run dev` running, `uv run -m agent --cap 5` prints five claim lines and a summary. Afterwards 5 claims are decided or waiting for sign-off, 20 are `waiting`, none is `in_progress`, and `get_current_run` shows five items, all `done` or `left_for_handler`
- [x] `npm run check` passes

## Phase 5: Dashboard: the run, what the agent read, and the instructions

Add the "Current run" panel with the to-do list, the Left for a handler tile and chip, the "What the agent read" panel, `error` steps, and the two-part instructions page.

- [x] vitest covers the run panel (no runs yet, running, finished with summary), each to-do status chip, the read panel, `error` steps and the instructions page, against a stubbed `fetch`
- [x] e2e, to-do list: the test starts a run and writes a to-do list through the API. Without a reload, the queue page shows the items. When the test ticks one off and finishes the run, the page shows Done and the summary, again without a reload
- [x] e2e, left for a handler: the test starts and releases a claim twice through the API. The queue shows Left for a handler on that row and a count of 1 on its tile
- [x] Browser, `/instructions`: "Running the queue" and "Working a claim", with no text box, input or edit button
- [x] Browser, with `browser_evaluate`: Left for a handler has a Raspberry background, and each to-do status has the color from the design
- [x] Browser: screenshots of the run panel in light and dark mode show rounded panels with no outlines
- [x] Browser: `browser_console_messages` shows no errors on any page, apart from the 404 for the missing run before the first run, if the page logs it
- [x] `npm run check` passes

## Phase 6: A live run of five, and the documents

Run the whole harness on the real model, and bring the documents up to date.

- [x] Live, in the browser: reseed, open `/` and run `uv run -m agent --cap 5`. Snapshots taken during the run show the to-do list appearing, items moving to In progress and Done, and the claims changing state. The page ends with the summary and 20 claims Waiting
- [x] Live, in the browser: a claim the run worked shows its steps, with "What the agent read" listing sections of the wording and the manual
- [x] Live: every decision has a section and a reason of two or three sentences. No claim is `in_progress`. Every approval over $1,000 is waiting for sign-off with no payment
- [x] `docs/SPEC.md` describes the manual, the run, the to-do list and claims left for a handler
- [x] `docs/TECH_STACK.md` describes the two agents, the middleware and the default model
- [x] `docs/STATUS.md` describes what's built, the three commands, and the result of the live run of five
- [x] `npm run check` passes

## Not in this plan

- Scoring the agent against `data/evals/`. The process says not to open it unless asked.
- Starting a run from the dashboard. Runs start from the command line, and the dashboard shows them.
- Paying an approved claim whose run failed after the decision. The backend won't decide it again. If it was approved but not paid, it shows as decided with no payment, and the summary should name it for a handler.
- Durable state across a restart beyond what's above, and running claims in parallel. Later briefs cover those.

## Open questions

1. **The live model.** The live criteria use `deepseek/deepseek-v4.1-flash` through OpenRouter, so they need credit on `OPENROUTER_API_KEY`. The local lab copies run on OpenAI directly instead. Is there OpenRouter credit for about three capped runs, or should the live checks use `MODEL_NAME=openrouter/free`?
2. **Search.** The brief asks the agent to "find" sections. `list_sections` plus `read_section` would be enough on their own, but `search_documents` makes notes like wild animals, which sit inside section 7, easy to find. I've kept it. Drop it if you'd rather keep the tools to a minimum.
