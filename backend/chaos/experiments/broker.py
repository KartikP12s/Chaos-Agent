"""A scoped HTTP broker. Container code receives response data, never target credentials."""

import asyncio, ipaddress, json, socket, time
from urllib.parse import urlsplit
import httpx
from .models import Target

TARGETS = {}


async def resolve_target(target: Target):
    parsed = urlsplit(target.url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError(
            "Use an HTTP(S) endpoint without embedded credentials or a fragment"
        )
    if any(c in target.url for c in "\r\n"):
        raise ValueError("Invalid endpoint")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    addresses = await asyncio.get_running_loop().getaddrinfo(
        parsed.hostname, port, type=socket.SOCK_STREAM
    )
    ips = list(dict.fromkeys(a[4][0] for a in addresses))
    for raw in ips:
        ip = ipaddress.ip_address(raw)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise ValueError(
                "Metadata, link-local, multicast, reserved and unspecified addresses are blocked"
            )
        if not ip.is_global and not target.allow_private:
            raise ValueError(
                "This endpoint needs explicit local/private-network access"
            )
    if not ips:
        raise ValueError("No endpoint address resolved")
    ip = ips[0]
    host = f"[{ip}]" if ":" in ip else ip
    url = f"{parsed.scheme}://{host}:{port}{parsed.path or '/'}"
    if parsed.query:
        url += "?" + parsed.query
    authority = parsed.hostname if port in (80, 443) else f"{parsed.hostname}:{port}"
    return url, authority, parsed.hostname


async def outbound(target: Target, method, body, timeout, extra_headers=None, form=False):
    if method != target.method:
        raise ValueError("Backend method is outside the configured scope")
    url, authority, hostname = await resolve_target(target)
    headers = {"Host": authority, "Accept": "application/json"}
    if extra_headers:
        if set(extra_headers) - {"X-Faultline-Run", "X-Faultline-Request", "Idempotency-Key"}:
            raise ValueError("Unsupported experiment header")
        headers.update(extra_headers)
    if target.bearer_token:
        headers["Authorization"] = "Bearer " + target.bearer_token
    # Pin the validated address; preserve TLS hostname verification and Host routing.
    async with httpx.AsyncClient(
        trust_env=False, follow_redirects=False, timeout=timeout
    ) as client:
        async with client.stream(
            method,
            url,
            **({"data":body} if form else {"json":body if body is not None else None}),
            headers=headers,
            extensions={"sni_hostname": hostname},
        ) as response:
            data = bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > 128_000:
                    raise ValueError("Backend response exceeded 128 KB")
            text = data.decode(errors="replace")
            try:
                value = json.loads(text)
            except ValueError:
                value = None
            return {"status": response.status_code, "body": text, "json": value}


class Broker:
    def __init__(self, experiment, targets, phase):
        self.experiment = experiment
        self.targets = targets
        self.phase = phase
        self.calls = []
        self.counts = {}

    async def call(self, message):
        if len(self.calls) >= 20:
            raise ValueError("Maximum 20 backend calls per handler invocation")
        name = message.get("target", "")
        method = message.get("method", "GET").upper()
        body = message.get("body")
        if len(json.dumps(body)) > 16000:
            raise ValueError("Backend request body exceeds 16 KB")
        if self.experiment.mode == "fixture" and name != "inventory":
            raise ValueError("Fixture exposes only inventory")
        if self.experiment.mode == "connected" and name not in self.targets:
            raise ValueError("Backend target not configured for this experiment")
        if self.experiment.mode == "connected" and method != self.targets[name].method:
            raise ValueError("Backend method is outside the configured scope")
        if self.experiment.mode == "fixture" and method != "GET":
            raise ValueError("Inventory fixture supports GET only")
        self.counts[name] = self.counts.get(name, 0) + 1
        fault = self.experiment.fault
        injected = (
            self.phase == "fault"
            and name == fault.target
            and self.counts[name] % fault.every_n == 0
            and fault.kind != "none"
        )
        started = time.perf_counter()
        entry = {
            "target": name,
            "method": method,
            "index": len(self.calls) + 1,
            "injected": injected,
            "fault": fault.kind if injected else None,
            "transport": "fixture" if self.experiment.mode == "fixture" else "http",
            "source": message.get("source"),
        }
        self.calls.append(entry)
        try:
            if injected and fault.kind == "latency":
                await asyncio.sleep(fault.latency_ms / 1000)
            if injected and fault.kind == "timeout":
                raise TimeoutError("Injected dependency timeout")
            if injected and fault.kind == "status":
                result = {
                    "status": fault.status,
                    "json": {"error": "Injected dependency response"},
                    "body": json.dumps({"error": "Injected dependency response"}),
                }
                entry["transport"] = "injected-response"
            elif self.experiment.mode == "fixture":
                value = {
                    "products": [
                        {
                            "sku": "tee-m",
                            "name": "Everyday tee",
                            "price_cents": 2500,
                            "stock": 20,
                        }
                    ]
                }
                result = {"status": 200, "json": value, "body": json.dumps(value)}
            else:
                result = await outbound(
                    self.targets[name], method, body, self.experiment.timeout_ms / 1000
                )
            entry["status"] = result["status"]
            return result
        except Exception as exc:
            entry["error"] = str(exc)
            raise
        finally:
            entry["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)
