# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: two agents built with LangChain's `create_agent` on OpenRouter. The queue agent (`agent/queue.py`) runs a whole queue: it keeps its to-do list through the backend and hands each claim to a fresh claim agent (`agent/claim.py`), which works that one claim and reports back in one line. Our code enforces the cap on a run, releases a claim that fails, and checks for missed claims before the run ends. Both agents use LangChain's `ModelRetryMiddleware` (two retries on a failed model call) and `ModelCallLimitMiddleware`. The claim agent looks up the sections of the policy wording and the claims manual it needs. Both reach claims, documents and their instructions only through the backend's API. They use `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`. No other agent framework.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.
