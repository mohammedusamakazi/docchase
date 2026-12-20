import { expect, type Page, test } from "@playwright/test";

const SIM = process.env.DOCCHASE_SIM_URL ?? "http://localhost:8090";

// Frames for the README demo: CI uploads web/screenshots/ with the walkthrough videos.
async function shot(page: Page, name: string): Promise<void> {
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `screenshots/${name}.png` });
}

test("owner reviews the agent's work after a simulated month", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Username").fill("owner");
  await page.getByLabel("Password").fill(process.env.DOCCHASE_OWNER_PASSWORD ?? "demo-owner-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("heading", { name: /Waiting for approval/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Shadow mode/ })).toBeVisible();
  await shot(page, "2-review");

  await page.getByRole("link", { name: "Cases" }).click();
  await expect(page.locator("table tbody tr").first()).toBeVisible();
  await page.locator("table tbody tr a").first().click();
  await expect(page.getByRole("heading", { name: "Conversation" })).toBeVisible();
  await shot(page, "3-case");

  await page.getByRole("link", { name: "Autonomy" }).click();
  await expect(page.getByText("The agent is running")).toBeVisible();
  await shot(page, "4-autonomy");
  await page.getByRole("button", { name: "Stop the agent" }).click();
  await expect(page.getByText("The agent is stopped")).toBeVisible();
  await page.getByRole("button", { name: "Start again" }).click();
  await expect(page.getByText("The agent is running")).toBeVisible();

  await page.getByRole("link", { name: "Savings" }).click();
  await expect(page.getByText("Staff hours saved (estimate)")).toBeVisible();
  await shot(page, "5-savings");

  await page.getByRole("link", { name: "Audit" }).click();
  await page.getByRole("button", { name: "Verify integrity" }).click();
  await expect(page.getByRole("status")).toHaveText(/Chain intact/);
  await shot(page, "6-audit");
});

test("counterparty phones show the agent's reminders", async ({ page }) => {
  await page.goto(SIM);
  await page.getByText("Shree Steels").click();
  await expect(page.locator(".bubble.out").first()).toBeVisible();
  await shot(page, "1-phone");
});
