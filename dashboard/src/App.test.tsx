import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { claimRoutes, mockApi, queueItem } from "./mockApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const queue = Array.from({ length: 25 }, (_, i) => ({
  ...queueItem,
  claim_id: `CLM-${String(1001 + i)}`,
}));
queue[0] = {
  ...queueItem,
  status: "decided",
  decision: "approve",
  payout: 370,
};

it("shows the queue with a status for every claim", async () => {
  mockApi({ "/api/claims": queue });
  render(<App />);
  expect(await screen.findByText("CLM-1025")).toBeDefined();
  const rows = screen.getAllByRole("row").slice(1);
  expect(rows).toHaveLength(25);
  expect(within(rows[0]).getByText("Decided")).toBeDefined();
  expect(within(rows[0]).getByText("$370.00")).toBeDefined();
  expect(within(rows[1]).getByText("Waiting")).toBeDefined();
});

it("opens a claim from the queue", async () => {
  mockApi({ "/api/claims": queue, ...claimRoutes });
  render(<App />);
  (await screen.findByText("CLM-1001")).click();
  expect(await screen.findByText("Approve, payout $370.00")).toBeDefined();
});

it("shows the instructions read only", async () => {
  mockApi({ "/api/instructions": { text: "You are the UnderCover Agent." } });
  window.location.hash = "#/instructions";
  render(<App />);
  expect(
    await screen.findByText("You are the UnderCover Agent."),
  ).toBeDefined();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

it("refreshes the queue", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = mockApi({ "/api/claims": queue });
  render(<App />);
  await screen.findByText("CLM-1025");
  await act(() => vi.advanceTimersByTimeAsync(3000));
  expect(fetchMock.mock.calls.length).toBeGreaterThan(1);
  vi.useRealTimers();
});
