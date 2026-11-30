# Repository to verified change

Start `make api` and `make web` from the repository root. The main whiteboard includes **Import project** and **Verify change**. **Connected system** runs experiments against a registered application and presents measured evidence.

## Import and reconcile

Import a public GitHub URL or upload a ZIP. Choose the architecture profile you want to load. A repository can define both a local profile and one or more cloud deployments. Each declared resource keeps its provider, logical name, type and source evidence. The import review also shows supported Python and JavaScript route declarations, source locations and limited static hypotheses.

| Repository configuration | What the importer reads |
| --- | --- |
| AWS SAM and CloudFormation | Template resource declarations, supported references, EventBridge rules and Step Functions definitions, plus supported AWS SDK dependencies in referenced handlers |
| Terraform for AWS, Azure and Google Cloud | HCL and Terraform JSON resources, checked-in local modules, direct references and simple module input/output wiring |
| Azure ARM and Bicep | ARM JSON resource types and supported resource IDs, plus Bicep declarations, checked-in Bicep modules, selected Azure Verified Module resource types, and symbolic references |
| Google Cloud manifests | Config Connector resource declarations and Cloud Run manifests with Google-specific identifying annotations |
| Portable Kubernetes | Deployment and service declarations, Ingress backends and namespace-scoped service selectors |
| Local Docker Compose | Local service types and relationships supported by service configuration |

The canvas keeps unsupported types and unresolved conditional declarations as architecture-only cards. Dashed edges preserve deployment and configuration evidence. The simulator uses solid connections for recognized routing, such as Event Grid to Azure Functions or Pub/Sub to Cloud Run. Source-derived relationships do not establish actual traffic. Faultline reads checked-in files and leaves remote Terraform modules, external parameter values, and imperative infrastructure code unresolved. For Helm or Bicep, import rendered Kubernetes manifests or compiled ARM JSON when you need the expanded topology. Import deployed inventory or traces to inspect resources created outside the repository. State files and raw secret values are excluded.

When a scan encounters a service outside the bundled catalog, **Service library → Discovered** shows the new entry. A supported declaration such as Amplify Hosting, Azure Static Web Apps, or Firebase Hosting gets a simplified documented model. An unfamiliar resource gets a persistent architecture-only card and a provider reference when the lookup can confirm its exact type. These lookups use public provider documentation and send only the resource type. Unverified types remain labeled as detected. Generic discoveries do not receive prices, runtime code support, or fault adapters from documentation alone.

**Design patterns** shows source-backed findings such as managed hosting, event delivery, dead-letter routes and autoscaling. It also saves supported routing sequences from the imported graph. **Add example** copies the relevant resources and connections onto the open board. New patterns and service discoveries persist in the local workspace across restarts and are deduplicated on later scans.

Use **Compare with a connected environment** to check exact label matches, live trace coverage and registered adapters. A label match alone does not attest the source revision. Serverless routing follows the supported forward graph. The board preserves other relationships as evidence.

For private repositories, configure a GitHub App with Contents read permission and install it on selected repositories. Set `FAULTLINE_GITHUB_APP_ID`, `FAULTLINE_GITHUB_INSTALLATION_ID`, `FAULTLINE_GITHUB_KEY_FILE`, and a comma-separated `FAULTLINE_GITHUB_REPOSITORIES` allowlist on the local API. The picker shows that allowlist and the server requests an installation token scoped to the selected repository. A read-only token in `FAULTLINE_GITHUB_TOKEN` with the same allowlist also works. Keys and tokens remain on the API host. This configuration uses one administrator-managed installation. Full self-service installation and organization identity are outside the local workspace. [GitHub installation token documentation](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app)

## Test a connected journey

Register up to ten ordered steps in a workload under `steps`. Each step declares an ID, service, HTTP method, path, expected status and optional JSON-field captures. Fill the connector's matching `workloads.<id>.steps` entries with the local endpoints and bodies. A body value such as `${create.id}` substitutes a scalar captured by the named step. Placeholders in a path substitute one escaped segment. `encoding: form` selects form data, and `${request_id}` can be used as a per-journey idempotency key. Steps stop at the first unexpected status or transport failure. One timeout bounds the entire journey.

Set a business assertion such as `{"path":"steps.create.id","equals_path":"steps.repeat.id"}` to verify the two results refer to the same record. Exported evidence contains only configured assertion fields, statuses, timings and instrumented call observations. Keep credential fields out of assertions. Workload bodies and tokens remain connector-local. Replay the ordered results on the canvas and use **Explain with evidence links** to inspect recorded events and traces.

The HTTP JSON telemetry receiver accepts `/v1/traces`, `/v1/metrics` and `/v1/logs` below `/api/connected/agent/<environment-id>`. Metric points expose supported gauge, sum and histogram numeric fields. Logs retain severity and IDs. The evidence view can link exports already received when the run seals when spans have both `faultline.run_id` and `faultline.request_id` matching the run and a measured request. Metric exemplars and log records join on that trace ID. Uncorrelated observations remain in the rolling live view. Raw log messages, query text and application response bodies are omitted.

## Verify a candidate and run it in CI

Use **Verify change** with a trusted handler project saved in Studio. Enter replacement files, or request an AI proposal for a completed failing run on the same revision. The AI action sends the selected source and check summaries to the configured provider. Review the diff before running two matched fixture trials. The original and candidate run in separate Docker workspaces. An improvement requires the fault to have fired in both versions, baseline and recovery to have passed in the original, and the candidate to pass all checks. Download the diff for code review. This workflow leaves repository publication to the reviewer.

**Explore bounded dependency delays** runs a fixed set of delays against a local fixture. It stops at the first observed failure and returns inconclusive if the baseline fails or the workload did not reach the fault. **Compare & improve → Suggest executable experiments** prepares reviewed plans from registered adapter capabilities. Suggestions are hypotheses until the requested fault fires and the workload is measured.

```sh
PYTHONPATH=backend uv run python -m chaos.experiments.verify_ci \
  --baseline examples/handler-studio/python \
  --candidate examples/candidate-verification/candidate \
  --experiment examples/candidate-verification/experiment.json \
  --require-improvement
```

The process exits nonzero if the candidate fails, or if improvement was required but not demonstrated. The example workflow under `examples/candidate-verification/` uses a deliberately selected local Docker runner and a manual trigger. It is provided as configuration and is currently inactive.

## Local access and cloud controls

Create local workspace credentials with `uv run python scripts/create_workspace_user.py --help` and set `FAULTLINE_ACCESS_FILE` before starting the API. Viewers read evidence, editors prepare plans, operators run local experiments, and administrators enroll environments. Browser credentials use an HTTP-only cookie and mutations are audited. The workspace remains loopback-only and uses a single local access file. Public multi-tenant hosting, SSO and untrusted-code sandbox guarantees require additional infrastructure.

Production plans require explicit connector opt-in and a second administrator to load the exact reviewed plan ID, approve it and launch it. The approval expires after ten minutes and is consumed at launch. AWS execution separately defaults to disabled in the connector. The test profile reported an expired session, and the project was kept local at the user's request. Native FIS reconciliation records a known experiment ID for cleanup after connector restart. An unknown start outcome still requires manual reconciliation. AWS FIS, Kubernetes mutations, and deployment-revision attestation have no live verification in this workspace.

## Reproduce the ClaimLens validation

Start Docker Desktop. From the repository root:

```sh
uv run python scripts/start_claimlens_validation.py
uv run python scripts/test_claimlens_journey.py --server http://127.0.0.1:8000
uv run python scripts/compare_claimlens.py --server http://127.0.0.1:8000
```

The setup uses a pinned ClaimLens checkout, a separate Docker Compose project, synthetic claims and a local API on port 18030. It mounts the SQLAlchemy staging adapter into the API without editing the upstream source. The journey checks authentication, duplicate submission with the same idempotency key and retrieval of the created claim. Baseline and recovery must pass. The fault phase injects a scoped client-side exception on a compiled `claims` SELECT and must fail, with cleanup confirmed afterward. The native database stays running.

Open **Connected system → ClaimLens isolated validation → Evidence** to replay the run. Results are in `artifacts/claimlens-validation/journey.json`. The matched comparison exercises two claim-list journeys per phase on the original API and a separate candidate on port 18031. The candidate retries one read-only SELECT after SQLSTATE `57014` and checks that repeated reads return the same first claim ID. The injected fault fired in both versions. Both original fault journeys failed and both candidate fault journeys passed. Cleanup was confirmed for both. `candidate.diff` contains the reviewable change and `comparison.json` contains the measured comparison. The generated patch stays in the local validation workspace. Persistent failures, write retries, real database cancellation and behavior under production load require separate tests.

Stop that isolated stack with `docker compose -f artifacts/claimlens-validation/compose.yaml down`.
