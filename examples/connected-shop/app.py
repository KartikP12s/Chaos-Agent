"""Independent staging reference: real PostgreSQL + Redis calls, opt-in response hooks."""
import os
import uuid
from contextlib import asynccontextmanager
import asyncpg
from redis.asyncio import Redis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from chaos.connected.hooks import FaultGate

FALLBACK=os.getenv('CATALOG_FALLBACK','0')=='1'
REVISION='catalog-fallback-v1' if FALLBACK else 'catalog-original-v1'
gate=FaultGate(os.environ['FAULTLINE_HOOK_TOKEN'],REVISION,'catalog',[
    {'target':'database','protocol':'sql','resource':'products','operations':['SELECT']},
    {'target':'cache','protocol':'cache','resource':'catalog','operations':['GET','SET']},
])

@asynccontextmanager
async def lifespan(app):
    app.state.pool=await asyncpg.create_pool(os.environ['DATABASE_URL'],min_size=1,max_size=5)
    app.state.redis=Redis.from_url(os.environ['REDIS_URL'],decode_responses=True)
    yield
    await app.state.pool.close();await app.state.redis.aclose()

app=FastAPI(lifespan=lifespan)
app.include_router(gate.router())

@app.get('/health')
async def health():return {'ready':True,'revision':REVISION}

@app.get('/products')
async def catalog(request:Request):
    import json
    run=request.headers.get('x-faultline-run','');rid=request.headers.get('x-faultline-request',uuid.uuid4().hex)
    try:
        async def query():
            async with app.state.pool.acquire() as c:return await c.fetch('SELECT sku, name, price_cents, stock FROM products ORDER BY sku')
        rows=await gate.call(run,rid,'database','products','SELECT',query)
        products=[dict(r) for r in rows]
        await gate.call(run,rid,'cache','catalog','SET',lambda:app.state.redis.set('catalog',json.dumps(products),ex=120))
        return {'products':products,'degraded':False,'checkout_enabled':True,'revision':REVISION}
    except (asyncpg.PostgresError,TimeoutError) as exc:
        if FALLBACK:
            cached=await gate.call(run,rid,'cache','catalog','GET',lambda:app.state.redis.get('catalog'))
            if cached:return {'products':json.loads(cached),'degraded':True,'checkout_enabled':False,'revision':REVISION}
        return JSONResponse({'error':'Catalog dependency unavailable','checkout_enabled':False,'revision':REVISION},status_code=503)
