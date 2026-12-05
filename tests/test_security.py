from tests.test_cache_jobs import client, fake, queue, listing
from tests.test_app import account, upload
from app import jobs, db

def grant(c,h,w,email,role):
    return c.post(f'/api/workspaces/{w}/members',headers=h,json={'email':email,'role':role})

def test_viewer_permissions_and_revocation(client,fake):
    owner,w=account(client); viewer,other=account(client,'viewer@example.com')
    doc=upload(client,owner,w).json()['id']; root=f'/api/workspaces/{w}'
    assert client.get(root+'/documents',headers=viewer).status_code==404
    r=grant(client,owner,w,'viewer@example.com','viewer'); assert r.status_code==200
    member=r.json()['user_id']; assert any(x['id']==w and x['role']=='viewer' for x in client.get('/api/workspaces',headers=viewer).json())
    for suffix in ('documents','history','stats','ingestion-jobs'):
        assert client.get(root+'/'+suffix,headers=viewer).status_code==200
    for suffix in ('members','audit'):
        assert client.get(root+'/'+suffix,headers=viewer).status_code==403
    assert upload(client,viewer,w).status_code==403
    assert queue(client,viewer,w).status_code==403
    assert client.delete(root+'/documents/'+doc,headers=viewer).status_code==403
    q={'question':'How many days of annual leave?'}
    assert client.post(root+'/ask',headers=viewer,json=q).json()['supported']
    assert client.post(root+'/ask',headers=viewer,json=q).json()['cache_hit']
    assert client.delete(root+'/members/'+member,headers=owner).status_code==200
    assert client.post(root+'/ask',headers=viewer,json=q).status_code==404
    assert not any(x['id']==w for x in client.get('/api/workspaces',headers=viewer).json())

def test_editor_and_audit(client):
    owner,w=account(client); editor,_=account(client,'editor@example.com'); root=f'/api/workspaces/{w}'
    assert grant(client,owner,w,'editor@example.com','editor').status_code==200
    assert grant(client,editor,w,'alice@example.com','viewer').status_code==403
    assert grant(client,owner,w,'alice@example.com','viewer').status_code==409
    assert grant(client,owner,w,'editor@example.com','owner').status_code==422
    doc=upload(client,editor,w).json()['id']; assert client.delete(root+'/documents/'+doc,headers=editor).status_code==200
    assert queue(client,editor,w).status_code==202; assert jobs.run_once()
    assert listing(client,editor,w)[0]['status']=='completed'
    events=client.get(root+'/audit',headers=owner).json()
    assert {'workspace.created','member.added','document.added','document.deleted','ingestion.queued','ingestion.completed'} <= {e['action'] for e in events}
    assert all('password' not in e and 'question' not in e for e in events)

def test_downgrade_pending_job(client):
    owner,w=account(client); editor,_=account(client,'editor@example.com')
    assert grant(client,owner,w,'editor@example.com','editor').status_code==200
    j=queue(client,editor,w).json()['id']
    assert grant(client,owner,w,'editor@example.com','viewer').status_code==200
    assert jobs.run_once(); assert listing(client,owner,w)[0]['status']=='failed'
    with db.db() as c:
        assert c.execute('SELECT payload FROM ingestion_jobs WHERE id=?',(j,)).fetchone()['payload'] is None
        assert c.execute('SELECT COUNT(*) AS n FROM documents WHERE workspace=?',(w,)).fetchone()['n']==0
    assert upload(client,editor,w).status_code==403
    assert 'member.role_changed' in {e['action'] for e in client.get(f'/api/workspaces/{w}/audit',headers=owner).json()}

def test_owner_and_other_workspace(client):
    h,w=account(client); b,other=account(client,'bob@example.com')
    assert grant(client,b,w,'bob@example.com','editor').status_code==404
    assert client.get(f'/api/workspaces/{w}/audit',headers=b).status_code==404
    owner=client.get(f'/api/workspaces/{w}/members',headers=h).json()[0]['user_id']
    assert client.delete(f'/api/workspaces/{w}/members/{owner}',headers=h).status_code==409
    assert grant(client,h,w,'unregistered@example.com','viewer').status_code==404
