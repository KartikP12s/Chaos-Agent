import { expect, test } from "@playwright/test";

test("a first-time reviewer can run the guided demo without changing their board", async ({ page }) => {
  await page.goto("/");
  const architecture = page.getByLabel("Architecture name");
  await expect(page.locator(".cloud-node")).toHaveCount(6);
  await architecture.fill("My working board");

  await page.goto("/demo");
  await expect(page.getByRole("heading", { name: "What happens when traffic spikes?" })).toBeVisible();
  await page.getByRole("button", { name: "Run guided demo", exact: true }).click();
  const story = page.locator(".story-bubble");
  await expect(story).toContainText("Before the fault");
  await page.getByRole("button", { name: "Pause story" }).click();
  await page.getByRole("button", { name: "Next service" }).click();
  await expect(story).toContainText("Traffic surge hits here");
  await expect(story).toContainText("EC2 autoscaling group");
  await expect(story).toContainText("Capacity is starting");

  await page.getByLabel("Simulation timeline").fill("8");
  const compute = page.locator('[data-id="n2"]');
  await expect(compute.locator(".cost-up")).toBeVisible();
  await expect(compute.locator(".accrued-cost")).toContainText("5 active");

  await page.getByRole("link", { name: "Open full workspace" }).click();
  await expect(architecture).toHaveValue("My working board");
});

test("the demo starts and shows an on-canvas explanation on a phone-sized viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/demo");
  await page.getByRole("button", { name: "Run guided demo", exact: true }).click();
  await page.getByRole("button", { name: "Pause story" }).click();
  await page.getByRole("button", { name: "Next service" }).click();
  await expect(page.locator(".story-bubble")).toContainText("Traffic surge hits here");
  await expect(page.getByRole("link", { name: "Open full workspace" })).toBeVisible();
});
