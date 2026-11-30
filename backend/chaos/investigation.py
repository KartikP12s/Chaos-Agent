"""Source-backed hypotheses and optional source-matched local request evidence."""
import ast,hashlib,json,asyncio
from pydantic import BaseModel,Field
from fastapi import APIRouter,HTTPException
from .code_lab import ROOT
router=APIRouter(prefix='/api/code')

def explain_requests(rows):
    failures=[]
    for row in rows:
        if row.get('status',0)<500:continue
        exc=row.get('exception') or ''
        queries=row.get('queries') or []
        slow=max(queries,key=lambda q:q.get('elapsed_ms',0),default=None)
        if 'LockNotAvailable' in exc and 'lock timeout' in exc:
            explanation='PostgreSQL canceled a statement after waiting for a conflicting lock. The API mapped that database exception to HTTP 503.'
            next_step='Inspect the transaction holding this row lock and shorten its critical section. More API replicas still contend for the same row; reproduce with concurrent checkouts for the same SKU before changing capacity.'
        elif 'TimeoutError' in exc:
            explanation='The application raised a timeout at the source location shown in the traceback.'
            next_step='Inspect the timed operation and transaction boundaries. Verify rollback and idempotency before retrying.'
        elif exc:
            explanation='A server error has a recorded exception. Inspect its traceback rather than assuming the compute instance failed.'
            next_step='Replay the same endpoint and input under a controlled fault, then compare its request ID and stack.'
        else:continue
        failures.append({'request_id':row['request_id'],'endpoint':row['endpoint'],'status':row['status'],'explanation':explanation,'slowest_sql':slow,'traceback':exc,'next_step':next_step})
    return failures

class Investigation(BaseModel):
    files:dict[str,str]
    fault:str=Field(default='',max_length=100)
    local_threadline:bool=False

@router.post('/investigate')
async def investigate(body:Investigation):
    if len(body.files)>20 or sum(len(v) for v in body.files.values())>300000:
        raise HTTPException(422,'Investigation is limited to 20 files / 300 KB')
    findings=[];routes=[];hashes={}
    for path,source in body.files.items():
        if not path.endswith('.py'):continue
        hashes[path]=hashlib.sha256(source.encode()).hexdigest()
        try: tree=ast.parse(source)
        except SyntaxError:continue
        lines=source.splitlines()
        for node in ast.walk(tree):
            if isinstance(node,ast.Constant) and isinstance(node.value,str) and node.value.startswith('/api/'):
                routes.append({'endpoint':node.value,'file':path,'line':node.lineno})
            if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):continue
            for call in ast.walk(node):
                if not isinstance(call,ast.Call):continue
                name=ast.unparse(call.func)
                description=remedy=None
                if name.endswith('.execute') and any(call in list(ast.walk(loop)) for loop in ast.walk(node) if isinstance(loop,(ast.For,ast.While))):
                    description='Database call inside a loop: SQL work grows with the number of items. Concurrent calls to this path can amplify database load.'
                    remedy='Measure SQL count by cart size and concurrent checkouts. Consider batching these statements while preserving stock locking and transaction correctness.'
                elif name.endswith('.connect'):
                    description='This call creates a database connection. Repeated invocations can consume connection slots across every application replica.'
                    remedy='Measure connection concurrency under endpoint load; consider a bounded connection pool and a total connection budget across the autoscaling group.'
                elif name.endswith('pbkdf2_hmac'):
                    description='Password derivation performs CPU work on each invocation. A login burst can compete with other API requests for CPU.'
                    remedy='Measure login versus checkout latency under concurrent traffic. Rate-limit authentication and consider isolating its CPU budget; do not weaken password hashing.'
                if description:
                    findings.append({'file':path,'line':call.lineno,'function':node.name,'snippet':lines[call.lineno-1].strip(),'hypothesis':description,'next_test':remedy})
    result={'fault_context':body.fault,'routes':routes,'findings':findings,'source_hashes':hashes,'requests':[],'failures':[],'evidence_note':'Static hypotheses only. No runtime failure has been established.'}
    if body.local_threadline:
        # Read only the known local demo stack, never paths or commands supplied by the caller.
        try:
            proc=await asyncio.create_subprocess_exec('docker','compose','-f',str(ROOT/'examples/threadline-project/compose.yaml'),'logs','--no-log-prefix','--tail','100','api',stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
            async def limited(stream):
                data=bytearray()
                while chunk := await stream.read(65536):
                    data.extend(chunk)
                    if len(data)>1_000_000:raise ValueError('Log limit exceeded')
                return bytes(data)
            output,_,_=await asyncio.wait_for(asyncio.gather(limited(proc.stdout),limited(proc.stderr),proc.wait()),8)
            stale=0
            for line in output.decode(errors='replace').splitlines():
                try: row=json.loads(line)
                except ValueError:continue
                if not isinstance(row,dict) or not row.get('request_id'):continue
                matched=all(hashes.get('backend/'+name)==sha for name,sha in row.get('source_hashes',{}).items()) and bool(row.get('source_hashes'))
                if matched:result['requests'].append(row)
                else:stale+=1
            result['evidence_note']=f"{len(result['requests'])} source-matched local HTTP requests; {stale} unmatched records excluded. Logs describe actual local calls, not the canvas simulation. Correlation alone does not establish causation."
        except (FileNotFoundError,TimeoutError,ValueError):
            result['evidence_note']='Local logs unavailable. Start the downloaded Threadline Compose project and exercise its endpoints. Findings remain unverified hypotheses.'
    result['failures']=explain_requests(result['requests'])
    return result
