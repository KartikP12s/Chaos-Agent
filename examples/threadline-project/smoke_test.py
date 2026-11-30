"""Run against the local Compose project: python smoke_test.py."""
import json,uuid,urllib.request,urllib.error
import http.cookiejar
opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
BASE='http://127.0.0.1:8091'
def request(path,body=None):
    req=urllib.request.Request(BASE+path,data=json.dumps(body).encode() if body else None,headers={'Content-Type':'application/json'})
    try:
        with opener.open(req,timeout=8) as r:return r.status,json.load(r)
    except urllib.error.HTTPError as e:return e.code,json.load(e)
if __name__=='__main__':
    credentials={'email':str(uuid.uuid4())+'@example.test','password':'local-test-password-123'}
    assert request('/api/register',credentials)[0]==201
    assert request('/api/login',credentials)[0]==200
    assert request('/api/me')[0]==200
    status,products=request('/api/products');assert status==200 and len(products)==3
    sku=products[0]['sku'];stock=products[0]['stock']
    cart={'request_key':str(uuid.uuid4()),'items':[{'sku':sku,'quantity':1}]}
    status,order=request('/api/checkout',cart);assert status==200
    status,retry=request('/api/checkout',cart);assert retry['id']==order['id']
    _,after=request('/api/products');assert after[0]['stock']==stock-1
    status,_=request('/api/checkout',{'request_key':str(uuid.uuid4()),'items':[{'sku':sku,'quantity':100}]});assert status==400
    _,after2=request('/api/products');assert after2[0]['stock']==stock-1
    print('PASS catalog, checkout, idempotent retry, inventory decrement, rejected cart rollback')
