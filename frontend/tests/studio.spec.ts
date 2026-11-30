import { test, expect } from "@playwright/test";
test("real Python evidence, source change, controlled comparison, and responsive studio", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/studio");
  await expect(
    page.getByRole("heading", { name: /Find the breaking point/ }),
  ).toBeVisible();
  await expect(page.getByLabel("Source code")).toContainText(
    "request('inventory')",
  );
  await page.screenshot({
    path: "../artifacts/studio-desktop.png",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Run experiment", exact: true })
    .click();
  await expect(page.locator(".run-summary")).toContainText(
    "Acceptance failed",
    { timeout: 90000 },
  );
  await page
    .locator(".phase-strip")
    .getByRole("button", { name: /Introduce the fault/ })
    .click();
  await expect(page.locator(".trace-detail")).toContainText("HTTP 503");
  await expect(page.locator(".call-span")).toContainText("app.py:9");
  await expect(page.locator(".call-span")).toContainText("Injected status");
  await page.locator('.evidence-section').getByRole('button',{name:'Replay request',exact:true}).click();
  await expect(page.locator('.scene-story')).toContainText('A request enters the handler');
  await page.getByRole('button',{name:'Pause request story',exact:true}).click();
  await expect(page.locator('.scene-story')).toBeVisible();
  await page.getByRole('button',{name:'Next request stage',exact:true}).click();
  await page.getByRole('button',{name:'Next request stage',exact:true}).click();
  await expect(page.locator('.scene-story')).toContainText('HTTP 503');
  await page.screenshot({path:'../artifacts/studio-story.png'});
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Try catalog fallback" }).click();
  await page
    .getByRole("button", { name: "Run experiment", exact: true })
    .click();
  await expect(page.locator(".run-summary")).toContainText("Acceptance met", {
    timeout: 90000,
  });
  await page.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(page.locator(".comparison-result")).toContainText(
    "+1 passing invocations",
  );
  await page
    .locator(".phase-strip")
    .getByRole("button", { name: /Introduce the fault/ })
    .click();
  await expect(page.locator(".response-block")).toContainText(
    '"checkout_enabled": false',
  );
  await page.screenshot({
    path: "../artifacts/studio-evidence.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(
    page.getByRole("heading", { name: /Find the breaking point/ }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "../artifacts/studio-mobile.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});
test("connected backend sends real HTTP, fault substitutes call, Node records source", async ({
  page,
}) => {
  await page.goto("/studio");
  await page.getByRole("button", { name: "Node 22 preset" }).click();
  await expect(page.getByLabel("Source code")).toContainText("exports.handler");
  await page.getByLabel("Dependency mode").selectOption("connected");
  await page.getByRole("button", { name: "Connect an endpoint" }).click();
  const dialog = page.getByRole("dialog");
  await dialog
    .getByLabel("Allow this local or private-network endpoint")
    .check();
  await dialog
    .getByLabel("I own this endpoint or have permission to test it")
    .check();
  await dialog
    .getByRole("button", { name: "Connect endpoint", exact: true })
    .click();
  await expect(dialog).not.toBeVisible();
  await page
    .getByRole("button", { name: "Run experiment", exact: true })
    .click();
  await expect(page.locator(".run-summary")).toContainText(
    "Acceptance failed",
    { timeout: 90000 },
  );
  await expect(page.locator(".trace-detail")).toContainText(
    "Actual HTTP request",
  );
  await expect(page.locator(".call-span")).toContainText("index.cjs:");
  await page
    .locator(".phase-strip")
    .getByRole("button", { name: /Introduce the fault/ })
    .click();
  await expect(page.locator(".call-span")).toContainText(
    "Substituted dependency response",
  );
  await expect(page.locator(".trace-detail")).toContainText("HTTP 503");
});
