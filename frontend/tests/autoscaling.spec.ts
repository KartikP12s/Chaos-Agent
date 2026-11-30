import { test, expect } from "@playwright/test";
test("guided autoscaling, hourly burn, accrued cost and spatial view", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(page.locator(".cloud-node")).toHaveCount(6);
  await page.getByRole("button", { name: "Templates", exact: true }).click();
  await page.getByRole("button", { name: /Elastic web tier/ }).click();
  await page.getByRole("button", { name: /Traffic surge/ }).click();
  await page.getByRole("button", { name: "Run simulation" }).click();
  await expect(page.locator(".stage-director")).toBeVisible();
  await page.getByLabel("Simulation timeline").fill("3");
  const ec2 = page.locator('[data-id="n2"]');
  await expect(ec2.locator(".live-explanation")).toContainText(
    "Scaling requested",
  );
  await expect(ec2.locator(".accrued-cost")).toContainText("1 active");
  await expect(ec2.locator('.replica-enclosure')).toBeVisible();
  await expect(ec2.locator('.replica-instance.running')).toHaveCount(1);
  await expect(ec2.locator('.replica-instance.starting')).toHaveCount(4);
  await page.waitForTimeout(750);
  await page.screenshot({path:'../artifacts/autoscaling-group-starting.png',fullPage:true});
  await page.getByLabel("Simulation timeline").fill("8");
  await expect(ec2.locator(".cost-up")).toBeVisible();
  await expect(ec2.locator(".node-cost")).toContainText("/hr");
  await expect(ec2.locator(".accrued-cost")).toContainText("5 active");
  await expect(ec2.locator('.replica-instance.running')).toHaveCount(5);
  await expect(ec2.locator('.replica-instance.starting')).toHaveCount(0);
  await page.getByLabel("Next simulation step").click();
  await expect(page.locator(".stage-index")).toContainText("09");
  await expect
    .poll(() =>
      page
        .locator(".react-flow__viewport")
        .evaluate((e) => new DOMMatrix(getComputedStyle(e).transform).a),
    )
    .toBeCloseTo(1, 1);
  await page.screenshot({
    path: "../artifacts/guided-autoscaling.png",
    fullPage: true,
  });
  await page.getByTitle("Toggle spatial view").click();
  await expect(page.locator(".spatial-view")).toBeVisible();
  await expect(
    page.locator(".spatial-view canvas,.spatial-view .spatial-fallback"),
  ).toBeVisible();
  await page.screenshot({
    path: "../artifacts/spatial-observatory.png",
    fullPage: true,
  });
  await page.getByTitle("Toggle spatial view").click();
  await expect(page.locator(".spatial-view")).toHaveCount(0);
  await page.getByLabel("Simulation timeline").fill("33");
  await expect(ec2.locator('.replica-instance.draining')).toHaveCount(4);
  await page.getByLabel("Simulation timeline").fill("38");
  await expect(ec2.locator('.replica-instance.running')).toHaveCount(1);
  await expect(ec2.locator('.replica-instance.draining')).toHaveCount(0);
  expect(errors).toEqual([]);
});
