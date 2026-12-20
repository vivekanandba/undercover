# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: two agents built with LangChain's `create_agent` on OpenAI, in three modules. `api.py` is the backend's API: one function per operation and the base URL, and the only module that calls the backend. `tools.py` holds every tool and the contexts they read (`ClaimContext`, `RunContext`), passed with `context_schema` and `ToolRuntime`. `harness.py` builds and runs the agents. The queue agent keeps its to-do list through the backend and hands each claim to a fresh claim agent, which looks up the sections of the policy wording and the claims manual it needs and reports back in one line. Our code enforces the cap on a run, releases a claim that fails, and checks for missed claims before the run ends. LangChain middleware does the rest: `ModelRetryMiddleware` (two retries on a failed model call), `ModelCallLimitMiddleware`, `ToolErrorMiddleware` (the backend's refusals go back to the model), and our `StepRecorder`, which records each step of a claim agent's work on its claim. They use `gpt-6-luna` with low reasoning effort through OpenAI's Responses API by default, or the OpenAI model in the environment variable `MODEL_NAME` if set. No other agent framework.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenAI key is `OPENAI_API_KEY` in `.env`.
