"""Opt-in protected deployment: durable, atomic fixed-window request budgets."""
import hashlib
import os
import time
from fastapi import HTTPException
from . import db


def protected():
    return os.getenv('ATLAS_PROTECTED_MODE', '0') == '1'


def allowed(email):
    return email.strip().lower() in {s.strip().lower() for s in os.getenv('ATLAS_ALLOWED_EMAILS','').split(',') if s.strip()}


def config_int(name, default):
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(name + ' must be positive')
    return value


def validate():
    if os.getenv('RENDER') and os.getenv('GEMINI_API_KEY','').strip() and not protected():
        raise RuntimeError('Enable ATLAS_PROTECTED_MODE before using Gemini on Render.')
    if protected():
        if not os.getenv('DATABASE_URL','').strip():
            raise RuntimeError('Protected mode requires persistent PostgreSQL storage.')
        if not any(s.strip() for s in os.getenv('ATLAS_ALLOWED_EMAILS','').split(',')):
            raise RuntimeError('Set ATLAS_ALLOWED_EMAILS before enabling protected mode.')
        config_int('ATLAS_AI_DAILY_UNITS', 300)
        config_int('ATLAS_ASK_PER_MINUTE', 6)


def consume(scope, subject, period, limit, cost=1):
    if not protected(): return
    if cost < 1 or cost > limit:
        raise HTTPException(429, 'Usage budget exceeded. Try again later.')
    now = int(time.time()); window = now // period
    key = hashlib.sha256(subject.encode()).hexdigest()
    try:
        with db.db() as c:
            # Atomic across requests and replicas; a failed reservation never calls the AI provider.
            c.execute('DELETE FROM usage_limits WHERE expires<=?', (now,))
            row = c.execute('INSERT INTO usage_limits(scope,subject,window_id,used,expires) VALUES(?,?,?,?,?) ON CONFLICT(scope,subject,window_id) DO UPDATE SET used=usage_limits.used+excluded.used WHERE usage_limits.used+excluded.used<=? RETURNING used', (scope,key,window,cost,(window+1)*period,limit)).fetchone()
    except Exception:
        raise HTTPException(503, 'Usage protection temporarily unavailable.') from None
    if not row:
        raise HTTPException(429, 'Usage budget exceeded. Try again later.', headers={'Retry-After':str((window+1)*period-now)})


def ai_budget(method, payload):
    # Count embedding inputs individually; count each generation or reranking call once.
    cost = len(payload.get('requests', [])) if method == 'batchEmbedContents' else 1
    consume('ai-daily','global',86400,config_int('ATLAS_AI_DAILY_UNITS',300),max(1,cost))
