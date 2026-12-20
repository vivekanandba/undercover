# Status

The claims pilot in `docs/PLAN.md` is built: all six phases are done.

The harness in `docs/PLAN_HARNESS.md` is built: all six phases are done.

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on http://localhost:5173.
- `uv run -m backend.seed` rebuilds the database from `data/`, putting every claim back in the queue.
- `uv run -m agent` runs the queue agent on every waiting claim. `uv run -m agent --cap 5` works at most five and leaves the rest waiting. Both print each claim's line as it comes back, then the summary. `uv run -m agent CLM-1001` hands one claim straight to a claim agent and prints its line. All use the real model through OpenRouter: `deepseek/deepseek-v4.1-flash` by default, or `MODEL_NAME`.

## Built

- `backend/`: SQLite database seeded from `data/` (never `data/evals/`), at `undercover.db` or the path in `UNDERCOVER_DB`, created on startup when missing. The policy wording and the claims manual are stored in numbered sections, looked up with `list_sections`, `read_section` and `search_documents`. Runs and their to-do lists: `start_run`, `get_current_run`, `write_todos`, `finish_run`. `release_claim` puts a claim that failed before its decision back in the queue, or leaves it for a handler after its second failure, and `start_run` releases any claim a stopped run left in progress. Read operations: `health`, `list_claims`, `get_claim`, `get_policy`, `get_claim_history`, `list_handlers`, `list_steps`, `get_instructions`. Workflow operations: `start_claim`, `record_step`, `record_decision`, `pay_claim`, `sign_off_claim`. A claim moves from waiting to in progress to decided, or to waiting for sign-off when an approval pays over the limit in `company.json`. `pay_claim` refuses such a payout with a 403 until a handler signs off, and signing off pays it. The agent's instructions are in `backend/instructions/queue.md` and `claim.md`, and `get_instructions` serves both. A test checks that every operation follows the API rules.
- `agent/`: the queue agent (`agent/queue.py`) lists the waiting claims, keeps its to-do list through the backend, and hands each claim to `work_claim`, which enforces the cap. Our code checks for waiting claims still within the cap before the run ends, and stores the summary even if the run fails. The claim agent (`agent/claim.py`) works one claim from a clean start with eight tools: `get_claim`, `get_policy`, `get_claim_history`, `list_sections`, `read_section`, `search_documents`, `record_decision` and `pay_claim`. It records every tool call, result and message as a step, and each section read as a `read` step. It releases a claim that fails before its decision and replies in one line. Both agents retry a failed model call twice and stop after a set number of model calls.
- `dashboard/`: the queue (`/`), with counts by state, the current run's to-do list and summary, and a line per claim. A claim in full (`/claims/:claimId`), with its policy, earlier claims, the decision and payment, what the agent read, the agent's steps as it works (failed attempts in Raspberry), and a sign-off form for a held payout. The agent's instructions for running the queue and working a claim (`/instructions`), read only. Pages refresh every two seconds. Styled to `BRAND.md` in light and dark mode.
- `e2e/`: tests of the three pages, the agent's steps appearing on a claim page, a handler signing off a held payout, the run's to-do list filling in, and a claim left for a handler. Playwright runs its own backend on port 8001 with `e2e/undercover.db`, and its own dashboard on port 5174, so it can run next to `npm run dev`. The tests in `agent.spec.ts` run in order, because starting a run releases claims left in progress.

## Last live run

On December 20, 2026, after reseeding, `uv run -m agent --cap 5` on `deepseek/deepseek-v4.1-flash` worked CLM-1001 to CLM-1005 in 2 minutes: 5 approve, 0 decline, 0 refer. CLM-1003 ($3,750.00) waits for sign-off, and the other four were paid. Nothing failed, and the other 20 claims stayed waiting. Each claim agent read about a dozen sections of the wording and the manual. The dashboard showed the to-do list fill in and tick off as the run went. These decisions have not been scored against the handlers' decisions in `data/evals/`.
