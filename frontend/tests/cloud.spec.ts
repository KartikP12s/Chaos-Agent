import { test, expect } from "@playwright/test";
test("build, inspect, plan, simulate, scrub, and persist a cloud architecture", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(page.locator(".cloud-node")).toHaveCount(6);
  await page.screenshot({ path: "../artifacts/workbench.png", fullPage: true });
  await page.getByRole("button", { name: "Azure", exact: true }).click();
  await page.getByTitle("Add Virtual Machines").click();
  await expect(page.locator(".cloud-node")).toHaveCount(7);
  await page.getByLabel("Service label").fill("worker-east");
  await page.getByRole("button", { name: "Delete selected service" }).click();
  await expect(page.locator(".cloud-node")).toHaveCount(6);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(page.locator(".cloud-node")).toHaveCount(7);
  await page.getByRole("button", { name: "Templates", exact: true }).click();
  await page.getByRole("button", { name: /A real-time data platform/ }).click();
  await expect(page.locator(".cloud-node")).toHaveCount(6);
  await page.getByLabel("Agent instruction").fill("slow BigQuery down");
  await page.getByRole("button", { name: "Send fault message", exact: true }).click();
  await expect(page.locator(".chat-plan")).toContainText("Validated scenario");
  await page.getByRole("button",{name:"Use this scenario",exact:true}).click();
  await expect(page.getByLabel("Target service")).toHaveValue("n4");
  await page.getByRole("button", { name: "Run simulation" }).click();
  await expect(page.locator(".frame-badge")).toBeVisible();
  await page.getByLabel("Simulation timeline").fill("10");
  await expect(page.locator(".cloud-node.degraded").first()).toBeVisible();
  await page.getByRole("button", { name: "Impact", exact: true }).click();
  await expect(page.locator(".impact-grid")).toContainText(
    "Modeled path latency",
  );
  await page.screenshot({
    path: "../artifacts/workbench-simulation.png",
    fullPage: true,
  });
  const dl = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Download simulation results" })
    .click();
  expect((await dl).suggestedFilename()).toBe("simulation-report.json");
  await page.reload();
  await expect(page.locator(".cloud-node")).toHaveCount(6);
  await expect(page.getByLabel("Architecture name")).toHaveValue(
    "A real-time data platform",
  );
  expect(errors).toEqual([]);
});
test("new board, canvas drop, cost sources, and compact layout", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.locator(".cloud-node")).toHaveCount(6);
  await page.getByRole("button", { name: "New board" }).click();
  await expect(page.locator(".cloud-node")).toHaveCount(0);
  const transfer = await page.evaluateHandle(() => {
    const d = new DataTransfer();
    d.setData("application/cloud-service", "AWS:lambda");
    return d;
  });
  await page
    .locator(".canvas")
    .dispatchEvent("drop", {
      dataTransfer: transfer,
      clientX: 650,
      clientY: 300,
    });
  await expect(page.locator(".cloud-node")).toHaveCount(1);
  await page.locator(".cost-preview button").click();
  await expect(page.getByRole("dialog")).toContainText("million requests");
  await page.getByLabel("Close dialog").click();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "../artifacts/workbench-mobile.png",
    fullPage: true,
  });
});

test('draw and undo a dependency connection', async ({page}) => {
 await page.goto('/');
 await expect(page.locator('.cloud-node')).toHaveCount(6);
 await expect(page.locator('.react-flow__edge')).toHaveCount(5);
 const from=await page.locator('[data-id="n0"] .react-flow__handle-right').boundingBox();
 const to=await page.locator('[data-id="n5"] .react-flow__handle-left').boundingBox();
 expect(from).toBeTruthy();expect(to).toBeTruthy();
 await page.mouse.move(from!.x+from!.width/2,from!.y+from!.height/2);
 await page.mouse.down();await page.mouse.move(to!.x+to!.width/2,to!.y+to!.height/2,{steps:15});await page.mouse.up();
 await expect(page.locator('.react-flow__edge')).toHaveCount(6);
 await page.getByTitle('Undo',{exact:true}).click();
 await expect(page.locator('.react-flow__edge')).toHaveCount(5);
});
