# Conversational architecture experiments

Use **Design an experiment** in the architecture canvas sidebar (`/`). No separate workspace is needed. The conversation compiles an intent into a typed plan; the simulator validates the plan again before running it. The language model cannot execute code or directly modify cloud resources.

## Custom call scenarios (not preset classification)

The LLM can author a response program instead of selecting an outage category. For example:

> Make every third SELECT on the orders table in RDS return 42P01 with message “relation orders does not exist”, after 12 calls. Leave INSERTs and other tables working.

The resulting contract names the target, resource, operation, optional connected caller, call-count gate, timing and response actions. It can combine a precise delay with an error, or simulate a timeout. HTTP routes, native cache operations, supported queue operations and object/document storage calls use the same interpreter with their protocol-specific operations. Operation names are normalized model operations, not provider SDK method names. Block disks do not accept object-store calls; streaming/pub-sub event buses without the queue adapter are excluded. No additional fault enum is required for each resource, error code or combination.

For “make the RDS table return an error when called”, the agent resolves the RDS service alias, asks for the table, and asks for the exact error. Imported `CREATE TABLE` names appear as choices with their source file. You can supply another table or a custom error instead. Imported names describe the supplied schema; they do not verify a live deployment or imply that a declared table exists. Only extracted names and file paths are sent to the LLM, not raw SQL/source contents.

The sidebar shows a **call response program** and its declared workload before applying. The simulator evaluates that program, records matched/affected call counts, and puts the exact operation, resource and response in the node card and story bubble. A caller-scoped failure propagates to that caller; unrelated callers retain their own result. Recovery removes the custom rule and propagates normally.

Workload shares are explicit synthetic assumptions, not inferred endpoint usage. If omitted, the planner distributes traffic evenly over the distinct rule selectors, using a concrete default operation where a rule matches all operations. These assumptions are shown for review and can be refined through the LLM chat (for example, “50% SELECT orders, 25% INSERT orders, 25% SELECT products”). Unlisted traffic passes unchanged by the custom rule. “Every N calls” counts per rule, caller, resource and operation from injection start; `after_calls` excludes the initial calls without resetting that ordinal. The one-second aggregate model uses continuous request mass for fractional rates. Capacity faults and other independent conditions can still fail unmatched calls.

The contract permits up to eight disjoint rules per program and four actions per rule (at most one terminal error/timeout). Overlapping rules, duplicate traffic profiles, shares above 100%, incompatible protocols, disconnected callers and invalid response codes are rejected. Each service has at most one custom program per scenario. Delays/timeouts are bounded to 30 seconds per action. SQL response examples use [PostgreSQL SQLSTATE definitions](https://www.postgresql.org/docs/current/errcodes-appendix.html); returning an error does not actually drop a table, cause a deadlock, or execute SQL. Custom codes are synthetic responses, not necessarily provider-defined errors.

This is an extensible response interpreter, not unrestricted code generation. It supports arbitrary combinations within these semantics; it cannot yet implement transaction state, consensus, data corruption, arbitrary response bodies or every imaginable cloud fault. The agent must identify those limits rather than substitute an outage.

## Example: “Break the caching time limit”

1. The agent asks whether you mean entries expiring too early or stale data being retained too long. These are different failures.
2. It offers only native cache/CDN services present on the current board: ElastiCache, Managed Redis, Memorystore, CloudFront, Front Door or Cloud CDN. It does not infer an application cache just because a node is EC2, Lambda or a database.
3. For premature expiration, it asks where misses go. An eligible origin must be explicitly connected cache → origin, or be a backing data store sharing the cache's caller (cache-aside). With no valid origin, the plan cannot run.
4. Review start, duration, affected fraction and baseline hit rate. **Use this scenario** validates those values again and attaches the plan to the canvas. **Run simulation** executes the model.
5. The story starts at the injected cache and follows callers and dependencies. Cards expose hit rate and origin demand. Origin overload and caller failures arise from modeled capacity and topology. Recovery includes five modeled seconds of warming.

For example, with 100 requests/s and a 90% baseline hit rate, origin demand is 10 requests/s. Affecting all cached hits raises modeled origin demand to 100 requests/s. A 60 requests/s backing store is overloaded, and its caller sees the resulting failure one hop later. This is an explicit simulation assumption, not a claim about actual key distributions or production measurements.

## Conversation and execution contract

When `CHAOS_LLM_API_KEY` is configured, **Use LLM** is enabled initially. The model receives only the bounded conversation, current draft, labels, service IDs, compatible call protocols, imported table names, program schema, available mechanisms and edges. It does not receive raw attached source code or credentials. Provider errors leave the scenario unapplied; the UI never silently falls back to a different interpretation.

Without a configured model, an explicitly labeled local parser supports direct phrases, service names, clarification buttons and basic parameter changes. It does not have unrestricted language understanding. You can switch modes. Examples:

- “Make Catalog cache expire early for 20 seconds.”
- “Keep stale cache responses on Edge.”
- “Pause queue consumers.”
- “Exhaust the connection pool on Orders.”
- “Slow queries because of an index regression on Orders.”
- “Freeze autoscaling on Web during a traffic surge on Web.”
- “Slow Orders for 10 seconds then outage on Web for 5 seconds.”

Up to four mechanisms can be combined. `and`/`during`/`while` use simultaneous starts in the local parser; `then` starts after the preceding step ends. Per-step timing can be edited before applying. Backend bounds are start 3–90s, duration 5–120s, all fault windows ending by 123s, and affected fraction 5–100%. Duplicate mechanisms on the same service and two cache controllers on the same origin edge are rejected rather than given invented semantics.

Changing topology or configuration invalidates the chat draft; late responses from an old board cannot be applied. The backend independently rejects missing nodes, incompatible services, unsupported origins, invalid times and unknown mechanisms. A new conversation does not secretly remove a previously applied scenario; use **Clear scenario** or a quick fault to replace it.

## Supported behavior and limits

| Mechanism | Compatible target | What the model changes |
| --- | --- | --- |
| Availability, delay, throttling, surge | Existing services | Error fraction, added latency, rejected requests or demand |
| Premature cache expiration | Explicit cache/CDN allowlist + origin | Effective hit rate, miss traffic, origin capacity pressure, warming |
| Stale cached responses | Explicit cache/CDN allowlist | Data-quality fraction propagated to callers, independently of HTTP errors |
| DNS resolution failure | DNS services | Resolution error fraction propagated to dependent paths |
| Consumer pause | SQS, Service Bus, Pub/Sub, Cloud Tasks | Delivery capacity, backlog, bounded-buffer pressure, drain after recovery |
| Redelivery | Same queue allowlist | Additional consumer deliveries; does not claim duplicate payments |
| Connection exhaustion | RDS PostgreSQL, Aurora, Azure PostgreSQL/SQL, Cloud SQL, AlloyDB | Reduced aggregate connection-serving capacity |
| Query access-path regression | Same database allowlist | Assumed query latency multiplier; no index is actually dropped |
| Scaling suspended | Compute/container/function node with autoscaling enabled | Prevents new/pending scaling actions while existing replicas serve |
| Uneven balancing | Load balancer | Reduced effective routing capacity, not per-target packet tracing |
| Telemetry loss | Observability services | Missing telemetry fraction; no fabricated application downtime |

The stories are generated from actual simulator frames and selected mechanisms, not a second model guessing an outcome. The animation uses resulting demand and failure state; paused deliveries stop forwarding particles. Code investigations remain separately labeled source hypotheses/local evidence.

The cache model uses a configured effective hit rate and affected fraction. It does **not** model exact per-key TTL seconds, eviction policy, working-set distributions, invalidation protocols or provider edge-location behavior. A stale scenario assumes origin data changed and invalidation failed. CDN scenarios assume caching is enabled for the modeled route. Queue buffers and throughput, database multipliers and routing capacity are scenario assumptions. Providers' delivery guarantees and modes are not reproduced fully.

Arbitrary code bugs, SQL injection, consensus/quorum, sharding/hash-ring topology, full transactional semantics, replication lag and exact business side effects are not implemented by this planner. Requests requiring those semantics are returned as unsupported or needing more topology/evidence, never silently remapped to an outage. The response interpreter handles new call scenarios without a new mechanism enum. New stateful semantics still require implementation, capability validation, narration and tests; the model cannot invent unsupported simulator operations.

## Behavior references

Checked against primary documentation; references establish service capabilities, not the model's numerical assumptions:

- [ElastiCache caching practices](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/semantic-caching-best-practices.html), [Managed Redis expiration](https://learn.microsoft.com/en-us/azure/redis/troubleshoot-data-loss), [Memorystore TTL metrics](https://docs.cloud.google.com/memorystore/docs/redis/supported-monitoring-metrics).
- [CloudFront expiration](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Expiration.html), [Front Door caching](https://learn.microsoft.com/en-us/azure/frontdoor/front-door-caching), [Cloud CDN TTL policies](https://docs.cloud.google.com/cdn/docs/using-ttl-overrides).
- [SQS visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html), [Service Bus delivery and settlement](https://learn.microsoft.com/en-us/azure/service-bus-messaging/message-transfers-locks-settlement), [Pub/Sub subscription delivery](https://docs.cloud.google.com/pubsub/docs/subscription-overview), [Cloud Tasks behavior](https://docs.cloud.google.com/tasks/docs/common-pitfalls).
- Block/object storage separation follows [Amazon EBS](https://docs.aws.amazon.com/ebs/latest/userguide/what-is-ebs.html); queue receive/ack operations follow [SQS actions](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/APIReference/API_Operations.html).
- [PostgreSQL connection limits](https://www.postgresql.org/docs/current/runtime-config-connection.html), [PostgreSQL index access paths](https://www.postgresql.org/docs/current/indexes-intro.html), [EC2 Auto Scaling process suspension](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-suspend-resume-processes.html).

Validation includes backend selector isolation, operation/caller-specific propagation, call counters, recovery, invalid programs, schema extraction and LLM-authored custom programs through a mocked provider. Browser checks cover clarification, custom response review and exact call results on the canvas. Provider integration tests do not spend live LLM quota.
