"""Read-only deployment profiles. References describe configuration, not live traffic."""

import json
import posixpath
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

import hcl2
import yaml
from lark.exceptions import LarkError

from .deployment_models import (
    GCP_KINDS,
    azure_model,
    terraform_model,
    terraform_provider,
)


@dataclass(frozen=True)
class Resource:
    address: str
    kind: str
    provider: str
    model: str | None
    source: str
    conditional: bool = False
    api_group: str | None = None


class Deployment:
    def __init__(self):
        self.resources = {}
        self.connections = {}
        self.findings = []

    def add(self, resource):
        if resource.address not in self.resources and len(self.resources) >= 100:
            raise ValueError("Deployment exceeds the 100-resource import limit")
        self.resources[resource.address] = resource

    def connect(self, source, target, evidence, kind="configuration"):
        if source != target and source in self.resources and target in self.resources:
            # Prefer precise routing evidence when both a generic reference and a route exist.
            key = (source, target)
            if key not in self.connections or kind == "route":
                self.connections[key] = (evidence, kind)

    def profile(self, key, title, source, name):
        if not self.resources:
            return None
        ids = {k: i for i, k in enumerate(self.resources)}
        services = [
            {
                "label": node.address[:100],
                "address": node.address,
                "service": node.model,
                "provider": node.provider,
                "declared_kind": node.kind,
                "api_group": node.api_group,
                "evidence": node.source,
                "role": node.kind
                + (
                    " · conditional or repeated declaration" if node.conditional else ""
                ),
                "files": [],
                "review_only": not node.model or node.conditional,
            }
            for node in self.resources.values()
        ]
        edges = []
        relationships = []
        successors = {}

        def reaches(start, end):
            pending = [start]
            visited = set()
            while pending:
                current = pending.pop()
                if current == end:
                    return True
                if current not in visited:
                    visited.add(current)
                    pending.extend(successors.get(current, []))
            return False

        for (a, b), (evidence, kind) in self.connections.items():
            source_index, target_index = ids[a], ids[b]
            modeled = (
                kind == "route"
                and self.resources[a].model is not None
                and self.resources[b].model is not None
                and not self.resources[a].conditional
                and not self.resources[b].conditional
                and not reaches(target_index, source_index)
                and len(edges) < 300
            )
            if modeled:
                successors.setdefault(source_index, []).append(target_index)
                edges.append([source_index, target_index])
            relationships.append(
                {
                    "source": source_index,
                    "target": target_index,
                    "modeled": modeled,
                    "evidence": evidence,
                    "kind": kind,
                }
            )
        return {
            "id": key,
            "label": title,
            "source": source,
            "name": f"{name[:70]} · {title}"[:100],
            "notice": "Declared configuration from repository files. Dashed connections show configuration evidence. Solid connections show supported routing in the simulation.",
            "services": services,
            "edges": edges,
            "relationships": relationships[:300],
            "retain_inventory": True,
            "findings": self.findings[:40],
        }


def blocks(doc, name):
    value = doc.get(name, [])
    if isinstance(value, dict):
        return [value]
    return value if isinstance(value, list) else []


def fields(value, path="", depth=0):
    """Yield paths of string expressions without retaining their contents in a profile."""
    if depth >= 30:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            yield from fields(child, f"{path}.{key}" if path else str(key), depth + 1)
    elif isinstance(value, list):
        for child in value:
            yield from fields(child, path, depth + 1)
    elif isinstance(value, str):
        yield path, value


TF_REFERENCE = re.compile(r"(?<![\w.-])(?:\w[\w-]*\.)+\w[\w-]*")


def terraform_profiles(files, name):
    folders = {}
    failures = {}
    for path, source in files.items():
        if not path.endswith((".tf", ".tf.json")):
            continue
        folder = str(PurePosixPath(path).parent)
        try:
            doc = json.loads(source) if path.endswith(".json") else hcl2.loads(source)
        except (ValueError, LarkError, RecursionError):
            failures.setdefault(folder, []).append(
                f"{path}: Terraform source could not be parsed"
            )
            continue
        if isinstance(doc, dict):
            folders.setdefault(folder, []).append((path, doc))

    def modules(folder):
        for path, doc in folders.get(folder, []):
            for group in blocks(doc, "module"):
                for module, spec in group.items():
                    if not isinstance(spec, dict):
                        continue
                    source = spec.get("source")
                    relative = (
                        posixpath.normpath(posixpath.join(folder, source))
                        if isinstance(source, str) and source.startswith(("./", "../"))
                        else None
                    )
                    yield path, module, relative, spec

    referenced = {
        child
        for folder in folders
        for _, _, child, _ in modules(folder)
        if child in folders
    }
    roots = sorted(set(folders) - referenced) or sorted(folders)
    result = []
    for root in roots:
        profile = terraform_profile(root, folders, failures, modules, name)
        if profile:
            result.append(profile)
            if len(result) == 10:
                break
    return result


def terraform_profile(root, folders, failures, modules, name):
    deployment = Deployment()
    settings = {}
    aliases = {}
    visited = 0

    def visit(folder, prefix, ancestors):
        nonlocal visited
        if folder in ancestors or len(ancestors) >= 12 or visited >= 64:
            deployment.findings.append(
                f"{folder}: recursive or oversized local module tree needs review"
            )
            return
        visited += 1
        deployment.findings.extend(failures.get(folder, []))
        for path, doc in folders[folder]:
            for group in blocks(doc, "resource"):
                for kind, declarations in group.items():
                    provider = terraform_provider(kind)
                    if provider is None or not isinstance(declarations, dict):
                        continue
                    for logical_name, values in declarations.items():
                        if not isinstance(values, dict):
                            continue
                        address = prefix + kind + "." + logical_name
                        model = terraform_model(kind, values)
                        deployment.add(
                            Resource(
                                address,
                                kind,
                                provider,
                                model,
                                path,
                                "for_each" in values or "count" in values,
                            )
                        )
                        settings[address] = (prefix, values)
            for group in blocks(doc, "output"):
                for output, values in group.items():
                    if prefix and isinstance(values, dict):
                        # The parent references this output as module.NAME.OUTPUT.
                        aliases[prefix + output] = (prefix, values.get("value"))
        for path, child, folder_, spec in modules(folder):
            if folder_ not in folders:
                deployment.findings.append(
                    f"{path}: module {child} is not available as local source"
                )
                continue
            child_prefix = prefix + "module." + child + "."
            for key, value in spec.items():
                if key not in {
                    "source",
                    "version",
                    "providers",
                    "depends_on",
                    "count",
                    "for_each",
                }:
                    aliases[child_prefix + "var." + key] = (prefix, value)
            visit(folder_, child_prefix, {*ancestors, folder})

    def references(prefix, value, depth=0, bare=False):
        if depth >= 8:
            return
        for _, expression in fields(value):
            # Bare HCL quoted literals are not references. Explicit depends_on is normalized by hcl2.
            if "${" not in expression and not (
                bare and TF_REFERENCE.fullmatch(expression)
            ):
                continue
            for match in TF_REFERENCE.finditer(expression):
                for end in range(len(match[0].split(".")), 1, -1):
                    address = prefix + ".".join(match[0].split(".")[:end])
                    if address in deployment.resources:
                        yield address
                        break
                    if address in aliases:
                        scope, child = aliases[address]
                        yield from references(scope, child, depth + 1)
                        break

    try:
        visit(root, "", set())
    except ValueError as exc:
        deployment.findings.append(str(exc))
    for address, (prefix, values) in settings.items():
        resource = deployment.resources[address]
        for field, value in fields(values):
            for target in references(prefix, value, bare=field == "depends_on"):
                kind = "deployment order" if field == "depends_on" else "configuration"
                evidence = f"{resource.source} · {resource.address}.{field}"
                if (
                    resource.kind == "google_pubsub_subscription"
                    and field == "topic"
                    and deployment.resources[target].model == "GCP:pubsub"
                ):
                    deployment.connect(target, address, evidence, "route")
                elif (
                    (
                        resource.kind == "google_pubsub_subscription"
                        and field == "push_config.push_endpoint"
                        and deployment.resources[target].model == "GCP:run"
                    )
                    or resource.kind == "google_eventarc_trigger"
                    and field
                    in {
                        "destination.cloud_run_service.service",
                        "destination.workflow",
                    }
                ):
                    deployment.connect(address, target, evidence, "route")
                elif (
                    resource.kind == "azurerm_eventgrid_event_subscription"
                    and field == "scope"
                ):
                    deployment.connect(target, address, evidence, "route")
                elif resource.kind in {
                    "azurerm_eventgrid_event_subscription",
                    "azurerm_eventgrid_system_topic_event_subscription",
                } and field in {
                    "azure_function_endpoint.function_id",
                    "service_bus_queue_endpoint_id",
                    "service_bus_topic_endpoint_id",
                    "eventhub_endpoint_id",
                }:
                    deployment.connect(address, target, evidence, "route")
                else:
                    deployment.connect(address, target, evidence, kind)
        if resource.kind == "google_eventarc_trigger":
            criteria = blocks(values, "matching_criteria")
            storage_event = any(
                isinstance(c, dict)
                and c.get("attribute") == "type"
                and str(c.get("value", "")).startswith("google.cloud.storage.object.")
                for c in criteria
            )
            if storage_event:
                for criterion in criteria:
                    if (
                        not isinstance(criterion, dict)
                        or criterion.get("attribute") != "bucket"
                    ):
                        continue
                    for target in references(prefix, criterion.get("value")):
                        if deployment.resources[target].model == "GCP:storage":
                            deployment.connect(
                                target,
                                address,
                                f"{resource.source} · {resource.address}.matching_criteria[bucket]",
                                "route",
                            )
    provider_label = " + ".join(
        sorted({r.provider for r in deployment.resources.values()})
    )
    profile = deployment.profile(
        "terraform:" + root, f"{provider_label} Terraform", root, name
    )
    return profile


ARM_ID = re.compile(r"\bresourceId\(\s*'([^']+)'\s*,\s*'([^']+)'\s*\)", re.IGNORECASE)
BICEP_DECLARATION = re.compile(
    r"^[ \t]*(resource|module)\s+(\w+)\s+'([^']+)'\s+(existing\s+)?=\s*(if\s*\(|\[\s*for\b)?",
    re.MULTILINE,
)
BICEP_AVM = {
    "api-management/service": "Microsoft.ApiManagement/service",
    "app/container-app": "Microsoft.App/containerApps",
    "document-db/database-account": "Microsoft.DocumentDB/databaseAccounts",
    "key-vault/vault": "Microsoft.KeyVault/vaults",
    "service-bus/namespace": "Microsoft.ServiceBus/namespaces",
    "storage/storage-account": "Microsoft.Storage/storageAccounts",
    "web/serverfarm": "Microsoft.Web/serverfarms",
    "web/site": "Microsoft.Web/sites",
    "web/static-site": "Microsoft.Web/staticSites",
}


def bicep_declarations(source):
    source = re.sub(
        r"/\*[\s\S]*?\*/|^[ \t]*//[^\n]*",
        lambda m: "\n" * m[0].count("\n"),
        source,
        flags=re.MULTILINE,
    )
    matches = list(BICEP_DECLARATION.finditer(source))[:100]
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(source)
        yield (
            *match.groups(),
            source.count("\n", 0, match.start()) + 1,
            source[match.end() : end],
        )


def bicep_local_path(path, reference):
    if reference.startswith(("./", "../")) and reference.endswith(".bicep"):
        return posixpath.normpath(posixpath.join(posixpath.dirname(path), reference))
    return None


def bicep_profile(root, sources, name):
    deployment = Deployment()
    visits = 0

    def visit(path, prefix, ancestors, conditional=False, inherited_kind=""):
        nonlocal visits
        if path in ancestors or len(ancestors) >= 12 or visits >= 64:
            deployment.findings.append(
                f"{path}: recursive or oversized Bicep module tree needs review"
            )
            return []
        visits += 1
        symbols = {}
        bodies = {}
        default_kind = re.search(
            r"(?m)^param\s+kind\s+string\s*=\s*'([^']+)'", sources[path]
        )
        parameter_kind = inherited_kind or (default_kind[1] if default_kind else "")
        for (
            declaration,
            symbol,
            reference,
            existing,
            gated,
            line,
            body,
        ) in bicep_declarations(sources[path]):
            if len(deployment.resources) >= 100:
                deployment.findings.append(
                    "Bicep profile reached the 100-resource review limit."
                )
                break
            address = prefix + symbol
            declared_kind = re.search(r"\bkind\s*:\s*(?:'([^']+)'|(kind)\b)", body)
            app_kind = (declared_kind[1] or parameter_kind) if declared_kind else ""
            evidence = f"{path}:{line}"
            if declaration == "module":
                child = bicep_local_path(path, reference)
                if child in sources:
                    symbols[symbol] = visit(
                        child,
                        address + ".",
                        (*ancestors, path),
                        conditional or bool(gated),
                        app_kind,
                    )
                    bodies[symbol] = body
                    continue
                avm = re.fullmatch(
                    r"(?:br/public:|br:mcr\.microsoft\.com/bicep/)avm/res/(.+):[^:]+",
                    reference,
                )
                kind = BICEP_AVM.get(avm[1]) if avm else None
                if not kind:
                    deployment.findings.append(
                        f"{evidence}: module {symbol} could not be expanded from the repository"
                    )
                    continue
                evidence += f" · {reference}"
            else:
                kind = reference.split("@", 1)[0]
                if not kind.lower().startswith("microsoft."):
                    continue
            deployment.add(
                Resource(
                    address,
                    kind + (" · existing resource" if existing else ""),
                    "Azure",
                    azure_model(kind, app_kind),
                    evidence,
                    conditional or bool(gated),
                )
            )
            symbols[symbol] = [address]
            bodies[symbol] = body

        for symbol, body in bodies.items():
            # Module output references identify a resource only when the module expands to one resource.
            members = symbols[symbol]
            if len(members) != 1:
                continue
            clean = re.sub(r"'[^'\n]*'|//[^\n]*", "", body)
            for target in set(
                re.findall(r"(?<![\w.])([A-Za-z_]\w*)\.[A-Za-z_]\w*", clean)
            ):
                dependencies = symbols.get(target, [])
                if len(dependencies) == 1:
                    deployment.connect(
                        members[0],
                        dependencies[0],
                        f"{path} · symbolic reference from {symbol}",
                    )
            for order in re.findall(r"\bdependsOn\s*:\s*\[([^\]]*)\]", clean):
                for target in re.findall(r"\b[A-Za-z_]\w*\b", order):
                    dependencies = symbols.get(target, [])
                    if len(dependencies) == 1:
                        deployment.connect(
                            members[0],
                            dependencies[0],
                            f"{path} · {symbol}.dependsOn",
                            "deployment order",
                        )
        return [address for members in symbols.values() for address in members]

    visit(root, "", ())
    deployment.findings.append(
        "Bicep profile includes checked-in modules and recognized Azure Verified Module resource types. Import compiled ARM JSON to inspect expanded parameters and auxiliary resources."
    )
    return deployment.profile("bicep:" + root, "Azure Bicep source", root, name)


def arm_walk(resources, deployment, source, raw, parent_type="", parent_address=""):
    items = resources.items() if isinstance(resources, dict) else enumerate(resources)
    for symbol, item in items:
        if not isinstance(item, dict) or not isinstance(item.get("type"), str):
            continue
        kind = item["type"]
        if parent_type and not kind.lower().startswith("microsoft."):
            kind = parent_type + "/" + kind
        if not kind.lower().startswith("microsoft."):
            continue
        value = item.get("name", "")
        literal = (
            value
            if isinstance(value, str) and value and not value.startswith("[")
            else None
        )
        label = literal or (symbol if isinstance(symbol, str) else f"{kind} [{symbol}]")
        key = parent_address + "/" + label if parent_address else label
        if key in raw:
            key = f"{key} ({kind})"
        app_kind = item.get("kind", "")
        deployment.add(
            Resource(
                key,
                kind,
                "Azure",
                azure_model(kind, app_kind if isinstance(app_kind, str) else ""),
                source,
                "condition" in item or "copy" in item,
            )
        )
        raw[key] = (literal, symbol, item, parent_address)
        children = item.get("resources")
        if isinstance(children, (list, dict)) and key:
            arm_walk(children, deployment, source, raw, kind, key)


def azure_profiles(files, name):
    result = []
    for path, source in files.items():
        if path.endswith(".json") and "deploymentTemplate.json" in source:
            try:
                doc = json.loads(source)
                resources = doc.get("resources")
                if not isinstance(resources, (dict, list)):
                    continue
                deployment = Deployment()
                raw = {}
                arm_walk(resources, deployment, path, raw)
            except (ValueError, TypeError, AttributeError, RecursionError):
                continue
            by_identity = {
                (deployment.resources[key].kind.lower(), value[0]): key
                for key, value in raw.items()
                if value[0]
            }
            by_symbol = {
                value[1]: key for key, value in raw.items() if isinstance(value[1], str)
            }
            for key, (_, _, item, parent) in raw.items():
                if parent:
                    deployment.connect(key, parent, f"{path} · nested resource")
                for field, expression in fields(
                    {
                        k: v
                        for k, v in item.items()
                        if k not in {"resources", "name", "type"}
                    }
                ):
                    kind = (
                        "deployment order" if field == "depends_on" else "configuration"
                    )
                    for resource_type, label in ARM_ID.findall(expression):
                        deployment.connect(
                            key,
                            by_identity.get((resource_type.lower(), label)),
                            f"{path} · {key}.{field}",
                            kind,
                        )
                    if field == "depends_on":
                        deployment.connect(
                            key,
                            by_symbol.get(expression),
                            f"{path} · {key}.depends_on",
                            kind,
                        )
            profile = deployment.profile(
                "arm:" + path, "Azure ARM template", path, name
            )
            if profile:
                result.append(profile)
    bicep = {path: source for path, source in files.items() if path.endswith(".bicep")}
    children = {
        bicep_local_path(path, reference)
        for path, source in bicep.items()
        for declaration, _, reference, *_ in bicep_declarations(source)
        if declaration == "module"
    }
    for path in sorted(set(bicep) - children or set(bicep)):
        profile = bicep_profile(path, bicep, name)
        if profile:
            result.append(profile)
    return sorted(result, key=lambda profile: len(profile["services"]), reverse=True)[
        :10
    ]


def google_profiles(files, name):
    result = []
    # A directory can hold multiple manifests for one configuration; keep directories separate.
    groups = {}
    for path, text in files.items():
        if not path.endswith((".yaml", ".yml", ".json")) or not (
            "cnrm.cloud.google.com/" in text or "serving.knative.dev/" in text
        ):
            continue
        try:
            docs = list(yaml.safe_load_all(text))
        except (yaml.YAMLError, RecursionError):
            continue
        for doc in docs:
            if not isinstance(doc, dict):
                continue
            items = doc.get("items", []) if doc.get("kind") == "List" else [doc]
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict) or not isinstance(
                    item.get("apiVersion"), str
                ):
                    continue
                version = item["apiVersion"]
                if (
                    "cnrm.cloud.google.com/" not in version
                    and version != "serving.knative.dev/v1"
                ):
                    continue
                groups.setdefault(str(PurePosixPath(path).parent), []).append(
                    (path, item)
                )
    for folder, manifests in sorted(groups.items())[:10]:
        deployment = Deployment()
        known = {}
        for path, item in manifests[:100]:
            metadata = item.get("metadata")
            if not isinstance(metadata, dict) or not isinstance(
                metadata.get("name"), str
            ):
                continue
            kind = item.get("kind")
            if not isinstance(kind, str):
                continue
            model = GCP_KINDS.get(kind)
            if item["apiVersion"] == "serving.knative.dev/v1":
                annotations = metadata.get("annotations") or {}
                # Knative Service is portable; require a Google-specific annotation to classify Cloud Run.
                if (
                    kind != "Service"
                    or not isinstance(annotations, dict)
                    or not any(
                        isinstance(k, str) and k.startswith("run.googleapis.com/")
                        for k in annotations
                    )
                ):
                    continue
                model = "run"
            namespace = metadata.get("namespace") or "default"
            key = f"{namespace}/{kind}/{metadata['name']}"
            known[key] = (path, item, namespace)
            deployment.add(
                Resource(
                    key,
                    kind,
                    "GCP",
                    f"GCP:{model}" if model else None,
                    path,
                    api_group=item["apiVersion"].split("/")[0],
                )
            )
        for key, (path, item, namespace) in known.items():
            for field, value in fields(item.get("spec", {})):
                match = re.fullmatch(
                    r"(?:.*\.)?(topic|instance|bucket|service|cluster)Ref\.name", field
                )
                if not match:
                    continue
                target_kind = {
                    "topic": "PubSubTopic",
                    "instance": "SQLInstance",
                    "bucket": "StorageBucket",
                    "service": "RunService",
                    "cluster": "ContainerCluster",
                }[match[1]]
                target = f"{namespace}/{target_kind}/{value}"
                if (
                    item.get("kind") == "PubSubSubscription"
                    and target_kind == "PubSubTopic"
                ):
                    deployment.connect(target, key, f"{path} · spec.{field}", "route")
                else:
                    deployment.connect(key, target, f"{path} · spec.{field}")
        profile = deployment.profile(
            "gcp-manifests:" + folder, "GCP deployment manifests", folder, name
        )
        if profile:
            result.append(profile)
    return result


K8S_WORKLOADS = {"Deployment", "StatefulSet", "DaemonSet", "Pod"}
K8S_MODELS = {
    **dict.fromkeys(K8S_WORKLOADS, "Kubernetes:workload"),
    "Service": "Kubernetes:service",
    "Ingress": "Kubernetes:ingress",
    "PersistentVolumeClaim": None,
    "HorizontalPodAutoscaler": None,
    "Job": None,
    "CronJob": None,
}


def kubernetes_profiles(files, name):
    groups = {}
    for path, text in files.items():
        if (
            not path.endswith((".yaml", ".yml", ".json"))
            or "apiVersion" not in text
            or "kind" not in text
        ):
            continue
        try:
            documents = list(yaml.safe_load_all(text))
        except (yaml.YAMLError, RecursionError):
            continue
        for document in documents:
            if not isinstance(document, dict):
                continue
            items = (
                document.get("items") if document.get("kind") == "List" else [document]
            )
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                version, kind = item.get("apiVersion"), item.get("kind")
                if (
                    version
                    not in {
                        "v1",
                        "apps/v1",
                        "batch/v1",
                        "networking.k8s.io/v1",
                        "autoscaling/v1",
                        "autoscaling/v2",
                    }
                    or not isinstance(kind, str)
                    or kind not in K8S_MODELS
                ):
                    continue
                groups.setdefault(str(PurePosixPath(path).parent), []).append(
                    (path, item)
                )
    result = []
    for folder, items in sorted(groups.items())[:10]:
        deployment = Deployment()
        by_key = {}
        for path, item in items[:100]:
            metadata = item.get("metadata") or {}
            spec = item.get("spec") or {}
            if (
                not isinstance(metadata, dict)
                or not isinstance(spec, dict)
                or not isinstance(metadata.get("name"), str)
            ):
                continue
            namespace = metadata.get("namespace") or "default"
            kind = item["kind"]
            address = f"{namespace}/{kind}/{metadata['name']}"
            deployment.add(
                Resource(address, kind, "Kubernetes", K8S_MODELS[kind], path)
            )
            by_key[address] = (namespace, path, item, spec)
        for address, (namespace, path, item, spec) in by_key.items():
            kind = item["kind"]
            if kind == "Service":
                selector = spec.get("selector")
                if not isinstance(selector, dict) or not selector:
                    continue
                for target, (ns, _, workload, pod_spec) in by_key.items():
                    if namespace != ns or workload["kind"] not in K8S_WORKLOADS:
                        continue
                    template = pod_spec.get("template", {})
                    labels = (
                        workload["metadata"].get("labels")
                        if workload["kind"] == "Pod"
                        else template.get("metadata", {}).get("labels")
                        if isinstance(template, dict)
                        else None
                    )
                    if isinstance(labels, dict) and all(
                        labels.get(key) == value for key, value in selector.items()
                    ):
                        deployment.connect(
                            address,
                            target,
                            f"{path} · spec.selector matches pod labels",
                            "route",
                        )
            elif kind == "Ingress":
                for field, service in fields(spec):
                    if field in {
                        "defaultBackend.service.name",
                        "rules.http.paths.backend.service.name",
                    }:
                        deployment.connect(
                            address,
                            f"{namespace}/Service/{service}",
                            f"{path} · spec.{field}",
                            "route",
                        )
            elif kind == "HorizontalPodAutoscaler":
                ref = spec.get("scaleTargetRef") or {}
                if isinstance(ref, dict):
                    deployment.connect(
                        address,
                        f"{namespace}/{ref.get('kind')}/{ref.get('name')}",
                        f"{path} · spec.scaleTargetRef",
                    )
        if len(items) > 100:
            deployment.findings.append(
                "Only the first 100 resource declarations are shown for this directory."
            )
        deployment.findings.append(
            "Kubernetes manifests are portable. The repository must identify the cluster provider separately."
        )
        profile = deployment.profile(
            "kubernetes:" + folder, "Kubernetes manifests", folder, name
        )
        if profile:
            result.append(profile)
    return result
