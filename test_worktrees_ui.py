"""Offline user journey from project to reviewed local merge."""
from pathlib import Path
import json
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import sync_playwright,expect

import app
from test_worktrees import setup


def answer(d):
    files=json.loads(d['prompt'].splitlines()[-1])['files']
    return json.dumps(dict(files={name:'print(123)\n' for name in files}))


with tempfile.TemporaryDirectory() as folder,sync_playwright() as pw,patch.object(app,'generate',answer):
    root=setup(Path(folder))
    with app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as hub:
        threading.Thread(target=hub.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(channel='chrome')
        page=browser.new_page(viewport=dict(width=1300,height=850))
        page.set_default_timeout(12000)
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.on('dialog',lambda d:d.accept())
        page.goto(f'http://127.0.0.1:{hub.server_port}/')
        page.wait_for_selector('.task')
        page.evaluate("keys.OpenAI='demo';state.models.OpenAI='test'")
        page.click('#advanced summary')
        page.click('#treesOpen')
        for title,name in [('融合模块','a.py'),('评估脚本','b.py')]:
            if name=='b.py':
                page.click('#wtNew')
            page.fill('#wtTitle',title)
            page.select_option('#wtRoute','OpenAI API')
            page.fill('#wtGoal','添加一行输出')
            page.fill('#wtFiles',name)
            page.click('#wtCreate')
            page.wait_for_selector('#wtOne')
            page.get_by_label('选择 '+title).check()
        page.click('#wtRun')
        expect(page.locator('#wtList')).to_contain_text('待审核',timeout=20000)
        page.click('#wtCompare')
        expect(page.locator('.wtPatch')).to_have_count(2,timeout=15000)
        assert page.locator('.wtAdd').count()>=2
        page.locator('.wtItem button').first.click()
        page.click('#wtPreview')
        page.locator('#wtReview button').click()
        expect(page.locator('#wtList')).to_contain_text('已合并',timeout=16000)
        assert sum((root/n).read_text().strip()=='print(123)' for n in ['a.py','b.py'])==1
        page.click('#wtClose')
        page.click('#activityOpen')
        page.click('#acRuns')
        page.locator('.acRow').filter(has_text='已合并').get_by_text('查看工作区').click()
        expect(page.locator('#wtBody')).to_contain_text('已合并')
        assert not errors,errors
        browser.close()
        hub.shutdown()
print('PASS worktrees UI')
