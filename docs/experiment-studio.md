# Executable experiment studio

Open `http://127.0.0.1:5173/studio` after starting `make api` and `make web`. Docker Desktop must be running. The architecture header and the Code lab both link to the studio.

The studio executes Python 3.12 or Node 22 handlers. It constructs an HTTP API payload v2 request, calls your exported handler, records its response and brokered dependency calls, and repeats baseline → injected fault → recovery. It is a local development tool for trusted source projects, not a hosted multi-tenant execution service.

## First experiment

1. Choose the Python or Node catalog preset. The default request is `GET /products`; `inventory` is a local fixture.
2. Run. Baseline and recovery return 200. The injected inventory response is 503 and the application returns 503. This fails the configured HTTP 200 acceptance criterion.
3. Select the fault phase. The call span shows the injected dependency, status, elapsed time and source file/line. Handler exceptions include tracebacks.
4. Use **Try catalog fallback**, review the changed code, and run again. The example serves a read-only cached catalog with `degraded: true` and `checkout_enabled: false` when inventory is unavailable. It does not claim fresh stock or a successful checkout.
5. Compare with the previous run. Workload, target IDs, fault and acceptance criteria must match. The source revision may differ. Status-only checks do not prove business correctness; add a JSON-path equality assertion as appropriate. JSON assertions currently apply to every phase.

The 3D scene illustrates the configured request path; it is not live distributed tracing. Results beneath it come from local execution. Source call sites identify observed adapter calls, not inferred infrastructure defects.

## Projects and dependencies

Upload a ZIP containing up to 200 UTF-8 text files, 2 MB total (compressed upload at most 5 MB, archive inspection at most 10 MB expanded). A single enclosing repository folder is stripped. Binary assets, `.env*`, `.git`, virtual environments and node_modules are skipped. Symlinks, traversal paths and runner-reserved names are rejected. Review uploads before importing; other filenames can still contain secrets.

Include `faultline.json`:

```json
{"name":"My catalog", "runtime":"python", "handler":"app.handler"}
```

Python: `def handler(event, context)`; async handlers work. Use slash-separated package paths, e.g. `src/app.handler`. Node: `exports.handler = async (event, context) => …`; `.cjs`, `.mjs` and package-aware `.js` are supported, e.g. `index.cjs.handler`. API Gateway response objects require an integer `statusCode` and a string `body`. Plain JSON results use HTTP 200. This is a subset of the gateway/Lambda invocation contract, not a Lambda runtime emulator.

Dependency installation is opt-in: `requirements.txt` for Python, `package.json` plus `package-lock.json` for Node. Preparation runs in a disposable Docker container with network access when opted in. Node lifecycle scripts are disabled. Private registries, native build toolchains and full production filesystem layouts are not configured. No host directory or Docker socket is mounted into submitted code. Runtime workers have no network, a read-only filesystem, an ephemeral `/tmp`, a non-root user, dropped capabilities, and CPU/memory/process/deadline limits. Docker containers are not a sufficient boundary for a public hostile-code SaaS; that requires a separate hardened runner fleet and stronger isolation.

## Connected backend calls

An arbitrary URL is already running somewhere. Calling it does not execute your uploaded source. This studio supports both: it runs the uploaded handler locally, and its adapter can call an explicitly configured backend.

Python:

```python
from faultline_backend import request
inventory = request('inventory')
# {'status': 200, 'body': '...', 'json': {...}}
```

Node at project root (adjust the relative import for nested files):

```js
const { request } = require('./faultline_backend.cjs');
const inventory = await request('inventory');
```

`request(name, method, body)` maps a name to one exact authorized endpoint and method in the host broker. Direct requests made with fetch/requests/cloud SDKs do not go through this adapter and cannot access the network from the worker. Adapt those call sites explicitly. Up to three backend connections may be selected. Credentials are held in API-process memory and are not copied into the worker or run snapshot. Restarting the API expires connections. Logs, code and application responses are retained locally in evidence and can contain application-sensitive data.

The existing Threadline clothing-store project can be connected as `inventory` → `GET http://127.0.0.1:8091/api/products`, with explicit private-network access. Start it using its own README first. Real calls go to the existing backend; the studio does not deploy it. Each baseline and recovery invocation sends real calls. A latency injection delays and then sends the call. A response-status injection substitutes a response, and a timeout injection raises at the adapter boundary without sending that selected call. The nth-call setting counts each named target separately within an invocation. Configured concurrency is bounded to 3 and requests per phase to 5; this is a functional resilience experiment, not a DDoS/load benchmark.

The broker resolves and pins validated addresses, preserves Host/TLS names, blocks metadata/link-local destinations, refuses redirects and limits response size. Private/local addresses need explicit opt-in. Authorization means you may test this specific backend, including possible mutations for write methods.

## Evidence and repeatability

Projects and run snapshots live in `artifacts/experiment-studio/`. A run retains its exact source, request, fault, acceptance checks, response bodies, log excerpts, call spans, and source hash. Editing a project never changes old runs. Export evidence as JSON. Recorded timings are local handler elapsed times including module loading and broker calls, excluding Docker launch; they are not production latency predictions. Each invocation uses a fresh worker; it does not reproduce Lambda warm reuse or EC2 process lifecycle. The runner queue executes one experiment at a time with bounded intra-phase concurrency.

OpenAPI JSON import extracts route/method and inline request examples. It does not infer IAM, authorizers, topology, parameter substitutions or remote `$ref` schemas. The architecture Code lab can hand off its attached module with an HTTP wrapper; the JSON body becomes the old module's `handle(event)` argument. This does not automatically replace internal SDK or database calls with adapter calls, nor attach studio recordings back to a canvas node.

## CI

From the repository root, with Docker available:

```bash
PYTHONPATH=backend uv run python -m chaos.experiments.cli \
  --project examples/handler-studio/python \
  --experiment examples/handler-studio/experiment.json \
  --output artifacts/catalog-result.json
```

The supplied unfixed preset intentionally exits **1** because the fault violates acceptance. Exit 0 means all configured assertions passed; exit 2 means the runner or configuration failed. Store the result JSON as a CI artifact. For a connected endpoint add `--target inventory=http://127.0.0.1:8091/api/products --authorized --allow-private`. An optional bearer token comes from `FAULTLINE_BACKEND_TOKEN` in the CI environment. Never put credentials in the experiment JSON. CI requires its own Docker-enabled environment; this repository does not provision or publish a hosted runner.

## What remains modeled or future work

The existing architecture simulator still models capacity, autoscaling, propagation and costs. The studio measures uploaded handlers and explicit HTTP dependencies. Neither claims to faithfully reproduce AWS/Azure/GCP IAM, cold starts, billing, networking, managed database failover or provider autoscaling. Those need calibrated workloads and provider-side staging validation. Automatic IaC/service discovery, trace ingestion, runtime SQL instrumentation for arbitrary imports, hosted/customer runner management, collaboration/authentication, and broad managed-service emulation remain separate engineering work. The existing Threadline-specific SQL investigation remains available in the architecture canvas.

Contract references: [AWS HTTP API Lambda integration](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-develop-integrations-lambda.html), [Python handler](https://docs.aws.amazon.com/lambda/latest/dg/python-handler.html), [Node handler](https://docs.aws.amazon.com/lambda/latest/dg/nodejs-handler.html).

Validation for this implementation: 81 backend tests; 15 browser workflows across the canvas and studio; real Python and Node fixture runs; a connected call to the local Threadline backend; Python dependency installation; Node ESM call-site tracing; deadline/cancellation cleanup; and a direct-network isolation check. The CI preset correctly returned exit 1 for failed acceptance. Runner integration checks can be repeated with `PYTHONPATH=backend uv run python scripts/test_experiment_runner.py` (Docker required; the dependency check downloads the pinned Python package).
