"""End-to-end direct channel routing with fake local clients and no external accounts."""
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch
import uuid
import time
from threading import Timer
from playwright.sync_api import sync_playwright,expect
import app
import desktop
import workbuddy

calls=[]
sid=str(uuid.uuid4())

def append(path,*items):
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('a',encoding='utf8') as f:
        for item in items:
            f.write(json.dumps(item)+'\n')


def codex(prompt,cwd,**kwargs):
    assert kwargs['resume'] or Path(cwd).parent.name=='codex-projects'
    assert not calls or kwargs['resume']==sid
    calls.append(prompt)
    answer='CLI reply '+str(len(calls))

    path=app.HOME/'sessions'/('rollout-'+sid+'.jsonl')
    append(path,dict(type='event_msg',payload=dict(type='user_message',message=prompt)))
    if len(calls)==2:
        append(path,dict(type='event_msg',payload=dict(type='agent_message',message='checking the preview')))
        with app.codex_chat.reserve(kwargs['request'],sid):
            app.codex_chat._active[kwargs['request']]=dict(confirmed=True,latest='checking the preview')
            time.sleep(5)
        append(path,dict(type='event_msg',payload=dict(type='agent_message',message='::browser-complete{}')))
    append(path,dict(type='event_msg',payload=dict(type='agent_message',message=answer)))
    return sid,answer


sessions={}
def fake_window(action,**data):
    if action=='send':
        client=data['client']
        if client not in sessions:
            assert not data['session'] and not data['background']
            assert Path(data['folder']).is_dir()
            sessions[client]=str(uuid.uuid4())
        else:
            assert data['session']==sessions[client] and data['background']
        log=desktop.ROOTS[client]/'local'/(sessions[client]+'.jsonl')
        if client=='WorkBuddy AI':
            rid=str(uuid.uuid4())
            info=dict(conversationRequestId=rid)
            def answer(text):
                return dict(type='message',role='assistant',status='completed',providerData=info,
                            content=[dict(type='output_text',text=text)])
            append(log,dict(type='ai-title',aiTitle='new '+client),
                   dict(type='message',role='user',providerData=dict(startsNewUserRequest=True,**info),
                        content=[dict(type='input_text',text='<user_query>'+data['prompt']+'</user_query>')]),
                   answer('progress only'),dict(type='function_call'))
            Timer(4,append,args=(log,answer('reply '+client),
                                dict(type='acp-terminal-state',requestId=rid,stopReason='end_turn'))).start()
            return dict(detail='ok')
        append(log,dict(type='ai-title',aiTitle='new '+client),
            dict(type='message',role='user',providerData=dict(startsNewUserRequest=True),
                 content=[dict(type='input_text',text='<user_query>'+data['prompt']+'</user_query>')]),
            dict(type='message',role='assistant',status='completed',
                 content=[dict(type='output_text',text='reply '+client)]))
    return dict(detail='ok')


with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
    app.DATA=Path(temp)/'data'
    app.HOME=Path(temp)/'home'
    for client in desktop.ROOTS:
        desktop.ROOTS[client]=Path(temp)/client
    browser=pw.chromium.launch(channel='chrome')
    page=browser.new_page()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    dialogs=[]
    page.on('dialog',lambda d:(dialogs.append(d.message),d.accept()))
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with patch.object(app.codex_projects,'ensure',return_value=dict(id='test',name='test')),patch.object(app.codex_chat,'run',codex),patch.object(workbuddy,'control',fake_window):
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.wait_for_selector('#startContext')
        assert page.locator('#platform option[value="ChatGPT"]').count()==0
        page.evaluate("async()=>{t.platform='ChatGPT';await save()}")
        page.reload()
        expect(page.locator('#platform')).to_have_value('Codex CLI')
        for i,name in enumerate(['Codex CLI','Codex CLI','WorkBuddy AI','WorkBuddy','WorkBuddy AI']):
            page.select_option('#platform',name)
            page.fill('#input','Question'+str(i))
            page.click('#send')
            if i==1:
                expect(page.locator('#channelStatus')).to_contain_text('checking the preview',timeout=4800)
            if i==2:
                expect(page.locator('#buddyOpen')).to_be_visible()
                assert page.evaluate("!!t.wbRequest?.session")
                assert not dialogs
                assert page.evaluate("buddySources(t).length")==1
                assert page.locator('#record').is_hidden()
                page.reload()
            expect(page.locator('article')).to_have_count(2*i+2,timeout=15000)
            expect(page.locator('article').last).to_contain_text('CLI reply' if i<2 else 'reply '+name)
            if i==1:
                page.evaluate('pullCodex(t,Object.values(t.codex)[0])')
                expect(page.locator('article')).to_have_count(4)
        assert len(calls)==2 and 'Question0' not in calls[1]
        assert sessions['WorkBuddy AI']!=sessions['WorkBuddy']
        assert page.evaluate('localSources(t).length')==3
        expect(page.locator('article')).to_have_count(10)
        assert not page.get_by_text('progress only',exact=True).count()
        log=desktop.ROOTS['WorkBuddy AI']/'local'/(str(uuid.uuid4())+'.jsonl')
        append(log,dict(type='message',role='user',timestamp=int(time.time()*1000),
                        providerData=dict(startsNewUserRequest=True,conversationRequestId='manual'),
                        content=[dict(type='input_text',text='<user_query>legacy</user_query>')]),
               dict(type='message',role='assistant',status='completed',providerData=dict(conversationRequestId='manual'),
                    content=[dict(type='output_text',text='recovered')]),
               dict(type='acp-terminal-state',requestId='manual',stopReason='end_turn'))
        page.evaluate("""async()=>{
            const a=task('old')
            a.pending=a.platform='WorkBuddy AI'
            p.tasks.push(a)
            await rememberDelivery(a,a.platform,'legacy')
            await select(0,1)
        }""")
        page.reload()
        expect(page.locator('article')).to_have_count(1)
        expect(page.locator('article')).to_contain_text('recovered')
        assert page.evaluate("!t.pending && buddySources(t).length===1")
        assert not errors,errors
    browser.close()
    server.shutdown()
    print('Direct desktop routing PASS')
