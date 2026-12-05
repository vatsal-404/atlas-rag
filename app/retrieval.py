"""Bounded database-side candidate retrieval and reciprocal rank fusion."""
import json
import math
from collections import Counter
from . import db, rag

CANDIDATES = 30
FTS = "to_tsvector('english', coalesce(c.text, ''))"
DENSE_SQL = """
WITH candidates AS MATERIALIZED (
    SELECT c.id, c.page, c.text, d.name, d.id AS document_id,
           c.vector::vector(768) <=> CAST(? AS vector(768)) AS distance
    FROM chunks c JOIN documents d ON c.document=d.id
    WHERE d.workspace=? AND d.mode=? AND vector_dims(c.vector)=768
    ORDER BY distance LIMIT ?
)
SELECT id,page,text,name,document_id,distance FROM candidates
WHERE distance < 0.82 ORDER BY distance, id
"""
LEXICAL_SQL = f"""
SELECT c.id,c.page,c.text,d.name,d.id AS document_id,
       ts_rank_cd({FTS}, websearch_to_tsquery('english', ?)) AS lexical_score
FROM chunks c JOIN documents d ON c.document=d.id
WHERE d.workspace=? AND d.mode=? AND vector_dims(c.vector)=768
  AND {FTS} @@ websearch_to_tsquery('english', ?)
ORDER BY lexical_score DESC,c.id LIMIT ?
"""

def engine(provider):
    return 'postgresql-pgvector-fts' if db.backend() == 'postgresql' and provider.key else 'python-bm25-cosine'

def has_chunks(c, workspace, mode):
    return bool(c.execute('SELECT 1 FROM chunks c JOIN documents d ON c.document=d.id WHERE d.workspace=? AND d.mode=? LIMIT 1', (workspace,mode)).fetchone())

def fuse(rankings, k):
    scores, records = Counter(), {}
    for ranking in rankings:
        seen = set()
        for rank, row in enumerate(ranking, 1):
            chunk = row['id']
            if chunk in seen: continue
            seen.add(chunk)
            records[chunk] = dict(row)
            scores[chunk] += 1/(60+rank)
    return [dict(records[i], score=round(scores[i],6)) for i in sorted(scores, key=lambda i:(-scores[i],i))[:k]]

def search(c, workspace, provider, question, vector, k, strategy):
    if engine(provider) != 'postgresql-pgvector-fts':
        return rag.retrieve(question, db.rows(c,workspace,provider.mode), vector,k,strategy)
    rankings=[]
    if strategy in ('lexical','hybrid'):
        # Quote individual tokens so user punctuation/operators cannot change query semantics.
        terms=list(dict.fromkeys(rag.tokens(question)))[:64]
        query=' OR '.join('"'+word+'"' for word in terms)
        if query:
            rankings.append(list(c.execute(LEXICAL_SQL,(query,workspace,provider.mode,query,CANDIDATES))))
    if strategy in ('vector','hybrid'):
        if len(vector)!=768 or any(not math.isfinite(x) for x in vector) or not any(vector):
            raise ValueError('Expected a finite nonzero 768-dimensional query embedding.')
        # pgvector >=0.8: scan additional candidates when workspace filters exclude rows.
        c.execute("SET LOCAL hnsw.iterative_scan = 'strict_order'")
        rankings.append(list(c.execute(DENSE_SQL,(json.dumps(vector,allow_nan=False),workspace,provider.mode,CANDIDATES))))
    return fuse(rankings,k)
