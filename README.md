# Faultline

Faultline imports repository infrastructure onto an interactive AWS, Azure, and Google Cloud canvas. Describe a dependency failure, review the experiment it proposes, and follow the modeled impact across your services. A separate local Docker lab measures failure and recovery against an actual demo application.

## Run the five-minute demo locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), Python 3.12 or newer, Node.js 22.12 or newer, Git, and Make. Use macOS, Linux, or a WSL terminal on Windows. The guided demo and canvas run without Docker, a cloud account, or an LLM key.

```sh
git clone https://github.com/KartikP12s/Chaos-Agent.git
cd Chaos-Agent
make setup
make api
```

Leave that terminal running. Open a second terminal in the same checkout and run `make web`. Open **[the guided demo](http://127.0.0.1:5173/demo)** and click **Run guided demo**. Use **Next service** to watch the EC2 fleet take errors while new instances start. Move the timeline forward to compare live replica counts and modeled cost. Click **Open full workspace** to build or import a board.

If ports 8000 or 5173 are in use, pass the same port overrides to both terminals:

```sh
# Terminal 1
make api API_PORT=8001 WEB_PORT=5174
# Terminal 2
make web API_PORT=8001 WEB_PORT=5174
```

Then open [localhost:5174/demo](http://127.0.0.1:5174/demo).

## Try your own architecture

1. Open **Import project**, paste a public GitHub repository URL, and scan it. Leave the ref blank for the default branch. You can also specify a commit or upload a ZIP.
2. Select an architecture profile and inspect source evidence. Solid links participate in modeled routing. Dashed links preserve declared configuration. New cloud technologies appear under **Service library → Discovered**.
3. Select a target and run a simulation, or use the **Design an experiment** chat. Try “Break the caching time limit” on a board with a cache. The agent will ask what kind of cache failure you mean and which compatible service to use.

To enable live LLM planning, set `CHAOS_LLM_API_KEY` in the checkout's `.env` and restart `make api`. `make api` creates the file from `.env.example` when needed. The local parser works with an empty key. The provider bills any live model requests according to your own plan. [Experiment language and examples](docs/conversational-scenarios.md)

Simulated costs and traffic use editable assumptions. A local experiment supplies measured evidence for the application and fixture it tested. [Model and pricing details](docs/cloud-workbench.md) · [Tested public projects](docs/release-validation.md) · [Platform workflows](docs/platform-workflows.md)

---

# Original Docker lab — break with intention, verify with evidence

A local-first reliability engineering agent with a React control room. It runs a real FastAPI/PostgreSQL application, stalls its database connection, records the failure, creates a bounded-timeout patch in a disposable copy, and repeats the experiment to verify the result.

**Current scope:** one trusted demonstration fixture, one deterministic TCP-stall fault, one reviewed patch strategy. This is an implemented vertical slice, not a universal chaos platform. LLM-assisted diagnosis is optional; the default reasoning mode is explicitly deterministic.

## Run locally

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 20.19+ or 22.12+, Docker Desktop with Compose and its engine running.

```sh
make setup
make lab
make api
```

In another terminal:

```sh
make web
```

Open **http://127.0.0.1:5173/docker**. Select **New investigation**, review the fixed target and acceptance criteria, then **Approve & run experiment**. An investigation usually takes about 15 seconds after images are built. `make down` removes the disposable lab, including its in-memory database.

The backend is at http://127.0.0.1:8000; API documentation is at `/docs`. The original fixture is accessible at http://127.0.0.1:18080/products. All published ports bind to loopback.

### Reproducible terminal demo

With the lab and API running:

```sh
uv run python scripts/demo.py                  # plan only
uv run python scripts/demo.py --approve        # explicit approval of the local fixture
uv run python scripts/demo.py --approve --repeat 3
```

The CLI uses the same API and approval path as the UI. Run one control-plane process; multi-worker deployment is unsupported. The repeat command writes actual measurements to `artifacts/repeatability.json`. This checks repeatability for one fixture, not general diagnosis accuracy.

## What actually happens

1. Python AST inspection identifies the routes, asyncpg dependency, and missing explicit connection timeout.
2. The planner creates a validated, fixed-target experiment and waits for approval.
3. Five healthy `/products` requests establish the baseline.
4. A controlled TCP proxy stalls database traffic. Five original requests are observed with a 1.2-second deadline. The proxy resets in `finally` and independently expires its fault within 20 seconds.
5. The reasoner correlates source facts and recorded samples. Missing expected evidence stops the workflow.
6. A reviewed transform adds 250 ms connection/query deadlines and explicit HTTP 503 handling in a disposable working copy. No arbitrary model-generated code is executed.
7. Fixture tests run against the copy. A separate container runs the candidate. The healthy baseline, equivalent fault, and recovery are measured again.
8. Verification requires **every** healthy/recovery sample to return HTTP 200 and **every** patched fault sample to return HTTP 503 in under 600 ms. Original fault samples must reproduce read timeouts. Failure is recorded honestly.
9. The proxy is reset, the candidate container is removed, and evidence is preserved. Original source is untouched.

**A bounded 503 is graceful failure, not restored availability.** The original observer timeout is a censored measurement, not its eventual response time. The UI does not count 503s as successful requests.

## Architecture

```mermaid
flowchart LR
  UI[React / TypeScript dashboard] --> API[FastAPI control plane]
  API --> AST[AST analyzer + validated plan]
  API --> DB[(SQLite history)]
  API --> Evidence[Raw JSON / diff / logs / reports]
  API --> Gateway[Loopback ingress gateway]
  subgraph internal[Internal Docker network]
    Original[Original FastAPI fixture] --> Proxy[Expiring TCP fault proxy]
    Candidate[Disposable patched fixture] --> Proxy
    Proxy --> PG[(PostgreSQL)]
  end
  Gateway --> Original
  Gateway --> Candidate
  Gateway --> Proxy
  API --> Reasoner[Deterministic or structured LLM diagnosis]
  Reasoner --> Transform[Constrained patch + pytest]
```

The trusted gateway bridges loopback ingress to the internal network because Docker Desktop does not publish ports for internal-only containers. It has fixed destinations and no Docker socket. Application, proxy, candidate, and database stay exclusively on the internal network. The gateway also joins a dedicated control network; it is not an outbound proxy for the fixture.

```text
backend/chaos/    API, analyzer, schema, engine, provider, patcher, store, reports
backend/tests/    Safety, analyzer, patch, verification, cancellation, API tests
demo/            Deliberately weak FastAPI app, proxy, gateway, SQL, fixture tests
frontend/        React + TypeScript + Tailwind + React Flow + React Bits
scripts/demo.py  Approved CLI and repeatability measurements
artifacts/       SQLite history, per-run raw evidence and disposable working copies
compose.yaml     Fixed local lab, resource limits and network boundary
```

### Evidence

Each completed/failed run has `artifacts/<run-id>/`:

- `analysis.json`, `experiment.json`, `diagnosis.json`
- `baseline.json`, `faulted.json`, `patched_baseline.json`, `patched.json`, `recovery.json`
- `patch.diff`, `tests.txt`, `containers.log`
- `report.json`, `report.md` (human-readable report)
- `working-copy/` (preserved candidate source for review)

Files exist only for phases reached. The dashboard supports run history, raw sample downloads, diagnosis, candidate diff and report export. Logs and facts are evidence, never tool instructions.

### Optional LLM diagnosis

The `Reasoner` protocol decouples planning/execution from interpretation. The included adapter supports an OpenAI-compatible chat-completions endpoint with strict JSON-schema output. Configure these in the project-root `.env` file before starting `make api` (or export them in the backend process environment):

```sh
export CHAOS_LLM_URL='https://api.openai.com/v1/chat/completions'
export CHAOS_LLM_MODEL='your-supported-model'
export CHAOS_LLM_API_KEY='your-key'
```

`make api` automatically loads the project-root `.env` file and creates it from `.env.example` if missing. Restart the backend after changing it. Exported environment variables take precedence. Never commit API keys. With no key, the UI and report explicitly say deterministic. Provider failures and invalid schemas fail the run; they are not silently presented as AI success. Provider input is limited to AST facts and observations. The model cannot select arbitrary targets, invoke a shell, or create executable patches. A live LLM integration needs credentials and has not been validated here; contract tests mock the provider. No tool-calling agent loop is implemented in this slice.

## Validation

```sh
make test                            # backend safety/API/unit tests
make build                           # TypeScript check + production bundle
cd frontend && npx playwright test   # requires API + lab + Vite + installed Chrome
```

Browser tests execute real approved local experiments, exercise emergency stop, check desktop/mobile layout and export evidence. They intentionally add history records. See [docs/validation.md](docs/validation.md) for measured results and boundaries.

## Safety boundaries

- Dedicated Compose project, fixed application and fault allowlists; no caller-supplied shell commands or target URLs.
- Approval required for each disruptive run; patches only in disposable copies.
- Maximum experiment deadline 120 seconds; proxy TTL at most 20 seconds.
- Automatic reset on completion, failure, cancellation and graceful shutdown; emergency-stop API/UI.
- CPU/memory/process limits; dropped capabilities; non-root processes; read-only app filesystems; no privileged containers or mounted Docker sockets.
- Only fixed fixture SQL and candidate source files are mounted, read-only. No host home directories or credentials enter the lab.
- The host control plane invokes fixed Compose commands. It necessarily has the user's Docker permissions; this is not a secure multi-user service.
- The loopback API rejects foreign browser origins and host headers. It has no user authentication and must not be exposed through a public bind, reverse proxy or tunnel.
- PostgreSQL uses trust authentication **only inside this ephemeral demo network**, has no host-published port, and holds non-sensitive generated product data. This is not a production configuration.
- Abrupt host/process loss cannot guarantee container removal. Proxy faults still expire independently; use `make down` to clean the lab after an ungraceful crash.
- Docker is not a complete security boundary for malicious repositories. Only the trusted fixture is supported.

## Design and attribution

Dark olive control-room styling, animated orbital artwork, React Flow topology, measured latency charts, live investigation timeline, reduced-motion support, and mobile layouts. [React Bits](https://reactbits.dev/) **SpotlightCard** and **DecryptedText** are vendored from its official registry. License and attribution are retained under `frontend/src/components/react-bits/`. Icons: Lucide. Google Fonts are optional network-loaded typography with local fallbacks.

## Next milestones

A general repository analyzer; multiple reviewed fault/patch strategies; stricter provider evidence citation validation; tool-calling support; LLM usage/cost accounting; CPU/memory telemetry; benchmark fixtures with held-out weaknesses and false-positive controls; durable recovery across host crashes. No general benchmark, cloud execution, production readiness, or automatic arbitrary-code repair is claimed.

See [docs/demo-storyboard.md](docs/demo-storyboard.md) for a 45-second demonstration outline.

### Executable experiment studio

Open `/studio` for the new spatial workbench: import a multi-file Python/Node project, choose an API request, inject a fault into a named backend dependency, inspect real call-site evidence, and compare a code change against the same experiment. The studio runs trusted source locally in Docker and can broker explicitly authorized backend HTTP calls. It does not deploy cloud resources. See [the complete workflow and CI command](docs/experiment-studio.md).

### Conversational fault design on the canvas

The architecture sidebar has a multi-turn fault agent that can author custom call-response programs: match a table or API path, operation, caller and call-count gate, then return an exact error, delay or timeout. For example, fail every third SELECT on `orders` while preserving writes and other tables. It resolves service aliases, offers imported SQL table names, asks for missing response details and shows evaluated call results in the canvas story. Existing cache, queue, capacity and autoscaling scenarios remain available. See [supported scenarios, examples and explicit limits](docs/conversational-scenarios.md).

### Connect an actual local system

Choose **Connected system** on the main whiteboard to register a local application, run scoped dependency faults through an outbound connector, replay measured evidence and compare an improvement against the same experiment. A PostgreSQL/Redis catalog example includes both a failing original and a cache fallback. Start with `make connected-up`, then follow [the connector setup and verification guide](docs/connected-systems.md). This milestone is local staging; production/cloud execution is not validated.

For repository-to-deployment reconciliation, connected user journeys, source-linked evidence, repeated candidate verification, local roles and the independent ClaimLens run, see [Platform workflows](docs/platform-workflows.md).
