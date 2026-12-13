# Status

The claims pilot from `docs/PLAN.md` is built.

- `backend/`: FastAPI on SQLite (`undercover.db`), seeded from `data/` on first start. It never reads `data/evals/` or `data/security/`. It serves the queue, each claim with its policy, customer, plan and the policy wording, and the agent's instructions (`backend/instructions.md`). It records decisions, payments, sign-offs and the agent's steps. A payout over $1,000 can't be paid until a handler with `can_approve_over_limit` signs off, whoever asks.
- `agent/`: the UnderCover Agent, LangChain's `create_agent` on OpenRouter. It reaches everything through the backend's API, loads its instructions from it and posts each step to the claim's log.
- `dashboard/`: the queue, each claim in full with the agent's decision, its steps live while it works, sign-off for payouts over the limit, and the agent's instructions, read only.
- `e2e/`: Playwright tests of the queue, a claim, the instructions and sign-off. They run against their own database (`e2e/test.db`) on ports 8001 and 5174.

## Run it

- `uv sync` and `npm install` once. The OpenRouter key goes in `.env` as `OPENROUTER_API_KEY`.
- `npm run dev` starts the backend on port 8000 and the dashboard at <http://localhost:5173>.
- `uv run -m agent` works every waiting claim in queue order, with the backend running.
- `uv run -m agent CLM-1001` works one claim.
- The agent uses `openai/gpt-6-luna` by default. Set `MODEL_NAME`, such as `openrouter/free`, to use another model.
- `uv run -m backend.seed` rebuilds the database from `data/`, putting every claim back in the queue.
- `npm run check` runs every check.

## Pages

- `#/`: the queue, refreshed every 3 seconds.
- `#/claims/CLM-1001`: one claim, refreshed every second until it is decided or waiting for sign-off.
- `#/instructions`: the agent's instructions.

## Known limits

- If a run stops partway, for example on a model error, its claim stays in progress. `uv run -m agent` works only waiting claims, so reseed to run it again.
