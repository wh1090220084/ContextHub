"""Run real subprocess MCP exchanges and exercise the workbench with fake data."""
import base64
import json
from pathlib import Path
import tempfile
import threading
from playwright.sync_api import sync_playwright,expect
import app
import hub_tools as hub

FIXTURE='''
import json,sys
for line in sys.stdin:
    req=json.loads(line)
    if "id" not in req:continue
    params=req.get("params",{})
    if req["method"]=="initialize":
        result=dict(protocolVersion=params["protocolVersion"],capabilities={"tools":{}})
    elif req["method"]=="tools/list":
        if "cursor" not in params:result=dict(tools=[],nextCursor="next")
        else:result=dict(tools=[dict(name="echo",description="<img src=x>",inputSchema={"type":"object","required":["value"]})])
    else:
        result=dict(content=[dict(type="text",text="received "+params["arguments"]["value"])])
    print(json.dumps(dict(jsonrpc="2.0",id=req["id"],result=result)),flush=True)
'''

def rejected(action):
    try:action()
    except ValueError:return
    raise AssertionError("missing denial")


with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    app.DATA=tmp/'data'
    entry=tmp/'demo.py'
    entry.write_text(FIXTURE,encoding="utf8")
    skill=tmp/'skills'/'sample'
    skill.mkdir(parents=True)
    (skill/'SKILL.md').write_text('Use evidence for every finding.',encoding="utf8")
    hub.SKILL_ROOTS=[skill.parent]
    def project(k):
        return dict(name=k,kbId=k,memory=k+' memory',files=[],tasks=[dict(name='test',platform='Gemini',messages=[],notes='',status='active')])
    app.route('/save',dict(rev=0,state=dict(models={},i=0,j=0,projects=[project('alpha'),project('beta')])))
    def call(action,owner='alpha',**more):
        return app.route('/tools',dict(owner=owner,action=action,**more))
    call('register',name='fixture',path=str(entry),args=[])
    server=call('list')[1]['id']
    assert len(call('list',owner='beta'))==1
    rejected(lambda:call('discover',server=server))
    assert call('discover',server=server,confirmed=True)==1
    test=dict(task='demo',server=server,tool='echo',args=dict(value='🙂'),confirmed=True)
    rejected(lambda:call('call',**test))
    call('grant',server=server,tool='echo',enabled=True)
    rejected(lambda:call('call',owner='beta',**test))
    rejected(lambda:call('call',**dict(test,confirmed=False)))
    assert not call('call',**dict(test,args={}))['ok']
    assert call('call',**test)['result']=='received 🙂'
    assert not call('history',owner='beta')
    call('discover',server=server,confirmed=True)
    rejected(lambda:call('call',**test))
    call('remove',server=server)
    doc=dict(name='demo.txt',content=base64.b64encode(b'the integration fixture').decode())
    app.route('/knowledge',dict(action='ingest',owner='alpha',**doc))
    call('grant',server='local',tool='knowledge_search',enabled=True)
    data=call('call',server='local',tool='knowledge_search',task='demo',args=dict(query='integration'),confirmed=True)
    assert 'integration fixture' in data['result'],data
    print("PASS real MCP initialization, pagination, validation, grant isolation, revocation and knowledge")
    http=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    pw=sync_playwright().start()
    b=pw.chromium.launch(channel='chrome')
    page=b.new_page()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('dialog',lambda d:d.accept())
    page.set_default_timeout(7000)
    page.goto(f'http://127.0.0.1:{http.server_port}/')
    page.wait_for_selector('#startImport')
    click=page.click
    choose=lambda s:page.get_by_text(s,exact=True).click()
    click('#advanced summary')
    click('#toolbox')
    stats=page.locator('.toolCard').filter(has_text='text_stats')
    stats.get_by_text('授权本项目').click()
    stats.get_by_text('配置调用').click()
    choose('加入工作流')
    click('#toolTabs button:first-child')
    stats.get_by_text('配置调用').click()
    page.fill('#toolArgs','{"text":"{{previous}}"}')
    choose('加入工作流')
    page.fill('#flowName','stats twice')
    choose('保存到项目')
    page.get_by_text('stats twice',exact=True).wait_for()
    choose('执行工作流')
    expect(page.locator('.attachTool')).to_have_count(2)
    page.locator('.attachTool').first.click()
    choose('Skills')
    click('#availableSkills .hit')
    choose('应用技能')
    expect(page.locator('#toolsBody .toolCard')).to_have_count(2)
    click('#ok')
    page.fill('#input','review')
    click('#channelManual')
    prompt=page.input_value('#preview')
    assert 'Use evidence' in prompt and 'characters' in prompt
    click('#cancel')
    click('#collab')
    for name in ['Gemini','Qwen']:page.check('.participant[data-name="'+name+'"] .pick')
    assert len(page.locator('#payloads pre').all_text_contents())==2
    for text in page.locator('#payloads pre').all_text_contents():assert 'Use evidence' in text and 'characters' in text
    click('#exitStudio')
    click('#toolbox')
    stats.get_by_text('共享工具定义').click()
    stats.get_by_text('取消共享定义').wait_for()
    click('#ok')
    click('#record')
    page.fill('#reply',json.dumps({'hub_tool':'T1','arguments':{'text':'review demo'}}))
    click('#ok')
    click('.inspectProposal')
    assert json.loads(page.input_value('#toolArgs'))=={'text':'review demo'}
    choose('预览并执行')
    page.wait_for_selector('.attachTool')
    choose('返回工具')
    stats.get_by_text('撤销授权').click()
    stats.get_by_text('授权本项目').wait_for()
    click('#ok')
    expect(page.locator('.inspectProposal')).to_have_count(0)
    print('PASS model proposal preview, execution and removal after revocation')
    page.reload()
    page.wait_for_selector('#toolChips button')
    click('#toolbox')
    choose('工作流')
    choose('载入')
    page.wait_for_selector('#flowName')
    choose('执行记录')
    assert page.locator('#toolsBody img').count()==0
    click('#ok')
    click('.task[data-i="1"]')
    expect(page.locator('#toolChips button')).to_have_count(0)
    click('#toolbox')
    expect(stats.get_by_text('授权本项目')).to_be_visible()
    assert not errors,errors
    print('PASS two-step workflow, shared output, skill selection, model previews, persistence and isolation')
    b.close()
    pw.stop()
    http.shutdown()
