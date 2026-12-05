import pytest
from types import SimpleNamespace
from app import retrieval, db

def row(i): return {'id':i,'page':1,'text':'evidence','name':i+'.md','document_id':i}
class Connection:
    def __init__(self): self.calls=[]
    def execute(self,sql,params=()):
        self.calls.append((sql,params))
        if sql==retrieval.LEXICAL_SQL: return [row('a'),row('b')]
        if sql==retrieval.DENSE_SQL: return [row('b'),row('c')]
        return []

@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(db,'backend',lambda:'postgresql')
    return SimpleNamespace(key='fake',mode='gemini-embedding-001')

def test_hybrid_bounded_and_scoped(provider):
    c=Connection(); result=retrieval.search(c,'workspace',provider,'annual leave',[1.0]*768,2,'hybrid')
    assert [r['id'] for r in result]==['b','a']
    assert c.calls[0][1][1:3]==('workspace',provider.mode)
    assert c.calls[2][1][1:3]==('workspace',provider.mode)
    assert c.calls[2][1][-1]==30
    assert 'vector_dims(c.vector)=768' in c.calls[2][0]
    assert 'ORDER BY distance LIMIT' in c.calls[2][0]
    assert 'strict_order' in c.calls[1][0]

def test_lexical_does_not_require_vector(provider):
    c=Connection(); assert len(retrieval.search(c,'w',provider,'leave',[],5,'lexical'))==2
    assert len(c.calls)==1 and c.calls[0][0]==retrieval.LEXICAL_SQL

def test_vector_only(provider):
    c=Connection(); assert [r['id'] for r in retrieval.search(c,'w',provider,'leave',[1.0]*768,5,'vector')]==['b','c']
    assert all(sql!=retrieval.LEXICAL_SQL for sql,_ in c.calls)

@pytest.mark.parametrize('vector', [[1.0]*256,[0.0]*768,[float('nan')]*768])
def test_reject_invalid_vector(provider,vector):
    with pytest.raises(ValueError): retrieval.search(Connection(),'w',provider,'leave',vector,5,'vector')

def test_no_keyword_query(provider):
    c=Connection(); assert retrieval.search(c,'w',provider,'the and',[],5,'lexical')==[]
    assert not c.calls
