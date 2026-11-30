"""Exercise durable discovery without contacting a cloud deployment."""

import json

import httpx
import pytest

from chaos.cloud import Scenario, catalog, simulate
from chaos.library import enrich, official_reference, verify_reference
from chaos.project_import import discover


@pytest.fixture(autouse=True)
def library_db(tmp_path, monkeypatch):
    monkeypatch.setenv("FAULTLINE_CONNECTED_DB", str(tmp_path / "library.sqlite3"))


@pytest.mark.asyncio
async def test_amplify_is_added_on_scan_and_deduplicated_between_formats():
    files = {"stack.yaml": "Resources:\n  Frontend: {Type: AWS::Amplify::App}\n"}
    first = await enrich(discover(files, "Web"))
    assert first["library"]["added"] == ["AWS:amplify"]
    service = first["profiles"][0]["services"][0]
    assert service["service"] == "AWS:amplify" and not service["review_only"]
    assert service["patterns"] == ["Managed web hosting"]
    result = simulate(
        Scenario(
            nodes=[{"id": "web", "service": "AWS:amplify"}], edges=[], target="web"
        )
    )
    assert result["affected"] == 1
    next_scan = await enrich(
        discover(
            {"main.tf": 'resource "aws_amplify_app" "frontend" { name = "x" }'},
            "Terraform site",
        )
    )
    assert next_scan["library"]["added"] == []
    library = await catalog()
    assert sum(s["id"] == "AWS:amplify" for s in library["services"]) == 1
    assert any(p["name"] == "Managed web hosting" for p in library["patterns"])


@pytest.mark.asyncio
async def test_unknown_resource_is_researched_and_deploys_no_simulated_behavior(
    monkeypatch,
):
    async def confirm(client, kind, url):
        assert (kind, url) == (
            "AWS::Transfer::Server",
            "https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-transfer-server.html",
        )
        return True

    monkeypatch.setattr("chaos.library.verify_reference", confirm)
    project = await enrich(
        discover(
            {
                "stack.yaml": """Resources:
  Gateway: {Type: 'AWS::Transfer::Server'}
  Attachment: {Type: 'AWS::IAM::Policy'}
"""
            },
            "File relay",
        )
    )
    [entry] = project["library"]["services"]
    assert entry["inventory_only"] and entry["verification"] == "documented-resource"
    assert entry["rate"] == 0 and entry["documentation"].startswith(
        "https://docs.aws.amazon.com/"
    )
    assert project["profiles"][0]["services"][0]["service"] == entry["id"]
    with pytest.raises(ValueError, match="Unknown cloud service"):
        Scenario(
            nodes=[{"id": "file", "service": entry["id"]}], edges=[], target="file"
        )


@pytest.mark.asyncio
async def test_discovery_does_not_confuse_amplify_backend_with_amplify_hosting():
    source = 'import { defineBackend } from "@aws-amplify/backend"; export const backend = defineBackend({});'
    project = await enrich(
        discover(
            {
                "amplify/backend.ts": source,
                "package.json": json.dumps({"dependencies": {"aws-amplify": "6"}}),
            },
            "Gen2 site",
        )
    )
    assert project["library"]["added"] == ["AWS:amplify-backend"]
    [entry] = project["library"]["services"]
    assert entry["inventory_only"]
    assert "AWS:amplify" not in [s["id"] for s in (await catalog())["services"]]


@pytest.mark.asyncio
async def test_azure_static_and_firebase_are_registered_without_losing_the_provider():
    project = await enrich(
        discover(
            {
                "site/main.tf": 'resource "azurerm_static_web_app" "site" { name = "portal" }',
                "web/firebase.json": '{"hosting":{"public":"dist"}}',
            },
            "Portals",
        )
    )
    by_id = {s["id"]: s["provider"] for s in project["library"]["services"]}
    assert by_id == {"Azure:static-web-apps": "Azure", "GCP:firebase-hosting": "GCP"}


@pytest.mark.asyncio
async def test_explicit_event_flow_creates_a_reusable_pattern():
    project = await enrich(
        discover(
            {
                "main.tf": """
resource "google_pubsub_topic" "uploads" { name = "uploads" }
resource "google_cloud_run_v2_service" "worker" { name = "worker" }
resource "google_pubsub_subscription" "ocr" {
  topic = google_pubsub_topic.uploads.id
  push_config { push_endpoint = google_cloud_run_v2_service.worker.uri }
}
"""
            },
            "Pipeline",
        )
    )
    patterns = project["library"]["patterns"]
    route = next(p for p in patterns if p["id"].startswith("route:"))
    assert route["example"]["edges"] == [[0, 1], [1, 2]]
    assert [s["service"] for s in route["example"]["services"]] == [
        "GCP:pubsub",
        "GCP:pubsub",
        "GCP:run",
    ]
    assert any(
        "Event-driven delivery" in n.get("patterns", [])
        for n in project["profiles"][0]["services"]
    )


@pytest.mark.asyncio
async def test_docs_lookup_uses_fixed_provider_hosts_and_matches_resource_name():
    url = official_reference("GCP", "google_document_ai_processor")
    assert url.startswith(
        "https://raw.githubusercontent.com/hashicorp/terraform-provider-google/"
    )
    assert official_reference("AWS", "aws_../example.org") is None
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, text="Unrelated generic documentation")
    )
    async with httpx.AsyncClient(transport=transport) as client:
        assert not await verify_reference(client, "google_document_ai_processor", url)
