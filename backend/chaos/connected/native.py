"""AWS FIS bridge for customer-owned, pre-reviewed templates. No cloud credentials leave the runner."""

import asyncio
import json
import re
import time
from .store import now


class FISAdapter:
    def __init__(self, config, plan, persist=None):
        self.persist = persist
        self.plan = plan
        self.config = config.get("aws_fis", {}).get(plan.template)
        if not self.config:
            raise ValueError("FIS template not configured in this connector")
        self.id = None
        self.start_requested = False
        self.events = []

    async def cli(self, *args, service="fis"):
        cmd = [
            "aws",
            service,
            *args,
            "--region",
            self.config["region"],
            "--output",
            "json",
            "--no-cli-pager",
            "--cli-connect-timeout",
            "5",
            "--cli-read-timeout",
            "10",
        ]
        if self.config.get("profile"):
            cmd += ["--profile", self.config["profile"]]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), 20)
        except BaseException:
            proc.kill()
            await proc.wait()
            raise
        if proc.returncode:
            raise RuntimeError(
                "AWS FIS API request failed; inspect connector IAM/configuration"
            )
        if len(out) > 1_000_000:
            raise RuntimeError("AWS response exceeds adapter limit")
        return json.loads(out)

    async def preflight(self):
        value = await self.cli(
            "get-experiment-template", "--id", self.config["template_id"]
        )
        t = value["experimentTemplate"]
        expected_account = self.config.get("expected_account_id")
        if expected_account:
            identity = await self.cli("get-caller-identity", service="sts")
            if identity.get("Account") != expected_account:
                raise ValueError(
                    "AWS credential account differs from the configured account"
                )
            for target in t.get("targets", {}).values():
                for arn in target.get("resourceArns", []):
                    parts = arn.split(":")
                    if (
                        len(parts) < 6
                        or parts[4] != expected_account
                        or parts[3] != self.config["region"]
                    ):
                        raise ValueError(
                            "FIS resource is outside the configured account/region"
                        )
        alarm_allowlist = self.config.get("allowed_alarm_arns")
        if alarm_allowlist is not None:
            alarms = [c.get("value") for c in t.get("stopConditions", [])]
            if not alarms or any(a not in alarm_allowlist for a in alarms):
                raise ValueError("FIS stop alarm is outside the local allowlist")
            result = await self.cli(
                "describe-alarms",
                "--alarm-names",
                *[a.split(":alarm:")[-1] for a in alarms],
                service="cloudwatch",
            )
            states = {
                a["AlarmArn"]: a.get("StateValue")
                for a in result.get("MetricAlarms", [])
                + result.get("CompositeAlarms", [])
            }
            if any(states.get(a) != "OK" for a in alarms):
                raise ValueError("Every stop alarm must exist and currently be OK")
        allowed = set(self.config.get("allowed_resource_arns", []))
        allowed_actions = set(self.config.get("allowed_actions", []))
        if not allowed or not allowed_actions:
            raise ValueError("FIS requires explicit resource ARN and action allowlists")
        if not t.get("stopConditions") or any(
            c.get("source") != "aws:cloudwatch:alarm" for c in t["stopConditions"]
        ):
            raise ValueError("FIS template must have CloudWatch stop conditions")
        for target in t.get("targets", {}).values():
            if (
                not target.get("resourceArns")
                or set(target["resourceArns"]) - allowed
                or target.get("resourceTags")
                or target.get("filters")
            ):
                raise ValueError(
                    "FIS template must use only explicit allowlisted resource ARNs"
                )
        for action in t.get("actions", {}).values():
            if action.get("actionId") not in allowed_actions:
                raise ValueError("FIS action is not in the local allowlist")
            duration = action.get("parameters", {}).get("duration", "")
            match = re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+)S)?", duration)
            if (
                not match
                or int(match[1] or 0) * 60 + int(match[2] or 0) <= 0
                or int(match[1] or 0) * 60 + int(match[2] or 0)
                > self.plan.fault_ttl_seconds
            ):
                raise ValueError(
                    "Only bounded-duration FIS actions within the fault lease are supported"
                )
            if action.get("startAfter"):
                raise ValueError(
                    "Sequential FIS actions are outside this adapter lease model"
                )
        if not t.get("actions") or not t.get("targets"):
            raise ValueError("FIS template needs explicit actions and targets")
        # A digest is checked again immediately before execution; immutable IAM controls are still required.
        from .models import fingerprint

        self.digest = fingerprint(t)

    async def start(self, run_id):
        from .models import fingerprint

        current = (
            await self.cli(
                "get-experiment-template", "--id", self.config["template_id"]
            )
        )["experimentTemplate"]
        if fingerprint(current) != self.digest:
            raise ValueError("FIS template changed after preflight")
        self.start_requested = True
        if self.persist:
            self.persist({"start_requested": True, "experiment_id": None})
        result = await self.cli(
            "start-experiment",
            "--experiment-template-id",
            self.config["template_id"],
            "--client-token",
            run_id,
        )
        self.id = result["experiment"]["id"]
        if self.persist:
            self.persist({"start_requested": True, "experiment_id": self.id})
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            value = (await self.cli("get-experiment", "--id", self.id))["experiment"]
            status = value["state"]["status"]
            if status == "running" and any(
                a.get("state", {}).get("status") == "running"
                for a in value.get("actions", {}).values()
            ):
                self.events.append(
                    {
                        "phase": "fault",
                        "timestamp": now(),
                        "message": "AWS FIS reports experiment running",
                        "provider_experiment_id": self.id,
                        "provider_active": True,
                    }
                )
                return
            if status in {"failed", "stopped", "completed", "cancelled"}:
                raise RuntimeError("FIS finished before the workload could be observed")
            await asyncio.sleep(0.5)
        raise TimeoutError("FIS did not become active before the startup deadline")

    async def stop(self):
        if not self.id:
            if self.start_requested:
                raise RuntimeError(
                    "FIS start outcome is unknown; inspect AWS before running again"
                )
            return
        value = (await self.cli("get-experiment", "--id", self.id))["experiment"]
        if value["state"]["status"] not in {
            "completed",
            "stopped",
            "failed",
            "cancelled",
        }:
            await self.cli("stop-experiment", "--id", self.id)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            value = (await self.cli("get-experiment", "--id", self.id))["experiment"]
            if value["state"]["status"] in {
                "completed",
                "stopped",
                "failed",
                "cancelled",
            }:
                self.events.append(
                    {
                        "phase": "cleanup",
                        "timestamp": now(),
                        "message": "AWS FIS experiment reached terminal state; application recovery is checked separately",
                        "provider_experiment_id": self.id,
                        "provider_status": value["state"]["status"],
                    }
                )
                return
            await asyncio.sleep(0.5)
        raise RuntimeError("FIS stop is not confirmed; inspect the AWS experiment")
