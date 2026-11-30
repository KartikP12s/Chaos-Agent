# Connected systems: local Docker milestone

Open the main whiteboard and choose **Connected system**. This mode sends bounded real requests to an application running beside a customer-side connector. **Simulate** continues to use the architecture model. Importing source or infrastructure alone does not start that application or establish production behavior.

## Run the reference system

From the repository root, start `make api` and `make web` in separate terminals. Docker Desktop must be running. In another terminal:

```sh
make connected-up
export FAULTLINE_HOOK_TOKEN=local-staging-hook-token-only
PYTHONPATH=backend uv run python -m chaos.connected.connector enroll --config examples/connected-shop/original.json --credentials .faultline-original.json
PYTHONPATH=backend uv run python -m chaos.connected.connector run --config examples/connected-shop/original.json --credentials .faultline-original.json
```

Enroll once; subsequent starts only need `run`. The token shown above belongs only to this disposable demo. Connector credentials are written with owner-only permissions and excluded from version control. Keep the connector running. In the UI, refresh environments and select **Catalog staging — original**.

The reference system contains a real FastAPI catalog, PostgreSQL products table and Redis cache. Original API: `http://127.0.0.1:8093/products`; fallback API: port `8094`. Database/cache ports are not published to the host. Both variants share the fixture database/cache.

## Run and compare

1. Select **Experiment**, workload `catalog-read`, target `database`. The default response program fails SELECT calls on `products` with SQLSTATE `42P01`.
2. Add the catalog fallback business assertions. They require a fault-phase response with `degraded=true` and `checkout_enabled=false`, as well as HTTP 200 and the latency budget.
3. Review the exact plan, confirm the displayed environment name, and run. Only the instrumented experiment requests receive the injected response.
4. Open **Evidence**. Baseline and recovery should pass; the original app returns 503 during the fault. Follow the bubble on each service, inspect call sites and export the evidence bundle.
5. Enroll/run a second connector using `examples/connected-shop/improved.json` and `.faultline-improved.json` in another terminal. Use the same demo hook environment variable.
6. Run the same experiment and assertions on **Catalog staging — fallback**. The app serves the cached catalog with checkout disabled. In **Compare & improve**, enter the original run ID and compare it with the selected fallback run.

Comparisons reject different workload/fault/acceptance contracts. A successful comparison establishes improvement for those recorded requests only. It is not a general resilience certification or proof that configuration/data differences had no influence.

## Connect your own application

Copy the example JSON to a private local configuration. Its `registration` section declares inventory, stable resource IDs, workload method/path/revision and available fault capabilities. `workloads` holds the actual URLs, request bodies and optional bearer-token environment-variable names. `hook` identifies the application adapter. Only registration metadata is sent to the control plane; endpoint bindings and credentials stay in the connector.

The initial adapter supports Python/FastAPI applications. Install the backend package dependencies in the application, create a `chaos.connected.hooks.FaultGate`, include its router, and wrap the dependency operation:

```python
from chaos.connected.hooks import FaultGate

gate = FaultGate(token, revision, "catalog", [
    {"target": "database", "protocol": "sql", "resource": "products",
     "operations": ["SELECT"]}
])
app.include_router(gate.router())

# Inside the actual request handler:
rows = await gate.call(
    request.headers.get("X-Faultline-Run"),
    request.headers.get("X-Faultline-Request"),
    "database", "products", "SELECT",
    lambda: connection.fetch("SELECT * FROM products"),
)
```

Use a separate strong hook token for your own application and restrict adapter access. The initial adapter keeps leases in process memory: use a single application process for this milestone. Multi-worker/distributed adapters need shared lease routing and are not implemented. Other languages require an equivalent adapter; registering a capability does not install one.

A hook-generated SQL exception tests application handling. It does **not** drop a table, induce actual lock contention, reproduce transaction-abort state, or measure managed database internals. HTTP requests outside the experiment cohort are unaffected. Source file/line evidence comes from the wrapper call; revision identity is application-reported, not cryptographically verified against a deployment.

## Infrastructure and telemetry

**Connect & discover** imports JSON manifests, Terraform JSON, Kubernetes List JSON and Compose JSON (`docker compose config --format json`). Imports retain allowlisted metadata, exclude secret/environment payloads and distinguish configuration/deployment relationships from observed runtime calls. Review exports before sharing; extraction currently happens in the local API. Unsupported resources remain visible without executable fault capabilities. Deployment graphs can contain cycles.

OTLP/HTTP JSON trace batches can be imported. `faultline.resource.id`, or an unambiguous matching `service.name`, associates a span with inventory. `faultline.target.id` can identify an instrumented dependency. Parent/child trace relationships can add observed links. Unmapped services and spans without explicit status stay unknown. Imported traces are separate from run evidence and are never retrospectively claimed as experiment observations. Continuous OTLP JSON trace ingestion is described below. For metrics, logs and experiment correlation, see [Platform workflows](platform-workflows.md).

## Execution and evidence boundaries

The connector polls outbound, authenticates per environment, independently validates its local allowlist, checks deployed revision, and sends real bounded workload requests. Plans have fixed scope, deadlines, acceptance assertions and stop thresholds. A local fault lease expires even when the UI disconnects. Emergency stop latches the environment. Cleanup that cannot be confirmed blocks further runs; stopping a fault does not undo application side effects.

Evidence includes phase samples, configured scalar response assertions, instrumented dependency calls, events, source locations and cleanup status. Response bodies, query statements and endpoint credentials are not included. Do not configure assertions on sensitive response fields. All requested fault rules must actually fire before a run can pass. Recommendations remain evidence-backed hypotheses until a comparable repeat test supports them.

The control plane remains loopback-only and single-user; it has no production organization/RBAC service. Do not expose it publicly. Native AWS FIS bridge code is experimental and unit-tested only, requires an explicitly configured existing template, resource/action allowlists and alarm stop conditions, and has not been live validated. Interrupted native experiments with a saved experiment ID can be reconciled by the connector. An unknown native start outcome requires provider-side investigation. Azure, Chaos Mesh, Envoy, live cloud inventory, automatic code patches and production failover testing remain future integrations.

## Repeatable verification

With the reference stack and API running:

```sh
uv run python scripts/test_connected_system.py
```

This starts short-lived connector processes and checks both variants through the actual HTTP API, PostgreSQL and Redis. It writes `artifacts/connected/endtoend.json`. The original fault-phase acceptance fails; the fallback passes. Both must recover and confirm cleanup. These tests deliberately add environment/run records.

For browser verification after generating that artifact:

```sh
cd frontend
CHAOS_TEST_URL=http://127.0.0.1:5173 npx playwright test connected.spec.ts
```

Stop your connector terminals with Ctrl+C. Remove the demo containers with `make connected-down`. Evidence remains in `artifacts/connected/control.sqlite3`; set `FAULTLINE_CONNECTED_DB` to isolate another control-plane database.

## Continuous traces (OTLP HTTP JSON)

The authenticated receiver is `POST /api/connected/agent/{environment_id}/v1/traces`. Send `Content-Type: application/json` and `Authorization: Bearer <connector token>`. Configure your exporter to send **JSON**, not protobuf or gRPC. The existing loopback control-plane boundary still applies. An exporter on another host needs a loopback tunnel; this is not a public ingestion service.

In **Connect & discover**, enable **Follow live telemetry**. The canvas polls every three seconds. Only spans ending within the last 60 seconds contribute to current observations; old/replayed data cannot refresh service health. The receiver deduplicates by trace/span ID, retains up to 2,000 spans per environment, caps each request at 2 MB and uses the existing metadata redactor. Streaming traces stay separate from experiment evidence. This is a bounded trace window. Metric points and log metadata have separate short live windows. Existing manual trace import remains available.

The JSON encoding follows the [OTLP specification](https://opentelemetry.io/docs/specs/otlp/). Not all exporters default to JSON; protobuf submissions receive HTTP 415.

## HTTP dependency sidecar

A new opt-in adapter forwards allowlisted JSON HTTP requests to a fixed upstream and applies the existing scoped response program to the experiment cohort. Start the example beside the connected catalog:

```sh
export FAULTLINE_HOOK_TOKEN=local-staging-hook-token-only
PYTHONPATH=backend uv run python -m chaos.connected.http_adapter --config examples/http-adapter/config.json --port 8096
```

Register it as an `application-hook` capability with protocol `http`, target `catalog`, resource `/products`, operation `GET`. Set the connector hook URL to `http://127.0.0.1:8096/__faultline`, workload URL to `http://127.0.0.1:8096/products`, and workload revision to `http-adapter-v1`. The regular connector then drives baseline, fault and recovery through this adapter.

For an actual application dependency test, route the application's selected dependency through the sidecar and propagate `X-Faultline-Run` and `X-Faultline-Request`. Without those headers, faults intentionally do not apply. Calling the sidecar directly measures its response path, not the application's handling of that response. Its reported revision identifies the adapter, not the upstream deployment.

This first sidecar supports explicit paths/methods, JSON bodies, errors, delays and timeout responses; it is not a transparent proxy. Query strings, cookies, arbitrary request headers, response headers, streaming, binary traffic and WebSockets are unsupported. Authentication to the upstream can use a locally configured `upstream_token_env`. The upstream is fixed by local config and uses the outbound destination checks. A 504 response is not a TCP disconnect or proof of a network timeout. The sidecar must remain reachable only by intended local clients.

## AWS preflight additions

Production FIS plans now require local `expected_account_id` and `allowed_alarm_arns` settings, in addition to existing resource/action allowlists and production opt-in. Preflight checks STS account identity, resource account/region, the configured stop-alarm allowlist, and that each alarm exists and currently reports `OK`. The runner needs read permissions for `sts:GetCallerIdentity` and `cloudwatch:DescribeAlarms`, alongside its scoped FIS permissions. AWS stop conditions use [CloudWatch alarms](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html).

These checks have mocked AWS contract coverage, not live account validation. Production readiness, durable native-experiment reconciliation, organization authentication/RBAC, additional native adapters and full cloud failure verification remain outstanding. No cloud resources were modified while developing these changes.
