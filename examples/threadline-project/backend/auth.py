"""Local account/session implementation; shared PostgreSQL state survives replica changes."""
import hashlib, hmac, secrets
from http.cookies import SimpleCookie

def password_hash(password, salt):
    return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),200_000).hex()

def register(db, body):
    email=str(body.get('email','')).strip().lower(); password=body.get('password','')
    if '@' not in email or len(email)>200 or not isinstance(password,str) or not 12<=len(password)<=128:
        raise ValueError('Use an email and a 12–128 character password')
    salt=secrets.token_hex(16)
    db.execute('INSERT INTO users(email,salt,password_hash) VALUES (%s,%s,%s)',(email,salt,password_hash(password,salt)))
    return {'status':'registered'}

def login(db,body):
    user=db.execute('SELECT * FROM users WHERE email=%s',(str(body.get('email','')).strip().lower(),)).fetchone()
    password=body.get('password','')
    if not isinstance(password,str) or len(password)>128: raise PermissionError('Invalid credentials')
    salt=user['salt'] if user else '00'*16
    candidate=password_hash(password,salt)
    if not user or not hmac.compare_digest(candidate,user['password_hash']):raise PermissionError('Invalid credentials')
    token=secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",(hashlib.sha256(token.encode()).hexdigest(),user['id']))
    return token

def session_hash(cookie):
    jar=SimpleCookie();jar.load(cookie or '')
    token=jar.get('threadline_session')
    return hashlib.sha256((token.value if token else '').encode()).hexdigest()

def current_user(db,cookie):
    row=db.execute('SELECT user_id FROM sessions WHERE token_hash=%s AND expires_at>now()',(session_hash(cookie),)).fetchone()
    if not row:raise PermissionError('Sign in before checkout')
    return row['user_id']
