import pytest
from chaos.investigation import investigate, Investigation

@pytest.mark.asyncio
async def test_source_specific_hypotheses_do_not_claim_reproduction():
    src='def checkout(items):\n    for item in items:\n        db.execute("SELECT stock FROM products")\n'
    r=await investigate(Investigation(files={'app.py':src},fault='overload'))
    assert r['findings'][0]['line']==3
    assert r['findings'][0]['function']=='checkout'
    assert r['requests']==[]
    assert 'No runtime failure' in r['evidence_note']

@pytest.mark.asyncio
async def test_no_loop_no_amplification_claim():
    r=await investigate(Investigation(files={'app.py':'def catalog():\n    db.execute("SELECT 1")'}))
    assert r['findings']==[]

def test_lock_timeout_explains_specific_observed_failure():
    from chaos.investigation import explain_requests
    r=explain_requests([{'request_id':'r1','endpoint':'/api/checkout','status':503,'exception':'psycopg.errors.LockNotAvailable: lock timeout','queries':[{'sql':'SELECT stock FOR UPDATE','elapsed_ms':2000,'file':'app.py','line':46}]}])
    assert r[0]['slowest_sql']['line']==46
    assert 'conflicting lock' in r[0]['explanation']
    assert explain_requests([{'status':503,'exception':None}])==[]
