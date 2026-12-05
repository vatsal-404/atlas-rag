"""Durable PostgreSQL (or SQLite demo) job queue, with a leased in-process worker."""
import hashlib, logging, time, threading
from . import db, rag, security
from fastapi import HTTPException

LEASE=1200
MAX_ATTEMPTS=3
wake=threading.Event()
log=logging.getLogger('uvicorn.error')

def enqueue(w,u,name,data):
    sha=hashlib.sha256(data).hexdigest(); mode=rag.Provider().mode; j=db.uid(); now=int(time.time())
    with db.db() as c:
        security.require(c,w,u,security.WRITE,lock=True)
        if c.execute('SELECT 1 FROM documents WHERE workspace=? AND sha=?',(w,sha)).fetchone(): raise ValueError('This document already exists.')
        if c.execute("SELECT 1 FROM ingestion_jobs WHERE workspace=? AND sha=? AND status IN ('pending','processing')",(w,sha)).fetchone(): raise ValueError('This document is already queued.')
        n=c.execute('SELECT COUNT(*) AS n FROM documents WHERE workspace=?',(w,)).fetchone()['n']
        active=c.execute("SELECT COUNT(*) AS n FROM ingestion_jobs WHERE workspace=? AND status IN ('pending','processing')",(w,)).fetchone()['n']
        if n+active>=50 or active>=10: raise ValueError('Workspace or pending-job limit reached.')
        c.execute('INSERT INTO ingestion_jobs(id,workspace,owner,name,sha,mode,payload,status,attempts,available,lease_until,lease_token,created,updated,error,document_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(j,w,u,name,sha,mode,data,'pending',0,now,0,'',now,now,'',None))
        security.audit(c,w,u,'ingestion.queued',j)
    wake.set()
    return {'id':j,'name':name,'status':'pending'}

def claim():
    now=int(time.time()); token=db.uid()
    with db.db() as c:
        c.execute("UPDATE ingestion_jobs SET status='failed',error='Processing lease expired after maximum attempts.',payload=NULL,updated=? WHERE status='processing' AND lease_until<=? AND attempts>=?",(now,now,MAX_ATTEMPTS))
        sql="SELECT id FROM ingestion_jobs WHERE attempts<? AND ((status='pending' AND available<=?) OR (status='processing' AND lease_until<=?)) ORDER BY created,id LIMIT 1"
        if db.backend()=='postgresql': sql+=' FOR UPDATE SKIP LOCKED'
        row=c.execute(sql,(MAX_ATTEMPTS,now,now)).fetchone()
        if not row: return None
        j=row['id']
        n=c.execute("UPDATE ingestion_jobs SET status='processing',attempts=attempts+1,lease_until=?,lease_token=?,updated=? WHERE id=? AND ((status='pending' AND available<=?) OR (status='processing' AND lease_until<=?))",(now+LEASE,token,now,j,now,now)).rowcount
        if not n: return None
        return dict(c.execute('SELECT * FROM ingestion_jobs WHERE id=?',(j,)).fetchone())

def fail(job,message,retry):
    now=int(time.time()); pending=retry and job['attempts']<MAX_ATTEMPTS
    with db.db() as c:
        c.execute("UPDATE ingestion_jobs SET status=?,error=?,available=?,updated=?,payload=CASE WHEN ?=1 THEN payload ELSE NULL END WHERE id=? AND status='processing' AND lease_token=?",('pending' if pending else 'failed',message,now+5*2**(job['attempts']-1),now,int(pending),job['id'],job['lease_token']))

def process(job):
    with db.db() as c: permitted=security.role(c,job['workspace'],job['owner']) in security.WRITE
    if not permitted:
        fail(job,'Upload permission was revoked.',False); return
    p=rag.Provider()
    if p.mode!=job['mode']:
        fail(job,'Embedding configuration changed; upload again.',False); return
    try: chunks=rag.extract(job['name'],bytes(job['payload']))
    except Exception: fail(job,'Unable to extract document text. Check format and OCR.',False); return
    try: vectors=p.embed([t for _,t in chunks])
    except HTTPException as e: fail(job,'AI usage budget exhausted or protection unavailable; upload again later.',False); return
    except Exception: fail(job,'AI provider failed; check quota, key and model.',True); return
    try:
        with db.db() as c:
            security.require(c,job['workspace'],job['owner'],security.WRITE,lock=True)
            # Claim guard and document commit happen in the same transaction.
            if not c.execute("UPDATE ingestion_jobs SET updated=? WHERE id=? AND status='processing' AND lease_token=?",(int(time.time()),job['id'],job['lease_token'])).rowcount: return
            existing=c.execute('SELECT id,mode FROM documents WHERE workspace=? AND sha=?',(job['workspace'],job['sha'])).fetchone()
            if existing:
                if existing['mode']!=p.mode: raise ValueError('Document exists in a different mode.')
                doc=existing['id']
            else:
                if c.execute('SELECT COUNT(*) AS n FROM documents WHERE workspace=?',(job['workspace'],)).fetchone()['n']>=50: raise ValueError('Workspace document limit reached.')
                doc=db.uid(); c.execute('INSERT INTO documents VALUES(?,?,?,?,?,?)',(doc,job['workspace'],job['name'],job['sha'],p.mode,int(time.time())))
                db.insert_chunks(c,doc,chunks,vectors)
            c.execute("UPDATE ingestion_jobs SET status='completed',payload=NULL,error='',document_id=?,updated=? WHERE id=? AND lease_token=?",(doc,int(time.time()),job['id'],job['lease_token']))
            security.audit(c,job['workspace'],job['owner'],'ingestion.completed',job['id'],doc)
    except HTTPException: fail(job,'Upload permission was revoked.',False)
    except ValueError: fail(job,'Duplicate mode or workspace limit conflict.',False)
    except Exception: fail(job,'Temporary database processing failure.',True)

def run_once():
    job=claim()
    if job: process(job)
    return bool(job)

def next_delay():
    with db.db() as c:
        row=c.execute("SELECT MIN(CASE WHEN status='pending' THEN available ELSE lease_until END) AS due FROM ingestion_jobs WHERE status IN ('pending','processing')").fetchone()
    return max(1,row['due']-int(time.time())) if row['due'] is not None else None

def worker(stop):
    while not stop.is_set():
        try:
            wake.clear()
            if not run_once():
                delay=next_delay()
                if not stop.is_set(): wake.wait(delay)
        except Exception:
            log.warning('Atlas ingestion worker: temporary queue failure')
            stop.wait(5)

def start():
    stop=threading.Event(); wake.set()
    t=threading.Thread(target=worker,args=(stop,),daemon=True,name='atlas-ingestion'); t.start()
    return stop,t
