"""Threadline API. Deploy this application on EC2/container compute, not CDN/RDS."""
import json, os, uuid, time, traceback, threading, hashlib
import auth
from pathlib import Path
SOURCE_HASHES={name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in ("app.py","auth.py")}

telemetry = threading.local()
class TracedDB:
    def __init__(self, db): self.db=db
    def __enter__(self): self.db.__enter__(); return self
    def __exit__(self,*args):return self.db.__exit__(*args)
    def execute(self,query,params=None):
        start=time.perf_counter()
        try:return self.db.execute(query,params)
        finally:
            if hasattr(telemetry,"queries"):
                frame=traceback.extract_stack()[-2]
                telemetry.queries.append({"sql":query,"elapsed_ms":round((time.perf_counter()-start)*1000,3),"file":os.path.basename(frame.filename),"line":frame.lineno})
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import psycopg
from psycopg.rows import dict_row

def connect():
    return TracedDB(psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row, connect_timeout=3, options="-c lock_timeout=2000 -c statement_timeout=5000"))

def checkout(body, user_id):
    key = body.get('request_key')
    items = body.get('items')
    if not isinstance(key,str) or not 1 <= len(key) <= 100 or not isinstance(items,list) or not 1 <= len(items) <= 30:
        raise ValueError('Provide a request_key and 1–30 cart items')
    key=hashlib.sha256(f"{user_id}:{key}".encode()).hexdigest()
    cart = {}
    for item in items:
        sku, qty = item.get('sku'), item.get('quantity')
        if not isinstance(sku,str) or type(qty) is not int or not 1 <= qty <= 100:
            raise ValueError('Invalid product or quantity')
        cart[sku] = cart.get(sku,0) + qty
    with connect() as db:
        # Serialize retries with the same idempotency key, including concurrent requests.
        db.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(key,))
        prior = db.execute('SELECT id,total_cents FROM orders WHERE request_key=%s',(key,)).fetchone()
        if prior:
            return {**prior,'status':'confirmed','replayed':True}
        rows=[]; total=0
        for sku,qty in sorted(cart.items()):
            product=db.execute('SELECT * FROM products WHERE sku=%s FOR UPDATE',(sku,)).fetchone()
            if not product or product['stock'] < qty:
                raise ValueError('Product unavailable or insufficient inventory')
            rows.append((sku,qty,product['price_cents']))
            total += qty*product['price_cents']
        if os.getenv('PAYMENT_MODE') == 'timeout':
            raise TimeoutError('Sandbox payment timed out; no order committed')
        # Sandbox payment approval only. No real card details or charges.
        order_id=str(uuid.uuid4())
        db.execute('INSERT INTO orders(id,request_key,total_cents,user_id) VALUES (%s,%s,%s,%s)',(order_id,key,total,user_id))
        for sku,qty,price in rows:
            db.execute('UPDATE products SET stock=stock-%s WHERE sku=%s',(qty,sku))
            db.execute('INSERT INTO order_items VALUES (%s,%s,%s,%s)',(order_id,sku,qty,price))
        return {'id':order_id,'status':'confirmed','total_cents':total,'payment':'sandbox-approved'}

class API(BaseHTTPRequestHandler):
    def begin(self):
        self.request_id=str(uuid.uuid4());self.started=time.perf_counter();telemetry.queries=[];self.failure=None;self.cookie=None
    def reply(self,status,value):
        raw=json.dumps(value).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.send_header('X-Request-ID',self.request_id)
        if self.cookie:self.send_header('Set-Cookie',self.cookie)
        self.end_headers();self.wfile.write(raw)
        print(json.dumps({'source_hashes':SOURCE_HASHES,'request_id':self.request_id,'endpoint':self.path,'method':self.command,'status':status,'elapsed_ms':round((time.perf_counter()-self.started)*1000,3),'sql_count':len(telemetry.queries),'queries':telemetry.queries,'exception':self.failure}),flush=True)
    def do_GET(self):
        self.begin()
        try:
            if self.path == '/api/products':
                with connect() as db: self.reply(200,db.execute('SELECT * FROM products ORDER BY sku').fetchall())
            elif self.path == '/api/health':
                with connect() as db: db.execute('SELECT 1')
                self.reply(200,{'status':'ready'})
            elif self.path == '/api/me':
                with connect() as db: user=auth.current_user(db,self.headers.get('Cookie'))
                self.reply(200,{'user_id':user})
            else:self.reply(404,{'error':'Not found'})
        except PermissionError as e:self.reply(401,{'error':str(e)})
        except psycopg.Error:
            self.failure=traceback.format_exc();self.reply(503,{'error':'Database unavailable'})
    def do_POST(self):
        self.begin()
        try:
            origin=self.headers.get('Origin')
            if origin and origin not in ('http://'+self.headers.get('Host',''),'https://'+self.headers.get('Host','')):
                return self.reply(403,{'error':'Origin rejected'})
            length=int(self.headers.get('Content-Length','0'))
            if not 0 < length <= 16384:raise ValueError('Invalid body size')
            body=json.loads(self.rfile.read(length))
            if self.path == '/api/register':
                with connect() as db: value=auth.register(db,body)
                return self.reply(201,value)
            if self.path == '/api/login':
                with connect() as db: token=auth.login(db,body)
                self.cookie='threadline_session='+token+'; HttpOnly; SameSite=Strict; Path=/; Max-Age=3600'
                return self.reply(200,{'status':'signed in'})
            if self.path == '/api/logout':
                with connect() as db: db.execute('DELETE FROM sessions WHERE token_hash=%s',(auth.session_hash(self.headers.get('Cookie')),))
                self.cookie='threadline_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'
                return self.reply(200,{'status':'signed out'})
            if self.path != '/api/checkout':return self.reply(404,{'error':'Not found'})
            with connect() as db: user=auth.current_user(db,self.headers.get('Cookie'))
            self.reply(200,checkout(body,user))
        except PermissionError as e:self.reply(401,{'error':str(e)})
        except (ValueError,TypeError,AttributeError):self.reply(400,{'error':'Invalid request or insufficient inventory'})
        except TimeoutError as e:
            self.failure=traceback.format_exc();self.reply(504,{'error':str(e)})
        except psycopg.errors.UniqueViolation:self.reply(409,{'error':'Account already exists'})
        except psycopg.Error:
            self.failure=traceback.format_exc();self.reply(503,{'error':'Database unavailable'})

if __name__=='__main__':ThreadingHTTPServer(('0.0.0.0',8080),API).serve_forever()
