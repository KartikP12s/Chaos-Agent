# Demo and validation guide

Start with [the local quick start](../README.md#run-the-five-minute-demo-locally). The guided `/demo` route uses a preset architecture and the local simulator. It leaves the board saved in the full workspace intact.

## Try public projects

Paste a repository URL into **Import project** and use the pinned commit below for reproducible results. Wait for the review, choose the listed profile, and then load it onto the canvas. These checks read public source and exercise a simulated fault and recovery locally.

| Repository | Pinned commit | Profile and what to look for |
| --- | --- | --- |
| [AWS Step Functions waitable pattern](https://github.com/aws-samples/aws-step-functions-waitable-pattern) | `d8418b0e6f906c0bad43b935faf45b8e92128869` | AWS SAM in `template.yaml`. Step Functions calls DynamoDB. API Gateway methods remain configuration details. |
| [ClaimLens](https://github.com/KartikP12s/claimlens-ai-claims-processing) | `7adcef8b346b46acba2bbdf73f833be7d2d8255f` | AWS SAM in `deploy/template.yaml`. Lambda calls Textract. The local Compose profile is also available. |
| [Azure ToDo with MongoDB](https://github.com/Azure-Samples/todo-nodejs-mongo) | `16695b06631a166eb5dc90ea2f0d52b917578013` | Azure Bicep in `infra/main.bicep`. App Service and Cosmos DB appear through local and Azure Verified Module declarations. Connections are configuration evidence. |
| [Google Cloud Run Terraform module](https://github.com/GoogleCloudPlatform/terraform-google-cloud-run) | `4af0fec6b0115f23a7b87fb79e891331112be24a` | Terraform root profile. Cloud Run has a model and its domain mapping is shown as configuration. |
| [Google Cloud alert forwarding](https://github.com/GoogleCloudPlatform/cloud-alerting-notification-forwarding) | `6de548a0ae3ba23a6c7a9b545372e319889f2466` | Terraform in `environments/main`. A Pub/Sub push subscription sends traffic to Cloud Run. |

With `make api` running, verify all five imports and their modeled latency and recovery:

```sh
uv run --locked python scripts/check_public_imports.py
```

## Exercise the experiment planner

The test suite covers built-in availability, latency, throttling, and surge faults, along with custom call selectors, cache expiration and staleness, queue behavior, database capacity, scaling suspension, DNS, and telemetry loss. The simulator shows the scope, affected calls, and recovery. The pointer in the story follows the service affected at each step.

| Request tried with the live planner | What it produced |
| --- | --- |
| Return `42P01` on every third `SELECT claims` after 12 calls for 10 seconds | The plan preserved the table, operation, error, gate, and duration. The exact error appeared in the simulation. |
| Return HTTP 503 on `GET /recommendations` on Cloud Run | The reviewed plan selected the named route. Replay showed the scoped response and path-specific guidance. |
| Delay `GET /api/todos` by 900 ms then return HTTP 504 every third matching call on Azure App Service | The model authored the ordered actions. Replay used the named route and every-third-call gate. |
| Change Cosmos DB consensus and show corrupted records | Faultline explained the missing distributed-state model and returned no executable plan. |

Use **Assumptions** to check declared synthetic traffic and modeled cost. Use **Next service** to inspect which nodes were affected, and **Impact** or the JSON export to review the result. For measured evidence, run the [local Docker lab](../README.md#original-docker-lab--break-with-intention-verify-with-evidence) or [the ClaimLens comparison](platform-workflows.md#reproduce-the-claimlens-validation).

## Re-run the local checks

```sh
make test
make build
```

With the API and frontend running without an LLM key, run the guided browser checks from `frontend`:

```sh
npx playwright test guided-demo.spec.ts
```

The browser configuration uses installed Google Chrome. The full browser suite also exercises the local Docker lab, connector and trusted handler fixtures. Start Docker, run `make lab`, `make connected-up`, and `make connected-check`, then generate ClaimLens evidence using [these steps](platform-workflows.md#reproduce-the-claimlens-validation). Run `uv run --locked python scripts/check_public_imports.py --save-claimlens` from the checkout to prepare the ClaimLens import test. Then run `npx playwright test` from `frontend`. Evidence replay tests skip when their generated artifacts are absent.

AWS, Azure, and Google Cloud execution are outside this validation. The public repository imports and guided replay require no cloud credentials.
