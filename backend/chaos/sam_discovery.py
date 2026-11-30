"""Extract supported AWS deployment profiles from repository files without evaluating IaC."""

import ast
import json
import re
from pathlib import PurePosixPath

import yaml

from .deployment_models import aws_disambiguation
from .library import curated

RESOURCE_MODELS = {
    "AWS::S3::Bucket": "AWS:s3",
    "AWS::Serverless::Function": "AWS:lambda",
    "AWS::Lambda::Function": "AWS:lambda",
    "AWS::Serverless::StateMachine": "AWS:stepfunctions",
    "AWS::StepFunctions::StateMachine": "AWS:stepfunctions",
    "AWS::RDS::DBInstance": "AWS:rds",
    "AWS::SQS::Queue": "AWS:sqs",
    "AWS::Events::Rule": "AWS:eventbridge",
    "AWS::Logs::LogGroup": "AWS:cloudwatch",
    "AWS::CloudWatch::Alarm": "AWS:cloudwatch",
    "AWS::ECS::Service": "AWS:ecs-service",
    "AWS::RDS::DBCluster": "AWS:rds-database",
    "AWS::ElasticLoadBalancingV2::LoadBalancer": "AWS:elastic-load-balancer",
    "AWS::EKS::Cluster": "AWS:eks",
    "AWS::EC2::Instance": "AWS:ec2",
    "AWS::DynamoDB::Table": "AWS:dynamodb",
    "AWS::CloudFront::Distribution": "AWS:cloudfront",
    "AWS::ApiGatewayV2::Api": "AWS:apigateway",
    "AWS::ApiGateway::RestApi": "AWS:apigateway",
}
SDK_MODELS = {
    "textract": ("AWS:textract", "Textract OCR"),
    "sagemaker-runtime": ("AWS:sagemaker", "SageMaker endpoint"),
}


class TemplateLoader(yaml.SafeLoader):
    pass


def intrinsic(loader, tag, node):
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node)
    else:
        value = loader.construct_mapping(node)
    return {tag if tag in {"Ref", "Condition"} else "Fn::" + tag: value}


TemplateLoader.add_multi_constructor("!", intrinsic)


def reference(value):
    if isinstance(value, dict):
        ref = value.get("Ref") or value.get("Fn::GetAtt")
        if isinstance(ref, str):
            return ref.split(".")[0]
        if isinstance(ref, list) and ref and isinstance(ref[0], str):
            return ref[0]
    return None


def handler_source(files, properties):
    command = (properties.get("ImageConfig") or {}).get("Command", [])
    handler = properties.get("Handler") or (command[0] if command else "")
    if not isinstance(handler, str) or "." not in handler:
        return None, None
    module, function = handler.rsplit(".", 1)
    suffix = module.replace(".", "/").lstrip("/") + ".py"
    for path, text in files.items():
        if path == suffix or path.endswith("/" + suffix):
            try:
                tree = ast.parse(text)
            except SyntaxError:
                return None, None
            return path, next(
                (
                    n
                    for n in tree.body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and n.name == function
                ),
                None,
            )
    return None, None


def sdk_clients(tree):
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "boto3"
            and node.func.attr == "client"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            yield node.args[0].value, node.lineno


def called_helpers(files, path, handler):
    """Resolve constructor calls to class definitions in the handler's own package."""
    called = {
        n.func.id
        for n in ast.walk(handler)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    tree = ast.parse(files[path])
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or node.level != 1 or not node.module:
            continue
        names = {a.name for a in node.names if (a.asname or a.name) in called}
        module = str(
            PurePosixPath(path).parent / (node.module.replace(".", "/") + ".py")
        )
        if not names or module not in files:
            continue
        try:
            helpers = ast.parse(files[module])
        except SyntaxError:
            continue
        for item in helpers.body:
            if isinstance(item, ast.ClassDef) and item.name in names:
                yield module, item


def extract(files, template_path, resources, globals_):
    services = []
    relationships = []
    findings = []
    ids = {}

    def add(key, model, label, role, evidence, owned=()):
        if key not in ids:
            if len(services) >= 60:
                raise ValueError("AWS profile exceeds the 60-resource import limit")
            ids[key] = len(services)
            services.append(
                {
                    "label": label,
                    "service": model,
                    "role": role,
                    "evidence": evidence,
                    "files": list(owned),
                    "review_only": model is None
                    or model in {"AWS:cloudwatch", "AWS:sagemaker"},
                    "provider": "AWS",
                }
            )
        return ids[key]

    def connect(a, b, evidence, modeled=True):
        if (
            a in ids
            and b in ids
            and a != b
            and not any(
                r["source"] == ids[a] and r["target"] == ids[b] for r in relationships
            )
        ):
            relationships.append(
                {
                    "source": ids[a],
                    "target": ids[b],
                    "evidence": evidence,
                    "modeled": modeled,
                }
            )

    for key, resource in resources.items():
        kind = resource.get("Type") if isinstance(resource, dict) else None
        if not isinstance(kind, str) or not kind.startswith(("AWS::", "Custom::")):
            continue
        model = curated(kind) or RESOURCE_MODELS.get(kind)
        props = resource.get("Properties") or {}
        if not isinstance(props, dict):
            continue
        variants = {
            "AWS::ECS::Service": "ecs",
            "AWS::RDS::DBInstance": "rds",
            "AWS::RDS::DBCluster": "rds-cluster",
            "AWS::ElasticLoadBalancingV2::LoadBalancer": "lb",
        }
        if kind in variants:
            model = aws_disambiguation(
                variants[kind],
                engine=props.get("Engine"),
                launch_type=props.get("LaunchType"),
                load_balancer_type=props.get("Type"),
            )
        path, _ = (
            handler_source(files, props) if model == "AWS:lambda" else (None, None)
        )
        role = "Declared " + kind
        if resource.get("Condition"):
            role += " · conditional"
        add(
            key,
            model,
            str(key),
            role,
            f"{template_path} → Resources.{key}",
            [path] if path else [],
        )
        services[ids[key]]["declared_kind"] = kind
        if resource.get("Condition"):
            services[ids[key]]["review_only"] = True

    for key, resource in resources.items():
        if key not in ids:
            continue
        props = resource.get("Properties") or {}
        model = services[ids[key]]["service"]
        source = f"{template_path} → Resources.{key}"
        if model == "AWS:lambda":
            for event_name, event in (props.get("Events") or {}).items():
                if (
                    not isinstance(event, dict)
                    or event.get("Type") != "EventBridgeRule"
                ):
                    continue
                pattern = (event.get("Properties") or {}).get("Pattern", {})
                if not isinstance(pattern, dict) or "aws.s3" not in pattern.get(
                    "source", []
                ):
                    continue
                names = pattern.get("detail", {}).get("bucket", {}).get("name", [])
                for bucket in names:
                    bucket_id = reference(bucket)
                    if bucket_id not in ids:
                        continue
                    rule_id = (key, event_name)
                    evidence = f"{source}.Properties.Events.{event_name}"
                    add(
                        rule_id,
                        "AWS:eventbridge",
                        f"{key} {event_name} rule",
                        "S3 object-created event rule",
                        evidence,
                    )
                    connect(bucket_id, rule_id, evidence)
                    connect(rule_id, key, evidence)
            invoke = props.get("EventInvokeConfig") or {}
            failures = (invoke.get("DestinationConfig") or {}).get("OnFailure") or {}
            if failures.get("Type") == "SQS":
                connect(
                    key,
                    reference(failures.get("Destination")),
                    f"{source}.Properties.EventInvokeConfig.OnFailure",
                )
            path, handler = handler_source(files, props)
            if not handler:
                continue
            default_env = (globals_.get("Function", {}).get("Environment") or {}).get(
                "Variables", {}
            )
            env = {
                **default_env,
                **(props.get("Environment") or {}).get("Variables", {}),
            }
            call_names = {
                n.func.id
                for n in ast.walk(handler)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            }
            if "database" in call_names:
                connect(
                    key,
                    reference(env.get("DB_HOST")),
                    f"{path}:{handler.lineno} · database call and DB_HOST",
                )
            if {"S3Storage", "TextractOCR"} & call_names:
                connect(
                    key,
                    reference(env.get("S3_BUCKET")),
                    f"{path}:{handler.lineno} · S3 adapter and S3_BUCKET",
                    modeled=False,
                )
            for client, line in sdk_clients(handler):
                if client == "cloudwatch":
                    telemetry = ("sdk", "cloudwatch")
                    add(
                        telemetry,
                        "AWS:cloudwatch",
                        "CloudWatch metrics",
                        "Application telemetry",
                        f"{path}:{line} · CloudWatch client",
                    )
                    connect(key, telemetry, f"{path}:{line}", modeled=False)
                if client == "stepfunctions":
                    connect(
                        key,
                        reference(env.get("STATE_MACHINE_ARN")),
                        f"{path}:{line} · Step Functions client and STATE_MACHINE_ARN",
                    )
            for module, helper in called_helpers(files, path, handler):
                for client, line in sdk_clients(helper):
                    if client not in SDK_MODELS:
                        continue
                    sdk_model, label = SDK_MODELS[client]
                    role = "AWS SDK dependency"
                    if client == "sagemaker-runtime":
                        role = "Optional existing endpoint · requires configuration"
                    add(
                        ("sdk", client),
                        sdk_model,
                        label,
                        role,
                        f"{module}:{line} · called from {path}",
                    )
                    connect(
                        key,
                        ("sdk", client),
                        f"{module}:{line}",
                        modeled=client != "sagemaker-runtime",
                    )
        if model == "AWS:stepfunctions":
            uri = props.get("DefinitionUri")
            definition = props.get("Definition")
            if isinstance(uri, str):
                relative = PurePosixPath(uri)
                if relative.is_absolute() or ".." in relative.parts:
                    continue
                definition_path = str(PurePosixPath(template_path).parent / relative)
                try:
                    definition = json.loads(files.get(definition_path, ""))
                except ValueError:
                    findings.append(
                        f"{source}: state machine definition could not be read"
                    )
                    continue
            else:
                definition_path = template_path
            if isinstance(definition, dict):
                substitutions = props.get("DefinitionSubstitutions") or {}
                for match in re.finditer(
                    r"\$\{([A-Za-z0-9_]+)\}", json.dumps(definition.get("States", {}))
                ):
                    connect(
                        key,
                        reference(substitutions.get(match[1])),
                        f"{definition_path} · {match[1]}",
                    )
            for destination in (props.get("Logging") or {}).get("Destinations", []):
                logs = destination.get("CloudWatchLogsLogGroup", {})
                connect(
                    key,
                    reference(logs.get("LogGroupArn")),
                    f"{source}.Properties.Logging",
                    modeled=False,
                )
        if model == "AWS:sqs":
            dlq = (props.get("RedrivePolicy") or {}).get("deadLetterTargetArn")
            connect(key, reference(dlq), f"{source}.Properties.RedrivePolicy")

    def refs(value, seen):
        if isinstance(value, (dict, list)):
            if id(value) in seen:
                return
            seen.add(id(value))
        if isinstance(value, dict):
            direct = reference(value)
            if direct:
                yield direct
            substitute = value.get("Fn::Sub")
            if isinstance(substitute, str):
                for match in re.finditer(
                    r"\$\{([A-Za-z]\w*)(?:\.[^}]+)?\}", substitute
                ):
                    yield match[1]
            for child in value.values():
                yield from refs(child, seen)
        elif isinstance(value, list):
            for child in value:
                yield from refs(child, seen)

    for key, resource in resources.items():
        if key not in ids:
            continue
        for target in refs(resource.get("Properties"), set()):
            connect(
                key,
                target,
                f"{template_path} · Resources.{key} reference",
                modeled=False,
            )
        ordering = resource.get("DependsOn", [])
        for target in (
            [ordering]
            if isinstance(ordering, str)
            else ordering
            if isinstance(ordering, list)
            else []
        ):
            if isinstance(target, str):
                connect(
                    key,
                    target,
                    f"{template_path} · Resources.{key}.DependsOn",
                    modeled=False,
                )
    # The simulation accepts a DAG. Keep feedback paths and optional dependencies in the review.
    edges = []

    def reachable(start, end):
        seen = set()
        pending = [start]
        while pending:
            node = pending.pop()
            if node == end:
                return True
            if node not in seen:
                seen.add(node)
                pending.extend(b for a, b in edges if a == node)
        return False

    for r in relationships:
        if r["modeled"] and (
            services[r["source"]]["review_only"]
            or services[r["target"]]["review_only"]
            or reachable(r["target"], r["source"])
        ):
            r["modeled"] = False
        if r["modeled"]:
            edges.append([r["source"], r["target"]])
    if any(not r["modeled"] for r in relationships):
        findings.append(
            "Feedback, telemetry and unconfigured dependencies are listed in the review. The simulation uses the forward task and event paths."
        )
    return services, edges, relationships, findings


def profiles(files, name):
    result = []
    for path, text in files.items():
        if (
            PurePosixPath(path).suffix not in {".yaml", ".yml", ".json"}
            or "AWS::" not in text
            or "Resources" not in text
        ):
            continue
        try:
            template = yaml.load(text, Loader=TemplateLoader)
            if not isinstance(template, dict) or not isinstance(
                template.get("Resources"), dict
            ):
                continue
            services, edges, relationships, findings = extract(
                files, path, template["Resources"], template.get("Globals") or {}
            )
        except (
            yaml.YAMLError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            RecursionError,
        ):
            continue
        if services:
            result.append(
                {
                    "id": "aws:" + path,
                    "label": "AWS deployment template",
                    "source": path,
                    "notice": "Declared AWS architecture from the repository. Live deployment status is unverified.",
                    "services": services,
                    "edges": edges,
                    "relationships": relationships,
                    "retain_inventory": True,
                    "findings": findings,
                    "name": (name[:75] + " · AWS architecture"),
                }
            )
        if len(result) >= 10:
            break
    return result
