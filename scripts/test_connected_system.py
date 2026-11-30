"""Exercise the actual HTTP control plane, connector CLI, PostgreSQL/Redis application and comparison.
Start examples/connected-shop/compose.yaml and the API first. No cloud resources are touched.
"""
import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
import httpx

ROOT=Path(__file__).resolve().parents[1]

async def main(server):
    records=[]
    async with httpx.AsyncClient(base_url=server,timeout=20,trust_env=False) as c:
        for variant in ['original','improved']:
            config_path=ROOT/'examples/connected-shop'/f'{variant}.json';cfg=json.loads(config_path.read_text())
            registration=await c.post('/api/connected/environments',json=cfg['registration']);registration.raise_for_status();reg=registration.json();eid=reg['environment']['id'];auth={'Authorization':'Bearer '+reg['connector_token']}
            (await c.post(f'/api/connected/agent/{eid}/poll',headers=auth)).raise_for_status()
            p={'environment_id':eid,'title':'Catalog read regression','workload':'catalog-read','target':'database','program':{'title':'Product reads return 42P01','protocol':'sql','rules':[{'resource':'products','operation':'SELECT','actions':[{'type':'error','code':'42P01','message':'relation products does not exist'}]}]},'assertions':[{'phase':'fault','path':'checkout_enabled','equals':False},{'phase':'fault','path':'degraded','equals':True}]}
            planned=await c.post('/api/connected/plans',json=p);planned.raise_for_status();saved=planned.json()
            started=await c.post('/api/connected/runs',json={'plan_id':saved['id'],'reviewed_digest':saved['digest'],'environment_confirmation':reg['environment']['inventory']['name']});started.raise_for_status();rid=started.json()['id']
            with tempfile.TemporaryDirectory() as tmp:
                credential=Path(tmp)/'runner.credentials.json';credential.write_text(json.dumps({'server':server,'environment_id':eid,'token':reg['connector_token']}));credential.chmod(0o600)
                env={**os.environ,'PYTHONPATH':str(ROOT/'backend'),'FAULTLINE_HOOK_TOKEN':'local-staging-hook-token-only'}
                process=await asyncio.create_subprocess_exec(sys.executable,'-m','chaos.connected.connector','run','--config',str(config_path),'--credentials',str(credential),'--once',cwd=ROOT,env=env,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
                stdout,stderr=await asyncio.wait_for(process.communicate(),90)
                assert process.returncode==(0 if variant=='improved' else 1),stderr.decode()
            result=await c.get('/api/connected/runs/'+rid);result.raise_for_status();run=result.json();a=run['assessment']
            assert run['status']=='complete' and run['cleanup']=='confirmed',run
            assert a['coverage']['fault_exercised'] and a['injected_calls']==3
            assert a['phases']['baseline']['passed'] and a['phases']['recovery']['passed']
            assert a['passed']==(variant=='improved')
            assert len(run['evidence']['samples'])==9
            assert all('body' not in s for s in run['evidence']['samples'])
            assert run['recommendations'] if variant=='original' else True
            records.append({'variant':variant,'environment_id':eid,'run_id':rid,'passed':a['passed'],'phases':a['phases'],'cleanup':run['cleanup']})
            print(json.dumps(records[-1]),flush=True)
        response=await c.get('/api/connected/compare',params={'before':records[0]['run_id'],'after':records[1]['run_id']});response.raise_for_status();comparison=response.json()
        assert comparison['verified_for_this_experiment']
        folder=ROOT/'artifacts/connected';folder.mkdir(exist_ok=True,parents=True);(folder/'endtoend.json').write_text(json.dumps({'records':records,'comparison':comparison},indent=2))
        print(json.dumps({'verified_for_this_experiment':True,'artifact':'artifacts/connected/endtoend.json'}))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--server',default='http://127.0.0.1:8000');args=parser.parse_args();asyncio.run(main(args.server))
