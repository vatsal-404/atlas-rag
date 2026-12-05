import hashlib, json, time, sqlite3, os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Header
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import db, rag, retrieval, cache, jobs, rerank, security, limits

@asynccontextmanager
async def lifespan(app):
    limits.validate()
    db.init()
    worker=jobs.start() if os.getenv('ATLAS_WORKER','1')!='0' else None
    try: yield
    finally:
        if worker: worker[0].set(); jobs.wake.set(); worker[1].join(timeout=2)
app=FastAPI(title='Atlas RAG',version='0.6.0',lifespan=lifespan)

class Auth(BaseModel):
    email:str=Field(min_length=5,max_length=254)
    password:str=Field(min_length=10,max_length=128)
class Workspace(BaseModel):
    name:str=Field(min_length=1,max_length=80)
class Membership(BaseModel):
    email:str=Field(min_length=5,max_length=254)
    role:str=Field(pattern='^(editor|viewer)$')
class Question(BaseModel):
    question:str=Field(min_length=3,max_length=2000)
    k:int=Field(default=5,ge=1,le=10)
    strategy:str=Field(default='hybrid',pattern='^(hybrid|lexical|vector|reranked)$')
class EvalCase(BaseModel):
    question:str=Field(min_length=3,max_length=2000)
    expected_document:str=Field(min_length=1,max_length=255)
class Evaluation(BaseModel):
    include_reranked:bool=False
    cases:list[EvalCase]=Field(min_length=1,max_length=20)
    k:int=Field(default=5,ge=1,le=10)

def user(authorization:str=Header(default='')):
    if not authorization.startswith('Bearer '): raise HTTPException(401,'Sign in first.')
    with db.db() as c:
        row=c.execute('SELECT sessions.user_id, users.email FROM sessions JOIN users ON users.id=sessions.user_id WHERE token=? AND expires>?',(db.token_hash(authorization[7:]),int(time.time()))).fetchone()
    if not row: raise HTTPException(401,'Session expired.')
    if limits.protected() and not limits.allowed(row['email']): raise HTTPException(403,'Account is not approved for this deployment.')
    return row['user_id']
def access(c,w,u,allowed=None,lock=False): return security.require(c,w,u,allowed,lock)
def find_sources(c,w,p,question,vector,k,strategy):
    # Fetch candidates under the same workspace authorization as normal retrieval.
    return retrieval.search(c,w,p,question,vector,rerank.CANDIDATE_LIMIT if strategy=='reranked' else k,'hybrid' if strategy=='reranked' else strategy)

def finish_ranking(p,question,sources,k,strategy):
    # Network calls happen after the database connection is released.
    return rerank.rank(p,question,sources,k) if strategy=='reranked' else (sources,'disabled')

def provider_error(): return HTTPException(502,'AI provider failed. Check API key, model availability, quota and network; no partial document was stored.')

@app.get('/api/health')
def health(): return {'status':'ok','database':db.backend(),'mode':rag.Provider().mode,'generation':'gemini' if rag.Provider().key else 'extractive-demo','retrieval_engine':retrieval.engine(rag.Provider()),'cache':'redis-configured' if cache.enabled() else 'disabled','ingestion_worker':os.getenv('ATLAS_WORKER','1')!='0','reranker':rerank.VERSION if rag.Provider().key else 'disabled-local','authorization':'workspace-rbac-v1','audit_log':True,'protected_mode':limits.protected(),'public_registration':not limits.protected(),'usage_limits':limits.protected()}
@app.post('/api/register',status_code=201)
def register(a:Auth):
    if limits.protected(): raise HTTPException(403,'Registration is closed. Contact the administrator.')
    email=a.email.strip().lower()
    if '@' not in email or '.' not in email.split('@')[-1]: raise HTTPException(422,'Enter a valid email.')
    u=db.uid()
    try:
        with db.db() as c:
            c.execute('INSERT INTO users VALUES(?,?,?)',(u,email,db.hash_password(a.password)))
            w=db.uid(); c.execute('INSERT INTO workspaces VALUES(?,?,?)',(w,u,'My knowledge base')); security.audit(c,w,u,'workspace.created',w)
            token=db.session(c,u)
    except db.IntegrityError: raise HTTPException(409,'Account already exists.')
    return {'token':token}
@app.post('/api/login')
def login(a:Auth):
    if limits.protected():
        limits.consume('login-global','global',60,30)
        if not limits.allowed(a.email): raise HTTPException(401,'Invalid credentials.')
        limits.consume('login-account',a.email.strip().lower(),60,5)
    with db.db() as c:
        row=c.execute('SELECT * FROM users WHERE email=?',(a.email.strip().lower(),)).fetchone()
        if not row or not db.check_password(a.password,row['password']): raise HTTPException(401,'Invalid credentials.')
        return {'token':db.session(c,row['id'])}
@app.post('/api/logout')
def logout(authorization:str=Header(default=''),u=Depends(user)):
    with db.db() as c: c.execute('DELETE FROM sessions WHERE token=?',(db.token_hash(authorization[7:]),))
    return {'ok':True}
@app.get('/api/workspaces')
def workspaces(u=Depends(user)):
    with db.db() as c: return [dict(r) for r in c.execute("SELECT w.id,w.name,CASE WHEN w.owner=? THEN 'owner' ELSE m.role END AS role FROM workspaces w LEFT JOIN workspace_members m ON w.id=m.workspace AND m.user_id=? WHERE w.owner=? OR m.user_id=? ORDER BY w.name",(u,u,u,u))]
@app.post('/api/workspaces',status_code=201)
def create_workspace(a:Workspace,u=Depends(user)):
    limits.consume('workspace',u,86400,5)
    w=db.uid()
    with db.db() as c:
        c.execute('INSERT INTO workspaces VALUES(?,?,?)',(w,u,a.name.strip() or 'Untitled')); security.audit(c,w,u,'workspace.created',w)
    return {'id':w,'name':a.name.strip() or 'Untitled','role':'owner'}
@app.get('/api/workspaces/{w}/members')
def members(w:str,u=Depends(user)):
    with db.db() as c:
        access(c,w,u,('owner',))
        return [dict(r) for r in c.execute("SELECT users.id AS user_id,email,'owner' AS role FROM users JOIN workspaces ON users.id=workspaces.owner WHERE workspaces.id=? UNION ALL SELECT users.id AS user_id,email,workspace_members.role FROM users JOIN workspace_members ON users.id=workspace_members.user_id WHERE workspace_members.workspace=? ORDER BY email",(w,w))]
@app.post('/api/workspaces/{w}/members')
def set_member(w:str,a:Membership,u=Depends(user)):
    with db.db() as c:
        access(c,w,u,('owner',),lock=True)
        target=c.execute('SELECT id FROM users WHERE email=?',(a.email.strip().lower(),)).fetchone()
        if not target: raise HTTPException(404,'No registered account with that email.')
        t=target['id']
        if t==u: raise HTTPException(409,'The owner role cannot be changed.')
        old=security.role(c,w,t)
        c.execute('INSERT INTO workspace_members(workspace,user_id,role) VALUES(?,?,?) ON CONFLICT(workspace,user_id) DO UPDATE SET role=excluded.role',(w,t,a.role))
        if old!=a.role: security.audit(c,w,u,'member.role_changed' if old else 'member.added',t,(old or 'none')+' -> '+a.role)
    return {'user_id':t,'role':a.role}
@app.delete('/api/workspaces/{w}/members/{member}')
def remove_member(w:str,member:str,u=Depends(user)):
    with db.db() as c:
        access(c,w,u,('owner',),lock=True)
        if member==u: raise HTTPException(409,'The owner cannot be removed.')
        if not c.execute('DELETE FROM workspace_members WHERE workspace=? AND user_id=?',(w,member)).rowcount: raise HTTPException(404,'Member not found.')
        security.audit(c,w,u,'member.removed',member)
    return {'ok':True}
@app.get('/api/workspaces/{w}/audit')
def audit_log(w:str,u=Depends(user)):
    with db.db() as c:
        access(c,w,u,('owner',))
        return [dict(r) for r in c.execute('SELECT a.id,a.action,a.target,a.detail,a.created,users.email AS actor FROM audit_events a JOIN users ON a.actor=users.id WHERE a.workspace=? ORDER BY a.created DESC,a.id DESC LIMIT 100',(w,))]
@app.get('/api/workspaces/{w}/documents')
def documents(w:str,u=Depends(user)):
    with db.db() as c:
        access(c,w,u)
        return [dict(r) for r in c.execute('SELECT d.id,d.name,d.mode,d.created,COUNT(c.id) AS chunks FROM documents d LEFT JOIN chunks c ON d.id=c.document WHERE d.workspace=? GROUP BY d.id ORDER BY d.created DESC',(w,))]
@app.post('/api/workspaces/{w}/documents',status_code=201)
def upload(w:str,file:UploadFile=File(...),u=Depends(user)):
    with db.db() as c: access(c,w,u,security.WRITE)
    limits.consume('upload',u,86400,5)
    name=Path((file.filename or 'document').replace('\\','/')).name[:255]
    data=file.file.read(10*1024*1024+1)
    if len(data)>10*1024*1024: raise HTTPException(413,'File limit: 10 MB.')
    sha=hashlib.sha256(data).hexdigest(); p=rag.Provider()
    with db.db() as c:
        if c.execute('SELECT 1 FROM documents WHERE workspace=? AND sha=?',(w,sha)).fetchone(): raise HTTPException(409,'This document already exists in this workspace.')
        if c.execute('SELECT COUNT(*) AS count FROM documents WHERE workspace=?',(w,)).fetchone()['count']>=50: raise HTTPException(409,'Workspace limit: 50 documents.')
    try: chunks=rag.extract(name,data)
    except Exception as e: raise HTTPException(422,str(e) if isinstance(e,ValueError) else 'Unable to parse document.')
    try: vectors=p.embed([t for _,t in chunks])
    except HTTPException: raise
    except Exception: raise provider_error()
    doc=db.uid()
    try:
        with db.db() as c:
            access(c,w,u,security.WRITE,lock=True)
            if c.execute('SELECT COUNT(*) AS count FROM documents WHERE workspace=?',(w,)).fetchone()['count']>=50: raise HTTPException(409,'Workspace limit: 50 documents.')
            c.execute('INSERT INTO documents VALUES(?,?,?,?,?,?)',(doc,w,name,sha,p.mode,int(time.time())))
            db.insert_chunks(c,doc,chunks,vectors); security.audit(c,w,u,'document.added',doc)
    except db.IntegrityError: raise HTTPException(409,'Duplicate document.')
    return {'id':doc,'name':name,'chunks':len(chunks),'mode':p.mode}
@app.post('/api/workspaces/{w}/ingestion-jobs',status_code=202)
def enqueue_upload(w:str,file:UploadFile=File(...),u=Depends(user)):
    with db.db() as c: access(c,w,u,security.WRITE)
    limits.consume('upload',u,86400,5)
    name=Path((file.filename or 'document').replace(chr(92),'/')).name[:255]
    if Path(name).suffix.lower() not in ('.pdf','.txt','.md'): raise HTTPException(422,'Use PDF, TXT or Markdown.')
    data=file.file.read(10*1024*1024+1)
    if len(data)>10*1024*1024: raise HTTPException(413,'File limit: 10 MB.')
    if not data: raise HTTPException(422,'Empty document.')
    try: return jobs.enqueue(w,u,name,data)
    except ValueError as e: raise HTTPException(409,str(e))

@app.get('/api/workspaces/{w}/ingestion-jobs')
def list_jobs(w:str,u=Depends(user)):
    with db.db() as c:
        access(c,w,u)
        return [dict(r) for r in c.execute("SELECT id,name,status,attempts,created,updated,error,document_id FROM ingestion_jobs WHERE workspace=? ORDER BY CASE WHEN status IN ('pending','processing') THEN 0 ELSE 1 END,created DESC,id DESC LIMIT 50",(w,))]

@app.delete('/api/workspaces/{w}/documents/{doc}')
def delete(w:str,doc:str,u=Depends(user)):
    with db.db() as c:
        access(c,w,u,security.WRITE,lock=True)
        if not c.execute('DELETE FROM documents WHERE id=? AND workspace=?',(doc,w)).rowcount: raise HTTPException(404,'Document not found.')
        # Remove saved answer text that may have used deleted content.
        c.execute('DELETE FROM history WHERE workspace=?',(w,)); security.audit(c,w,u,'document.deleted',doc)
    return {'ok':True}
@app.post('/api/workspaces/{w}/ask')
def ask(w:str,q:Question,u=Depends(user)):
    limits.consume('ask',u,60,limits.config_int('ATLAS_ASK_PER_MINUTE',6))
    start=time.perf_counter(); p=rag.Provider()
    with db.db() as c:
        access(c,w,u); ready=retrieval.has_chunks(c,w,p.mode); rev=cache.revision(c,w)
    if rev and not ready: raise HTTPException(409,'Documents use a different embedding mode. Delete and re-upload them after changing provider.')
    key=cache.key('answer',u,w,rev,p.mode,p.model,retrieval.engine(p),q.question,q.k,q.strategy,rerank.VERSION if q.strategy=='reranked' else 'baseline')
    result=cache.get(key) if ready else None
    hit=isinstance(result,dict) and result.get('supported') is True and 'citations' in result
    if not hit:
        try:
            vector=cache.embedding(p,w,u,q.question) if ready and q.strategy!='lexical' else [0.0]*(768 if p.key else 256)
        except HTTPException: raise
        except Exception: raise provider_error()
        with db.db() as c:
            access(c,w,u)
            sources=find_sources(c,w,p,q.question,vector,q.k,q.strategy) if ready else []
        sources,rank_status=finish_ranking(p,q.question,sources,q.k,q.strategy)
        try: answer,supported,cited=p.answer(q.question,sources)
        except HTTPException: raise
        except Exception: raise provider_error()
        result={'answer':answer,'supported':supported,'citations':[{'number':i,'document':x['name'],'document_id':x['document_id'],'page':x['page'],'excerpt':x['text'],'rrf_score':x['score']} for i,x in enumerate(sources,1) if i in cited],'retrieved':len(sources),'mode':p.mode,'retrieval_engine':retrieval.engine(p),'rerank_status':rank_status}
    latency=round((time.perf_counter()-start)*1000)
    with db.db() as c:
        access(c,w,u,lock=True)
        if cache.revision(c,w)!=rev: raise HTTPException(409,'Documents changed during your query; please retry.')
        c.execute('INSERT INTO history VALUES(?,?,?,?,?,?,?)',(db.uid(),w,q.question,result['answer'],latency,int(result['supported']),int(time.time())))
        security.audit(c,w,u,'query.executed',detail=q.strategy)
    if not hit and result['supported'] and result.get('rerank_status')!='fallback-rrf': cache.put(key,result,300)
    return dict(result,latency_ms=latency,cache_hit=hit)
@app.get('/api/workspaces/{w}/history')
def history(w:str,u=Depends(user)):
    with db.db() as c:
        access(c,w,u); return [dict(r) for r in c.execute('SELECT question,answer,latency,supported,created FROM history WHERE workspace=? ORDER BY created DESC,id DESC LIMIT 30',(w,))]
@app.get('/api/workspaces/{w}/stats')
def stats(w:str,u=Depends(user)):
    with db.db() as c:
        access(c,w,u)
        d=c.execute('SELECT COUNT(*) AS count FROM documents WHERE workspace=?',(w,)).fetchone()['count']
        ch=c.execute('SELECT COUNT(*) AS count FROM chunks JOIN documents ON chunks.document=documents.id WHERE workspace=?',(w,)).fetchone()['count']
        h=c.execute('SELECT COUNT(*) AS queries,AVG(latency) AS avg_latency,AVG(supported) AS supported_rate FROM history WHERE workspace=?',(w,)).fetchone()
        return {'documents':d,'chunks':ch,'queries':h['queries'],'avg_latency_ms':round(h['avg_latency'] or 0),'supported_rate':round(float(h['supported_rate'] or 0),3)}
@app.post('/api/workspaces/{w}/evaluate')
def evaluate(w:str,e:Evaluation,u=Depends(user)):
    limits.consume('evaluate',u,86400,2)
    p=rag.Provider()
    with db.db() as c: access(c,w,u); ready=retrieval.has_chunks(c,w,p.mode)
    if not ready: raise HTTPException(409,'Upload matching-mode documents before evaluation.')
    try: vectors=p.embed([x.question for x in e.cases],query=True)
    except HTTPException: raise
    except Exception: raise provider_error()
    results={}
    for strategy in ('lexical','vector','hybrid')+ (('reranked',) if e.include_reranked else ()):
        details=[]
        for case,v in zip(e.cases,vectors):
            with db.db() as c:
                access(c,w,u); found=find_sources(c,w,p,case.question,v,e.k,strategy)
            found,rank_status=finish_ranking(p,case.question,found,e.k,strategy)
            rank=next((i for i,r in enumerate(found,1) if r['name']==case.expected_document),None)
            details.append({'question':case.question,'expected':case.expected_document,'rank':rank,'rerank_status':rank_status})
        results[strategy]={'hit_at_k':sum(x['rank'] is not None for x in details)/len(details),'mrr':sum(1/x['rank'] for x in details if x['rank'])/len(details),'cases':details}
    with db.db() as c: access(c,w,u)
    return {'k':e.k,'mode':p.mode,'results':results,'retrieval_engine':retrieval.engine(p)}
app.mount('/',StaticFiles(directory=Path(__file__).parent/'static',html=True),name='frontend')
