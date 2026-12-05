import json, time
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import cache, db, jobs, rag
from tests.test_app import account, upload

class FakeRedis:
    def __init__(self): self.data={}; self.writes=[]
    def get(self,k): return self.data.get(k)
    def set(self,k,value,ex): self.data[k]=value; self.writes.append((k,ex))

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.delenv('DATABASE_URL',raising=False); monkeypatch.delenv('GEMINI_API_KEY',raising=False)
    monkeypatch.setenv('DB_PATH',str(tmp_path/'test.db')); monkeypatch.setenv('ATLAS_WORKER','0'); monkeypatch.delenv('REDIS_URL',raising=False)
    with TestClient(app) as c: yield c

@pytest.fixture
def fake(client,monkeypatch):
    r=FakeRedis(); monkeypatch.setenv('REDIS_URL','rediss://fake'); monkeypatch.setattr(cache,'client',lambda url:r); return r

def ask(c,h,w,question='How many days of annual leave?',**kw):
    return c.post(f'/api/workspaces/{w}/ask',headers=h,json={'question':question,**kw}).json()

def queue(c,h,w,name='new.md',content=b'Employees receive 24 days of annual leave.'):
    return c.post(f'/api/workspaces/{w}/ingestion-jobs',headers=h,files={'file':(name,content,'text/plain')})

def listing(c,h,w): return c.get(f'/api/workspaces/{w}/ingestion-jobs',headers=h).json()

def test_cache_hit_and_scope(client,fake):
    h,w=account(client); upload(client,h,w)
    first=ask(client,h,w); second=ask(client,h,w)
    assert first['supported'] and not first['cache_hit'] and second['cache_hit']
    assert first['answer']==second['answer'] and first['citations']==second['citations']
    assert sorted(x[1] for x in fake.writes)==[300,3600]
    assert not ask(client,h,w,strategy='lexical')['cache_hit']
    assert not ask(client,h,w,k=3)['cache_hit']
    assert client.get(f'/api/workspaces/{w}/stats',headers=h).json()['queries']==4
    h2,w2=account(client,'bob@example.com'); upload(client,h2,w2)
    assert not ask(client,h2,w2)['cache_hit']
    assert client.post(f'/api/workspaces/{w}/ask',headers=h2,json={'question':'annual leave'}).status_code==404

def test_cache_revision_changes(client,fake):
    h,w=account(client); doc=upload(client,h,w).json()['id']; ask(client,h,w); assert ask(client,h,w)['cache_hit']
    upload(client,h,w,'second.md',b'Other policy: leave requests must be approved.')
    assert not ask(client,h,w)['cache_hit']
    assert client.delete(f'/api/workspaces/{w}/documents/{doc}',headers=h).status_code==200
    result=ask(client,h,w); assert not result['cache_hit'] and all(x['document_id']!=doc for x in result['citations'])

def test_cache_fail_open(client,monkeypatch):
    class Broken:
        def get(self,k): raise ConnectionError
        def set(self,*a,**kw): raise ConnectionError
    monkeypatch.setenv('REDIS_URL','rediss://fake'); monkeypatch.setattr(cache,'client',lambda url:Broken())
    h,w=account(client); upload(client,h,w); result=ask(client,h,w)
    assert result['supported'] and not result['cache_hit']

def test_rejection_not_cached(client,fake):
    h,w=account(client); upload(client,h,w)
    for _ in range(2):
        result=ask(client,h,w,'Neptune orbital eccentricity'); assert not result['supported'] and not result['cache_hit']
    assert not any(k.startswith('atlas:answer:') for k in fake.data)

def test_job_completion_and_access(client):
    h,w=account(client); other,wo=account(client,'bob@example.com')
    response=queue(client,h,w); assert response.status_code==202
    assert queue(client,h,w).status_code==409
    assert queue(client,other,w).status_code==404
    assert client.get(f'/api/workspaces/{w}/ingestion-jobs',headers=other).status_code==404
    assert listing(client,h,w)[0]['status']=='pending'
    assert jobs.run_once() and not jobs.run_once()
    j=listing(client,h,w)[0]; assert j['status']=='completed' and j['attempts']==1
    with db.db() as c: assert c.execute('SELECT payload FROM ingestion_jobs WHERE id=?',(j['id'],)).fetchone()['payload'] is None
    assert ask(client,h,w)['supported']

def test_job_retry_and_recovery(client,monkeypatch):
    h,w=account(client); queue(client,h,w); original=rag.Provider.embed
    def broken(*args,**kwargs): raise RuntimeError('secret')
    monkeypatch.setattr(rag.Provider,'embed',broken)
    assert jobs.run_once(); j=listing(client,h,w)[0]; assert j['status']=='pending' and j['attempts']==1 and 'secret' not in j['error']
    with db.db() as c: c.execute('UPDATE ingestion_jobs SET available=0 WHERE id=?',(j['id'],))
    claim=jobs.claim(); assert claim['attempts']==2
    with db.db() as c: c.execute('UPDATE ingestion_jobs SET lease_until=0 WHERE id=?',(j['id'],))
    monkeypatch.setattr(rag.Provider,'embed',original)
    assert jobs.run_once(); assert listing(client,h,w)[0]['status']=='completed'
    jobs.process(claim) # stale lease cannot commit again
    assert client.get(f'/api/workspaces/{w}/stats',headers=h).json()['documents']==1

def test_job_failure_clears_payload(client,monkeypatch):
    h,w=account(client); queue(client,h,w,'broken.pdf',b'not a pdf'); assert jobs.run_once()
    j=listing(client,h,w)[0]; assert j['status']=='failed'
    with db.db() as c: assert c.execute('SELECT payload FROM ingestion_jobs WHERE id=?',(j['id'],)).fetchone()['payload'] is None

def test_real_worker_local(tmp_path,monkeypatch):
    monkeypatch.delenv('DATABASE_URL',raising=False); monkeypatch.delenv('GEMINI_API_KEY',raising=False); monkeypatch.delenv('REDIS_URL',raising=False)
    monkeypatch.setenv('DB_PATH',str(tmp_path/'worker.db')); monkeypatch.setenv('ATLAS_WORKER','1')
    with TestClient(app) as c:
        h,w=account(c); assert queue(c,h,w).status_code==202
        for _ in range(100):
            if listing(c,h,w)[0]['status']=='completed': break
            time.sleep(.03)
        assert listing(c,h,w)[0]['status']=='completed'
