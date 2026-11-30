"""Ephemeral Docker workers with a line-delimited scoped backend RPC channel."""

import asyncio, json, time, uuid
from .models import Project

PYTHON_RUNNER = r"""
import sys,json,time,types,traceback,importlib,inspect,asyncio,os
payload=json.loads(sys.stdin.readline());marker=payload['marker']
def emit(value):print(marker+json.dumps(value),flush=True)
def request(target,method='GET',body=None):
    caller=traceback.extract_stack()[-2]
    emit({'type':'call','target':target,'method':method,'body':body,'source':{'file':caller.filename.replace('/workspace/',''),'line':caller.lineno,'function':caller.name}})
    response=json.loads(sys.stdin.readline())
    if 'error' in response:
        if response.get('timeout'):raise TimeoutError(response['error'])
        raise RuntimeError(response['error'])
    return response['value']
module=types.ModuleType('faultline_backend');module.request=request;sys.modules['faultline_backend']=module
sys.path[:0]=['/workspace','/workspace/vendor'];os.chdir('/workspace')
start=time.perf_counter()
context=types.SimpleNamespace(aws_request_id=payload['request_id'],function_name=payload['handler'],get_remaining_time_in_millis=lambda:max(0,int(payload['timeout_ms']-(time.perf_counter()-start)*1000)))
try:
    name,export=payload['handler'].rsplit('.',1)
    fn=getattr(importlib.import_module(name.replace('/','.')),export)
    value=fn(payload['event'],context)
    if inspect.isawaitable(value):value=asyncio.run(value)
    emit({'type':'result','output':value,'elapsed_ms':round((time.perf_counter()-start)*1000,2)})
except BaseException as e:
    emit({'type':'result','error':str(e),'stack':traceback.format_exc(),'elapsed_ms':round((time.perf_counter()-start)*1000,2)})
"""
NODE_SDK = "exports.request = (target, method='GET', body=null) => global.__faultline_request(target,method,body);"
NODE_RUNNER = r"""
const fs=require('fs'), readline=require('readline'), {pathToFileURL}=require('url');
const rl=readline.createInterface({input:process.stdin});let initResolve;const init=new Promise(r=>initResolve=r);const waiting=[];
rl.on('line',line=>{const value=JSON.parse(line);if(initResolve){initResolve(value);initResolve=null}else{const cb=waiting.shift();if(cb)cb(value)}});
(async()=>{const p=await init;const emit=value=>process.stdout.write(p.marker+JSON.stringify(value)+'\n');
global.__faultline_request=(target,method,body)=>new Promise((resolve,reject)=>{
 const frames=new Error().stack.split('\n').filter(x=>x.includes('/workspace/')&&!x.includes('__faultline')&&!x.includes('faultline_backend.cjs'));
 const stack=frames.join('\n');const match=stack.match(/(?:file:\/\/)?\/workspace\/(.+?):(\d+):\d+/);const source=match?{file:match[1],line:Number(match[2]),stack}:{stack};
 waiting.push(r=>r.error?reject(new Error(r.error)):resolve(r.value));emit({type:'call',target,method,body,source});
});
const start=performance.now();
try {
 process.chdir('/workspace');const dot=p.handler.lastIndexOf('.');let name=p.handler.slice(0,dot),exp=p.handler.slice(dot+1);
 if(!/\.(mjs|cjs|js)$/.test(name))name+='.js';
 const m=await import(pathToFileURL('/workspace/'+name).href);const fn=m[exp]||m.default?.[exp];
 const output=await fn(p.event,{awsRequestId:p.request_id,functionName:p.handler,getRemainingTimeInMillis:()=>Math.max(0,p.timeout_ms-(performance.now()-start))});
 emit({type:'result',output,elapsed_ms:Math.round((performance.now()-start)*100)/100});
}catch(e){emit({type:'result',error:String(e),stack:e.stack,elapsed_ms:Math.round((performance.now()-start)*100)/100})}
rl.close();process.exit(0);
})().catch(e=>{process.stderr.write(String(e));process.exit(1)});
"""

PREP_PY = r"""
import sys,json,pathlib,subprocess,os
p=json.load(sys.stdin);os.chdir('/workspace')
for name,content in p['files'].items():
 path=pathlib.Path(name);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(content)
if p['install'] and pathlib.Path('requirements.txt').exists():subprocess.run([sys.executable,'-m','pip','install','--no-cache-dir','--no-input','--target','vendor','-r','requirements.txt'],check=True)
"""
PREP_NODE = r"""
const fs=require('fs'),path=require('path'),cp=require('child_process');let raw='';process.stdin.on('data',x=>raw+=x);process.stdin.on('end',()=>{const p=JSON.parse(raw);process.chdir('/workspace');for(const [n,s]of Object.entries(p.files)){fs.mkdirSync(path.dirname(n),{recursive:true});fs.writeFileSync(n,s)}if(p.install&&fs.existsSync('package.json')){if(!fs.existsSync('package-lock.json'))throw Error('Node dependencies require package-lock.json');cp.execFileSync('npm',['ci','--omit=dev','--ignore-scripts','--no-audit','--no-fund'],{stdio:'inherit'})}});
"""


async def command(*args, input=None, timeout=30, limit=200_000):
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.PIPE if input is not None else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    async def read(stream):
        data = bytearray()
        while chunk := await stream.read(16384):
            data.extend(chunk)
            if len(data) > limit:
                raise RuntimeError("Worker output limit exceeded")
        return data.decode(errors="replace")

    async def send():
        if input is not None:
            proc.stdin.write(input)
            await proc.stdin.drain()
            proc.stdin.close()

    try:
        out, err, _, _ = await asyncio.wait_for(
            asyncio.gather(read(proc.stdout), read(proc.stderr), proc.wait(), send()),
            timeout,
        )
        if proc.returncode:
            raise RuntimeError((err or out)[-4000:] or "Docker command failed")
        return out
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


class Workspace:
    def __init__(self, project: Project):
        self.project = project
        self.id = "faultline-exec-" + uuid.uuid4().hex[:12]
        self.volume = self.id + "-files"
        self.containers = set()
        self.image = (
            "python:3.12-slim" if project.runtime == "python" else "node:22-slim"
        )

    async def prepare(self):
        await command("docker", "volume", "create", self.volume)
        name = self.id + "-prepare"
        self.containers.add(name)
        files = {
            **self.project.files,
            "__faultline_runner.py": PYTHON_RUNNER,
            "__faultline_runner.cjs": NODE_RUNNER,
            "faultline_backend.cjs": NODE_SDK,
        }
        payload = json.dumps(
            {"files": files, "install": self.project.install_dependencies}
        ).encode()
        executable, script = (
            ("python", PREP_PY)
            if self.project.runtime == "python"
            else ("node", PREP_NODE)
        )
        await command(
            "docker",
            "run",
            "--rm",
            "-i",
            "--name",
            name,
            "--network",
            "bridge" if self.project.install_dependencies else "none",
            "--memory",
            "512m",
            "--cpus",
            "1",
            "--pids-limit",
            "128",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--ulimit",
            "core=0:0",
            "--ulimit",
            "nofile=256:256",
            "--mount",
            f"type=volume,source={self.volume},target=/workspace",
            self.image,
            "timeout",
            "115",
            executable,
            "-c" if executable == "python" else "-e",
            script,
            input=payload,
            timeout=120,
        )
        self.containers.discard(name)

    async def close(self):
        for name in list(self.containers):
            try:
                await command("docker", "rm", "-f", name, timeout=10)
            except Exception:
                pass
        try:
            await command("docker", "volume", "rm", "-f", self.volume, timeout=10)
        except Exception:
            pass

    async def invoke(self, event, broker, timeout_ms):
        name = self.id + "-" + uuid.uuid4().hex[:8]
        self.containers.add(name)
        marker = "FAULTLINE_" + uuid.uuid4().hex + ":"
        executable, file = (
            ("python", "__faultline_runner.py")
            if self.project.runtime == "python"
            else ("node", "__faultline_runner.cjs")
        )
        args = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--name",
            name,
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--ulimit",
            "core=0:0",
            "--ulimit",
            "nofile=256:256",
            "--memory",
            "256m",
            "--cpus",
            "1",
            "--pids-limit",
            "64",
            "--user",
            "65534:65534",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=32m",
            "--log-driver",
            "none",
            "--mount",
            f"type=volume,source={self.volume},target=/workspace,readonly",
            self.image,
            "timeout",
            str(timeout_ms / 1000 + 3),
            executable,
            "/workspace/" + file,
        ]
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=200_000,
        )
        payload = {
            "marker": marker,
            "handler": self.project.handler,
            "event": event,
            "request_id": event["requestContext"]["requestId"],
            "timeout_ms": timeout_ms,
        }
        proc.stdin.write((json.dumps(payload) + "\n").encode())
        await proc.stdin.drain()
        logs = []
        used = 0
        started = time.perf_counter()

        async def stderr():
            nonlocal used
            while line := await proc.stderr.readline():
                used += len(line)
                if used > 200_000:
                    raise RuntimeError("Worker log limit exceeded")
                if len(logs) < 30:
                    logs.append(line.decode(errors="replace").strip()[:2000])

        async def loop():
            nonlocal used
            while line := await proc.stdout.readline():
                used += len(line)
                if used > 200_000:
                    raise RuntimeError("Worker output limit exceeded")
                text = line.decode(errors="replace").strip()
                if not text.startswith(marker):
                    if len(logs) < 30:
                        logs.append(text[:2000])
                    continue
                message = json.loads(text[len(marker) :])
                if message.get("type") == "result":
                    return message
                if message.get("type") != "call":
                    raise RuntimeError("Invalid worker protocol")
                try:
                    response = {"value": await broker.call(message)}
                except Exception as exc:
                    response = {
                        "error": str(exc),
                        "timeout": isinstance(exc, TimeoutError),
                    }
                proc.stdin.write((json.dumps(response) + "\n").encode())
                await proc.stdin.drain()
            raise RuntimeError("Handler exited without returning a result")

        reader = asyncio.create_task(stderr())
        try:
            result = await asyncio.wait_for(
                loop(), timeout_ms / 1000 + 2
            )  # bounded allowance for Docker startup
            result["logs"] = logs
            result["calls"] = broker.calls
            return result
        except TimeoutError:
            return {
                "error": "Invocation deadline exceeded",
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                "calls": broker.calls,
                "logs": logs,
            }
        except Exception as exc:
            return {
                "error": str(exc),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                "calls": broker.calls,
                "logs": logs,
            }
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
            try:
                await command("docker", "rm", "-f", name, timeout=10)
            except Exception:
                pass
            if proc.returncode is None:
                try:
                    await asyncio.wait_for(proc.wait(), 3)
                except TimeoutError:
                    proc.kill()
                    await proc.wait()
            self.containers.discard(name)
