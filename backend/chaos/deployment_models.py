"""Explicit static mappings from IaC resource types to Faultline models."""

from .library import curated

TF_MODELS = {}


def add_tf(provider, prefix, groups):
    for model, names in groups.items():
        TF_MODELS.update(
            {f"{prefix}_{name}": f"{provider}:{model}" for name in names.split()}
        )


add_tf(
    "AWS",
    "aws",
    {
        "ec2": "instance autoscaling_group",
        "ecs": "ecs_service ecs_task_definition",
        "eks": "eks_cluster",
        "lambda": "lambda_function",
        "rds": "db_instance",
        "aurora": "rds_cluster",
        "elasticache": "elasticache_cluster elasticache_replication_group",
        "s3": "s3_bucket",
        "sqs": "sqs_queue",
        "sns": "sns_topic",
        "dynamodb": "dynamodb_table",
        "eventbridge": "cloudwatch_event_rule cloudwatch_event_bus",
        "stepfunctions": "sfn_state_machine",
        "alb": "alb lb",
        "cloudfront": "cloudfront_distribution",
        "apigateway": "api_gateway_rest_api apigatewayv2_api",
        "cloudwatch": "cloudwatch_log_group cloudwatch_metric_alarm",
    },
)
add_tf(
    "Azure",
    "azurerm",
    {
        "vm": "linux_virtual_machine windows_virtual_machine linux_virtual_machine_scale_set windows_virtual_machine_scale_set",
        "functions": "linux_function_app windows_function_app function_app",
        "containers": "container_app",
        "aks": "kubernetes_cluster",
        "appservice": "linux_web_app windows_web_app app_service",
        "storage-account": "storage_account",
        "blob": "storage_container",
        "sql": "mssql_server mssql_database",
        "postgres": "postgresql_flexible_server postgresql_server",
        "cosmos": "cosmosdb_account",
        "redis": "redis_cache",
        "servicebus": "servicebus_namespace servicebus_queue servicebus_topic",
        "eventgrid": "eventgrid_topic eventgrid_system_topic eventgrid_event_subscription eventgrid_system_topic_event_subscription",
        "eventhubs": "eventhub eventhub_namespace",
        "apim": "api_management",
        "gateway": "application_gateway",
        "frontdoor": "cdn_frontdoor_profile frontdoor",
        "dns": "dns_zone private_dns_zone",
        "keyvault": "key_vault",
        "monitor": "monitor_metric_alert application_insights",
    },
)
add_tf(
    "GCP",
    "google",
    {
        "compute": "compute_instance compute_instance_group_manager compute_region_instance_group_manager",
        "run": "cloud_run_service cloud_run_v2_service",
        "functions": "cloudfunctions_function cloudfunctions2_function",
        "gke": "container_cluster",
        "appengine": "app_engine_application app_engine_standard_app_version",
        "storage": "storage_bucket",
        "disk": "compute_disk compute_region_disk",
        "sql": "sql_database_instance sql_database",
        "alloydb": "alloydb_cluster alloydb_instance",
        "spanner": "spanner_instance",
        "firestore": "firestore_database",
        "bigtable": "bigtable_instance",
        "memorystore": "redis_instance",
        "pubsub": "pubsub_topic pubsub_subscription",
        "eventarc": "eventarc_trigger",
        "workflows": "workflows_workflow",
        "documentai": "document_ai_processor",
        "tasks": "cloud_tasks_queue",
        "gateway": "api_gateway_gateway",
        "lb": "compute_forwarding_rule compute_global_forwarding_rule compute_backend_service",
        "dns": "dns_managed_zone",
        "bigquery": "bigquery_dataset bigquery_table",
    },
)

ARM_MODELS = {
    "microsoft.compute/virtualmachines": "vm",
    "microsoft.compute/virtualmachinescalesets": "vm",
    "microsoft.app/containerapps": "containers",
    "microsoft.app/jobs": "containers",
    "microsoft.containerservice/managedclusters": "aks",
    "microsoft.storage/storageaccounts": "storage-account",
    "microsoft.storage/storageaccounts/blobservices/containers": "blob",
    "microsoft.sql/servers": "sql",
    "microsoft.sql/servers/databases": "sql",
    "microsoft.dbforpostgresql/flexibleservers": "postgres",
    "microsoft.dbforpostgresql/servers": "postgres",
    "microsoft.documentdb/databaseaccounts": "cosmos",
    "microsoft.cache/redis": "redis",
    "microsoft.servicebus/namespaces": "servicebus",
    "microsoft.servicebus/namespaces/queues": "servicebus",
    "microsoft.servicebus/namespaces/topics": "servicebus",
    "microsoft.eventgrid/topics": "eventgrid",
    "microsoft.eventgrid/eventsubscriptions": "eventgrid",
    "microsoft.eventgrid/systemtopics": "eventgrid",
    "microsoft.eventhub/namespaces": "eventhubs",
    "microsoft.apimanagement/service": "apim",
    "microsoft.network/applicationgateways": "gateway",
    "microsoft.network/frontdoors": "frontdoor",
    "microsoft.network/dnszones": "dns",
    "microsoft.keyvault/vaults": "keyvault",
    "microsoft.insights/components": "monitor",
    "microsoft.insights/metricalerts": "monitor",
}

GCP_KINDS = {
    "RunService": "run",
    "CloudFunctionsFunction": "functions",
    "CloudFunctions2Function": "functions",
    "StorageBucket": "storage",
    "SQLInstance": "sql",
    "SQLDatabase": "sql",
    "PubSubTopic": "pubsub",
    "EventarcTrigger": "eventarc",
    "WorkflowsWorkflow": "workflows",
    "PubSubSubscription": "pubsub",
    "RedisInstance": "memorystore",
    "ComputeInstance": "compute",
    "ComputeDisk": "disk",
    "ContainerCluster": "gke",
    "SpannerInstance": "spanner",
    "BigtableInstance": "bigtable",
    "BigQueryDataset": "bigquery",
    "BigQueryTable": "bigquery",
    "DNSManagedZone": "dns",
}


def terraform_provider(kind):
    return next(
        (
            provider
            for prefix, provider in (
                ("aws_", "AWS"),
                ("azurerm_", "Azure"),
                ("azapi_", "Azure"),
                ("google_", "GCP"),
                ("google-beta_", "GCP"),
            )
            if kind.startswith(prefix)
        ),
        None,
    )


def azure_model(kind, app_kind=""):
    if model := curated(kind):
        return model
    if (
        kind.lower() == "microsoft.cognitiveservices/accounts"
        and app_kind.lower() == "formrecognizer"
    ):
        return "Azure:document-intelligence"
    if kind.lower() == "microsoft.web/sites":
        return (
            "Azure:functions"
            if "functionapp" in {kind.strip() for kind in app_kind.lower().split(",")}
            else "Azure:appservice"
            if app_kind
            else None
        )
    model = ARM_MODELS.get(kind.lower())
    return f"Azure:{model}" if model else None


def aws_disambiguation(kind, *, engine=None, launch_type=None, load_balancer_type=None):
    if kind == "ecs":
        return "AWS:ecs" if launch_type == "FARGATE" else "AWS:ecs-service"
    if kind == "rds":
        return "AWS:rds" if engine == "postgres" else "AWS:rds-database"
    if kind == "rds-cluster":
        return (
            "AWS:aurora"
            if isinstance(engine, str) and engine.startswith("aurora")
            else "AWS:rds-database"
        )
    if kind == "lb":
        return (
            "AWS:alb"
            if load_balancer_type == "application"
            else "AWS:elastic-load-balancer"
        )
    return None


def terraform_model(kind, values):
    if model := curated(kind):
        return model
    aws_types = {
        "aws_ecs_service": "ecs",
        "aws_db_instance": "rds",
        "aws_rds_cluster": "rds-cluster",
        "aws_lb": "lb",
        "aws_alb": "lb",
    }
    if kind in aws_types:
        return aws_disambiguation(
            aws_types[kind],
            engine=values.get("engine"),
            launch_type=values.get("launch_type"),
            load_balancer_type=values.get("load_balancer_type"),
        )
    if kind == "azurerm_cognitive_account":
        account_kind = values.get("kind")
        return azure_model(
            "Microsoft.CognitiveServices/accounts",
            account_kind if isinstance(account_kind, str) else "",
        )
    return TF_MODELS.get(kind.replace("google-beta_", "google_"))
