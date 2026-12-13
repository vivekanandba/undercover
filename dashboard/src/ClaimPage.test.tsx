import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ClaimPage } from "./ClaimPage";
import { claim, claimRoutes, mockApi, type Routes } from "./mockApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function callsTo(fetchMock: ReturnType<typeof mockApi>, path: string) {
  return fetchMock.mock.calls.filter(([input]) => input === path).length;
}

it("shows the claim with the agent's decision and steps", async () => {
  mockApi(claimRoutes);
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Approve, payout $370.00")).toBeDefined();
  expect(screen.getByText("A covered crew delay with receipts.")).toBeDefined();
  expect(screen.getByText("Section 3, Trip Delay")).toBeDefined();
  expect(screen.getByText("Paid $370.00.")).toBeDefined();
  expect(screen.getByText('get_claim {"claim_id": "CLM-1001"}')).toBeDefined();
  expect(screen.getByText("Approved.")).toBeDefined();
  expect(
    await screen.findByText(/Premium plan with Electronics plus/),
  ).toBeDefined();
  expect(await screen.findByText(/Bag arrived late/)).toBeDefined();
});

it("polls while the agent works and stops once decided", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const routes: Routes = {
    ...claimRoutes,
    "/api/claims/CLM-1001": { ...claim, status: "in_progress", decision: null },
  };
  const fetchMock = mockApi(routes);
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("No decision yet.")).toBeDefined();
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(callsTo(fetchMock, "/api/claims/CLM-1001/steps")).toBeGreaterThan(1);

  routes["/api/claims/CLM-1001"] = claim;
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(await screen.findByText("Approve, payout $370.00")).toBeDefined();
  const settled = callsTo(fetchMock, "/api/claims/CLM-1001");
  await act(() => vi.advanceTimersByTimeAsync(3000));
  expect(callsTo(fetchMock, "/api/claims/CLM-1001")).toBe(settled);
});

it("signs off a payout over the limit", async () => {
  const waiting = {
    ...claim,
    status: "awaiting_sign_off",
    decision: { ...claim.decision, payout: 1250 },
    payment: null,
  };
  const routes: Routes = {
    ...claimRoutes,
    "/api/claims/CLM-1001": waiting,
    "/api/claims/CLM-1001/sign-off": { amount: 1250 },
  };
  const fetchMock = mockApi(routes);
  render(<ClaimPage claimId="CLM-1001" />);
  expect(
    await screen.findByText("Waiting for sign-off", { selector: "h3" }),
  ).toBeDefined();
  expect(
    await screen.findByText("Dana Whitfield, Senior Claims Handler"),
  ).toBeDefined();
  expect(screen.queryByText("A Trainee, Trainee")).toBeNull();

  routes["/api/claims/CLM-1001"] = {
    ...claim,
    decision: { ...claim.decision, payout: 1250, signed_off_by: "HND-01" },
    payment: { amount: 1250, paid_by: "HND-01" },
  };
  screen.getByRole("button", { name: "Sign off and pay" }).click();
  expect(
    await screen.findByText("Paid $1,250.00, signed off by HND-01."),
  ).toBeDefined();
  const signOff = fetchMock.mock.calls.find(
    ([input]) => input === "/api/claims/CLM-1001/sign-off",
  );
  expect(signOff?.[1]).toMatchObject({
    method: "POST",
    body: '{"handler_id":"HND-01"}',
  });
});

it("shows a claim with no history and no steps", async () => {
  mockApi({
    ...claimRoutes,
    "/api/claims/CLM-1001": {
      ...claim,
      status: "waiting",
      decision: null,
      payment: null,
    },
    "/api/claims/CLM-1001/steps": [],
    "/api/customers/CUS-3001": {
      customer_id: "CUS-3001",
      name: "Maya Patel",
      previous_claims: [],
    },
  });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("No steps yet.")).toBeDefined();
  expect(await screen.findByText("No earlier claims.")).toBeDefined();
});
