import { act, cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Run, TodoStatus } from "./api";
import { Refusal, stubApi, summary } from "./testing";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const statuses: TodoStatus[] = [
  "to_do",
  "in_progress",
  "done",
  "left_for_handler",
];

const run: Run = {
  run_id: 1,
  cap: 5,
  started_at: "2026-12-20T16:40:00+00:00",
  finished_at: null,
  summary: null,
  todos: statuses.map((status, index) => ({
    claim_id: `CLM-100${String(index + 1)}`,
    content: `Decide claim ${String(index + 1)}`,
    status,
  })),
};

function showQueue(routes: Record<string, unknown>) {
  const shown: Record<string, unknown> = {
    "GET /api/claims": [summary],
    ...routes,
  };
  stubApi(shown);
  render(
    <MemoryRouter>
      <App />
    </MemoryRouter>,
  );
  return shown;
}

function panel() {
  return screen.getByRole("region", { name: "Current run" });
}

it("says when there are no runs yet", async () => {
  showQueue({});
  expect(await screen.findByText(/No runs yet/)).toBeDefined();
});

it("shows the to-do list with a chip for each status", async () => {
  showQueue({ "GET /api/runs/current": run });
  const list = await screen.findByRole("list", { name: "To-do list" });
  const items = within(list).getAllByRole("listitem");
  expect(items.map((item) => item.querySelector(".chip")?.className)).toEqual(
    statuses.map((status) => `chip todo-${status}`),
  );
  expect(within(items[3]).getByText("Left for a handler")).toBeDefined();
  expect(
    within(items[0])
      .getByRole("link", { name: "CLM-1001" })
      .getAttribute("href"),
  ).toBe("/claims/CLM-1001");
  expect(
    within(panel()).getByText(/capped at 5 claims\. 1 of 4 done\./),
  ).toBeDefined();
  expect(within(panel()).queryByLabelText("Summary")).toBeNull();
});

it("says when the agent hasn't planned yet", async () => {
  showQueue({ "GET /api/runs/current": { ...run, todos: [] } });
  expect(
    await screen.findByText(/hasn't written its to-do list/),
  ).toBeDefined();
});

it("shows a finished run with its summary", async () => {
  showQueue({
    "GET /api/runs/current": {
      ...run,
      finished_at: "2026-12-20T16:42:00+00:00",
      summary: "5 approved.\nNone left for a handler.",
    },
  });
  const shown = await screen.findByLabelText("Summary");
  expect(shown.textContent).toBe("5 approved.\nNone left for a handler.");
  expect(within(panel()).getByText(/Finished/)).toBeDefined();
});

it("fills in as the agent works", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const routes = showQueue({});
  expect(await screen.findByText(/No runs yet/)).toBeDefined();
  routes["GET /api/runs/current"] = run;
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(screen.getByRole("list", { name: "To-do list" })).toBeDefined();
});

it("shows an error when the run can't load", async () => {
  showQueue({ "GET /api/runs/current": new Refusal(500, "Server error") });
  const shown = await screen.findByRole("region", { name: "Current run" });
  expect((await within(shown).findByRole("alert")).textContent).toBe(
    "Server error",
  );
});

it("counts the claims left for a handler", async () => {
  showQueue({
    "GET /api/claims": [{ ...summary, status: "left_for_handler" }],
  });
  expect(await screen.findByLabelText("Left for a handler: 1")).toBeDefined();
});
