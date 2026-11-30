# Verified application runtime boundary

Audited 2026-11-16 against official provider documentation. Application attachment is an explicit allowlist in backend/chaos/capabilities.py and frontend/src/capabilities.ts, not an inference from a service name. The API refuses execution for any other service. Imported/restored boards strip old unsupported application attachments. The allowlist describes application workloads on workers, not code running on a Kubernetes control plane.

AWS: EC2 (https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts.html), Lambda (https://docs.aws.amazon.com/lambda/latest/dg/welcome.html), ECS (https://docs.aws.amazon.com/AmazonECS/latest/developerguide/Welcome.html), EKS workloads (https://docs.aws.amazon.com/eks/latest/userguide/what-is-eks.html).

Azure: VM (https://learn.microsoft.com/en-us/azure/virtual-machines/overview), Functions (https://learn.microsoft.com/en-us/azure/azure-functions/functions-overview), Container Apps (https://learn.microsoft.com/en-us/azure/container-apps/overview), AKS workloads (https://learn.microsoft.com/en-us/azure/aks/what-is-aks), App Service (https://learn.microsoft.com/en-us/azure/app-service/overview).

GCP: Compute Engine (https://cloud.google.com/compute/docs/overview), Cloud Run and Cloud Run functions (https://cloud.google.com/run/docs/overview/what-is-cloud-run), GKE workloads (https://cloud.google.com/kubernetes-engine/docs/concepts/kubernetes-engine-overview), App Engine (https://cloud.google.com/appengine/docs/an-overview-of-app-engine).

CloudFront does have dedicated edge-function mechanisms (https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/edge-functions.html), but these are not a generic Python runtime; this app has no edge-function adapter. API Gateway routes/integrates APIs (https://docs.aws.amazon.com/apigateway/latest/developerguide/welcome.html); application handlers live behind it. RDS runs database engines (https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Welcome.html); SQL schema/migrations are database artifacts, not Python application attachments. Storage assets and routing configurations are also distinct artifact roles. Other catalog products are conservatively unsupported by the Python attachment runner; this is not a claim that none support specialized code or query languages.

The local runner remains a standard-library handle(event) harness, not a native emulator for every allowed platform. Full Threadline project uses local Compose and PostgreSQL; it cannot be executed in this single-function harness.
