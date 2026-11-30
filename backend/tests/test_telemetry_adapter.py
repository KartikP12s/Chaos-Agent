import json
import time
import httpx
import pytest
from fastapi import FastAPI
from chaos.connected import api
from chaos.connected.models import Registration,Plan
from chaos.connected.telemetry import router
from chaos.connected.http_adapter import create_app

@pytest.fixture
def cfg(tmp_path,monkeypatch):
    monkeypatch.setenv('FAULTLINE_CONNECTED_DB',str(tmp_path/'db'))
    return Registration(inventory={'name':'test','resources':[{'id':'api','name':'API'}]})

async def test_continuous_telemetry_auth_dedup_redaction_and_staleness(cfg):
    result=api.register(cfg); eid=result['environment']['id']; token=result['connector_token']
    app=FastAPI();app.include_router(router)
    now=time.time_ns()
    payload={'resourceSpans':[{'resource':{'attributes':[{'key':'faultline.resource.id','value':{'stringValue':'api'}}]},'scopeSpans':[{'spans':[{'traceId':'a'*32,'spanId':'b'*16,'startTimeUnixNano':str(now-1000000),'endTimeUnixNano':str(now),'status':{'code':1},'attributes':[{'key':'db.statement','value':{'stringValue':'SECRET'}}]}]}]}]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app),base_url='http://test') as c:
        url=f'/api/connected/agent/{eid}/v1/traces'
        assert (await c.post(url,json=payload)).status_code==401
        for _ in range(2): assert (await c.post(url,json=payload,headers={'Authorization':'Bearer '+token})).status_code==200
        state=(await c.get(f'/api/connected/environments/{eid}/telemetry')).json()
        assert state['fresh'] and len(state['spans'])==1 and 'SECRET' not in json.dumps(state)
        payload['resourceSpans'][0]['scopeSpans'][0]['spans'][0]['endTimeUnixNano']=str(now-120_000_000_000)
        payload['resourceSpans'][0]['scopeSpans'][0]['spans'][0]['startTimeUnixNano']=str(now-121_000_000_000)
        await c.post(url,json=payload,headers={'Authorization':'Bearer '+token})
        state=(await c.get(f'/api/connected/environments/{eid}/telemetry')).json()
        assert not state['fresh'] and not state['spans']

async def test_http_sidecar_scopes_fault_and_recovers_real_forwarding(monkeypatch):
    from chaos.connected import http_adapter
    monkeypatch.setenv('TEST_HOOK_TOKEN','test-adapter-token-long-enough')
    calls=[]
    async def upstream(*args,**kwargs): calls.append(args);return {'status':200,'json':{'ok':True}}
    monkeypatch.setattr(http_adapter,'outbound',upstream)
    app=create_app({'token_env':'TEST_HOOK_TOKEN','revision':'v1','caller':'checkout','upstream':'http://127.0.0.1:9999','allow_private':True,'bindings':[{'target':'inventory','protocol':'http','resource':'/stock','operations':['GET']}]})
    plan=Plan(environment_id='e',workload='w',target='inventory',program={'title':'error','protocol':'http','rules':[{'resource':'/stock','operation':'GET','actions':[{'type':'error','code':'503','message':'unavailable'}]}]})
    rid='a'*32;auth={'Authorization':'Bearer test-adapter-token-long-enough'}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app),base_url='http://test') as c:
        assert (await c.post('/__faultline/sessions',json={'run_id':rid,'plan':plan.model_dump()},headers=auth)).status_code==200
        await c.put(f'/__faultline/sessions/{rid}/phase',json={'phase':'fault'},headers=auth)
        assert (await c.get('/stock',headers={'X-Faultline-Run':rid})).status_code==503
        assert (await c.get('/stock')).status_code==200
        assert (await c.get('/other')).status_code==404
        await c.delete(f'/__faultline/sessions/{rid}',headers=auth)
        assert (await c.get('/stock',headers={'X-Faultline-Run':rid})).status_code==200
        assert len(calls)==2

async def test_fis_checks_expected_account_and_alarm_state():
    from chaos.connected.native import FISAdapter
    p=Plan(environment_id='e',workload='w',target='db',adapter='aws-fis',template='bounded')
    arn='arn:aws:ec2:us-east-1:123456789012:instance/i-test'
    alarm='arn:aws:cloudwatch:us-east-1:123456789012:alarm:test'
    a=FISAdapter({'aws_fis':{'bounded':{'region':'us-east-1','template_id':'test','expected_account_id':'123456789012','allowed_alarm_arns':[alarm],'allowed_resource_arns':[arn],'allowed_actions':['bounded']}}},p)
    account='wrong';state='ALARM'
    async def cli(*args,service='fis'):
        if service=='sts': return {'Account':account}
        if service=='cloudwatch': return {'MetricAlarms':[{'AlarmArn':alarm,'StateValue':state}]}
        return {'experimentTemplate':{'stopConditions':[{'source':'aws:cloudwatch:alarm','value':alarm}],'targets':{'t':{'resourceArns':[arn]}},'actions':{'a':{'actionId':'bounded','parameters':{'duration':'PT10S'}}}}}
    a.cli=cli
    with pytest.raises(ValueError,match='account'):await a.preflight()
    account='123456789012'
    with pytest.raises(ValueError,match='currently be OK'):await a.preflight()
    state='OK'
    await a.preflight()
    assert a.digest
