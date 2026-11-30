"""Typed, bounded simulation mechanisms. Capability is never inferred from node labels."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .behavior_program import Behavior, validate_program

Kind = Literal[
    "behavior",
    "outage",
    "latency",
    "throttle",
    "overload",
    "cache_expiry",
    "cache_stale",
    "dns_failure",
    "queue_pause",
    "queue_redelivery",
    "pool_exhaustion",
    "index_slowdown",
    "scaling_freeze",
    "lb_skew",
    "telemetry_loss",
]
CACHE = {
    "AWS:elasticache",
    "Azure:redis",
    "GCP:memorystore",
    "AWS:cloudfront",
    "Azure:frontdoor",
    "GCP:cdn",
}
QUEUES = {"AWS:sqs", "Azure:servicebus", "GCP:pubsub", "GCP:tasks"}
SQL = {"AWS:rds", "AWS:aurora", "Azure:postgres", "Azure:sql", "GCP:sql", "GCP:alloydb"}
SOURCES = {
    "AWS:elasticache": "https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/semantic-caching-best-practices.html",
    "Azure:redis": "https://learn.microsoft.com/en-us/azure/redis/troubleshoot-data-loss",
    "GCP:memorystore": "https://docs.cloud.google.com/memorystore/docs/redis/supported-monitoring-metrics",
    "AWS:cloudfront": "https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Expiration.html",
    "Azure:frontdoor": "https://learn.microsoft.com/en-us/azure/frontdoor/front-door-caching",
    "GCP:cdn": "https://docs.cloud.google.com/cdn/docs/using-ttl-overrides",
    "AWS:sqs": "https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html",
    "Azure:servicebus": "https://learn.microsoft.com/en-us/azure/service-bus-messaging/message-transfers-locks-settlement",
    "GCP:pubsub": "https://docs.cloud.google.com/pubsub/docs/subscription-overview",
    "GCP:tasks": "https://docs.cloud.google.com/tasks/docs/common-pitfalls",
}
LABELS = {
    "behavior": "Custom call behavior",
    "outage": "Availability loss",
    "latency": "Added latency",
    "throttle": "Request throttling",
    "overload": "Traffic surge",
    "cache_expiry": "Premature cache expiration",
    "cache_stale": "Stale cached responses",
    "dns_failure": "DNS resolution failure",
    "queue_pause": "Consumer processing paused",
    "queue_redelivery": "Message redelivery",
    "pool_exhaustion": "Connection capacity exhausted",
    "index_slowdown": "Query access-path slowdown",
    "scaling_freeze": "Autoscaling suspended",
    "lb_skew": "Uneven load distribution",
    "telemetry_loss": "Telemetry delivery lost",
}
ADVICE = {
    "cache_expiry": "Consider TTL jitter, request coalescing and warming hot keys. Check origin capacity before increasing cache traffic.",
    "cache_stale": "Review invalidation and freshness requirements. Successful HTTP responses can still contain old data.",
    "dns_failure": "Review resolver timeouts, cached records and independent resolution paths; replicas alone do not fix DNS.",
    "queue_pause": "Restore consumer capacity and inspect backlog drain time. Accepted messages are not proof of completed processing.",
    "queue_redelivery": "Inspect consumer idempotency and acknowledgment timing. Duplicate delivery does not by itself prove duplicate charges.",
    "pool_exhaustion": "Inspect connection reuse, pool limits, long transactions and admission control before increasing database capacity.",
    "index_slowdown": "Check the actual query plan and affected predicates before adding an index; this is a modeled slowdown, not an EXPLAIN result.",
    "scaling_freeze": "Restore scaling and check launch delay, replica bounds and downstream headroom.",
    "lb_skew": "Inspect target health, routing weights and session affinity. Healthy spare targets do not help if traffic never reaches them.",
    "telemetry_loss": "Restore telemetry delivery and independent health checks. Missing observations are not proof that the application failed.",
}


class Injection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    program: Behavior | None = None
    kind: Kind
    target: str = Field(min_length=1, max_length=80)
    origin: str | None = None
    start: int = Field(default=3, ge=3, le=90)
    duration: int = Field(default=30, ge=5, le=120)
    strength: float = Field(default=0.8, ge=0.05, le=1)
    baseline_hit_rate: float = Field(default=0.9, ge=0, le=0.99)


def compatible(kind, node, services):
    family = services[node.service]["family"]
    if kind.startswith("cache_"):
        return node.service in CACHE
    if kind.startswith("queue_"):
        return node.service in QUEUES
    if kind in {"pool_exhaustion", "index_slowdown"}:
        return node.service in SQL
    if kind == "dns_failure":
        return family == "dns"
    if kind == "scaling_freeze":
        return family in {"compute", "container", "function"} and node.autoscale
    if kind == "lb_skew":
        return family == "loadbalancer"
    if kind == "telemetry_loss":
        return family == "observability"
    if kind == "behavior":
        return family in {
            "database",
            "nosql",
            "compute",
            "container",
            "function",
            "gateway",
            "loadbalancer",
            "cdn",
            "identity",
            "security",
            "cache",
            "queue",
            "stream",
            "storage",
        }
    return kind in {"outage", "latency", "throttle", "overload"}


def origins(cache, nodes, edges, services):
    # CDN/read-through: explicit caller→origin edge. Cache-aside: a shared caller and a data-store sibling.
    direct = {e.target for e in edges if e.source == cache}
    parents = {e.source for e in edges if e.target == cache}
    siblings = {e.target for e in edges if e.source in parents and e.target != cache}
    return [
        n
        for n in nodes
        if n.id in direct
        or (
            n.id in siblings
            and services[n.service]["family"] in {"database", "nosql", "storage"}
        )
    ]


def validate_injections(spec, services):
    nodes = {n.id: n for n in spec.nodes}
    cache_targets = set()
    affected_paths = set()
    mechanisms = set()
    for step in spec.injections:
        key = (step.kind, step.target)
        if key in mechanisms:
            raise ValueError(
                "Use one instance of each mechanism per service; edit its timing and strength instead"
            )
        mechanisms.add(key)
        if step.target not in nodes or not compatible(
            step.kind, nodes[step.target], services
        ):
            raise ValueError(
                f"{LABELS[step.kind]} is incompatible with the selected service or its configuration"
            )
        if step.kind == "behavior":
            validate_program(step.program, step.target, nodes, spec.edges, services)
        elif step.program is not None:
            raise ValueError("Behavior programs require kind=behavior")
        if step.start + step.duration > 123:
            raise ValueError("The combined fault window must finish by 123 seconds")
        if step.kind.startswith("cache_"):
            if step.target in cache_targets:
                raise ValueError("Use one cache mechanism per cache in a scenario")
            cache_targets.add(step.target)
        if step.kind == "cache_expiry":
            if step.origin not in {
                n.id for n in origins(step.target, spec.nodes, spec.edges, services)
            }:
                raise ValueError(
                    "Choose a connected origin or a data-store sibling of the cache caller"
                )
            paths = {
                (e.source, e.target)
                for e in spec.edges
                if e.target == step.origin
                and (
                    e.source == step.target
                    or any(
                        link.source == e.source and link.target == step.target
                        for link in spec.edges
                    )
                )
            }
            if affected_paths & paths:
                raise ValueError(
                    "Two caches cannot independently control the same origin edge in this model"
                )
            affected_paths.update(paths)
        elif step.origin is not None:
            raise ValueError("Origin is only used by premature cache expiration")


def edge_demand(parent, child, previous, spec):
    load = previous.get(parent, {}).get("forward_rps", spec.rps)
    for step in spec.injections:
        if step.kind != "cache_expiry" or step.origin != child:
            continue
        if parent == step.target or (
            any(e.source == parent and e.target == step.target for e in spec.edges)
        ):
            hit = previous.get(step.target, {}).get(
                "cache_hit_rate", step.baseline_hit_rate
            )
            load *= 1 - hit
    return load
