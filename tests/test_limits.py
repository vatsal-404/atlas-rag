import pytest
from fastapi import HTTPException
from app import limits, rag, db
from tests.test_app import client, account, upload


def enable(monkeypatch, emails='alice@example.com'):
    monkeypatch.setenv('ATLAS_PROTECTED_MODE','1')
    monkeypatch.setenv('ATLAS_ALLOWED_EMAILS',emails)


def test_closed_registration_and_revoked_session(client, monkeypatch):
    a,w=account(client); b,other=account(client,'bob@example.com')
    enable(monkeypatch)
    assert client.post('/api/register',json={'email':'new@example.com','password':'long-password123'}).status_code==403
    assert client.get('/api/workspaces',headers=b).status_code==403
    assert client.post('/api/login',json={'email':'bob@example.com','password':'long-password123'}).status_code==401
    assert client.post('/api/login',json={'email':'ALICE@example.com','password':'long-password123'}).status_code==200
    assert client.get('/api/workspaces',headers=a).status_code==200


def test_query_budget(client, monkeypatch):
    a,w=account(client); upload(client,a,w)
    enable(monkeypatch); monkeypatch.setenv('ATLAS_ASK_PER_MINUTE','2')
    monkeypatch.setattr(limits.time,'time',lambda:1800000000)
    # Existing sessions expire at a real timestamp; use a deterministic time prior to expiry.
    with db.db() as c: c.execute('UPDATE sessions SET expires=?',(1900000000,))
    for _ in range(2):
        assert client.post(f'/api/workspaces/{w}/ask',headers=a,json={'question':'annual leave days'}).status_code==200
    r=client.post(f'/api/workspaces/{w}/ask',headers=a,json={'question':'annual leave days'})
    assert r.status_code==429 and r.headers['retry-after']=='60'


def test_global_budget_counts_embeddings_and_blocks_provider(client, monkeypatch):
    enable(monkeypatch); monkeypatch.setenv('ATLAS_AI_DAILY_UNITS','3')
    monkeypatch.setattr(limits.time,'time',lambda:1800000000)
    limits.ai_budget('batchEmbedContents',{'requests':[{},{}]})
    limits.ai_budget('generateContent',{})
    def forbidden(*args,**kwargs): pytest.fail('Network must not be called after budget is exhausted')
    monkeypatch.setattr(rag.httpx,'Client',forbidden)
    with pytest.raises(HTTPException) as exc: rag.Provider().call('model','generateContent',{})
    assert exc.value.status_code==429
    with db.db() as c: assert c.execute('SELECT used FROM usage_limits').fetchone()['used']==3


def test_production_guard(monkeypatch):
    monkeypatch.setenv('RENDER','true'); monkeypatch.setenv('GEMINI_API_KEY','fake')
    monkeypatch.delenv('ATLAS_PROTECTED_MODE',raising=False)
    with pytest.raises(RuntimeError,match='Protected|protected|ATLAS_PROTECTED_MODE'): limits.validate()
    enable(monkeypatch); monkeypatch.delenv('DATABASE_URL',raising=False)
    with pytest.raises(RuntimeError,match='PostgreSQL'): limits.validate()
    monkeypatch.setenv('DATABASE_URL','postgresql://example.invalid/db')
    limits.validate()


def test_budget_fails_closed(client,monkeypatch):
    enable(monkeypatch)
    def broken(): raise RuntimeError('database down')
    monkeypatch.setattr(db,'db',broken)
    with pytest.raises(HTTPException) as exc: limits.ai_budget('generateContent',{})
    assert exc.value.status_code==503
