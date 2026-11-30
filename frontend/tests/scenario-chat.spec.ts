import { test, expect } from "@playwright/test";
const board = {
  name: "Cache-aside shop",
  nodes: [
    {
      id: "app",
      type: "service",
      position: { x: 100, y: 350 },
      data: {
        service: "AWS:ec2",
        label: "Web",
        replicas: 1,
        retries: 0,
        breaker: false,
        capacity: 1000,
        rate: 0.05,
        storage_gb: 100,
        buffer_seconds: 8,
      },
    },
    {
      id: "cache",
      type: "service",
      position: { x: 650, y: 100 },
      data: {
        service: "AWS:elasticache",
        label: "Catalog cache",
        replicas: 1,
        retries: 0,
        breaker: false,
        capacity: 5000,
        rate: 0.04,
        storage_gb: 100,
        buffer_seconds: 8,
      },
    },
    {
      id: "db",
      type: "service",
      position: { x: 650, y: 650 },
      data: {
        service: "AWS:rds",
        label: "Orders",
        replicas: 1,
        retries: 0,
        breaker: false,
        capacity: 60,
        rate: 0.12,
        storage_gb: 100,
        buffer_seconds: 8,
      },
    },
    {
      id: "edge",
      type: "service",
      position: { x: -420, y: 350 },
      data: {
        service: "AWS:cloudfront",
        label: "Edge",
        replicas: 1,
        retries: 0,
        breaker: false,
        capacity: 10000,
        rate: 0.085,
        storage_gb: 100,
        buffer_seconds: 8,
      },
    },
  ],
  edges: [
    { id: "a", source: "app", target: "cache" },
    { id: "b", source: "app", target: "db" },
    { id: "c", source: "edge", target: "app" },
  ],
};
test("cache conversation checks targets and origin, applies modeled effects, and tells the story on canvas", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.addInitScript(
    (b) => localStorage.setItem("chaos-board-v2", JSON.stringify(b)),
    board,
  );
  await page.goto("/");
  await expect(page.locator(".cloud-node")).toHaveCount(4);
  const chat = page.getByRole("region", {
    name: "Architecture fault conversation",
  });
  await chat
    .getByRole("button", { name: "Break the caching time limit" })
    .click();
  await expect(chat.getByRole("log")).toContainText("two different failures");
  await chat.getByRole("button", { name: /Expire too early/ }).click();
  const choices = chat.getByLabel("Compatible choices");
  await expect(choices.getByRole("button")).toHaveCount(2);
  await expect(choices).not.toContainText("Orders");
  await expect(choices).not.toContainText("Web");
  await choices.getByRole("button", { name: /Catalog cache/ }).click();
  await expect(chat.getByRole("log")).toContainText("Where do cache misses go");
  await choices.getByRole("button", { name: /Orders/ }).click();
  await expect(chat).toContainText("Validated scenario");
  await chat.getByLabel("Affected · %").fill("100");
  await chat.getByLabel("Start · s").fill("10");
  await chat.getByRole("button", { name: "Use this scenario" }).click();
  await expect(page.locator(".active-scenario")).toContainText(
    "Premature cache expiration",
  );
  await page.screenshot({
    path: "../artifacts/cache-chat-plan.png",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Run simulation", exact: true })
    .click();
  await page.getByLabel("Simulation timeline").fill("3");
  await expect(page.getByLabel("Simulation phase")).toContainText("Baseline");
  await page.getByLabel("Simulation timeline").fill("10");
  const story = page.getByRole("complementary", {
    name: "Story for Catalog cache",
  });
  await expect(story).toContainText("Cache hit rate 0%");
  await expect(story).toContainText("Entries expire too early");
  await expect(
    page.locator('[data-id="cache"] .mechanism-meters'),
  ).toContainText("100 req/s");
  await page.screenshot({
    path: "../artifacts/cache-expiry-story.png",
    fullPage: true,
  });
  await page.getByLabel("Simulation timeline").fill("12");
  await expect(page.locator('[data-id="db"] .cloud-node')).toHaveClass(
    /degraded|failed/,
  );
  await expect(page.locator('[data-id="app"] .cloud-node')).toHaveClass(
    /degraded|failed/,
  );
  expect(errors).toEqual([]);
});
test("unsupported requests and incompatible nodes do not create an executable plan", async ({
  page,
}) => {
  await page.addInitScript(
    (b) => localStorage.setItem("chaos-board-v2", JSON.stringify(b)),
    board,
  );
  await page.goto("/");
  await expect(page.locator(".cloud-node")).toHaveCount(4);
  await page
    .getByLabel("Agent instruction")
    .fill("make Web cache entries expire early");
  await page.getByRole("button", { name: "Send fault message" }).click();
  await expect(page.getByRole("log")).toContainText("not compatible");
  await expect(page.getByLabel("Compatible choices")).not.toContainText("Web");
  await page.getByRole("button", { name: "New fault conversation" }).click();
  await page
    .getByLabel("Agent instruction")
    .fill("break consensus and duplicate all payments");
  await page.getByRole("button", { name: "Send fault message" }).click();
  await expect(page.getByRole("log")).toContainText("cannot represent");
  await expect(
    page.getByRole("button", { name: "Use this scenario" }),
  ).toHaveCount(0);
});

test("a composed scenario visits both targets at their configured injection times", async ({
  page,
}) => {
  await page.addInitScript(
    (b) => localStorage.setItem("chaos-board-v2", JSON.stringify(b)),
    board,
  );
  await page.goto("/");
  await expect(page.locator(".cloud-node")).toHaveCount(4);
  await page
    .getByLabel("Agent instruction")
    .fill("slow Orders for 10 seconds then outage on Web for 5 seconds");
  await page.getByRole("button", { name: "Send fault message" }).click();
  await expect(page.locator(".chat-plan")).toContainText("2 steps");
  await page.getByRole("button", { name: "Use this scenario" }).click();
  await page
    .getByRole("button", { name: "Run simulation", exact: true })
    .click();
  await page.getByLabel("Simulation timeline").fill("3");
  await expect(
    page.getByRole("complementary", { name: "Story for Orders" }),
  ).toContainText("Added latency hits here");
  await page.getByLabel("Simulation timeline").fill("13");
  // Orders recovers at the same timestamp Web receives its fault; both beats remain available.
  const next = page.getByRole("button", { name: "Next service", exact: true });
  if (
    (await page
      .getByRole("complementary", { name: "Story for Web" })
      .count()) === 0
  )
    await next.click();
  await expect(
    page.getByRole("complementary", { name: "Story for Web" }),
  ).toContainText("Availability loss hits here");
  await expect(page.locator('[data-id="app"] .cloud-node')).toHaveClass(
    /failed/,
  );
});

test("custom RDS table error is clarified, reviewed and shown verbatim in the canvas story", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  const customBoard = structuredClone(board);
  const db = customBoard.nodes.find(n => n.id === "db")!;
  db.data.capacity = 1000;
  (db.data as any).projectArtifacts = {role: "schema", files: {"database/schema.sql": "CREATE TABLE orders(id int); CREATE TABLE products(id int);"}};
  await page.addInitScript(b => localStorage.setItem("chaos-board-v2", JSON.stringify(b)), customBoard);
  await page.goto("/");
  await expect(page.locator(".cloud-node")).toHaveCount(4);
  const chat = page.getByRole("region", {name: "Architecture fault conversation"});
  await chat.getByLabel("Agent instruction").fill("actually make the rds table return an error when called on");
  await chat.getByRole("button", {name: "Send fault message"}).click();
  await expect(chat.getByRole("log")).toContainText("Which table");
  await expect(chat.getByRole("log")).not.toContainText("not compatible");
  await chat.getByRole("button", {name: /orders Imported from database\/schema.sql/}).click();
  await expect(chat.getByRole("log")).toContainText("What exact error");
  await chat.getByLabel("Custom scenario detail").fill("P1001|Inventory reservation rejected for this test");
  await chat.getByRole("button", {name: "Use this detail"}).click();
  await expect(chat.getByLabel("Custom behavior contract")).toContainText("P1001");
  await expect(chat.getByLabel("Custom behavior contract")).toContainText("SELECT orders");
  await chat.getByRole("button", {name: "Use this scenario"}).click();
  await expect(page.locator(".active-scenario")).toContainText("P1001");
  await page.screenshot({path:"../artifacts/custom-call-plan.png",fullPage:true});
  await page.getByRole("button", {name:"Run simulation",exact:true}).click();
  await page.getByLabel("Simulation timeline").fill("3");
  const story = page.getByRole("complementary", {name:"Story for Orders"});
  await expect(story).toContainText("SELECT orders");
  await expect(story).toContainText("P1001: Inventory reservation rejected for this test");
  await expect(page.locator('[data-id="db"] .behavior-observed')).toContainText("100 / 100 calls");
  await expect(page.locator('[data-id="db"] .cloud-node')).toHaveClass(/failed/);
  await page.screenshot({path:"../artifacts/custom-call-story.png",fullPage:true});
  await page.getByLabel("Simulation timeline").fill("4");
  await expect(page.locator('[data-id="app"] .cloud-node')).toHaveClass(/failed/);
  await page.getByLabel("Simulation timeline").fill("35");
  await expect(page.locator('[data-id="db"] .cloud-node')).toHaveClass(/healthy/);
  await expect(page.locator('[data-id="db"] .behavior-observed')).toHaveCount(0);
  expect(errors).toEqual([]);
});
