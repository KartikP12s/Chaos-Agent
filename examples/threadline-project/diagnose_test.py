"""Reproduce checkout row-lock timeout against the local demo; no cloud calls."""
import subprocess,uuid
from smoke_test import request
credentials={'email':str(uuid.uuid4())+'@example.test','password':'local-test-password-123'}
assert request('/api/register',credentials)[0]==201
assert request('/api/login',credentials)[0]==200
lock_code="import psycopg,os,time; db=psycopg.connect(os.environ['DATABASE_URL']); db.execute(\"SELECT * FROM products WHERE sku='tee-m' FOR UPDATE\"); print('LOCK_READY',flush=True); time.sleep(6); db.rollback()"
p=subprocess.Popen(['docker','compose','exec','-T','--index','1','api','python','-c',lock_code],stdout=subprocess.PIPE,text=True)
try:
    assert p.stdout.readline().strip()=='LOCK_READY'
    status,value=request('/api/checkout',{'request_key':str(uuid.uuid4()),'items':[{'sku':'tee-m','quantity':1}]})
    assert status==503,(status,value)
    print('PASS reproduced checkout row-lock timeout; inspect local request logs for SQL timing and source line')
finally:p.wait(timeout=15)
assert request('/api/health')[0]==200
