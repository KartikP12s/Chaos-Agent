"""Persistent discoveries from repository declarations, with bounded public documentation lookup."""

import asyncio
import hashlib
import json
import re
from pathlib import PurePosixPath

import httpx
import yaml

from .connected import store

HOSTING = {
    "AWS:amplify": {
        "name": "AWS Amplify Hosting",
        "provider": "AWS",
        "documentation": "https://docs.aws.amazon.com/amplify/latest/userguide/welcome.html",
        "description": "Git-connected hosting for static and server-rendered web applications, with branch deployments and CDN delivery.",
    },
    "Azure:static-web-apps": {
        "name": "Azure Static Web Apps",
        "provider": "Azure",
        "documentation": "https://learn.microsoft.com/en-us/azure/static-web-apps/overview",
        "description": "Managed hosting for web frontends with repository-based deployments and optional API integration.",
    },
    "GCP:firebase-hosting": {
        "name": "Firebase Hosting",
        "provider": "GCP",
        "documentation": "https://firebase.google.com/docs/hosting",
        "description": "Managed web hosting with CDN delivery and configurable rewrites to supported backends.",
    },
}

FRAMEWORKS = {
    "AWS:amplify-backend": {
        "name": "AWS Amplify Gen 2 backend",
        "provider": "AWS",
        "documentation": "https://docs.amplify.aws/react/build-a-backend/",
        "description": "A code-first backend definition. The generated resources depend on its configuration and synthesized infrastructure.",
    },
}

DECLARATIONS = {
    "Amplify Gen 2 backend definition": "AWS:amplify-backend",
    "AWS::Amplify::App": "AWS:amplify",
    "aws_amplify_app": "AWS:amplify",
    "Amplify build specification": "AWS:amplify",
    "azurerm_static_web_app": "Azure:static-web-apps",
    "azurerm_static_site": "Azure:static-web-apps",
    "microsoft.web/staticsites": "Azure:static-web-apps",
    "Static Web Apps configuration": "Azure:static-web-apps",
    "google_firebase_hosting_site": "GCP:firebase-hosting",
    "Firebase Hosting configuration": "GCP:firebase-hosting",
}


def curated(kind):
    return (
        (DECLARATIONS.get(kind) or DECLARATIONS.get(kind.lower()))
        if isinstance(kind, str)
        else None
    )


PATTERNS = {
    "managed-web-hosting": (
        "Managed web hosting",
        "Serve a frontend through managed hosting and review its deployment and delivery settings.",
        "https://docs.aws.amazon.com/amplify/latest/userguide/welcome.html",
    ),
    "event-delivery": (
        "Event-driven delivery",
        "Route an event to a processing workload through an intermediary or trigger.",
        None,
    ),
    "dead-letter": (
        "Dead-letter routing",
        "Send messages to a separate destination after failed delivery attempts or workflow errors.",
        None,
    ),
    "horizontal-autoscaling": (
        "Horizontal autoscaling",
        "A scaling configuration controls the number of workload replicas.",
        "https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/",
    ),
}


def configuration_profiles(files, name, existing):
    """Recognize deployment-specific config without treating an SDK import as a deployed service."""
    found = {
        curated(s.get("declared_kind", "")) for p in existing for s in p["services"]
    }
    profiles = []
    for path, source in sorted(files.items()):
        filename = PurePosixPath(path).name
        kind = None
        try:
            if PurePosixPath(path).parts[-2:] in {
                ("amplify", "backend.ts"),
                ("amplify", "backend.js"),
            }:
                if re.search(
                    r"from\s*['\"]@aws-amplify/backend['\"]", source
                ) and re.search(r"\bdefineBackend\s*\(", source):
                    kind = "Amplify Gen 2 backend definition"
            elif filename in {"amplify.yaml", "amplify.yml"}:
                config = yaml.safe_load(source)
                if (
                    isinstance(config, dict)
                    and config.get("version") == 1
                    and ("frontend" in config or "applications" in config)
                ):
                    kind = "Amplify build specification"
            elif filename == "firebase.json":
                config = json.loads(source)
                if (
                    isinstance(config, dict)
                    and isinstance(config.get("hosting"), (dict, list))
                    and config["hosting"]
                ):
                    kind = "Firebase Hosting configuration"
            elif filename == "staticwebapp.config.json":
                config = json.loads(source)
                if isinstance(config, dict) and any(
                    k in config
                    for k in (
                        "routes",
                        "navigationFallback",
                        "platform",
                        "responseOverrides",
                        "globalHeaders",
                    )
                ):
                    kind = "Static Web Apps configuration"
        except (ValueError, yaml.YAMLError, RecursionError):
            continue
        service_id = curated(kind) if kind else None
        if not service_id or service_id in found:
            continue
        found.add(service_id)
        service = (HOSTING | FRAMEWORKS)[service_id]
        modeled = kind == "Firebase Hosting configuration"
        profiles.append(
            {
                "id": "hosting:" + path,
                "label": service["name"] + " configuration",
                "source": path,
                "name": (name[:65] + " · " + service["name"])[:100],
                "retain_inventory": True,
                "notice": "Hosting configuration discovered in source. Deployment status is unverified.",
                "services": [
                    {
                        "label": service["name"],
                        "provider": service["provider"],
                        "declared_kind": kind,
                        "role": kind,
                        "evidence": path,
                        "files": [],
                        "service": service_id,
                        "review_only": not modeled,
                    }
                ],
                "edges": [],
                "relationships": [],
                "findings": [],
            }
        )
    return profiles


def official_reference(provider, kind, api_group=None):
    """Only fixed provider hosts and validated resource identifiers become outbound URLs."""
    if (
        provider == "GCP"
        and api_group
        and re.fullmatch(r"[a-z]+\.cnrm\.cloud\.google\.com", api_group)
        and re.fullmatch(r"[A-Z][A-Za-z0-9]+", kind)
    ):
        return f"https://docs.cloud.google.com/config-connector/docs/reference/resource-docs/{api_group.split('.')[0]}/{kind.lower()}"
    cfn = re.fullmatch(r"AWS::([A-Za-z0-9]+)::([A-Za-z0-9]+)", kind)
    if cfn:
        family, resource = (v.lower() for v in cfn.groups())
        return f"https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-{family}-{resource}.html"
    if provider == "Azure" and re.fullmatch(
        r"microsoft\.[a-z0-9]+(?:/[a-z0-9-]+)+", kind, re.IGNORECASE
    ):
        return "https://learn.microsoft.com/en-us/azure/templates/" + kind.lower()
    for prefix, repo, owner in [
        ("aws_", "aws", "hashicorp"),
        ("azurerm_", "azurerm", "hashicorp"),
        ("google_", "google", "hashicorp"),
        ("google-beta_", "google-beta", "hashicorp"),
    ]:
        if kind.startswith(prefix) and re.fullmatch(r"[a-z0-9_]+", kind[len(prefix) :]):
            return f"https://raw.githubusercontent.com/{owner}/terraform-provider-{repo}/main/website/docs/r/{kind[len(prefix) :]}.html.markdown"
    return None


def meaningful_type(kind, api_group=None):
    """Keep IAM bindings and implementation details in the imported board, out of the service palette."""
    if not isinstance(kind, str) or len(kind) > 120:
        return False
    if api_group and re.fullmatch(r"[a-z]+\.cnrm\.cloud\.google\.com", api_group):
        return (
            bool(re.fullmatch(r"[A-Z][A-Za-z0-9]+", kind))
            and not kind.startswith("IAM")
            and not kind.endswith("Policy")
        )
    if re.fullmatch(r"AWS::[A-Za-z0-9]+::[A-Za-z0-9]+", kind):
        if re.fullmatch(
            r"AWS::ApiGateway(?:V2)?::(?:Method|Resource|Deployment|Stage|Integration|IntegrationResponse|Route|RouteResponse)",
            kind,
        ):
            return False
        detail = kind.split("::")[-1].casefold()
        return not any(
            word in detail
            for word in (
                "policy",
                "permission",
                "securitygroup",
                "subnetgroup",
                "role",
                "branch",
                "domain",
                "association",
                "targetgroup",
            )
        )
    if re.fullmatch(r"(?:aws|azurerm|google|google-beta)_[a-z0-9_]+", kind):
        return not any(
            word in kind
            for word in (
                "_iam_",
                "_iam",
                "_role",
                "_permission",
                "_security_group",
                "_service_account",
                "_association",
                "_attachment",
                "_binding",
                "_key_version",
                "_amplify_branch",
                "_firebase_hosting_version",
                "_domain_association",
                "_domain_mapping",
                "_api_gateway_method",
                "_api_gateway_resource",
                "_api_gateway_deployment",
                "_api_gateway_stage",
                "_api_gateway_integration",
                "_apigatewayv2_route",
                "_apigatewayv2_integration",
            )
        )
    if re.fullmatch(r"microsoft\.[a-z0-9]+(?:/[a-z0-9-]+)+", kind, re.IGNORECASE):
        return not any(
            word in kind.lower()
            for word in (
                "managedidentity/",
                "authorization/",
                "roleassignments",
                "diagnosticsettings",
                "networksecuritygroups",
                "privatednszonegroups",
                "microsoft.resources/resourcegroups",
                "microsoft.web/serverfarms",
            )
        )
    return False


def key_for(provider, kind):
    return (
        "discovered:"
        + hashlib.sha256(f"{provider}:{kind.casefold()}".encode()).hexdigest()[:20]
    )


def display_name(kind):
    if kind.startswith("AWS::"):
        service, resource = kind.split("::")[1:3]
        name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", resource)
        return (
            service
            if service.casefold() == resource.casefold()
            else f"{service} {name}"
        )
    if kind.lower().startswith("microsoft."):
        namespace, *path = kind.split("/")
        return namespace.split(".")[-1] + " · " + path[-1]
    return (
        re.sub(r"^(aws|azurerm|google-beta|google)_", "", kind)
        .replace("_", " ")
        .title()
    )


async def verify_reference(client, kind, url):
    if not url:
        return False
    try:
        async with asyncio.timeout(3), client.stream("GET", url) as response:
            if response.status_code != 200:
                return False
            data = bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                text = data.decode("utf-8", errors="ignore").lower()
                if kind.lower() in text:
                    return True
                if len(data) >= 250_000:
                    return False
    except (httpx.HTTPError, TimeoutError):
        return False
    return False


def library_records():
    with store.transaction() as db:
        return {
            "services": store.listing(db, "library-services", limit=-1),
            "patterns": store.listing(db, "library-patterns", limit=-1),
        }


def model_record(service_id, evidence):
    from .cloud import SERVICES

    item = HOSTING[service_id]
    return {
        **SERVICES[service_id],
        "description": item["description"],
        "documentation": item["documentation"],
        "verification": "documented-model",
        "discovered": True,
        "inventory_only": False,
        "evidence": evidence,
    }


def inventory_record(provider, kind, evidence, api_group=None):
    return {
        "id": key_for(provider, f"{api_group}/{kind}" if api_group else kind),
        "name": display_name(kind),
        "provider": provider,
        "family": "discovered",
        "latency": 0,
        "capacity": 500,
        "unit": "unmodeled",
        "rate": 0,
        "region": "Region unreported",
        "pricing_source": "",
        "pricing_status": "no-rate-modeled",
        "behavior": "Architecture-only component.",
        "description": "This declared resource can be placed on the board. Its failure and pricing behavior are unmodeled.",
        "declared_kind": kind,
        "api_group": api_group,
        "discovered": True,
        "inventory_only": True,
        "verification": "declared",
        "evidence": evidence,
    }


def patterns_for(profile):
    nodes = profile["services"]
    matches = {}

    def add(kind, indices, evidence):
        if any(i < 0 or i >= len(nodes) for i in indices):
            return
        if kind not in matches:
            matches[kind] = (set(indices), evidence)
        else:
            matches[kind][0].update(indices)

    for index, node in enumerate(nodes):
        service, kind = node.get("service"), node.get("declared_kind", "")
        if service in HOSTING:
            add("managed-web-hosting", [index], node["evidence"])
        if kind in {
            "HorizontalPodAutoscaler",
            "aws_autoscaling_group",
            "AWS::AutoScaling::AutoScalingGroup",
            "google_compute_autoscaler",
            "google_compute_region_autoscaler",
        }:
            add("horizontal-autoscaling", [index], node["evidence"])
    for link in profile.get("relationships", []):
        a, b = link["source"], link["target"]
        evidence = link["evidence"]
        normalized = evidence.casefold().replace("_", "")
        if any(
            token in normalized
            for token in (
                "redrivepolicy",
                "deadletterpolicy",
                "deadletterqueue",
                "onfailure",
            )
        ):
            add("dead-letter", [a, b], evidence)
        if link.get("modeled") and any(
            token in normalized
            for token in (
                "events.",
                "pushconfig",
                "matchingcriteria",
                "azurefunctionendpoint",
            )
        ):
            add("event-delivery", [a, b], evidence)
        if "scaletargetref" in normalized:
            add("horizontal-autoscaling", [a, b], evidence)
    from .cloud import SERVICES

    route_examples = {}
    outgoing = {}
    for source, target in profile["edges"]:
        outgoing.setdefault(source, []).append(target)
    for a, b in profile["edges"]:
        for c in outgoing.get(b, []):
            chain = (a, b, c)
            services = tuple(nodes[i].get("service") for i in chain)
            if len(set(services)) < 2 or any(
                service not in SERVICES for service in services
            ):
                continue
            signature = hashlib.sha256(json.dumps(services).encode()).hexdigest()[:14]
            route_examples.setdefault("route:" + signature, chain)
            if len(route_examples) >= 6:
                break
        if len(route_examples) >= 6:
            break

    definitions = dict(PATTERNS)
    for key, chain in route_examples.items():
        label = " → ".join(SERVICES[nodes[i]["service"]]["name"] for i in chain)
        definitions[key] = (
            label,
            "Routing sequence copied from the imported architecture.",
            None,
        )
        add(key, chain, " · ".join(dict.fromkeys(nodes[i]["evidence"] for i in chain)))

    for key, (indices, evidence) in matches.items():
        label, description, url = definitions[key]
        ordered = (
            list(route_examples[key]) if key in route_examples else sorted(indices)[:8]
        )
        if key == "managed-web-hosting":
            url = HOSTING[nodes[ordered[0]]["service"]]["documentation"]
        for index in indices:
            nodes[index].setdefault("patterns", []).append(label)
        # Keep a small reusable example based on the same declarations, including dashed relationships.
        remap = {v: i for i, v in enumerate(ordered)}
        sample = [
            {
                k: nodes[i].get(k)
                for k in (
                    "label",
                    "service",
                    "provider",
                    "role",
                    "review_only",
                    "evidence",
                    "patterns",
                )
            }
            | {"files": []}
            for i in ordered
        ]
        relationships = [
            {**r, "source": remap[r["source"]], "target": remap[r["target"]]}
            for r in profile.get("relationships", [])
            if r["source"] in remap and r["target"] in remap
        ]
        edges = [
            [remap[a], remap[b]]
            for a, b in profile["edges"]
            if a in remap and b in remap
        ]
        providers = sorted(
            {
                nodes[i].get("provider")
                or str(nodes[i].get("service") or "Other").split(":")[0]
                for i in ordered
            }
        )
        yield {
            "id": key + ":" + "+".join(providers),
            "name": label,
            "description": description,
            "documentation": url,
            "evidence": evidence,
            "source": profile["name"],
            "providers": providers,
            "example": {
                "name": label,
                "services": sample,
                "relationships": relationships,
                "edges": edges,
            },
        }


async def enrich(project):
    """Discover stable entries, verify a bounded batch, then commit data-only records."""
    existing = library_records()
    previous = {s["id"]: s for s in existing["services"]}
    candidates = {}
    for profile in project["profiles"]:
        for node in profile["services"]:
            kind, provider = node.get("declared_kind", ""), node.get("provider", "")
            model = curated(kind)
            if model in HOSTING:
                candidates[model] = model_record(model, node["evidence"])
                node["service"] = model
            elif model in FRAMEWORKS:
                item = FRAMEWORKS[model]
                candidates[model] = {
                    **inventory_record(item["provider"], kind, node["evidence"]),
                    **item,
                    "id": model,
                    "verification": "documented-resource",
                }
                node.update(service=model, review_only=True)
            elif not node.get("service") and meaningful_type(
                kind, node.get("api_group")
            ):
                entry = inventory_record(
                    provider, kind, node["evidence"], node.get("api_group")
                )
                if len(candidates) >= 60 and entry["id"] not in candidates:
                    continue
                candidates.setdefault(entry["id"], entry)
                node["service"] = entry["id"]
                node["review_only"] = True
    pending = []
    for id, record in candidates.items():
        if record["verification"] == "documented-model":
            continue
        prior = previous.get(id)
        if prior and prior.get("verification") == "documented-resource":
            record.update(
                documentation=prior["documentation"], verification="documented-resource"
            )
        elif len(pending) < 6:
            url = official_reference(
                record["provider"], record["declared_kind"], record.get("api_group")
            )
            if url:
                pending.append((record, url))
    if pending:
        async with httpx.AsyncClient(
            timeout=2.0, trust_env=False, follow_redirects=False
        ) as client:
            verdicts = await asyncio.gather(
                *(
                    verify_reference(client, row["declared_kind"], url)
                    for row, url in pending
                )
            )
        for (row, url), confirmed in zip(pending, verdicts, strict=True):
            if confirmed:
                row.update(documentation=url, verification="documented-resource")
    patterns = {
        p["id"]: p for profile in project["profiles"] for p in patterns_for(profile)
    }
    with store.transaction() as db:
        for id, row in candidates.items():
            try:
                current = store.get(db, "library-services", id)
            except KeyError:
                current = None
            if (
                current
                and current.get("verification") == "documented-resource"
                and row["verification"] == "declared"
            ):
                row.update(
                    documentation=current["documentation"],
                    verification="documented-resource",
                )
            store.put(db, "library-services", id, row)
        for id, row in patterns.items():
            store.put(db, "library-patterns", id, row)
    project["library"] = {
        **library_records(),
        "added": [id for id in candidates if id not in previous],
    }
    return project
