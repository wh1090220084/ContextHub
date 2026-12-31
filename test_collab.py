"""Isolated browser and API fixtures. No external provider traffic."""
import json, tempfile, threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright, expect
import app

with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    app.DATA=Path(tmp)/'data'
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    b=pw.chromium.launch(channel='chrome')
    page=b.new_page(viewport=dict(width=1440,height=900))
    page.set_default_timeout(5000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    calls=[]
    barrier=threading.Barrier(2,timeout=4)
    class Fake:
        def open(self,req,timeout):
            body=json.loads(req.data)
            model=body['model']
            prompt=body['messages'][0]['content']
            calls.append((model,prompt))
            if len(calls)<=2:
                barrier.wait()
                if model=='b':raise ValueError('temporary failure')
            self.answer='answer-'+model+'-'+str(len(calls))
            return self
        def read(self):
            return json.dumps(dict(choices=[dict(message=dict(content=self.answer))],usage=dict(prompt_tokens=150,completion_tokens=50))).encode()
        def __enter__(self):return self
        def __exit__(self,*args):pass
    click=page.click
    def choose(name):
        page.check('.participant[data-name="'+name+'"] .pick')
    def done():
        page.wait_for_selector('#comparisons .jobState[data-status=done]')
        expect(page.locator('#comparisons .jobState:not([data-status=done])')).to_have_count(0)
    with patch.object(app.urllib.request,'build_opener',side_effect=lambda *a:Fake()):
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.wait_for_selector('#startContext')
        for name,model in [('OpenAI','a'),('Gemini','b')]:
            click('#settings')
            page.select_option('#service',name)
            page.fill('#model',model)
            page.fill('#key','no-storage-test-key')
            click('#ok')
            page.wait_for_selector('dialog',state='hidden')
        page.fill('#input','Which method?')
        click('#advanced summary')
        click('#collab')
        choose('OpenAI API')
        assert page.is_disabled('#goRun')
        choose('Gemini API')
        page.fill('[data-name="OpenAI API"] .inputRate','5')
        page.fill('[data-name="OpenAI API"] .outputRate','10')
        click('#goRun')
        page.wait_for_selector('.jobState[data-status=error]')
        page.wait_for_selector('.jobState[data-status=done]')
        page.get_by_text('重试',exact=True).click()
        done()
        assert len(calls)==3 and calls[-1][0]=='b'
        assert '¥0.00125' in page.inner_text('.studioActions')
        assert page.locator('article').count()==0
        click('#reviewRun')
        choose('OpenAI API')
        click('#goRun')
        done()
        assert 'answer-b' in calls[-1][1] and 'answer-a' not in calls[-1][1]
        click('#mergeRun')
        choose('Gemini API')
        click('#goRun')
        done()
        assert 'answer-b' in calls[-1][1] and 'answer-a' in calls[-1][1]
        page.get_by_text('加入主任务',exact=True).click()
        page.get_by_text('已加入主任务',exact=True).wait_for()
        assert page.locator('article').count()==2
        with page.expect_download() as saved:
            click('#exportRun')
        report=Path(saved.value.path()).read_text('utf8')
        assert 'answer-b-5' in report and 'answer-a' in report
        page.get_by_text('独立分支',exact=True).click()
        page.wait_for_selector('#studio',state='hidden')
        expect(page.locator('.task')).to_have_count(2)
        assert 'answer-b-5' in page.inner_text('section')
        page.reload()
        click('.task[data-j="0"]')
        click('#collab')
        page.wait_for_selector('.jobText')
        assert 'answer-b-5' in page.inner_text('#comparisons')
        click('#newRun')
        page.fill('#sharedQ','manual')
        choose('WorkBuddy')
        choose('ChatGPT Web')
        click('#goRun')
        page.wait_for_selector('.jobState[data-status=manual]')
        page.locator('.resultCard textarea').first.fill('manual answer')
        page.locator('.jobActions').first.get_by_text('收录回答').click()
        page.get_by_text('manual answer',exact=True).wait_for()
        page.get_by_text('跳过',exact=True).click()
        page.wait_for_selector('#mergeRun')
        assert len(calls)==5
        page.evaluate("keys.OpenAI='no-storage-test-key'")
        click('#newRun')
        page.select_option('#preset',index=1)
        assert page.locator('.pick:checked').count()==2
        click('#newRun')
        page.fill('#sharedQ','compare two models')
        choose('OpenAI API')
        click('[data-name="OpenAI API"] .duplicate')
        second=page.locator('[data-name="OpenAI API"] .engine').nth(1)
        second.fill('a')
        assert page.is_disabled('#goRun')
        second.fill('other')
        click('#goRun')
        done()
        assert {m for m,_ in calls[-2:]}=={'a','other'}
        click('#newRun')
        page.select_option('#preset',index=1)
        expect(page.locator('.pick:checked')).to_have_count(2)
        assert page.locator('.participant[data-name="OpenAI API"] .engine').nth(1).input_value()=='other'
        assert 'no-storage-test-key' not in str(app.route('/state',{}))
        assert not errors,errors
    server.shutdown()
    b.close()
    print('PASS concurrent API, retry isolation, review, synthesis, price, fork, history and manual modes')
