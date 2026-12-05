"""Workspace authorization and metadata-only audit events."""
import time
from fastapi import HTTPException
from . import db

WRITE = ('owner', 'editor')

def role(c,w,u):
    row=c.execute('SELECT owner FROM workspaces WHERE id=?',(w,)).fetchone()
    if not row: return None
    if row['owner']==u: return 'owner'
    member=c.execute('SELECT role FROM workspace_members WHERE workspace=? AND user_id=?',(w,u)).fetchone()
    return member['role'] if member else None

def require(c,w,u,allowed=None,lock=False):
    if lock and db.backend()=='postgresql':
        c.execute('SELECT id FROM workspaces WHERE id=? FOR UPDATE',(w,))
    if lock and db.backend()=='sqlite':
        # Acquire a write reservation before reading authorization for mutations.
        c.execute('UPDATE workspaces SET name=name WHERE id=?',(w,))
    r=role(c,w,u)
    if not r: raise HTTPException(404,'Workspace not found.')
    if allowed and r not in allowed: raise HTTPException(403,'Your workspace role does not permit this action.')
    return r

def audit(c,w,u,action,target=None,detail=''):
    c.execute('INSERT INTO audit_events(id,workspace,actor,action,target,detail,created) VALUES(?,?,?,?,?,?,?)',(db.uid(),w,u,action,target,detail,int(time.time())))
