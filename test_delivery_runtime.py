"""Offline delivery ledger and UI tests. Never uses an external client or account."""
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect
import app


def race(path, payload):
    def submit(_):
        try:
            app.route(path, payload)
            return True
        except ValueError as e:
            assert '已登记' in str(e)
            return False
    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(submit, range(8))) == 1
    assert not submit(None)


with tempfile.TemporaryDirectory() as tmp:
    app.DATA = Path(tmp)
    with patch.object(app, 'generate', return_value='ok') as generate, \
            patch.object(app.qwen_desktop, 'handle', return_value={}) as qwen:
        for path in ['/generate','/qwen','/delivery-claim']:
            race(path, dict(deliveryId=str(uuid.uuid4()), action='send'))
        assert generate.call_count == qwen.call_count == 1
    with app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as server, \
            patch.object(app,'generate', side_effect=['reply',ValueError('offline')]) as generate, \
            sync_playwright() as pw:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(channel='chrome')
        page=browser.new_page(viewport=dict(width=1480,height=900))
        page.set_default_timeout(5000)
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.wait_for_selector('.task')
        page.evaluate("""()=>{
            window.events=[]
            document.addEventListener('hub:run',e=>events.push(e.detail.state))
            keys.OpenAI='synthetic-only'
            state.models.OpenAI='demo'
        }""")
        page.select_option('#platform','OpenAI API')
        page.fill('#input','hello')
        page.click('#send')
        history=page.locator('#deliveryHistory')
        expect(history).to_contain_text('已收到回复')
        assert page.evaluate('window.events')==['sending','done']
        assert not page.evaluate("deliveryRuntime.mark(t,t.deliveries[0].id,'waiting')")
        page.click('#deliveryHistory')
        expect(page.locator('#fields')).to_contain_text('正在发送')
        page.click('#ok')
        page.fill('#input','timeout')
        page.click('#send')
        expect(history).to_contain_text('送达待核对')
        page.evaluate('queue')
        page.reload()
        expect(history).to_contain_text('送达待核对')
        assert 'synthetic-only' not in page.evaluate('JSON.stringify(state)')
        assert generate.call_count==2 and not errors,errors
        browser.close()
        server.shutdown()
print('PASS concurrent claims, channel routing, terminal states, offline failure and reload')
