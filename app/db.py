import os, sqlite3, json, secrets, hashlib, hmac, time
from contextlib import contextmanager
from pathlib import Path

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None

IntegrityError = (sqlite3.IntegrityError, psycopg.IntegrityError) if psycopg else (sqlite3.IntegrityError,)

def backend(): return 'postgresql' if os.getenv('DATABASE_URL','').strip() else 'sqlite'
def path(): return os.getenv('DB_PATH','data/atlas.db')

class PostgresConnection:
    """Adapt the application's static parameterized SQL to psycopg."""
    def __init__(self, conn): self.conn=conn
    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace('?', '%s'), params)
    def executemany(self, sql, params):
        with self.conn.cursor() as cursor:
            cursor.executemany(sql.replace('?', '%s'), params)

@contextmanager
def db():
    if backend() == 'postgresql':
        if psycopg is None: raise RuntimeError('Install psycopg[binary] to use PostgreSQL.')
        with psycopg.connect(os.environ['DATABASE_URL'].strip(), row_factory=dict_row, connect_timeout=15) as conn:
            yield PostgresConnection(conn)
        return
    Path(path()).parent.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(path(),timeout=15); conn.row_factory=sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    try:
        with conn: yield conn
    finally: conn.close()

SCHEMA = '''
CREATE TABLE IF NOT EXISTS usage_limits(scope TEXT NOT NULL,subject TEXT NOT NULL,window_id BIGINT NOT NULL,used INTEGER NOT NULL,expires BIGINT NOT NULL,PRIMARY KEY(scope,subject,window_id));
CREATE INDEX IF NOT EXISTS usage_limits_expires ON usage_limits(expires);
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id) ON DELETE CASCADE,expires BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS workspaces(id TEXT PRIMARY KEY,owner TEXT REFERENCES users(id),name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS workspace_members(workspace TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,role TEXT NOT NULL CHECK(role IN ('editor','viewer')),PRIMARY KEY(workspace,user_id));
CREATE INDEX IF NOT EXISTS members_user ON workspace_members(user_id);
CREATE TABLE IF NOT EXISTS audit_events(id TEXT PRIMARY KEY,workspace TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,actor TEXT NOT NULL REFERENCES users(id),action TEXT NOT NULL,target TEXT,detail TEXT NOT NULL,created BIGINT NOT NULL);
CREATE INDEX IF NOT EXISTS audit_workspace ON audit_events(workspace,created);
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,workspace TEXT REFERENCES workspaces(id) ON DELETE CASCADE,name TEXT NOT NULL,sha TEXT NOT NULL,mode TEXT NOT NULL,created BIGINT NOT NULL, UNIQUE(workspace,sha));
CREATE TABLE IF NOT EXISTS chunks(id TEXT PRIMARY KEY,document TEXT REFERENCES documents(id) ON DELETE CASCADE,page INTEGER,text TEXT,vector {vector_type});
CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY,workspace TEXT REFERENCES workspaces(id) ON DELETE CASCADE,question TEXT,answer TEXT,latency INTEGER,supported INTEGER,created BIGINT);
CREATE TABLE IF NOT EXISTS ingestion_jobs(id TEXT PRIMARY KEY,workspace TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,owner TEXT NOT NULL REFERENCES users(id),name TEXT NOT NULL,sha TEXT NOT NULL,mode TEXT NOT NULL,payload {blob_type},status TEXT NOT NULL,attempts INTEGER NOT NULL,available BIGINT NOT NULL,lease_until BIGINT NOT NULL,lease_token TEXT NOT NULL,created BIGINT NOT NULL,updated BIGINT NOT NULL,error TEXT NOT NULL,document_id TEXT);
CREATE INDEX IF NOT EXISTS jobs_queue ON ingestion_jobs(status,available,lease_until);
CREATE INDEX IF NOT EXISTS jobs_workspace ON ingestion_jobs(workspace,created);
CREATE INDEX IF NOT EXISTS docs_workspace ON documents(workspace);
CREATE INDEX IF NOT EXISTS chunks_document ON chunks(document);
CREATE INDEX IF NOT EXISTS history_workspace ON history(workspace,created);
'''

def init():
    with db() as c:
        if backend() == 'postgresql':
            c.execute('CREATE EXTENSION IF NOT EXISTS vector')
            for stmt in SCHEMA.format(vector_type='vector',blob_type='BYTEA').split(';'):
                if stmt.strip(): c.execute(stmt)
            c.execute('CREATE INDEX IF NOT EXISTS chunks_vector_hnsw ON chunks USING hnsw ((vector::vector(768)) vector_cosine_ops) WITH (m=16,ef_construction=64) WHERE vector_dims(vector)=768')
            c.execute("CREATE INDEX IF NOT EXISTS chunks_text_gin ON chunks USING gin (to_tsvector('english',coalesce(text,'')))")
        else:
            c.executescript('PRAGMA journal_mode=WAL;'+SCHEMA.format(vector_type='TEXT',blob_type='BLOB'))

def uid(): return secrets.token_hex(16)
def hash_password(p, salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def check_password(p, hashed): return hmac.compare_digest(hash_password(p,hashed.split(':')[0]),hashed)
def token_hash(t): return hashlib.sha256(t.encode()).hexdigest()
def session(c,user):
    token=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires<?',(int(time.time()),)); c.execute('INSERT INTO sessions VALUES(?,?,?)',(token_hash(token),user,int(time.time())+86400)); return token

def rows(c,workspace,mode):
    return [dict(r,vector=json.loads(r['vector'])) for r in c.execute('SELECT c.id,c.page,c.text,CAST(c.vector AS TEXT) AS vector,d.name,d.id AS document_id FROM chunks c JOIN documents d ON c.document=d.id WHERE d.workspace=? AND d.mode=? ORDER BY c.id',(workspace,mode))]

def insert_chunks(c,doc,chunks,vectors):
    sql='INSERT INTO chunks(id,document,page,text,vector) VALUES(?,?,?,?,CAST(? AS vector))' if backend()=='postgresql' else 'INSERT INTO chunks(id,document,page,text,vector) VALUES(?,?,?,?,?)'
    c.executemany(sql,[(uid(),doc,page,t,json.dumps(v,allow_nan=False)) for (page,t),v in zip(chunks,vectors)])
