import json
import pytest
from app import rerank, rag
from tests.test_cache_jobs import client, fake, ask
from tests.test_app import account, upload


def candidates(n=4):
    return [dict(id=str(i), name=f'policy-{i}.md', page=1, text=f'candidate {i}', score=1/(i+60)) for i in range(1,n+1)]


def response(order):
    return {'candidates':[{'content':{'parts':[{'text':json.dumps({'ranking':order})}]}}]}


def provider(monkeypatch, order):
    monkeypatch.setenv('GEMINI_API_KEY','fake'); p=rag.Provider()
    monkeypatch.setattr(p,'call',lambda *a:response(order)); return p


def test_reorders_without_changing_evidence(monkeypatch):
    p=provider(monkeypatch,[4,2,1,3]); rows=candidates()
    assert rerank.rank(p,'leave?',rows,2)==([rows[3],rows[1]],'applied')


@pytest.mark.parametrize('order',[[1,1,3,4],[1,2,3,99],[1,2],[True,2,3,4],'1234'])
def test_invalid_rank_falls_back(monkeypatch,order):
    p=provider(monkeypatch,order); rows=candidates()
    assert rerank.rank(p,'leave?',rows,2)==(rows[:2],'fallback-rrf')


def test_provider_failure(monkeypatch):
    p=provider(monkeypatch,[]); rows=candidates()
    def broken(*a): raise RuntimeError('private error')
    monkeypatch.setattr(p,'call',broken)
    assert rerank.rank(p,'leave?',rows,2)==(rows[:2],'fallback-rrf')


def test_single_skips(monkeypatch):
    p=provider(monkeypatch,[]); rows=candidates(1)
    assert rerank.rank(p,'leave?',rows,5)==(rows,'skipped-few-candidates')


def test_input_bounded(monkeypatch):
    p=provider(monkeypatch,list(range(20,0,-1))); rows=candidates(30)
    def call(model,method,payload):
        data=json.loads(payload['contents'][0]['parts'][0]['text'])
        assert len(data['candidates'])==20
        return response(list(range(20,0,-1)))
    monkeypatch.setattr(p,'call',call)
    assert rerank.rank(p,'leave?',rows,2)==([rows[19],rows[18]],'applied')


def test_local_api_and_cache_scope(client,fake):
    h,w=account(client); upload(client,h,w)
    assert ask(client,h,w)['supported']
    first=ask(client,h,w,strategy='reranked')
    assert first['supported'] and not first['cache_hit'] and first['rerank_status']=='skipped-local'
    assert ask(client,h,w,strategy='reranked')['cache_hit']
    res=client.post(f'/api/workspaces/{w}/evaluate',headers=h,json={'cases':[{'question':'annual leave','expected_document':'leave.md'}],'k':1,'include_reranked':True}).json()
    assert res['results']['reranked']['cases'][0]['rerank_status']=='skipped-local'
