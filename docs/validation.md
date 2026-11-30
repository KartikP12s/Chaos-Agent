# Validation record

Measured locally on November 15, 2026 (America/New_York). Docker Desktop on macOS; Python 3.12; Chrome headless.

## Automated checks

- Backend: 27 tests passed (schema constraints, approval, browser origin/host checks, AST analysis, both source quote styles, source/image consistency, patch safety, verification criteria, persistence, cancellation, provider contract).
- Production frontend: TypeScript check and Vite build passed. Bundles split by React Flow and Motion.
- Browser: all 4 Playwright tests passed in 22.4 seconds: full real experiment, mobile layout/draft flow, emergency stop during injection, and independent proxy expiry.
- Candidate fixture: three tests executed against each disposable patch.

## Three consecutive repeatability runs

| Run | Baseline p95 | Original fault p95 | Patched fault p95 | Duration | Verified |
|---|---:|---:|---:|---:|---|
| `b23b7a4e1615` | 61.28 ms | 1207.83 ms | 266.22 ms | 13.50 s | True |
| `d732abfa6ec2` | 24.37 ms | 1207.86 ms | 260.19 ms | 12.77 s | True |
| `bf21907837a1` | 20.72 ms | 1207.05 ms | 263.45 ms | 12.84 s | True |

All 15 original fault observations hit the 1.2-second deadline. All 15 patched fault observations returned HTTP 503 under 600 ms. All original/patch healthy and recovery observations returned HTTP 200. Cleanup errors: zero.

Raw evidence is in `artifacts/repeatability.json` and the run directories. Five samples per phase is enough for this deterministic smoke demonstration, not statistical performance claims. Original response durations are right-censored by the observer deadline.

## Failures encountered and fixed

- Docker Desktop was stopped; started the installed engine.
- The existing npm cache had root-owned entries; used a dedicated temporary npm cache.
- Quoted the Compose tmpfs option string to prevent YAML treating its comma as a list separator.
- Added a trusted ingress gateway because Docker Desktop did not publish internal-only container ports.
- Fixed mobile configuration overflow and lowered topology minimum zoom for narrow screens.
- Formatting changed source quote styles; the constrained patch refused to apply. Three failed attempts are retained in history. Added quote-style regression tests and source/image fingerprint checks; the three subsequent repeatability runs above passed.

## Limits

- Live LLM diagnosis was not tested because no provider credentials were supplied. Provider behavior is contract-tested with mocked responses; all actual experiments used deterministic analysis.
- Only the trusted connection-stall fixture was evaluated. Root-cause accuracy, false-positive rate across applications, general patch success and LLM cost are not measured.
- HTTP 503 is controlled failure, not availability. No throughput, concurrency, query-stall, other fault types, resource metrics or production workload benchmark.
- Backend tests emit one upstream Starlette deprecation warning for its httpx TestClient integration; tests pass.
- Earlier successful reports predate Markdown report generation; their original JSON evidence remains intact.

## Connected local staging milestone

Validated with 145 passing backend tests and a successful production frontend build. The real connector CLI exercised the HTTP control plane against the Docker PostgreSQL/Redis catalog: original fault phase failed 3/3 requests; fallback passed 3/3 with business assertions; baseline/recovery passed and cleanup was confirmed for both. The integration artifact is `artifacts/connected/endtoend.json`.

`frontend/tests/connected.spec.ts` passed against those real run records: failure story, evidence download, matched-contract comparison, and mobile viewport coverage. Desktop/mobile screenshots are in `artifacts/connected/`. No live LLM or native cloud fault was executed in this verification. The build retains the existing large Three.js chunk warning.

## Platform workflow validation

The live GitHub import of the pinned ClaimLens repository identified five Compose services and eleven route declarations. The isolated application executed authentication, idempotent submission and claim lookup against local PostgreSQL. A client-side SQL exception interrupted the fault-phase journey and recovery passed. In a separate read-only experiment, both original fault-phase journeys failed and both candidate journeys passed after one bounded query retry. Both variants exercised the injected fault and confirmed cleanup.

The separate handler candidate passed two matched Docker verification trials. A delay sweep passed at 100 ms and failed at the next tested delay of 750 ms with a 300 ms acceptance budget. The catalog connector integration, eight browser checks, 157 backend tests and frontend production build passed. GitHub App token scoping and AWS preflight checks use mocked provider responses. No cloud resources were created or cloud experiments started.
