"""Offline UI integration with simulated native Qwen responses."""
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright, expect
import app

calls = []
def simulate(data):
    if data['action']=='sessions':
        return dict(messages=[dict(role='user',text='session question'),dict(role='assistant',text='session answer')])
    if data['action'] == 'send':
        calls.append(data)
        if len(calls) == 1:
            return dict(status='unsent', problem='暂无可用模型')
        return dict(status='submitted')
    assert data['tag'] == calls[-1]['tag']
    return dict(text='desktop reply '+str(len(calls)))

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw, patch.object(app.qwen_desktop,'handle',simulate):
    app.DATA = app.HOME = Path(tmp)
    server = app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    browser = pw.chromium.launch(channel='chrome')
    page = browser.new_page()
    page.on('pageerror',lambda e: print('ERROR',e))
    page.set_default_timeout(12000)
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    page.wait_for_selector('#startContext')
    page.select_option('#platform','Qwen 桌面版')
    page.fill('#input','desktop question')
    page.click('#send')
    expect(page.locator('#channelStatus')).to_have_text('暂无可用模型')
    expect(page.locator('#input')).to_have_value('desktop question')
    page.click('#send')
    expect(page.locator('#webRelease')).to_be_enabled()
    expect(page.locator('#webRelease')).to_be_visible()
    page.reload()
    page.get_by_text('desktop reply 2',exact=True).wait_for()
    assert calls[1]['project']==page.evaluate('p.name')
    assert len(calls)==2
    page.click('#transfer')
    page.select_option('#targetPlatform','Qwen 桌面版')
    page.fill('#nextRequest','follow up')
    page.click('#ok')
    page.get_by_text('desktop reply 3',exact=True).wait_for()
    assert len(calls)==3 and calls[2]['previous']==calls[1]['tag']
    assert 'follow up' in calls[2]['prompt'] and 'desktop reply 2' in calls[2]['prompt']
    assert page.evaluate('t.transfers[0].status')=='已收到回复'
    page.click('#qwenNew')
    assert page.evaluate('!t.qwenLast')
    page.click('#import')
    page.locator('#clients').get_by_text('Qwen 桌面版',exact=True).wait_for()
    expect(page.locator('#sessions option')).to_have_count(1)
    page.click('#ok')
    page.get_by_text('session answer',exact=True).wait_for()
    assert page.evaluate("t.platform==='Qwen 桌面版'&&t.messages.length===2")
    browser.close()
    server.shutdown()
    print('Qwen desktop draft, reload, reply and transfer PASS')
