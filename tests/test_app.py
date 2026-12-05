import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import rag

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.delenv('DATABASE_URL',raising=False); monkeypatch.setenv('DB_PATH',str(tmp_path/'test.db')); monkeypatch.delenv('GEMINI_API_KEY',raising=False)
    with TestClient(app) as c: yield c

def account(c,email='alice@example.com'):
    a=c.post('/api/register',json={'email':email,'password':'long-password123'}); assert a.status_code==201
    headers={'Authorization':'Bearer '+a.json()['token']}
    w=c.get('/api/workspaces',headers=headers).json()[0]['id']; return headers,w

def upload(c,h,w,name='leave.md',content=b'Employees receive 24 days of annual leave. Managers approve leave requests.'):
    return c.post(f'/api/workspaces/{w}/documents',headers=h,files={'file':(name,content,'text/plain')})

def test_ingest_ask_history_delete(client):
    h,w=account(client); doc=upload(client,h,w); assert doc.status_code==201
    assert upload(client,h,w).status_code==409
    answer=client.post(f'/api/workspaces/{w}/ask',headers=h,json={'question':'How many days of annual leave?'}).json()
    assert answer['supported'] and '24 days' in answer['answer'] and answer['citations'][0]['document']=='leave.md'
    assert client.get(f'/api/workspaces/{w}/history',headers=h).json()[0]['question']=='How many days of annual leave?'
    assert client.get(f'/api/workspaces/{w}/stats',headers=h).json()['queries']==1
    assert client.delete(f'/api/workspaces/{w}/documents/{doc.json()["id"]}',headers=h).status_code==200
    assert client.get(f'/api/workspaces/{w}/history',headers=h).json()==[]
    assert not client.post(f'/api/workspaces/{w}/ask',headers=h,json={'question':'annual leave days'}).json()['supported']

def test_workspace_isolation(client):
    a,w=account(client); b,other=account(client,'bob@example.com'); d=upload(client,a,w).json()['id']
    for suffix in ('documents','stats','history'):
        assert client.get(f'/api/workspaces/{w}/{suffix}',headers=b).status_code==404
    assert upload(client,b,w).status_code==404
    assert client.post(f'/api/workspaces/{w}/ask',headers=b,json={'question':'annual leave'}).status_code==404
    assert client.delete(f'/api/workspaces/{w}/documents/{d}',headers=b).status_code==404
    assert client.delete(f'/api/workspaces/{other}/documents/{d}',headers=b).status_code==404
    assert client.get('/api/workspaces').status_code==401

def test_evaluation(client):
    h,w=account(client); base=Path(__file__).parents[1]/'samples'
    for f in base.glob('*.md'): assert upload(client,h,w,f.name,f.read_bytes()).status_code==201
    result=client.post(f'/api/workspaces/{w}/evaluate',headers=h,json={'cases':json.loads((base/'evaluation.json').read_text()),'k':3})
    assert result.status_code==200
    assert result.json()['results']['hybrid']['hit_at_k']==1
    assert result.json()['results']['hybrid']['mrr']==1

def test_abstention_and_bad_input(client):
    h,w=account(client); upload(client,h,w)
    ans=client.post(f'/api/workspaces/{w}/ask',headers=h,json={'question':'What is Neptune orbital eccentricity?'}).json()
    assert not ans['supported'] and ans['citations']==[]
    assert upload(client,h,w,'image.png',b'bad').status_code==422
    assert upload(client,h,w,'empty.txt',b'').status_code==422
    assert upload(client,h,w,'broken.pdf',b'not pdf').status_code==422

def test_login_logout(client):
    h,w=account(client)
    assert client.post('/api/login',json={'email':'alice@example.com','password':'wrong-password'}).status_code==401
    login=client.post('/api/login',json={'email':'alice@example.com','password':'long-password123'}); assert login.status_code==200
    assert client.post('/api/logout',headers=h).status_code==200
    assert client.get('/api/workspaces',headers=h).status_code==401

def test_pdf_page_provenance(client):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    import io
    writer=PdfWriter(); page=writer.add_blank_page(400,300)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 20 100 Td (The reimbursement limit is 700 rupees.) Tj ET');page[NameObject('/Contents')]=writer._add_object(stream)
    data=io.BytesIO();writer.write(data)
    h,w=account(client); assert upload(client,h,w,'policy.pdf',data.getvalue()).status_code==201
    a=client.post(f'/api/workspaces/{w}/ask',headers=h,json={'question':'reimbursement limit'}).json(); assert '700 rupees' in a['answer'] and a['citations'][0]['page']==1

def test_gemini_invalid_citation(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','fake'); p=rag.Provider()
    monkeypatch.setattr(p,'call',lambda *a:{'candidates':[{'content':{'parts':[{'text':'{"answer":"Claim [99]","supported":true}'}]}}]})
    assert p.answer('q',[{'name':'doc','page':1,'text':'evidence'}])[1:]==(False,[])

def test_static_frontend(client):
    assert client.get('/').status_code==200 and 'Atlas' in client.get('/').text
    assert client.get('/app.js').status_code==200
