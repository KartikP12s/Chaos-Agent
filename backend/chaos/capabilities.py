"""Explicit application workload allowlist; other services are not generic runtimes."""

APPLICATION_SERVICES = {
    "Local:container",
    "AWS:ec2",
    "AWS:lambda",
    "AWS:ecs",
    "AWS:eks",
    "Azure:vm",
    "Azure:functions",
    "Azure:aks",
    "Azure:containers",
    "Azure:appservice",
    "GCP:compute",
    "GCP:run",
    "GCP:functions",
    "GCP:gke",
    "GCP:appengine",
}


def application_allowed(service):
    return service in APPLICATION_SERVICES
