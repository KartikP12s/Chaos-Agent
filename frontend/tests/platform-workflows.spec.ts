import { test, expect } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
test("imports the independently scanned ClaimLens project and reviews source facts", async ({
  page,
}) => {
  const path = "../artifacts/claimlens-import/discovery.json";
  test.skip(!existsSync(path), "Run scripts/check_public_imports.py --save-claimlens first.");
  const project = JSON.parse(
    readFileSync(path, "utf8"),
  );
  await page.route("**/api/projects/github", (route) =>
    route.fulfill({ json: project }),
  );
  await page.goto("/");
  await page
    .getByRole("button", { name: "Import project", exact: true })
    .click();
  await page
    .getByLabel("GitHub repository")
    .fill("https://github.com/KartikP12s/claimlens-ai-claims-processing");
  await page.getByRole("button", { name: "Scan GitHub repository" }).click();
  const profile = page.getByLabel("Architecture profile");
  await expect(profile).toHaveValue("aws:deploy/template.yaml");
  await expect(page.getByLabel("Service type for Textract OCR")).toHaveValue(
    "AWS:textract",
  );
  await expect(
    page.getByLabel("Service type for Workflow", { exact: true }),
  ).toHaveValue("AWS:stepfunctions");
  await expect(page.getByText(/Optional existing endpoint/)).toBeVisible();
  await profile.selectOption("local");
  await expect(
    page.getByText(/Review architecture · 5 services/),
  ).toBeVisible();
  await expect(page.getByLabel("Service type for api")).toHaveValue(
    "Local:container",
  );
  await expect(page.getByText(/includes local Tesseract OCR/)).toBeVisible();
  await profile.selectOption("aws:deploy/template.yaml");
  await page.getByText(/Source evidence · 11 routes/).click();
  await expect(
    page.getByText(/GET \/api\/me — backend\/claimlens\/main.py/),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Load reviewed architecture" })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator(".react-flow__node")).toHaveCount(17);
  await expect(
    page
      .locator(".react-flow__node")
      .getByText("Textract OCR", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Run simulation", exact: true })
    .click();
  await expect(page.getByLabel("Simulation timeline")).toBeVisible();
  await page.screenshot({
    path: "../artifacts/claimlens-import/browser.png",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Verify change", exact: true })
    .click();
  await expect(
    page.getByRole("dialog", { name: "Verify a code change" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Create reviewable candidate" }),
  ).toBeDisabled();
});

test("shows measured ClaimLens improvement from paired local runs", async ({
  page,
  request,
}) => {
  const path = "../artifacts/claimlens-validation/comparison.json";
  test.skip(!existsSync(path), "Generate the ClaimLens comparison using docs/platform-workflows.md.");
  const comparison = JSON.parse(
    readFileSync(path, "utf8"),
  );
  const response = await request.get("/api/connected/runs/" + comparison.after);
  expect(response.ok()).toBeTruthy();
  const run = await response.json();
  await page.goto("/");
  await page
    .getByRole("button", { name: "Connected system", exact: true })
    .click();
  await page
    .getByLabel("Connected environment")
    .selectOption(run.environment_id);
  await expect(page.getByLabel("Connected environment")).toBeEnabled();
  await page.getByRole("button", { name: "Evidence", exact: true }).click();
  await page.getByLabel("Recorded connected run").selectOption(run.id);
  await expect(
    page.getByText("Acceptance passed", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Explain with evidence links" })
    .click();
  await expect(
    page.getByText("Journey second: HTTP 200", { exact: true }).first(),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Compare & improve", exact: true })
    .click();
  await page.getByLabel("Baseline run ID").fill(comparison.before);
  await page
    .getByRole("button", { name: "Compare evidence", exact: true })
    .click();
  await expect(
    page.getByText("Improvement verified for this experiment", { exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "../artifacts/claimlens-validation/comparison-browser.png",
    fullPage: true,
  });
});
