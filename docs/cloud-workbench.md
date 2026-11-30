# Faultline cloud workbench

The default `/` page is now a browser-local architecture workbench. The original real Docker dashboard is preserved at `/docker`, and its backend, CLI and raw evidence are unchanged.

## Run

Restart `make api` after this upgrade so FastAPI registers `/api/cloud/catalog`, `/api/cloud/plan`, and `/api/cloud/simulate`. Run `make web` separately. Open http://127.0.0.1:5173.

No Docker or provider credentials are needed for the new simulation workspace. LLM planning is optional and uses the existing backend environment variables. Checking “Use LLM” makes an API request when you click Propose; it can incur provider usage charges. A plan is a hypothesis, not evidence. Review its target and fault, then explicitly run the simulation.

## Building

- Catalog: 20 AWS, 20 Azure, 20 GCP services, grouped by service family.
- Drag or click to add; drag a node's right handle to another node's left handle.
- Edges mean **caller → dependency**. Failures travel back toward callers, not along the direction of the request arrow.
- Scroll to zoom, middle/right drag to pan, left drag to select. Use the minimap, fit-view, and zoom controls.
- Delete selected nodes/connections. Undo/redo graph edits. Rename services and the board.
- Templates: elastic AWS web tier with autoscaling, AWS web application, Azure event-driven commerce, GCP analytics, and a cross-cloud request path.
- Autosave is local to this browser and origin. Export/import JSON to move a board. Import and simulation validate the graph; cyclic dependencies are rejected.

## Experiments

Faults: availability loss, added latency, request throttling, and load amplification. Intensity controls error fraction, delay, or load factor. Global request rate and fault duration are adjustable.

The timeline has a three-second baseline, the specified fault window, and eight subsequent recovery ticks. The simulator precomputes deterministic one-second frames. Playback, pause, speed, rewind, and scrubbing only change the displayed frame. Result files contain the architecture, scenario, all frames, events, and assumptions.

Select a node to adjust modeled capacity, replica count, retries, circuit-breaker fallback, queue buffer duration, rate, and storage/transfer quantity. Change the architecture and rerun to evaluate mitigation. Edits invalidate current results. The original Docker workflow remains the route for actual runtime verification; a canvas result is never called a verified code patch.

## Behavior model

- Each node has a configurable throughput capacity per replica, a synthetic base latency, and a billing meter.
- One-second dependency-hop propagation lets the failure and recovery move through the topology.
- Error probabilities compound across mandatory dependencies. Root error rate is the unweighted mean across entry nodes. Root latency is the maximum modeled entry path.
- Retries amplify request volume and waiting time; overload above aggregate configured capacity creates additional failure.
- Circuit breakers model an available fallback response. This assumes a valid business fallback and does not mean the dependency is repaired.
- Cache failures model an 80 ms fallback; queues/streams buffer downstream unavailability for a configured window and then apply backpressure. Delivery and draining are not fully simulated.
- Replicas multiply capacity and fixed resource cost. They do not create independent failure domains or magically protect against an injected service-wide outage.
- Traffic propagates one hop per tick, with full fan-out to every outgoing dependency. Routing weights, payload sizes, cold starts, regional control planes, IAM semantics, actual storage durability, and provider SLAs are not emulated.

All 60 services have family-level behavior profiles. This deliberately does not claim to reproduce the full APIs and semantics of 60 managed products.

## Cost model and provenance

Official pricing sources are linked per service in the inspector and the cost sheet. Every rate is editable. **Most default rates are educational scenario assumptions, not scraped live provider prices.** Explicit reference rates are marked separately. Editing a reference rate changes the displayed basis to user-specified.

Meters:
- Instance-hour: `rate × 730 × replicas`.
- Million requests: `rate × modeled requests/second × 730 × 3600 / 1,000,000`.
- Storage/transfer/ingestion: `rate × user-entered GB` for the modeled month.

Node cards show hourly run-rate for resource/request meters, monthly allocation for fixed-volume meters, and accrued cost for the displayed simulation interval. Monthly projections remain available in reports. No resources are deployed and no cloud bill is generated. Request retries can increase request-meter costs; instance unit rates remain fixed when overloaded, while autoscaling increases the number of billed replicas. One simplified meter per service excludes secondary compute/storage/request meters, free tiers, discounts, egress, taxes and regional SKU details. Cluster control-plane and worker billing are not complete. Never use the model as a purchasing quote.

Sources:
- https://aws.amazon.com/pricing/
- https://aws.amazon.com/s3/pricing/
- https://azure.microsoft.com/en-us/pricing/calculator/
- https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/pricing-calculator
- https://cloud.google.com/pricing/list

## Validation

`uv run pytest -q` includes tests for catalog coverage, hop-by-hop propagation/recovery, disconnected services, capacity scaling, retries/cost, cache/queue/circuit semantics, invalid graphs and planner validation. `cd frontend && npx playwright test cloud.spec.ts` exercises editing, templates, deterministic planning, simulation, scrubbing, persistence, file export, drag/drop, cost sources and compact layout. It does not inject real Docker faults.

The legacy `workflow.spec.ts` targets `/docker` and still requires the real lab. Run it only when you intend to execute its local fault tests.

Initial workbench validation: **40 backend tests passed**, **3 cloud-workbench browser tests passed**, and the TypeScript/Vite production build passed. The original Docker dashboard render was smoke-tested without executing additional faults. Live LLM planning was not exercised; missing-credential behavior and deterministic planning are tested. Preview screenshots are in `artifacts/workbench.png`, `artifacts/workbench-simulation.png`, and `artifacts/workbench-mobile.png`.

Additional public base-rate references used in the catalog:
- AWS Lambda request meter: https://aws.amazon.com/lambda/pricing/
- Azure Functions consumption execution meter: https://learn.microsoft.com/azure/azure-functions/pricing
- GCP regional Standard storage meter: https://cloud.google.com/storage/pricing-examples

These partial reference meters do not include the full service bill.

## Canvas interaction and simulation visualization update

- Use **Connect** on a service, then click any destination card or pick it in the destination dropdown. Enlarged input/output ports still support dragging and click-to-connect. Self-links, duplicates and cycles are rejected immediately; Escape cancels.
- **Focus** expands the canvas. Simulations enter focus automatically. The library and experiment panel can also be toggled separately. Results start collapsed and can be expanded using the bottom bar. **Auto arrange services** spaces the architecture; dragging/arranging preserves a current simulation because positions do not change its behavior.
- Request icons move through each service and along connections. Surges show denser crowds; delayed paths show clocks; outages show disconnect/cross symbols; throttling shows gates/rejection symbols. Icons are illustrative samples, not individual requests. Numeric req/s, error rate, capacity and latency are authoritative model outputs.
- Each service has an expandable status/failure card on the canvas containing the model's reason and failed request-rate estimate. Scrubbing changes cards and cost values to that frame. Pausing stops animation; reduced-motion preferences suppress motion.
- Every service displays its current hourly cost (monthly for fixed-volume meters), delta from baseline, and separate accrued simulation cost. Request meters follow traffic and retries; instance costs follow active replicas; fixed-volume allocations stay constant.

## Guided systems-design studio

The visual system now uses warm ivory, charcoal, copper accents, dimensional service cards, and a lazy-loaded Three.js spatial observatory. The working React/Vite architecture is retained: this is still an editable engineering tool, not a scrolling marketing page. Spatial mode pauses playback on entry and renders on camera changes; it has a WebGL-unavailable fallback and does not run an idle animation loop. The 2D canvas remains the accessible editing surface.

Playback defaults to 0.5× (one simulation second per two real seconds). Study mode offers 0.25×; previous/next buttons advance one frame. Every service now exposes its explanation directly, including arriving requests, capacity, the dependency or injection causing its state, and scaling actions. Follow story focuses the camera on successive event services; turn it off to navigate manually.

The **Elastic web tier** template includes an EC2 autoscaling group. Compute, container and function nodes expose minimum/maximum replica limits, target utilization, startup delay and scale-in cooldown. A policy requests new capacity, waits for its modeled startup, then updates active capacity and resource charges. Scaling can relieve one tier while shifting the bottleneck to a downstream dependency. Autoscaling groups are modeled as policies on compute nodes, not separately billed boxes.

Hourly resource charges are `configured hourly rate × active replicas`. Request meters follow modeled traffic/retries. Accrued simulation cost integrates the preceding one-second intervals, beginning at zero. Fixed-volume resources retain their monthly allocation (with a prorated accrual for comparison). This remains an illustrative model: actual provider billing minimums, SKU rounding, free tiers, data transfer, CPU credits and secondary meters are not implemented. EC2 On-Demand does not arbitrarily increase its unit rate during an attack: scaling raises the count of resources billed. Sources: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-on-demand-instances.html and https://aws.amazon.com/ec2/autoscaling/pricing/.

Request demand now travels toward dependencies one tick per hop, with successful locally handled requests forwarded along each outgoing edge. Each outgoing edge is a full fan-out (not load-balancer routing). Downstream failure returns toward callers with its own hop delay. Retries, queue drain, true regional failures, and cloud control-plane details remain simplified. The model can continue charging excess replicas beyond the simulated end; accrual only covers the displayed window.

Guided-studio validation: **44 backend tests and 9 browser tests passed**, including autoscaling startup, fixed versus variable cost behavior, request propagation, guided camera, frame stepping, spatial rendering, connections, all four fault visualizations, and compact layout. TypeScript/Vite production build passed; the lazy Three.js chunk produces a bundle-size advisory. Screenshots: `artifacts/guided-autoscaling.png` and `artifacts/spatial-observatory.png`.

## On-canvas guided story

Follow story now attaches a speech bubble directly beside the active service and centers the camera on the card/bubble pair. The tour begins at the injection target, checks connected callers and dependencies (including healthy services), revisits state and replica changes, and checks recovery. Simultaneous events are visited individually at the same model timestamp. Playback holds each story step for at least 5.5 seconds; Pause and Next service are inside the bubble. The timeline remains available for exact frame inspection. Turn off Follow story and use Fit View for unrestricted card inspection.

Bubbles report the current modeled error/latency and offer conditional improvement suggestions, not verified remediation. Detailed measurements remain in service cards. Red borders/badges indicate failed service, amber degraded, and green healthy; text and icons accompany the colors. The bottom narrative has been replaced by a compact phase/status legend.

On-canvas story validation: production build and all 10 workbench browser tests passed, including a six-service story traversal, target injection, simultaneous service visits, recovery, pause/next, status contrast and toggling the tour. Preview: `artifacts/story-bubble.png`.

## Autoscaling group boundaries

Autoscaling-enabled compute, container and function nodes render as dashed group boundaries containing instance tiles. The boundary retains the service's graph identity and connections, so existing saved architectures work without migration. Limits and target utilization are shown above the instances; total running-instance cost stays below. Expand “Group metrics & failure details” for the existing measurements.

Pending scale-out displays starting instances; they become running when modeled startup completes. Pending scale-in marks the excess running instances for removal, then removes their tiles when the model completes scaling. This visual state does not claim to simulate connection draining. Instance tiles show lifecycle and capacity; health is the aggregate model's group response, not independent per-instance telemetry. At most 12 tiles are rendered, with an explicit overflow count for larger groups. The spatial view also uses an outlined group with side-by-side instances.
