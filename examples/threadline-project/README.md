# Threadline clothing store

Complete local demo project: storefront + cart, Python HTTP API, PostgreSQL schema/seed data, transactional checkout, inventory updates, idempotent order creation, and sandbox payment outcomes. No real payment details, accounts or cloud deployment.

Run `docker compose up --build -d --wait`, then open http://127.0.0.1:8091.
Stop with `docker compose down`. To intentionally reset demo inventory, use `docker compose down -v` (deletes this project's database volume).

Fault experiments:
- Database outage: `docker compose stop db`; catalog/checkout return 503. Restore with `docker compose start db`.
- Payment timeout: `PAYMENT_MODE=timeout docker compose up -d --force-recreate api`; checkout returns 504 and its transaction rolls back. Restore with `PAYMENT_MODE=approved docker compose up -d --force-recreate api`.

architecture.json describes a possible AWS deployment and exact file ownership. Application code belongs to EC2. RDS owns SQL schema; S3 owns static assets; CloudFront/ALB own routing. nginx serves local static content and proxies APIs; it does not reproduce a cloud CDN or load balancer. Local PostgreSQL is not an RDS control-plane emulator. Compose has no cloud credentials or provisioning steps. This project is separate from the single-function code runner: run it with Compose, not handle(event).

## Accounts and multiple application instances

Create an account in the storefront (email + password of at least 12 characters), then sign in before checkout. Passwords use salted PBKDF2; opaque HttpOnly SameSite cookies reference hashed tokens in shared PostgreSQL sessions. Logout revokes the session. This local custom authentication is not Cognito emulation; production still needs TLS, email verification, password reset, abuse protection and operational hardening.

For an existing demo database, apply the additive migration once (safe to repeat):
`docker compose exec -T db psql -U shop -d threadline -f /docker-entrypoint-initdb.d/002_accounts.sql`

Run two local API instances using `docker compose up --build -d --scale api=2 --wait`. Recreate the storefront proxy after changing replica counts so its upstream DNS is refreshed: `docker compose restart storefront`. Local scaling is manual; the canvas separately models an EC2 ASG with minimum 2 / maximum 8 instances and utilization-based scaling.

## Specific failure investigations

Every API response includes X-Request-ID. API JSON logs record endpoint, status, elapsed time, SQL count, SQL text without parameter values, source line, exception trace, and hashes of app.py/auth.py. Account credentials and session tokens are excluded. Faultline's Investigate application component reads the last 100 API log lines per instance from this known local stack and includes only matching source revisions.

Run `python smoke_test.py` to check registration, login, checkout and inventory. Run `python diagnose_test.py` to reproduce a checkout failure caused by a competing inventory-row lock: the 2-second lock timeout produces a 503 while `/api/health` recovers. Inspect the failed SELECT FOR UPDATE's source line and duration. Generic 503 text alone would not identify this cause.

Static investigation highlights looped checkout SQL, new database connections, and password-derivation CPU work as hypotheses. Autoscaling application replicas can increase pressure on the same database; replica growth is not proof that a database bottleneck is fixed. Request logs are local evidence; canvas traffic is simulated and does not generate these HTTP requests.
