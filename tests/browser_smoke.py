"""Optional browser test: pip install playwright; playwright install chromium.
Routes browser requests through FastAPI TestClient, so no socket is required.
"""
import os,tempfile
from pathlib import Path
from urllib.parse import urlsplit
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from app.main import app

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as temp:
    os.environ['DB_PATH']=str(Path(temp)/'smoke.db'); os.environ.pop('GEMINI_API_KEY',None)
    with TestClient(app) as client, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':960}); errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
        def handle(route):
            req=route.request; url=urlsplit(req.url); path=url.path+('?' + url.query if url.query else '')
            result=client.request(req.method,path,headers=req.headers,content=req.post_data_buffer)
            route.fulfill(status=result.status_code,headers={'content-type':result.headers.get('content-type','text/plain')},body=result.content)
        page.route('https://atlas.test/**',handle)
        page.goto('https://atlas.test/'); page.locator('#auth-toggle').click(); page.locator('#email').fill('demo@example.com'); page.locator('#password').fill('password-demo-123'); page.locator('#auth-submit').click(); page.locator('#app').wait_for(state='visible')
        page.locator('[data-view=documents]').click(); page.locator('#files').set_input_files([str(f) for f in (ROOT/'samples').glob('*.md')]); page.locator('#upload-form button').click(); page.wait_for_function("document.querySelector('#stat-documents').textContent==='3'")
        page.locator('[data-view=chat]').click(); page.locator('#question').fill('How many days of annual leave do employees receive?'); page.locator('#ask-form button').click(); page.wait_for_function("document.querySelector('#answer').textContent.includes('24 days')"); page.locator('.source').first.locator('summary').click()
        if os.getenv('SCREENSHOT_PATH'): page.screenshot(path=os.environ['SCREENSHOT_PATH'],full_page=True)
        page.locator('[data-view=evaluate]').click(); page.locator('#eval-json').fill((ROOT/'samples/evaluation.json').read_text()); page.locator('#eval-form button').click(); page.locator('#eval-results .results').wait_for(); print(page.locator('#eval-results').inner_text()); page.locator('[data-view=history]').click(); page.get_by_text('How many days of annual leave do employees receive?',exact=True).wait_for(); page.locator('#logout').click(); page.locator('#auth').wait_for(state='visible'); assert not errors,errors
        browser.close(); print('Browser smoke test passed: registration, upload, query, citations, evaluation, history, sign-out.')
