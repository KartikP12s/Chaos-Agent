import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";

const repository = {
  "aws/template.yaml": `Resources:
  Frontend: {Type: 'AWS::Amplify::App'}
  Relay: {Type: 'AWS::Transfer::Server'}
`,
  "azure/main.tf":
    'resource "azurerm_static_web_app" "site" { name = "portal" }',
  "google/firebase.json": '{"hosting":{"public":"dist"}}',
};

test("discovered services and patterns are reusable after an import and reload", async ({
  page,
  request,
}) => {
  const archive = execFileSync(
    "python3",
    [
      "-c",
      "import io,json,sys,zipfile; b=io.BytesIO(); z=zipfile.ZipFile(b,'w'); [z.writestr('repo/'+p,s) for p,s in json.load(sys.stdin).items()]; z.close(); sys.stdout.buffer.write(b.getvalue())",
    ],
    { input: JSON.stringify(repository) },
  );
  await page.goto("/");
  await page
    .getByRole("button", { name: "Import project", exact: true })
    .click();
  await page
    .getByLabel("Project ZIP")
    .setInputFiles({
      name: "services.zip",
      mimeType: "application/zip",
      buffer: archive,
    });
  await expect(page.getByLabel("Service type for Frontend")).toHaveValue(
    "AWS:amplify",
  );
  await page
    .getByRole("button", { name: "Load reviewed architecture" })
    .click();
  await expect(page.locator(".inventory-only-node")).toContainText("Relay");
  await page.reload();
  await page.getByRole("button", { name: "Discovered", exact: true }).click();
  await expect(page.getByTitle("Add Azure Static Web Apps")).toBeVisible();
  await expect(page.getByTitle("Add Firebase Hosting")).toBeVisible();
  await page.getByTitle("Add AWS Amplify Hosting").click();
  await expect(page.locator(".react-flow__node")).toHaveCount(3);
  const catalog = await (await request.get("/api/cloud/catalog")).json();
  expect(
    catalog.services.filter((entry: any) => entry.id === "AWS:amplify"),
  ).toHaveLength(1);
  await page
    .getByRole("button", { name: "Design patterns", exact: true })
    .click();
  const pattern = page
    .locator(".library-pattern")
    .filter({ hasText: "Managed web hosting" })
    .filter({ hasText: "AWS" })
    .first();
  await pattern.getByRole("button", { name: "Add example" }).click();
  await expect(page.locator(".react-flow__node")).toHaveCount(4);
  const result = page.waitForResponse((response) =>
    response.url().endsWith("/api/cloud/simulate"),
  );
  await page.getByRole("button", { name: "Run simulation" }).click();
  const response = await result;
  expect(response.ok()).toBeTruthy();
  expect(
    response
      .request()
      .postDataJSON()
      .nodes.map((node: any) => node.service),
  ).toEqual(["AWS:amplify", "AWS:amplify", "AWS:amplify"]);
});
