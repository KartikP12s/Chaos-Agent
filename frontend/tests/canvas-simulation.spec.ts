import { test, expect } from "@playwright/test";
test("connect cards without dragging and reject cycles", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".cloud-node")).toHaveCount(6);
  await expect(page.locator(".react-flow__edge")).toHaveCount(5);
  await page
    .getByRole("button", { name: "Connect from CloudFront", exact: true })
    .click();
  await expect(page.getByRole("status")).toContainText("Click any destination");
  await page.locator('[data-id="n5"] .node-main').click();
  await expect(page.locator(".react-flow__edge")).toHaveCount(6);
  await page
    .getByRole("button", { name: "Connect from S3", exact: true })
    .click();
  await page.getByLabel("Destination service").selectOption("n0");
  await expect(page.getByRole("status")).toContainText("cycle");
  await expect(page.locator(".react-flow__edge")).toHaveCount(6);
  await page.keyboard.press("Escape");
  await expect(page.locator(".connection-guide")).toHaveCount(0);
});
for (const fault of [
  "Traffic surge",
  "Unavailable",
  "Slow response",
  "Rate limited",
]) {
  test(`${fault}: readable per-service activity, failure and costs`, async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("/");
    await expect(page.locator(".cloud-node")).toHaveCount(6);
    await page.getByRole("button", { name: "Templates", exact: true }).click();
    await page.getByRole("button", { name: /Event-driven commerce/ }).click();
    await page.getByRole("button", { name: new RegExp(fault) }).click();
    await page.getByLabel("Target service").selectOption("n1");
    await page.getByLabel("Request rate").fill("500");
    const originalWidth = await page
      .locator(".canvas")
      .evaluate((e) => e.clientWidth);
    await page.getByRole("button", { name: "Run simulation" }).click();
    await expect(page.locator(".workbench")).toHaveClass(/focus-mode/);
    await page.getByLabel("Simulation timeline").fill("8");
    expect(
      await page.locator(".canvas").evaluate((e) => e.clientWidth),
    ).toBeGreaterThan(originalWidth + 300);
    const target = page.locator('[data-id="n1"]');
    await expect(target.locator(".traffic-stage")).toHaveClass(
      new RegExp(
        fault === "Traffic surge"
          ? "overload"
          : fault === "Unavailable"
            ? "outage"
            : fault === "Slow response"
              ? "latency"
              : "throttle",
      ),
    );
    await expect(target.locator(".node-incident")).toHaveClass(
      /incident-active/,
    );
    await page.getByLabel("Follow story").uncheck();
    await page.getByRole("button", { name: "Fit View", exact: true }).click();
    await target.locator(".node-incident").click();
    await expect(target.locator(".incident-detail")).toContainText(
      "modeled failed requests",
    );
    await expect(page.locator(".node-cost")).toHaveCount(6);
    await expect(page.locator(".flow-person").first()).toBeVisible();
    expect(
      await page
        .locator(".flow-person")
        .first()
        .evaluate((e) => getComputedStyle(e).animationPlayState),
    ).toBe("paused");
    if (fault === "Traffic surge") {
      await expect(target.locator(".cost-up")).toBeVisible();
      await page.screenshot({
        path: "../artifacts/canvas-overload.png",
        fullPage: true,
      });
      await page.getByLabel("Simulation timeline").fill("40");
      await expect(target.locator(".cost-flat")).toBeVisible();
      await expect(target.locator(".node-status")).toHaveText("healthy");
    }
    expect(errors).toEqual([]);
  });
}
