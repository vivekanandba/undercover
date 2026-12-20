import {
  type APIRequestContext,
  type APIResponse,
  expect,
} from "@playwright/test";

// The backend calls the e2e tests make in place of the agent, through the
// dashboard's proxy: one function per operation, so each path is written once.
const BASE = "/api";

type StepKind = "tool_call" | "tool_result" | "message" | "read" | "error";
type TodoStatus = "to_do" | "in_progress" | "done" | "left_for_handler";

async function ok(response: Promise<APIResponse>): Promise<APIResponse> {
  const done = await response;
  expect(done.ok()).toBe(true);
  return done;
}

export function startClaim(
  request: APIRequestContext,
  claimId: string,
  threadId: string,
) {
  return ok(
    request.post(`${BASE}/claims/${claimId}/start`, {
      data: { thread_id: threadId },
    }),
  );
}

export function recordStep(
  request: APIRequestContext,
  claimId: string,
  kind: StepKind,
  content: string,
) {
  return ok(
    request.post(`${BASE}/claims/${claimId}/steps`, {
      data: { kind, content },
    }),
  );
}

export function recordDecision(
  request: APIRequestContext,
  claimId: string,
  decision: {
    decision: string;
    payout: number;
    section: string;
    reason: string;
  },
) {
  return ok(
    request.post(`${BASE}/claims/${claimId}/decision`, { data: decision }),
  );
}

/** Pay a claim, returning the response even when the backend refuses. */
export function payClaim(
  request: APIRequestContext,
  claimId: string,
  amount: number,
) {
  return request.post(`${BASE}/claims/${claimId}/payment`, {
    data: { amount },
  });
}

export function releaseClaim(
  request: APIRequestContext,
  claimId: string,
  reason: string,
) {
  return ok(
    request.post(`${BASE}/claims/${claimId}/release`, { data: { reason } }),
  );
}

export async function startRun(
  request: APIRequestContext,
  cap: number,
): Promise<number> {
  const response = await ok(request.post(`${BASE}/runs`, { data: { cap } }));
  const { run_id: runId } = (await response.json()) as { run_id: number };
  return runId;
}

export function writeTodos(
  request: APIRequestContext,
  runId: number,
  todos: { claim_id: string; content: string; status: TodoStatus }[],
) {
  return ok(
    request.put(`${BASE}/runs/${String(runId)}/todos`, { data: { todos } }),
  );
}

export function finishRun(
  request: APIRequestContext,
  runId: number,
  summary: string,
) {
  return ok(
    request.post(`${BASE}/runs/${String(runId)}/finish`, {
      data: { summary },
    }),
  );
}
