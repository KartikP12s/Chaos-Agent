import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";

const files = {
  "azure/template.json": JSON.stringify({
    $schema:
      "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
    resources: [
      { type: "Microsoft.Storage/storageAccounts", name: "uploads" },
      {
        type: "Microsoft.Web/sites",
        name: "ocr-api",
        kind: "functionapp,linux",
        dependsOn: [
          "[resourceId('Microsoft.Storage/storageAccounts', 'uploads')]",
        ],
      },
      {
        type: "Microsoft.ManagedIdentity/userAssignedIdentities",
        name: "worker-identity",
      },
    ],
  }),
  "gcp/main.tf": `
resource "google_pubsub_topic" "uploads" { name = "uploads" }
resource "google_cloud_run_v2_service" "worker" { name = "worker" }
resource "google_pubsub_subscription" "ocr" {
  topic = google_pubsub_topic.uploads.id
  push_config { push_endpoint = google_cloud_run_v2_service.worker.uri }
}
`,
  "aws/template.yaml": "Resources:\n  Documents: {Type: 'AWS::S3::Bucket'}\n",
};

test("loads provider-specific profiles and keeps configuration links outside the simulation", async ({
  page,
}) => {
  const archive = execFileSync(
    "python3",
    [
      "-c",
      "import io,json,sys,zipfile; b=io.BytesIO(); z=zipfile.ZipFile(b,'w'); [z.writestr('repo/'+p,s) for p,s in json.load(sys.stdin).items()]; z.close(); sys.stdout.buffer.write(b.getvalue())",
    ],
    { input: JSON.stringify(files) },
  );
  await page.goto("/");
  await page
    .getByRole("button", { name: "Import project", exact: true })
    .click();
  await page.getByLabel("Project ZIP").setInputFiles({
    name: "multi-cloud.zip",
    mimeType: "application/zip",
    buffer: archive,
  });
  const profile = page.getByLabel("Architecture profile");
  await profile.selectOption("arm:azure/template.json");
  await expect(page.getByLabel("Service type for ocr-api")).toHaveValue(
    "Azure:functions",
  );
  await page
    .getByRole("button", { name: "Load reviewed architecture" })
    .click();
  await expect(page.locator(".react-flow__node")).toHaveCount(3);
  await expect(page.locator(".inventory-only-node")).toContainText(
    "worker-identity",
  );
  await expect(page.locator(".react-flow__edge")).toHaveCount(1);
  await expect(page.getByLabel("Target service").locator("option")).toHaveCount(
    2,
  );
  const completed = page.waitForResponse((response) =>
    response.url().endsWith("/api/cloud/simulate"),
  );
  await page
    .getByRole("button", { name: "Run simulation", exact: true })
    .click();
  const response = await completed;
  expect(response.ok()).toBeTruthy();
  expect(response.request().postDataJSON().edges).toEqual([]);
  expect(
    response
      .request()
      .postDataJSON()
      .nodes.map((node: any) => node.service),
  ).toEqual(["Azure:storage-account", "Azure:functions"]);

  await page.goto("/");
  await page
    .getByRole("button", { name: "Import project", exact: true })
    .click();
  await page
    .getByLabel("Project ZIP")
    .setInputFiles({
      name: "multi-cloud.zip",
      mimeType: "application/zip",
      buffer: archive,
    });
  await profile.selectOption("terraform:gcp");
  await expect(
    page.getByLabel("Service type for google_cloud_run_v2_service.worker"),
  ).toHaveValue("GCP:run");
  await page
    .getByRole("button", { name: "Load reviewed architecture" })
    .click();
  await expect(page.locator(".react-flow__node")).toHaveCount(3);
  const gcpSimulation = page.waitForResponse((response) =>
    response.url().endsWith("/api/cloud/simulate"),
  );
  await page
    .getByRole("button", { name: "Run simulation", exact: true })
    .click();
  const gcp = await gcpSimulation;
  expect(gcp.ok()).toBeTruthy();
  expect(gcp.request().postDataJSON().edges).toHaveLength(2);
});
