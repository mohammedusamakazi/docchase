import { expect, test } from "@playwright/test";

const SIM = process.env.DOCCHASE_SIM_URL ?? "http://localhost:8090";

test("owner reviews the agent's work after a simulated month", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Username").fill("owner");
  await page.getByLabel("Password").fill(process.env.DOCCHASE_OWNER_PASSWORD ?? "demo-owner-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("heading", { name: /Waiting for approval/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Shadow mode/ })).toBeVisible();

  await page.getByRole("link", { name: "Cases" }).click();
  await expect(page.locator("table tbody tr").first()).toBeVisible();
  await page.locator("table tbody tr a").first().click();
  await expect(page.getByRole("heading", { name: "Conversation" })).toBeVisible();

  await page.getByRole("link", { name: "Autonomy" }).click();
  await expect(page.getByText("The agent is running")).toBeVisible();
  await page.getByRole("button", { name: "Stop the agent" }).click();
  await expect(page.getByText("The agent is stopped")).toBeVisible();
  await page.getByRole("button", { name: "Start again" }).click();
  await expect(page.getByText("The agent is running")).toBeVisible();

  await page.getByRole("link", { name: "Savings" }).click();
  await expect(page.getByText("Staff hours saved (estimate)")).toBeVisible();

  await page.getByRole("link", { name: "Audit" }).click();
  await page.getByRole("button", { name: "Verify integrity" }).click();
  await expect(page.getByRole("status")).toHaveText(/Chain intact/);
});

test("counterparty phones show the agent's reminders", async ({ page }) => {
  await page.goto(SIM);
  await page.getByText("Shree Steels").click();
  await expect(page.locator(".bubble.out").first()).toBeVisible();
});
