import { expect, test } from "@playwright/test";

import {
  finishRun,
  payClaim,
  recordDecision,
  recordStep,
  releaseClaim,
  startClaim,
  startRun,
  writeTodos,
} from "./api";

// These tests stand in for the agent by calling the API through the
// dashboard's proxy, and watch the pages update without a reload. They run in
// order, because starting a run releases any claim left in progress.
test.describe.configure({ mode: "serial" });

test("the claim page shows the agent at work", async ({ page, request }) => {
  await page.goto("/claims/CLM-1003");
  const heading = page.locator(".claim-heading");
  await expect(heading.getByText("Waiting")).toBeVisible();
  await expect(page.getByText(/No steps yet/)).toBeVisible();

  await startClaim(request, "CLM-1003", "e2e-1");
  await recordStep(
    request,
    "CLM-1003",
    "tool_call",
    'get_claim(claim_id="CLM-1003")',
  );
  await recordStep(
    request,
    "CLM-1003",
    "tool_result",
    'get_claim: {"claim_id":"CLM-1003"}',
  );
  await expect(heading.getByText("In progress")).toBeVisible();
  await expect(
    page.getByText("The agent is working on this claim."),
  ).toBeVisible();
  await expect(page.getByText('get_claim(claim_id="CLM-1003")')).toBeVisible();
  await expect(
    page.getByText('get_claim: {"claim_id":"CLM-1003"}').first(),
  ).toBeVisible();

  await recordDecision(request, "CLM-1003", {
    decision: "approve",
    payout: 500,
    section: "Section 7, Emergency Medical",
    reason: "The treatment was necessary and covered.",
  });
  expect((await payClaim(request, "CLM-1003", 500)).ok()).toBe(true);
  await recordStep(
    request,
    "CLM-1003",
    "message",
    "Approved and paid $500.00.",
  );
  await expect(heading.getByText("Decided")).toBeVisible();
  const decision = page.locator("section", {
    has: page.getByRole("heading", { name: "Decision" }),
  });
  await expect(decision.getByText("Approved")).toBeVisible();
  await expect(decision.getByText("Paid $500.00")).toBeVisible();
  await expect(page.getByText("Approved and paid $500.00.")).toBeVisible();
});

test("a handler signs off a payout over the limit", async ({
  page,
  request,
}) => {
  await startClaim(request, "CLM-1020", "e2e-2");
  await recordDecision(request, "CLM-1020", {
    decision: "approve",
    payout: 1350,
    section: "Section 5, Baggage and Personal Effects",
    reason: "The loss is covered.",
  });
  const refused = await payClaim(request, "CLM-1020", 1350);
  expect(refused.status()).toBe(403);

  await page.goto("/claims/CLM-1020");
  await expect(
    page.locator(".claim-heading").getByText("Waiting for sign-off"),
  ).toBeVisible();
  await page.getByRole("combobox", { name: "Handler" }).selectOption({
    label: "Dana Whitfield",
  });
  await page.getByRole("button", { name: "Sign off" }).click();
  await expect(
    page.locator(".claim-heading").getByText("Decided"),
  ).toBeVisible();
  await expect(
    page.getByText("Paid $1,350.00, signed off by Dana Whitfield"),
  ).toBeVisible();
});

test("the queue shows the run's to-do list", async ({ page, request }) => {
  await page.goto("/");
  const run = page.getByRole("region", { name: "Current run" });
  const runId = await startRun(request, 2);
  const todos = (first: "in_progress" | "done", second: "to_do") => [
    { claim_id: "CLM-1005", content: "Passport claim", status: first },
    { claim_id: "CLM-1006", content: "Baggage claim", status: second },
  ];
  await writeTodos(request, runId, todos("in_progress", "to_do"));
  const list = run.getByRole("list", { name: "To-do list" });
  await expect(list.getByText("Passport claim")).toBeVisible();
  await expect(list.getByText("In progress")).toBeVisible();
  await expect(list.getByText("To do")).toBeVisible();

  await writeTodos(request, runId, todos("done", "to_do"));
  await finishRun(request, runId, "One claim done, one left waiting.");
  await expect(list.getByText("Done")).toBeVisible();
  await expect(
    run.getByText("One claim done, one left waiting."),
  ).toBeVisible();
});

test("the queue shows a claim left for a handler", async ({
  page,
  request,
}) => {
  for (const thread of ["e2e-3", "e2e-4"]) {
    await startClaim(request, "CLM-1015", thread);
    await releaseClaim(request, "CLM-1015", "The model timed out");
  }
  await page.goto("/");
  const row = page.getByRole("row", { name: /CLM-1015/ });
  await expect(row.getByText("Left for a handler")).toBeVisible();
  await expect(page.getByLabel("Left for a handler: 1")).toBeVisible();
});
