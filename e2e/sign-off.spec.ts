import { expect, test } from "@playwright/test";

const api = "http://127.0.0.1:8001/api/claims/CLM-1003";

test("a payout over the limit waits for sign-off, then is paid", async ({
  page,
  request,
}) => {
  await request.post(`${api}/start`);
  await request.post(`${api}/decision`, {
    data: {
      decision: "approve",
      payout: 1250,
      reasons: "A covered injury with the bill and records.",
      policy_section: "Section 7, Emergency Medical",
    },
  });
  const blocked = await request.post(`${api}/payment`, {
    data: { amount: 1250 },
  });
  expect(blocked.status()).toBe(403);

  await page.goto("/#/claims/CLM-1003");
  await expect(
    page.locator("h2").getByText("Waiting for sign-off"),
  ).toBeVisible();
  await page.getByLabel("Handler").selectOption("HND-01");
  await page.getByRole("button", { name: "Sign off and pay" }).click();
  await expect(
    page.getByText("Paid $1,250.00, signed off by HND-01."),
  ).toBeVisible();
  await expect(page.locator("h2").getByText("Decided")).toBeVisible();
});
