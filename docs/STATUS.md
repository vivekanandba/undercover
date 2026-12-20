# Status

The claims pilot in `docs/PLAN.md` is built: all six phases are done.

The harness in `docs/PLAN_HARNESS.md` is being built. Done so far:

- Phase 1: the backend keeps runs (`start_run`, `get_current_run`, `finish_run`) and each run's to-do list (`write_todos`). `release_claim` puts a claim that failed before its decision back in the queue, and leaves it for a handler (state `left_for_handler`) after its second failure. Starting a run finishes any run that never ended and releases claims it left in progress.
- Phase 2: seeding splits the policy wording and the claims manual into numbered sections. `list_sections`, `read_section` and `search_documents` look them up. The instructions are in `backend/instructions/queue.md` and `claim.md`, and `get_instructions` serves both without pasting in the wording. The instructions page shows both. `SPEC.md` now includes the claims manual.
- Phase 3: `agent/claim.py` has `work_claim`, which works one claim with a fresh agent, the look-up tools, retries on model errors and a cap of 30 model calls. It records each section read as a `read` step, and replies in one line. A claim that fails before its decision is released. The default model is `deepseek/deepseek-v4.1-flash`. Live, `uv run -m agent CLM-1001` read 14 sections, approved $420.00 and paid it.
- Phase 4: `agent/queue.py` has `work_queue(cap)`. The queue agent lists the waiting claims, keeps its to-do list with `write_todos` and hands each claim to `work_claim`, which enforces the cap. Before the run ends, our code checks for waiting claims still within the cap and sends the agent back for them, at most twice. The summary is stored with `finish_run`, even when the run fails. `uv run -m agent --cap 5` works at most five claims.
- Phase 5: the queue page has a Current run panel with the to-do list, a chip for each item's status and the summary, refreshed every two seconds, and a tile for claims left for a handler. The claim page lists what the agent read and shows failed attempts. The e2e tests in `agent.spec.ts` run in order, because starting a run releases claims left in progress.

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on http://localhost:5173.
- `uv run -m backend.seed` rebuilds the database from `data/`, putting every claim back in the queue.
- `uv run -m agent` works every waiting claim in queue order and prints each decision, then a count. `uv run -m agent CLM-1001` works one claim. Both use the real model through OpenRouter.

## Built

- `backend/`: SQLite database seeded from `data/` (never `data/evals/`), at `undercover.db` or the path in `UNDERCOVER_DB`, created on startup when missing. Read operations: `health`, `list_claims`, `get_claim`, `get_policy`, `get_claim_history`, `list_handlers`, `list_steps`, `get_instructions`. Workflow operations: `start_claim`, `record_step`, `record_decision`, `pay_claim`, `sign_off_claim`. A claim moves from waiting to in progress to decided, or to waiting for sign-off when an approval pays over the limit in `company.json`. `pay_claim` refuses such a payout with a 403 until a handler signs off, and signing off pays it. The agent's instructions are in `backend/instructions.md`, and `get_instructions` serves them followed by the policy wording. A test checks that every operation follows the API rules.
- `agent/`: `run(claim_id, thread_id)` starts the claim, fetches its instructions from the backend and works the claim with five tools named after backend operations: `get_claim`, `get_policy`, `get_claim_history`, `record_decision` and `pay_claim`. It records every tool call, tool result and message as a step. `work_queue()` runs it on each waiting claim, and reports a failed claim and moves on.
- `dashboard/`: the queue (`/`), with counts by state and a line per claim. A claim in full (`/claims/:claimId`), with its policy, earlier claims, the decision and payment, the agent's steps as it works, and a sign-off form for a held payout. The agent's instructions (`/instructions`), read only. The queue and a claim page refresh every two seconds. Styled to `BRAND.md` in light and dark mode.
- `e2e/`: tests of the three pages, the agent's steps appearing on a claim page, and a handler signing off a held payout. Playwright runs its own backend on port 8001 with `e2e/undercover.db`, and its own dashboard on port 5174, so it can run next to `npm run dev`.

## Last live run

On September 27, 2026, `uv run -m agent` with `openai/gpt-6-luna` worked all 25 claims in 2 minutes 47 seconds: 17 approve, 5 decline and 3 refer. Three approvals were over $1,000 and waited for sign-off (CLM-1003, CLM-1008 and CLM-1011), and every other approval was paid its payout. These decisions have not yet been scored against the handlers' decisions in `data/evals/`.
