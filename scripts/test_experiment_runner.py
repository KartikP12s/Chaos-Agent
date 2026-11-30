import asyncio, json
from chaos.experiments.models import Project, Experiment, RequestSpec
from chaos.experiments.runtime import Workspace, command
from chaos.experiments.broker import Broker
from chaos.experiments.api import event_for


async def run(project, phase="baseline", exp=None):
    w = Workspace(project)
    try:
        await w.prepare()
        r = await w.invoke(
            event_for(RequestSpec(), "limits"),
            Broker(exp or Experiment(project_id="limits"), {}, phase),
            500,
        )
        return r
    finally:
        await w.close()
        assert w.volume not in await command(
            "docker", "volume", "ls", "--format", "{{.Name}}"
        )
        assert w.id not in await command("docker", "ps", "-a", "--format", "{{.Names}}")


async def main():
    r = await run(
        Project(
            name="deadline",
            files={"app.py": "def handler(event,context):\n    while True: pass\n"},
        )
    )
    assert "deadline" in r["error"].lower(), r
    print("Deadline, container cleanup, volume cleanup: passed", flush=True)
    r = await run(
        Project(
            name="dependency",
            install_dependencies=True,
            files={
                "requirements.txt": "idna==3.10\n",
                "app.py": 'import idna\ndef handler(event,context):\n    return {"value": idna.encode("bücher.de").decode()}\n',
            },
        )
    )
    assert r["output"]["value"] == "xn--bcher-kva.de", r
    print("Python dependency preparation and invocation: passed", flush=True)
    r = await run(
        Project(
            name="async",
            runtime="node",
            handler="index.mjs.handler",
            files={
                "package.json": '{"type":"module"}',
                "index.mjs": "import sdk from './faultline_backend.cjs';\nexport async function handler(event){ const r=await sdk.request('inventory'); return {statusCode:r.status,body:r.body}; }",
            },
        )
    )
    assert (
        r["output"]["statusCode"] == 200
        and r["calls"][0]["source"]["file"] == "index.mjs"
    ), r
    print("Node ESM and source attribution: passed", flush=True)
    r = await run(
        Project(
            name="network",
            files={
                "app.py": "import socket\ndef handler(event,context):\n    s=socket.socket();s.settimeout(.2)\n    try:s.connect(('1.1.1.1',443));return {'network':'reachable'}\n    except OSError:return {'network':'blocked'}\n"
            },
        )
    )
    assert r["output"]["network"] == "blocked", r
    print("Direct network blocked: passed", flush=True)


asyncio.run(main())
