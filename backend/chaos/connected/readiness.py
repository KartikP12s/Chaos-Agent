"""Compare source discovery with a selected environment without merging identities."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .telemetry import latest

router = APIRouter(prefix="/api/connected")


class SourceInventory(BaseModel):
    labels: list[str] = Field(max_length=100)
    relationships: list[tuple[int, int]] = Field(max_length=300)


@router.post("/environments/{id}/reconcile")
def reconcile(id: str, source: SourceInventory):
    from .api import environment

    env = environment(id)
    live = latest(id)
    resources = env["inventory"]["resources"]
    observed = {span["service"] for span in live["spans"] if span.get("service")}
    rows = []
    for label in source.labels:
        matches = [
            r
            for r in resources
            if label.casefold() in {r["id"].casefold(), r["name"].casefold()}
        ]
        resource = matches[0] if len(matches) == 1 else None
        resource_id = resource["id"] if resource else None
        rows.append(
            {
                "label": label,
                "resource": resource_id,
                "revision": resource.get("revision") if resource else None,
                "state": "exact label match"
                if resource
                else "ambiguous"
                if matches
                else "unmatched",
                "recent_spans": resource_id in observed,
                "adapters": [
                    c["adapter"]
                    for c in env["capabilities"]
                    if c["target"] == resource_id
                ],
            }
        )
    seen = {(link["source"], link["target"]) for link in live["links"]}
    declared = {(link["source"], link["target"]) for link in env["inventory"]["links"]}
    relationships = []
    for a, b in source.relationships:
        if not 0 <= a < len(rows) or not 0 <= b < len(rows):
            continue
        pair = (rows[a]["resource"], rows[b]["resource"])
        relationships.append(
            {
                "source": rows[a]["label"],
                "target": rows[b]["label"],
                "state": "observed in live traces"
                if pair in seen
                else "in environment inventory"
                if pair in declared
                else "source inference only",
            }
        )
    return {
        "resources": rows,
        "relationships": relationships,
        "workloads": [w["id"] for w in env["workloads"]],
        "connector_online": env["connected"],
        "limits": "Matching a label does not establish that the selected source revision is deployed.",
    }
