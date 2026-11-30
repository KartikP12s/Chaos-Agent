# Local code lab preview

Open Code lab in the header. Load the Threadline clothing-store checkout, import a Python file, or edit a module with a synchronous `handle(event)` entry point. Analyze reports function locations and explicit exception paths without executing the source. Download saves the edited module.

Run local scenarios executes code in a disposable Python Docker container with no network, host mounts or Docker socket, non-root user, read-only filesystem, dropped capabilities, resource limits, output limits and a 25-second deadline. Docker must be running. The image `python:3.12-slim` must be available (the initial download may exceed the execution deadline; run `docker pull python:3.12-slim` first). This is a trusted single-user local development feature, not a multi-tenant hostile-code hosting sandbox.

The five scenarios call the same module's handle function: baseline, database-unavailable input, payment-timeout input, overload input, recovery. Source can ignore those inputs. Results report returned values or exceptions, not a claim that a cloud fault was reproduced. Runtime is function elapsed time, not cloud latency. State is retained across scenario calls within a run. Each run starts a new container.

The example architecture button opens the existing elastic web tier as a proposed deployment. Choose a service in the code editor, then Save to service to attach the module. Attached source and recordings survive browser reloads and board export/import. Code is excluded from cloud simulation/planner payloads. Unsaved editor changes are discarded on close.

After running scenarios, Replay on canvas saves the attachment and focuses its service. Recorded bubbles show actual returned values or exceptions, source tracebacks, local elapsed times, timestamp and source hash. Previous/Next controls step through the five recorded scenarios. Exceptions mark the assigned node EXCEPTION; returned values are labeled RETURNED rather than presumed healthy. Other nodes are not measured. Editing source clears the editor recording; save to persist that invalidation. Source and results are included in board exports, so only share exports with intended recipients.

Not yet implemented: full repository/ZIP imports, dependency installation, inferred topology, trace capture, real network fault injection for imported apps, automatic multi-service tracing and multi-service presets. Threadline is a checkout module, not a complete storefront website. These require the repository manifest and instrumentation pipeline described in the design discussion.

## Service roles and full clothing-store project

Application targets are now restricted to the audited allowlist in `service-capabilities.md`. The API also enforces it; old invalid application attachments are removed when restoring a board. The Python function example remains labeled as a function example, not a full store.

Use **Clothing store** in the header for the full Threadline project, browse its files, download its ZIP, or load its architecture. Project artifacts are stored under their correct role: EC2 application, RDS schema, S3 static assets. Routing services have no application attachments. Run the complete stack using its Compose instructions; the single-function runner cannot execute this multi-service project. It remains a local demo with sandbox payments, not a production store or a native AWS emulator.

Validation: 55 backend tests and 12 browser tests passed. The real local Compose stack passed catalog, checkout, idempotent retry, inventory decrement, insufficient-stock rollback, database outage (503), and payment timeout (504 without inventory mutation) checks.

## Accounts, scaling and service-specific investigations

Threadline's EC2 node is now an autoscaling group (2 initial/minimum, 8 maximum, 65% utilization target). Local Compose defaults to two API containers; local scaling remains manual. Registration/login/logout and checkout authorization run as custom application code. Sessions live in PostgreSQL, so they do not depend on instance memory. This is not a Cognito emulator. Provider role references: https://docs.aws.amazon.com/autoscaling/ec2/userguide/what-is-amazon-ec2-auto-scaling.html and https://docs.aws.amazon.com/cognito/latest/developerguide/what-is-amazon-cognito.html.

When a modeled application node degrades, the workbench automatically requests a source investigation. The node and its story bubble expose Investigate application for details. Source hypotheses include database execution inside loops, new database connections, and password-hashing CPU work, with file/function/line and a validation step. These are source patterns, not automatic proof of runtime failure.

For the known local Threadline stack, the investigator reads bounded API logs and validates their source hashes against the saved project's app.py/auth.py. It reports real endpoint/status/timing, SQL counts and durations, source locations and traces, without credentials, cookies, bodies or bound SQL values. It explains observed PostgreSQL lock-timeout exceptions separately from static hypotheses. Local logs are not automatically attributed to the canvas's synthetic traffic; the model does not send HTTP load. Other projects require compatible instrumentation before measured diagnosis can be offered.

A real test held a product row lock while submitting an authenticated checkout. Checkout returned 503 after about 2.04 seconds; its SELECT FOR UPDATE at app.py:46 consumed about 2.01 seconds and raised LockNotAvailable. A successful one-item checkout executed 7 SQL calls; the idempotent retry used 3. Use the included diagnose_test.py to reproduce locally. Stale source records were tested and excluded.

Validation for accounts/investigations: 58 backend tests passed; all 13 workbench browser cases passed across the suite and a targeted story rerun after a browser timeout. Production build passed. Additional real-browser checks passed registration/login/checkout/logout and automatic investigation of a degraded application node. The local row-lock reproduction and stale-source exclusion checks passed. The demo runs two local API instances with shared database sessions.
