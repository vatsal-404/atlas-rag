"""Reproducible small-corpus benchmark for Atlas v0.6; no credentials in output."""
import argparse
import getpass
import json
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
from statistics import median
import time
import httpx

# Fictional policies with overlapping vocabulary, never real corporate data.
CORPUS = {
    'annual-leave.md': 'Annual leave policy. Full-time employees receive 24 days of paid annual leave per calendar year. Requests must be submitted seven calendar days in advance. Up to five unused days carry over. Managers approve leave in the HR portal.',
    'sick-leave.md': 'Sick leave policy. Employees receive 12 days of paid medical leave per calendar year. For absence exceeding two consecutive days, a medical certificate is required. Sick leave does not carry over.',
    'domestic-travel.md': 'Domestic business travel policy. Employees may claim INR 1,500 per day for meals during approved domestic business trips. Written manager approval is required. Expense claims must be filed within fourteen days of returning.',
    'international-travel.md': 'International business travel policy. The maximum meal allowance is USD 65 per day for approved overseas trips. A passport with six months validity is required. International travel must be approved by the finance director.',
    'expense-claims.md': 'Expense reimbursement policy. Receipts are mandatory for expense items above INR 500. Office supply reimbursements require a cost centre. Finance processes approved reimbursements within ten business days.',
    'incident-response.md': 'Information security incident policy. Staff must report suspected security incidents to the security team within one hour of discovery. Preserve relevant evidence and do not investigate compromised devices without authorization.',
    'account-security.md': 'Account and device security policy. Multi-factor authentication is mandatory on company accounts. Passwords must contain at least twelve characters. Company laptops require full-disk encryption.',
    'remote-work.md': 'Remote work policy. Staff may work remotely up to two days per week with manager approval. Company laptops must connect through the corporate VPN when accessing internal systems. Remote work does not consume annual leave.',
}
CASES = [
    ('What is the yearly vacation allowance for staff?', 'annual-leave.md'),
    ('How many unused vacation days can be transferred to the following year?', 'annual-leave.md'),
    ('What paperwork is needed after three consecutive days of illness?', 'sick-leave.md'),
    ('How many paid medical absence days do employees receive?', 'sick-leave.md'),
    ('What is the daily food budget for a work trip within India?', 'domestic-travel.md'),
    ('How soon after returning from a domestic trip must expenses be submitted?', 'domestic-travel.md'),
    ('Who signs off on an overseas business trip?', 'international-travel.md'),
    ('What is the food allowance in dollars when travelling abroad?', 'international-travel.md'),
    ('Above what amount must an expense item have a receipt?', 'expense-claims.md'),
    ('How quickly must a suspected cyber incident be reported?', 'incident-response.md'),
    ('What is the minimum length of a company account password?', 'account-security.md'),
    ('How many days per week can staff work from home?', 'remote-work.md'),
]

def request(client, method, path, expected=200, **kwargs):
    r = client.request(method, path, **kwargs)
    if r.status_code != expected:
        # Do not print headers, tokens, or connection strings.
        raise RuntimeError(f'{method} {path} returned HTTP {r.status_code}; check Atlas logs and Gemini quota.')
    return r.json()

def run(client, email, password, reranked=True, output=Path('.')):
    health = request(client, 'GET', '/api/health')
    token = request(client, 'POST', '/api/login', json={'email':email,'password':password})['token']
    headers = {'Authorization':'Bearer '+token}
    def call(method,path,expected=200,**kw):
        return request(client,method,path,expected,headers=headers,**kw)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    w = call('POST','/api/workspaces',201,json={'name':'Atlas benchmark '+stamp})
    base = '/api/workspaces/'+w['id']
    report = {'timestamp_utc':stamp,'health':health,'workspace':w['name'],'synthetic_documents':len(CORPUS),'case_count':len(CASES),'top_k':3}
    outfile = output / ('atlas_benchmark_'+stamp+'.json')
    def save(): outfile.write_text(json.dumps(report,indent=2),encoding='utf-8')
    save()
    try:
        for name, text in CORPUS.items():
            print('Indexing',name,flush=True)
            call('POST',base+'/documents',201,files={'file':(name,text.encode(),'text/markdown')})
        report['corpus_stats'] = call('GET',base+'/stats')
        print('Evaluating retrieval strategies...',flush=True)
        payload={'cases':[{'question':q,'expected_document':d} for q,d in CASES],'k':3,'include_reranked':reranked}
        result = call('POST',base+'/evaluate',json=payload)
        report['retrieval'] = result
        for name, data in result['results'].items():
            data['hit_at_1']=sum(c['rank']==1 for c in data['cases'])/len(CASES)
            data['rerank_status_counts']=dict(Counter(c['rerank_status'] for c in data['cases']))
            print(f"{name:10} Hit@1={data['hit_at_1']:.1%} Hit@3={data['hit_at_k']:.1%} MRR@3={data['mrr']:.3f} {data['rerank_status_counts']}",flush=True)
        save()
        report['cache_pairs']=[]
        for q,d in [CASES[i] for i in (0,4,10)]:
            pair={'question':q,'expected_document':d,'requests':[]}
            report['cache_pairs'].append(pair)
            for label in ('first','repeat'):
                start=time.perf_counter()
                a=call('POST',base+'/ask',json={'question':q,'k':3,'strategy':'hybrid'})
                row={key:a.get(key) for key in ('answer','supported','cache_hit','latency_ms','rerank_status')}
                row['wall_ms']=round((time.perf_counter()-start)*1000)
                row['cited_documents']=[c['document'] for c in a['citations']]
                row['request']=label
                pair['requests'].append(row)
                print(f"{label}: {row['wall_ms']} ms (client), cache_hit={row['cache_hit']}",flush=True)
                save()
        valid=[p['requests'] for p in report['cache_pairs'] if len(p['requests'])==2 and p['requests'][0]['cache_hit'] is False and p['requests'][1]['cache_hit'] is True]
        report['cache_summary']={'verified_miss_hit_pairs':len(valid),'attempted_pairs':len(report['cache_pairs'])}
        if valid:
            cold=median(p[0]['wall_ms'] for p in valid); warm=median(p[1]['wall_ms'] for p in valid)
            report['cache_summary'].update(median_miss_ms=cold,median_hit_ms=warm,median_latency_reduction_pct=round(100*(cold-warm)/cold,2) if cold else None)
        report['abstention']=[]
        for q in ('What is the company parental leave allowance?', 'Who won the 2022 FIFA World Cup?'):
            a=call('POST',base+'/ask',json={'question':q,'strategy':'hybrid','k':3})
            report['abstention'].append({'question':q,'supported':a['supported'],'answer':a['answer']})
        report['complete']=True
    except Exception as exc:
        report['complete']=False
        report['error_type']=type(exc).__name__
        raise
    finally:
        save()
        try: call('POST','/api/logout')
        except Exception: pass
        print('Report:',outfile,flush=True)
    print('Cache:',json.dumps(report['cache_summary']),flush=True)
    return report

def main():
    p=argparse.ArgumentParser(); p.add_argument('--no-rerank',action='store_true',help='Reduce Gemini calls; omit reranked evaluation.'); args=p.parse_args()
    email=input('Atlas account email: ').strip(); password=getpass.getpass('Atlas account password (hidden): ')
    with httpx.Client(base_url='http://127.0.0.1:8000',timeout=600) as c:
        run(c,email,password,not args.no_rerank)
if __name__=='__main__': main()
