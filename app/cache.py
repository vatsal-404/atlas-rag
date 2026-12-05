"""Optional Redis cache; network failures never prevent answering a question."""
import hashlib, json, os
from functools import lru_cache

@lru_cache(maxsize=2)
def client(url):
    import redis
    return redis.from_url(url, socket_connect_timeout=2, socket_timeout=2, protocol=2)

def enabled(): return bool(os.getenv('REDIS_URL','').strip())

def key(kind, *parts):
    namespace=hashlib.sha256(os.getenv('DATABASE_URL',os.getenv('DB_PATH','data/atlas.db')).encode()).hexdigest()
    payload=json.dumps(['atlas-v2-cache-1',namespace,kind,*parts],separators=(',',':'),ensure_ascii=False)
    return 'atlas:'+kind+':'+hashlib.sha256(payload.encode()).hexdigest()

def get(k):
    if not enabled(): return None
    try:
        data=client(os.environ['REDIS_URL'].strip()).get(k)
        return json.loads(data) if data else None
    except Exception: return None

def put(k,value,ttl):
    if not enabled(): return
    try: client(os.environ['REDIS_URL'].strip()).set(k,json.dumps(value,allow_nan=False),ex=ttl)
    except Exception: pass

def revision(c,w):
    # New document IDs on every upload; deleting or adding changes the namespace.
    return [r['id'] for r in c.execute('SELECT id FROM documents WHERE workspace=? ORDER BY id',(w,))]

def embedding(p,w,u,text):
    k=key('embedding',u,w,p.mode,768 if p.key else 256,text)
    value=get(k)
    if isinstance(value,list) and len(value)==(768 if p.key else 256): return value
    value=p.embed([text],query=True)[0]
    put(k,value,3600)
    return value
