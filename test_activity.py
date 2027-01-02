"""Cross-project activity with local fixtures only."""
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
import agents
import app


def project(name,owner,title):
    return dict(name=name,kbId=owner,memory='',files=[],tasks=[
        dict(name=title,uid='task',status='进行中',notes='',platform='Gemini',messages=[])])


with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    app.DATA=Path(folder)
    a=project('红外融合','a','复核 WFUSE 表格')
    b=project('mdnice','b','实现本地版 Markdown 编辑器')
    a['tasks'][0]['web']={'Gemini':dict(url='https://gemini.google.com/app/demo',active=False,id='web1')}
    b['tasks'][0]['codex']={'local':dict(name='示例会话',id='local',cwd='D:/demo',active=False)}
    b['tasks'][0]['deliveries']=[dict(name='Codex CLI',id='d1',kind='CLI',state='unknown',events=[dict(at=agents.now(),state='unknown')])]
    app.route('/save',dict(rev=0,state=dict(i=0,j=0,models={},projects=[a,b])))
    assert not app.route('/activity',{})
    steps=agents.graph([dict(route='Gemini',agent='研究员',role='复核',instruction='查证'),
                        dict(route='OpenAI API',model='demo',agent='审核员',role='核对',instruction='复核',deps=[])])
    for ident,owner,status,goal in [('first','a','running','检查实验指标'),('next','b','stopped','检查编辑器主题')]:
        agents.save(app.DATA,dict(id=ident,owner=owner,task='task',goal=goal,base='private',steps=steps,
                                  started=agents.now(),cursor=0,status=status))
    summary=app.route('/activity',{})
    assert len(summary)==2 and 'private' not in str(summary)
    assert next(r for r in summary if r['id']=='first')['status']=='paused'
    with app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(channel='chrome')
        page=browser.new_page(viewport=dict(width=1350,height=850))
        page.set_default_timeout(4000)
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.wait_for_selector('.task')
        page.fill('#input','保留草稿')
        page.locator('#advanced summary').click()
        page.click('#activityOpen')
        rows=page.locator('.acRow')
        expect(rows).to_have_count(2)
        page.fill('#acQuery','D:/demo')
        expect(rows).to_have_count(1)
        page.get_by_role('button',name='同步管理',exact=True).last.click()
        expect(page.locator('#sources')).to_contain_text('示例会话')
        page.click('#ok')
        page.click('#activityOpen')
        page.click('#acRuns')
        expect(rows).to_have_count(3)
        page.select_option('#acPlatform',label='OpenAI API')
        expect(rows).to_have_count(2)
        page.select_option('#acPlatform','')
        agents.ACTIVE.add('first')
        expect(page.locator('#acRows .running')).to_have_count(1,timeout=8000)
        agents.ACTIVE.remove('first')
        page.click('#acRefresh')
        expect(page.locator('#acRows .running')).to_have_count(0)
        page.click('[data-filter=issue]')
        expect(rows).to_have_count(2)
        page.select_option('#acProject','1')
        expect(rows).to_have_count(1)
        rows.locator('[data-detail]').click()
        expect(page.locator('#fields')).to_contain_text('d1')
        page.click('#ok')
        page.click('#activityOpen')
        page.click('#acRuns')
        page.select_option('#acPlatform',label='Gemini')
        expect(rows).to_have_count(2)
        rows.filter(has_text='检查实验指标').locator('[data-detail]').click()
        expect(page.locator('#agentMain')).to_contain_text('检查实验指标')
        page.click('#agentClose')
        expect(page.locator('#input')).to_have_value('保留草稿')
        assert not errors,errors
        browser.close()
        server.shutdown()
print('PASS cross-project filters, identity, delivery, sync and execution details, draft preservation')
