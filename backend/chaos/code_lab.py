"""Bounded local code experiments. Imported source is never executed by the API process."""
import hashlib
from datetime import datetime, timezone
import ast
import asyncio
import json
import uuid
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/code")
ROOT = Path(__file__).resolve().parents[2]

from .capabilities import application_allowed

class Source(BaseModel):
    service: str | None = None
    source: str = Field(max_length=100_000)

@router.get('/preset')
def preset():
    return {'source': (ROOT / 'examples/threadline/app.py').read_text()}

@router.post('/analyze')
def analyze(body: Source):
    try:
        tree = ast.parse(body.source)
    except SyntaxError as e:
        raise HTTPException(422, f'Syntax error at line {e.lineno}: {e.msg}')
    functions = [{'name': n.name, 'line': n.lineno} for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    imports = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    findings = [{'line': n.lineno, 'kind': 'Declared exception path', 'evidence': ast.unparse(n), 'status': 'Predicted; exercise this path to confirm'} for n in ast.walk(tree) if isinstance(n, ast.Raise)]
    return {'functions': functions, 'imports': imports, 'findings': findings, 'runnable': any(isinstance(n, ast.FunctionDef) and n.name == 'handle' for n in tree.body), 'scope': 'Python entry-point analysis; dependencies and cloud topology are not inferred from this file.'}

@router.post('/run')
async def run(body: Source):
    if not body.service or not application_allowed(body.service):
        raise HTTPException(422, "Select a verified application runtime. CDN, gateways, databases and storage cannot run this Python application module.")
    analysis = analyze(body)
    if not analysis['runnable']:
        raise HTTPException(422, 'Local runner requires a synchronous handle(event) function and standard-library dependencies.')
    name = 'faultline-code-' + uuid.uuid4().hex[:12]
    cases = [('baseline', {}), ('database unavailable', {'database_unavailable': True}), ('payment timeout', {'payment_timeout': True}), ('traffic surge', {'requests_per_second': 1000}), ('recovery', {})]
    runner = '''import json,sys,time,traceback
payload=json.load(sys.stdin)
ns={}
exec(compile(payload['source'],'project.py','exec'),ns)
for name,event in payload['cases']:
 start=time.perf_counter()
 try:
  value=ns['handle'](event)
  row={'scenario':name,'outcome':'returned','result':value}
 except Exception as e:
  row={'scenario':name,'outcome':'raised','error':str(e),'traceback':traceback.format_exc()}
 row['elapsed_ms']=round((time.perf_counter()-start)*1000,3)
 print('FAULTLINE_RESULT:'+json.dumps(row),flush=True)
'''
    try:
        proc = await asyncio.create_subprocess_exec('docker', 'run', '--rm', '-i', '--name', name, '--network', 'none', '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--pids-limit', '32', '--memory', '128m', '--cpus', '0.5', '--user', '65534:65534', '--log-driver', 'none', 'python:3.12-slim', 'python', '-I', '-c', runner, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        # Bound output independently; uploaded code can print indefinitely.
        async def read(stream):
            chunks = bytearray()
            while chunk := await stream.read(4096):
                chunks.extend(chunk)
                if len(chunks) > 100_000:
                    raise ValueError('Output exceeded 100 KB')
            return chunks.decode(errors='replace')
        proc.stdin.write(json.dumps({'source': body.source, 'cases': cases}).encode())
        await proc.stdin.drain()
        proc.stdin.close()
        output, error, _ = await asyncio.wait_for(asyncio.gather(read(proc.stdout), read(proc.stderr), proc.wait()), timeout=25)
        if proc.returncode:
            raise HTTPException(422, error[-4000:] or 'Container failed')
        rows = [json.loads(line.split(':', 1)[1]) for line in output.splitlines() if line.startswith('FAULTLINE_RESULT:')]
        if len(rows) != len(cases):
            raise HTTPException(422, 'Incomplete scenario output; no replay was recorded')
        return {'rows': rows, 'source_hash': hashlib.sha256(body.source.encode()).hexdigest(), 'recorded_at': datetime.now(timezone.utc).isoformat(), 'mode': 'Measured local code execution', 'output': output, 'limitations': 'Faults are inputs to handle(event), not injected cloud or network failures. Timings are local function timings, not cloud latency. Uploaded code may ignore these inputs.'}
    except FileNotFoundError:
        raise HTTPException(503, 'Docker is required for local execution. Analysis works without Docker.')
    except (TimeoutError, ValueError) as e:
        raise HTTPException(422, str(e) or 'Execution exceeded 25 seconds')
    finally:
        try:
            cleanup = await asyncio.create_subprocess_exec('docker', 'rm', '-f', name, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await asyncio.wait_for(cleanup.wait(), 5)
        except (FileNotFoundError, TimeoutError):
            pass

@router.get('/project')
def project():
    base = ROOT / 'examples/threadline-project'
    return {'manifest': json.loads((base/'architecture.json').read_text()), 'files': {str(p.relative_to(base)):p.read_text() for p in sorted(base.rglob('*')) if p.is_file() and '__pycache__' not in str(p)}}

@router.get('/project.zip')
def project_zip():
    import io, zipfile
    from fastapi.responses import Response
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in project()['files'].items():
            archive.writestr('threadline/'+name, content)
    return Response(buffer.getvalue(),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="threadline-project.zip"'})
