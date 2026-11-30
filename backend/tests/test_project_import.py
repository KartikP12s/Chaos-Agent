import io
import zipfile

import pytest
from chaos.project_import import discover, unpack


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for p, t in files.items():
            z.writestr(p, t)
    return b.getvalue()


def test_import_discovers_services_without_inventing_cloud_deployment():
    files = unpack(
        zipped(
            {
                "repo/compose.yaml": """services:
  api:
    build: ./api
    environment:
      DATABASE_URL: postgres://db/shop
    depends_on: [db, cache]
  db:
    image: postgres:16
  cache:
    image: redis:7
""",
                "repo/api/main.py": 'print("never executed")',
                "repo/.env": "SECRET",
                "repo/node_modules/lib/index.js": "ignored",
            }
        )
    )
    p = discover(files, "shop")
    assert len(p["manifest"]["services"]) == 3
    assert p["manifest"]["edges"] == [[0, 1]]
    assert p["manifest"]["services"][0]["files"] == ["api/main.py"]
    assert p["manifest"]["services"][2]["files"] == []
    assert "SECRET" not in str(p)
    assert [s["service"] for s in p["manifest"]["services"]] == [
        "Local:container",
        "Local:postgres",
        "Local:redis",
    ]
    assert [x["id"] for x in p["profiles"]] == ["local"]


def test_zip_path_escape_rejected():
    with pytest.raises(ValueError):
        unpack(zipped({"../outside.py": "x"}))


def test_application_manifest_fallback_does_not_invent_dependencies():
    p = discover({"package.json": "{}", "src/index.ts": "export const a = 1"}, "app")
    assert len(p["manifest"]["services"]) == 1 and p["manifest"]["edges"] == []
    assert p["findings"]


def test_unknown_infrastructure_image_is_not_attached_application_code():
    with pytest.raises(ValueError):
        discover(
            {"compose.yaml": "services:\n  mystery:\n    image: vendor/unknown\n"},
            "unknown",
        )


def test_sam_import_keeps_serverless_profile_separate_and_links_real_ocr():
    from chaos.cloud import Scenario, simulate

    files = {
        "compose.yaml": "services:\n  api:\n    build: .\n",
        "deploy/template.yaml": """
Transform: AWS::Serverless-2016-10-31
Resources:
  Uploads: {Type: 'AWS::S3::Bucket'}
  Starter:
    Type: AWS::Serverless::Function
    Properties:
      Handler: pkg.app.start
      Environment: {Variables: {STATE_MACHINE_ARN: !Ref Flow, S3_BUCKET: !Ref Uploads}}
      Events:
        Upload:
          Type: EventBridgeRule
          Properties:
            Pattern: {source: [aws.s3], detail: {bucket: {name: [!Ref Uploads]}}}
  Worker:
    Type: AWS::Serverless::Function
    Properties: {Handler: pkg.app.work}
  Flow:
    Type: AWS::Serverless::StateMachine
    Properties:
      DefinitionUri: workflow.json
      DefinitionSubstitutions: {WorkerArn: !GetAtt Worker.Arn}
""",
        "deploy/workflow.json": '{"States":{"OCR":{"Resource":"arn:aws:states:::lambda:invoke","Parameters":{"FunctionName":"${WorkerArn}"}}}}',
        "pkg/app.py": """import boto3
from .adapters import S3Storage, Textract
def start(event, context):
    storage = S3Storage()
    boto3.client('stepfunctions').start_execution()
def work(event, context):
    ocr = Textract()
""",
        "pkg/adapters.py": """import boto3
class Textract:
    def __init__(self):
        self.client = boto3.client('textract')
class S3Storage:
    def __init__(self):
        self.client = boto3.client('s3')
class Unused:
    def __init__(self):
        self.client = boto3.client('sagemaker-runtime')
""",
    }
    local, aws = discover(files, "Demo")["profiles"]
    assert [s["service"] for s in local["services"]] == ["Local:container"]
    names = [s["label"] for s in aws["services"]]
    edges = {(names[a], names[b]) for a, b in aws["edges"]}
    assert {
        ("Uploads", "Starter Upload rule"),
        ("Starter Upload rule", "Starter"),
        ("Starter", "Flow"),
        ("Flow", "Worker"),
        ("Worker", "Textract OCR"),
    } == edges
    assert "SageMaker endpoint" not in names
    assert any(
        names[r["source"]] == "Starter"
        and names[r["target"]] == "Uploads"
        and not r["modeled"]
        for r in aws["relationships"]
    )
    assert aws["services"][names.index("Textract OCR")]["files"] == []
    scenario = Scenario(
        nodes=[
            {"id": str(i), "service": s["service"]}
            for i, s in enumerate(aws["services"])
        ],
        edges=[{"source": str(a), "target": str(b)} for a, b in aws["edges"]],
        target=str(names.index("Textract OCR")),
    )
    assert simulate(scenario)["affected"] > 0


def topology(profile):
    labels = [s["label"] for s in profile["services"]]
    return {(labels[a], labels[b]) for a, b in profile["edges"]}


def test_terraform_preserves_multicloud_identity_and_local_module_references():
    files = unpack(
        zipped(
            {
                "repo/deploy/main.tf": """
resource "azurerm_storage_account" "uploads" { name = "devuploads" }
resource "azurerm_linux_function_app" "worker" { name = "worker" }
resource "azurerm_eventgrid_event_subscription" "dispatch" {
  scope = azurerm_storage_account.uploads.id
  azure_function_endpoint { function_id = "${azurerm_linux_function_app.worker.id}/functions/Process" }
}
resource "aws_s3_bucket" "backup" { bucket = "local-fixture-backup" }
module "gcp" { source = "./gcp" }
module "external" { source = "example/external/service" }
resource "google_cloud_run_v2_service" "client" {
  name = "client"
  depends_on = [module.gcp.processor]
}
""",
                "repo/deploy/gcp/main.tf": """
resource "google_storage_bucket" "incoming" { name = "inputs" }
resource "google_cloud_run_v2_service" "worker" { name = "worker" }
resource "google_eventarc_trigger" "ocr" {
  matching_criteria { attribute = "type" value = "google.cloud.storage.object.v1.finalized" }
  matching_criteria { attribute = "bucket" value = google_storage_bucket.incoming.name }
  destination { cloud_run_service { service = google_cloud_run_v2_service.worker.name } }
}
resource "google_document_ai_processor" "ocr" { type = "OCR_PROCESSOR" }
resource "google_service_account" "worker" { account_id = "worker" }
output "processor" { value = google_document_ai_processor.ocr.id }
""",
                "repo/deploy/terraform.tfstate.json": '{"private": "SHOULD_NOT_BE_SCANNED"}',
            }
        )
    )
    assert not any("tfstate" in path for path in files)
    [profile] = discover(files, "OCR")["profiles"]
    assert {s["provider"] for s in profile["services"]} == {"AWS", "Azure", "GCP"}
    models = {s["label"]: s["service"] for s in profile["services"]}
    assert models["aws_s3_bucket.backup"] == "AWS:s3"
    assert models["module.gcp.google_document_ai_processor.ocr"] == "GCP:documentai"
    assert models["module.gcp.google_service_account.worker"] is None
    assert topology(profile) == {
        (
            "azurerm_storage_account.uploads",
            "azurerm_eventgrid_event_subscription.dispatch",
        ),
        (
            "azurerm_eventgrid_event_subscription.dispatch",
            "azurerm_linux_function_app.worker",
        ),
        (
            "module.gcp.google_storage_bucket.incoming",
            "module.gcp.google_eventarc_trigger.ocr",
        ),
        (
            "module.gcp.google_eventarc_trigger.ocr",
            "module.gcp.google_cloud_run_v2_service.worker",
        ),
    }
    names = list(models)
    assert any(
        r["kind"] == "deployment order"
        and names[r["source"]] == "google_cloud_run_v2_service.client"
        and names[r["target"]] == "module.gcp.google_document_ai_processor.ocr"
        and not r["modeled"]
        for r in profile["relationships"]
    )
    assert any("module external" in f for f in profile["findings"])


def test_azure_arm_and_bicep_copy_declared_type_and_keep_dependencies_out_of_simulation():
    import json

    template = {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "resources": [
            {"type": "Microsoft.Storage/storageAccounts", "name": "uploads"},
            {
                "type": "Microsoft.Web/sites",
                "name": "api",
                "kind": "functionapp,linux",
                "dependsOn": [
                    "[resourceId('Microsoft.Storage/storageAccounts','uploads')]"
                ],
                "properties": {"secrets": "TOKEN_VALUE"},
            },
            {
                "type": "Microsoft.CognitiveServices/accounts",
                "name": "doc",
                "kind": "FormRecognizer",
            },
        ],
    }
    bicep = """
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = { name: 'input' }
resource app 'Microsoft.Web/sites@2022-09-01' = {
  name: 'api'
  kind: 'functionapp,linux'
  properties: { storageName: storage.name }
}
"""
    result = discover(
        {"deploy/template.json": json.dumps(template), "deploy/main.bicep": bicep},
        "Azure OCR",
    )
    arm, bicep = result["profiles"]
    assert [s["service"] for s in arm["services"]] == [
        "Azure:storage-account",
        "Azure:functions",
        "Azure:document-intelligence",
    ]
    assert [s["service"] for s in bicep["services"]] == [
        "Azure:storage-account",
        "Azure:functions",
    ]
    for profile in [arm, bicep]:
        assert not profile["edges"]
        assert [
            (r["source"], r["target"], r["modeled"]) for r in profile["relationships"]
        ] == [(1, 0, False)]
    assert "TOKEN_VALUE" not in str(result)


def test_gcp_manifest_profile_does_not_infer_cloud_run_from_portable_knative():
    manifests = """
apiVersion: pubsub.cnrm.cloud.google.com/v1beta1
kind: PubSubTopic
metadata: {name: incoming}
---
apiVersion: pubsub.cnrm.cloud.google.com/v1beta1
kind: PubSubSubscription
metadata: {name: ocr}
spec: {topicRef: {name: incoming}}
---
apiVersion: serving.knative.dev/v1
kind: Service
metadata: {name: portable}
---
apiVersion: serving.knative.dev/v1
kind: Service
metadata:
  name: worker
  annotations: {run.googleapis.com/ingress: internal}
"""
    [profile] = discover({"deploy/cloud.yaml": manifests}, "GCP OCR")["profiles"]
    mapping = {s["label"]: s["service"] for s in profile["services"]}
    assert mapping == {
        "default/PubSubTopic/incoming": "GCP:pubsub",
        "default/PubSubSubscription/ocr": "GCP:pubsub",
        "default/Service/worker": "GCP:run",
    }
    assert topology(profile) == {
        ("default/PubSubTopic/incoming", "default/PubSubSubscription/ocr")
    }


def test_portable_kubernetes_declares_routes_without_guessing_a_provider():
    manifests = """
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata: {name: public, namespace: app}
spec: {defaultBackend: {service: {name: web, port: {number: 80}}}}
---
apiVersion: v1
kind: Service
metadata: {name: web, namespace: app}
spec: {selector: {app: web}}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: frontend, namespace: app}
spec: {template: {metadata: {labels: {app: web}}}}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: other, namespace: other}
spec: {template: {metadata: {labels: {app: web}}}}
---
apiVersion: v1
kind: Secret
metadata: {name: private, namespace: app}
data: {token: TOKEN_VALUE}
"""
    result = discover({"deploy/app.yaml": manifests}, "Workload")
    [profile] = result["profiles"]
    assert {s["provider"] for s in profile["services"]} == {"Kubernetes"}
    assert topology(profile) == {
        ("app/Ingress/public", "app/Service/web"),
        ("app/Service/web", "app/Deployment/frontend"),
    }
    assert "TOKEN_VALUE" not in str(result) and all(
        s["label"] != "app/Secret/private" for s in profile["services"]
    )


def test_import_does_not_guess_fargate_or_postgres_from_aws_resource_type():
    [profile] = discover(
        {
            "main.tf": """
resource "aws_ecs_service" "unspecified" { name = "worker" }
resource "aws_ecs_service" "explicit" { name = "worker" launch_type = "FARGATE" }
resource "aws_db_instance" "mysql" { engine = "mysql" }
resource "aws_lb" "network" { load_balancer_type = "network" }
"""
        },
        "Catalog",
    )["profiles"]
    assert {s["label"]: s["service"] for s in profile["services"]} == {
        "aws_ecs_service.unspecified": "AWS:ecs-service",
        "aws_ecs_service.explicit": "AWS:ecs",
        "aws_db_instance.mysql": "AWS:rds-database",
        "aws_lb.network": "AWS:elastic-load-balancer",
    }


def test_bicep_profile_expands_local_modules_and_identifies_verified_module_types():
    result = discover(
        {
            "infra/main.bicep": """
module db 'br/public:avm/res/document-db/database-account:0.6.0' = {}
module web './web.bicep' = {
  params: { kind: 'app,linux', databaseName: db.outputs.name }
}
module second './web.bicep' = if (deploySecond) {
  params: { kind: 'functionapp,linux' }
}
module unresolved 'br/private:custom/app:1' = {}
""",
            "infra/web.bicep": """
param kind string
module site 'br/public:avm/res/web/site:0.6.0' = {
  params: { kind: kind }
}
""",
        },
        "Azure app",
    )
    [profile] = result["profiles"]
    assert profile["id"] == "bicep:infra/main.bicep"
    services = {s["label"]: s for s in profile["services"]}
    assert {name: s["service"] for name, s in services.items()} == {
        "db": "Azure:cosmos",
        "web.site": "Azure:appservice",
        "second.site": "Azure:functions",
    }
    assert "infra/web.bicep" in services["web.site"]["evidence"]
    assert services["second.site"]["review_only"]
    assert not profile["edges"]
    assert [
        (r["source"], r["target"], r["modeled"]) for r in profile["relationships"]
    ] == [(1, 0, False)]
    assert any("module unresolved" in finding for finding in profile["findings"])


def test_terraform_profile_limit_applies_to_architectures_not_empty_folders():
    files = {f"sample-{i:02}/vars.tf": 'variable "location" {}' for i in range(12)}
    files["sample-12/main.tf"] = 'resource "google_cloud_run_v2_service" "api" {}'
    [profile] = discover(files, "Cloud Run")["profiles"]
    assert profile["id"] == "terraform:sample-12"
    assert profile["services"][0]["service"] == "GCP:run"
