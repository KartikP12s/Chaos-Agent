"""Extract operational inventory from exports; never retain raw state, Secrets or environment values."""

import json
from .models import Inventory, Resource, Link
from .store import now

TF_TYPES = {
    "aws_instance": ("EC2", "AWS", "http"),
    "aws_ecs_service": ("ECS", "AWS", "http"),
    "aws_lambda_function": ("Lambda", "AWS", "http"),
    "aws_db_instance": ("RDS database", "AWS", "sql"),
    "aws_rds_cluster": ("RDS cluster", "AWS", "sql"),
    "aws_elasticache_cluster": ("ElastiCache", "AWS", "cache"),
    "aws_s3_bucket": ("S3", "AWS", "storage"),
    "aws_sqs_queue": ("SQS", "AWS", "queue"),
    "aws_lb": ("Load balancer", "AWS", "http"),
    "aws_autoscaling_group": ("Autoscaling group", "AWS", None),
    "aws_cloudfront_distribution": ("CloudFront", "AWS", "http"),
    "azurerm_linux_virtual_machine": ("Virtual machine", "Azure", "http"),
    "azurerm_postgresql_flexible_server": ("PostgreSQL", "Azure", "sql"),
    "azurerm_linux_function_app": ("Functions", "Azure", "http"),
    "azurerm_redis_cache": ("Redis", "Azure", "cache"),
    "google_compute_instance": ("Compute Engine", "GCP", "http"),
    "google_cloud_run_v2_service": ("Cloud Run", "GCP", "http"),
    "google_sql_database_instance": ("Cloud SQL", "GCP", "sql"),
    "google_redis_instance": ("Memorystore", "GCP", "cache"),
}


def imported(payload, format, name="Imported system", environment="staging"):
    if len(json.dumps(payload)) > 5_000_000:
        raise ValueError("Inventory export exceeds 5 MB")
    if format == "manifest":
        return Inventory.model_validate(payload)
    resources = []
    links = []
    warnings = []
    if format == "terraform":
        root = payload.get("values", payload.get("planned_values", {})).get(
            "root_module", {}
        )
        raw = []

        def visit(module):
            raw.extend(module.get("resources", []))
            for child in module.get("child_modules", []):
                visit(child)

        visit(root)
        for r in raw:
            if r.get("mode", "managed") != "managed":
                continue
            t = r.get("type", "")
            v = r.get("values", {})
            rid = r.get("address")
            if not rid:
                continue
            # Unknown types remain visible but receive no execution capability.
            kind, provider, protocol = TF_TYPES.get(t, (t, "Unknown", None))
            config = {
                k: v[k]
                for k in ["multi_az", "engine", "instance_type", "port"]
                if isinstance(v.get(k), (str, int, float, bool))
            }
            for a, b in [
                ("desired_count", "replicas"),
                ("desired_capacity", "replicas"),
                ("min_size", "min_replicas"),
                ("max_size", "max_replicas"),
            ]:
                if type(v.get(a)) is int:
                    config[b] = v[a]
            if t == "aws_autoscaling_group":
                config["autoscaling"] = True
            zone = v.get("availability_zone") or v.get("zone")
            zones = v.get("availability_zones") or (
                [zone] if isinstance(zone, str) else []
            )
            resources.append(
                Resource(
                    id=rid,
                    name=r.get("name", rid),
                    kind=kind,
                    provider=provider,
                    region=v.get("region")
                    if isinstance(v.get("region"), str)
                    else None,
                    zones=zones,
                    source="Terraform export",
                    config=config,
                    protocols=[protocol] if protocol else [],
                )
            )
        ids = {r.id for r in resources}
        for r in raw:
            if r.get("address") not in ids:
                continue
            for dep in r.get("depends_on", []):
                if dep in ids:
                    links.append(
                        Link(
                            source=r["address"],
                            target=dep,
                            kind="deployment",
                            provenance="configured",
                        )
                    )
        warnings.append(
            "Terraform dependencies describe deployment ordering, not observed request traffic. Unsupported resources remain unclassified. Raw values and secrets were discarded."
        )
    elif format == "compose":
        services = payload.get("services", {})
        for name_, spec in services.items():
            image = spec.get("image", "")
            base = image.split("/")[-1].split(":")[0]
            protocol = (
                "sql" if base == "postgres" else "cache" if base == "redis" else None
            )
            config = {}
            replicas = spec.get("deploy", {}).get("replicas")
            if type(replicas) is int:
                config["replicas"] = replicas
            if base == "postgres":
                config["engine"] = "postgres"
            resources.append(
                Resource(
                    id=name_,
                    name=name_,
                    kind="PostgreSQL"
                    if base == "postgres"
                    else "Redis"
                    if base == "redis"
                    else "Container",
                    provider="Local",
                    source="Docker Compose export",
                    protocols=[protocol] if protocol else [],
                    config=config,
                )
            )
            for dep in spec.get("depends_on", {}):
                if dep in services:
                    links.append(
                        Link(
                            source=name_,
                            target=dep,
                            kind="deployment",
                            provenance="configured",
                        )
                    )
        warnings.append(
            "Compose startup dependencies are not observed network calls. Environment values, build paths, commands, volumes and credentials were discarded. Execution requires separately registered workload bindings."
        )
    elif format == "kubernetes":
        items = payload.get("items", [payload])
        selected = []
        for item in items:
            kind = item.get("kind")
            meta = item.get("metadata", {})
            spec = item.get("spec", {})
            if kind not in {
                "Deployment",
                "StatefulSet",
                "DaemonSet",
                "Service",
                "Ingress",
                "HorizontalPodAutoscaler",
                "Pod",
            }:
                continue
            ns = meta.get("namespace", "default")
            name_ = meta.get("name")
            if not name_:
                continue
            rid = f"{ns}/{kind}/{name_}"
            config = {"namespace": ns}
            for a, b in [
                ("replicas", "replicas"),
                ("minReplicas", "min_replicas"),
                ("maxReplicas", "max_replicas"),
            ]:
                if type(spec.get(a)) is int:
                    config[b] = spec[a]
            if kind == "HorizontalPodAutoscaler":
                config["autoscaling"] = True
            resources.append(
                Resource(
                    id=rid,
                    name=name_,
                    kind=kind,
                    provider="Kubernetes",
                    source="Kubernetes API export",
                    config=config,
                )
            )
            selected.append((rid, item))
        for rid, item in selected:
            if item["kind"] != "Service":
                continue
            selector = item.get("spec", {}).get("selector", {})
            ns = item.get("metadata", {}).get("namespace", "default")
            if not selector:
                continue
            for other, workload in selected:
                if (
                    workload["kind"]
                    not in {"Deployment", "StatefulSet", "DaemonSet", "Pod"}
                    or workload.get("metadata", {}).get("namespace", "default") != ns
                ):
                    continue
                labels = (
                    workload.get("spec", {})
                    .get("template", {})
                    .get("metadata", {})
                    .get("labels", {})
                    if workload["kind"] != "Pod"
                    else workload.get("metadata", {}).get("labels", {})
                )
                if all(labels.get(k) == v for k, v in selector.items()):
                    links.append(
                        Link(
                            source=rid,
                            target=other,
                            kind="deployment",
                            provenance="configured",
                        )
                    )
        warnings.append(
            "Secrets, ConfigMaps, pod environment and command arguments were excluded. Service selectors are configuration evidence, not proof of traffic."
        )
    else:
        raise ValueError("Use manifest, compose, terraform or kubernetes JSON")
    if not resources:
        raise ValueError("No supported resource records found in the export")
    return Inventory(
        name=name,
        environment=environment,
        resources=resources,
        links=links,
        captured_at=now(),
        warnings=warnings,
    )


def otlp_spans(payload, inventory):
    """OTLP/HTTP JSON subset: extract allowlisted span metadata, never statements/bodies/headers."""
    if len(json.dumps(payload)) > 2_000_000:
        raise ValueError("Trace batch exceeds 2 MB")
    ids = {r.id for r in inventory.resources}
    byname = {}
    for r in inventory.resources:
        byname.setdefault(r.name, []).append(r.id)

    def attrs(rows):
        return {
            a.get("key"): next(iter(a.get("value", {}).values()), None) for a in rows
        }

    spans = []
    for resource in payload.get("resourceSpans", []):
        tags = attrs(resource.get("resource", {}).get("attributes", []))
        name = tags.get("service.name")
        bound = tags.get("faultline.resource.id")
        rid = (
            bound
            if bound in ids
            else byname.get(name, [None])[0]
            if len(byname.get(name, [])) == 1
            else None
        )
        for scope in resource.get("scopeSpans", []):
            for raw in scope.get("spans", []):
                data = attrs(raw.get("attributes", []))
                try:
                    start = int(raw["startTimeUnixNano"])
                    end = int(raw["endTimeUnixNano"])
                    if end < start:
                        continue
                except (KeyError, ValueError, TypeError):
                    continue
                code = raw.get("status", {}).get("code", 0)
                target = data.get("faultline.target.id")
                actual = target if target in ids else rid
                spans.append(
                    {
                        "trace_id": str(raw.get("traceId", ""))[:64],
                        "span_id": str(raw.get("spanId", ""))[:32],
                        "parent_span_id": str(raw.get("parentSpanId", ""))[:32],
                        "service": actual,
                        "caller": rid if actual != rid else None,
                        "service_name": str(name or "unmapped")[:160],
                        "name": str(
                            data.get("http.route")
                            or data.get("db.operation.name")
                            or "operation"
                        )[:160],
                        "start_ns": str(start),
                        "end_ns": str(end),
                        "elapsed_ms": round((end - start) / 1e6, 3),
                        "error": code in (2, "STATUS_CODE_ERROR"),
                        "status_known": code
                        in (1, 2, "STATUS_CODE_OK", "STATUS_CODE_ERROR"),
                        "operation": str(
                            data.get("http.request.method")
                            or data.get("db.operation.name")
                            or ""
                        )[:30],
                        "resource": str(
                            data.get("db.collection.name")
                            or data.get("http.route")
                            or ""
                        )[:160],
                        "revision": str(tags.get("service.version") or "unreported")[
                            :160
                        ],
                        "source": "OTLP JSON",
                        "run_id": str(data.get("faultline.run_id") or "")[:64],
                        "request_id": str(data.get("faultline.request_id") or "")[:64],
                    }
                )
                if len(spans) > 2000:
                    raise ValueError("Trace batch exceeds 2000 spans")
    return spans


def observed_links(spans):
    by_id = {(s["trace_id"], s["span_id"]): s for s in spans if s.get("span_id")}
    result = []
    seen = set()
    for s in spans:
        parent = by_id.get((s["trace_id"], s.get("parent_span_id")))
        caller = s.get("caller") or (parent.get("service") if parent else None)
        target = s.get("service")
        if not caller or not target or caller == target:
            continue
        kind = (
            "sql"
            if s.get("operation") in {"SELECT", "INSERT", "UPDATE", "DELETE"}
            and s.get("resource")
            else "http"
            if s.get("operation") in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}
            else "unknown"
        )
        key = (caller, target, kind)
        if key not in seen:
            result.append(
                Link(source=caller, target=target, kind=kind, provenance="observed")
            )
            seen.add(key)
    return result
