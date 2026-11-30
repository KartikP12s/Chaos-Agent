import { test, expect } from "@playwright/test";

test("mobile layout, draft approval, and navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/docker");
  await expect(
    page.getByRole("button", { name: "New investigation" }),
  ).toBeEnabled();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "../artifacts/dashboard-mobile.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "New investigation" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Keep as draft" }).click();
  await expect(
    page.getByRole("button", { name: "Review experiment" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Configuration", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Execution boundary" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("emergency stop cleans up an active fault", async ({ request }) => {
  const created = await request.post("/api/runs");
  const run = await created.json();
  const approval = await request.post(`/api/runs/${run.id}/approve`, {
    data: { approved: true },
  });
  expect(approval.ok()).toBeTruthy();
  await expect
    .poll(
      async () =>
        (await (await request.get("/api/status")).json()).lab.fault_active,
      { timeout: 15000 },
    )
    .toBe(true);
  expect((await request.post("/api/stop", { data: {} })).ok()).toBeTruthy();
  const stopped = await (await request.get(`/api/runs/${run.id}`)).json();
  expect(stopped.state).toBe("stopped");
  expect(stopped.verified).toBe(false);
  expect(stopped.cleanup_errors).toEqual([]);
  expect(
    (await (await request.get("/api/status")).json()).lab.fault_active,
  ).toBe(false);
});

test('proxy expires faults without orchestrator cleanup', async ({request}) => {
  try {
    const fault = await request.post('http://127.0.0.1:18081/fault', {data:{duration_seconds:0.3}});
    expect(fault.ok()).toBeTruthy();
    expect((await (await request.get('http://127.0.0.1:18081/health')).json()).fault_active).toBe(true);
    await expect.poll(async () => (await (await request.get('http://127.0.0.1:18081/health')).json()).fault_active, {timeout:3000}).toBe(false);
  } finally {
    await request.post('http://127.0.0.1:18081/reset');
  }
});
test("approved local experiment produces evidence and a verified patch", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/docker");
  await expect(
    page.getByRole("heading", { name: "Overview", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "New investigation" }),
  ).toBeEnabled();
  await page.screenshot({
    path: "../artifacts/dashboard-before.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "New investigation" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "A small, intentional failure." }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Approve & run experiment" }).click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await expect(
    page.getByRole("button", { name: "Emergency stop" }),
  ).toBeVisible();
  await expect(page.getByText("Resilience, backed by evidence.")).toBeVisible({
    timeout: 120000,
  });
  await page.getByRole("button", { name: "Diagnosis", exact: true }).click();
  await expect(
    page.getByText("Deterministic analysis", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Patch", exact: true }).click();
  await expect(page.locator(".diff")).toContainText("timeout=0.25");
  await page.screenshot({
    path: "../artifacts/dashboard-verified.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Evidence", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Evidence", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Download raw samples" }),
  ).toHaveCount(5);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Full report" }).click();
  expect((await download).suggestedFilename()).toMatch(/^chaos-.*\.json$/);
  expect(errors).toEqual([]);
});
