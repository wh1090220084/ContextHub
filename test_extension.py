import os, threading, tempfile
from pathlib import Path
import app
os.environ['PLAYWRIGHT_BROWSERS_PATH']=str(app.ROOT/'.testlib/browsers')
from playwright.sync_api import sync_playwright, expect

fixtures={
 'Gemini':'<rich-textarea><div contenteditable="true"></div></rich-textarea><model-response>Gemini answer</model-response>',
 'Qwen':'<textarea placeholder="Ask">draft</textarea><div data-role="assistant">Qwen answer</div>',
 'ChatGPT Web':'<div id="prompt-textarea" contenteditable="true"></div><div data-message-author-role="assistant">ChatGPT Web answer</div>'
}
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    app.DATA=Path(tmp)/'data'
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    ext=Path(tmp)/'extension'
    ext.mkdir()
    for f in Path('extension').iterdir():
        if f.suffix=='.png':
            (ext/f.name).write_bytes(f.read_bytes())
            continue
        (ext/f.name).write_text(f.read_text('utf8').replace('8765',str(server.server_port)),encoding='utf8')
    ctx=pw.chromium.launch_persistent_context(str(Path(tmp)/'profile'),channel='chromium',headless=True,args=[f'--disable-extensions-except={ext}',f'--load-extension={ext}'])
    ctx.set_default_timeout(15000)
    def route(r):
        url=r.request.url
        if url.startswith('http://127.0.0.1:'):return r.continue_()
        for name,html in fixtures.items():
            if name=='Qwen' and url=='https://chat.qwen.ai/c/recover':return r.fulfill(content_type='text/html; charset=utf-8',body=recovery)
            if url==app.SITES[name] or url==app.SITES[name]+'/thread1':
                return r.fulfill(content_type='text/html; charset=utf-8',body=html)
        r.abort()
    ctx.route('**/*',route)
    hub=ctx.pages[0]
    hub.goto(f'http://127.0.0.1:{server.server_port}/')
    hub.wait_for_selector('#startImport')
    assert '已连接' in hub.inner_text('#extension')
    for name in fixtures:
        hub.select_option('#platform',name)
        hub.fill('#input','问题 '+name)
        hub.click('#channelManual')
        with ctx.expect_page() as p:
            hub.click('#autoFill')
        web=p.value
        web.wait_for_selector('#read')
        if name=='Qwen':
            assert web.locator('body textarea').input_value()=='draft'
            web.locator('body textarea').fill('')
            web.click('#fill')
        web.get_by_text('已填入',exact=False).wait_for()
        if name=='Gemini':
            hub.click('#add')
            hub.fill('#name','other')
            hub.fill('#title','another')
            hub.click('#ok')
            hub.wait_for_selector('dialog',state='hidden')
        if name=='Gemini':
            web.locator('model-response').evaluate("e=>e.innerText='new Gemini answer'")
            web.wait_for_selector('#save',timeout=10000)
            assert web.locator('article textarea').input_value()=='new Gemini answer'
        else:
            web.click('#read')
        web.click('#save')
        web.get_by_text('回答已保存到原任务。').wait_for()
        if name=='Gemini':
            assert 'Gemini answer' not in hub.inner_text('section')
            hub.click('button.task[data-i="1"]')
        hub.get_by_text(('new ' if name=='Gemini' else '')+name+' answer',exact=True).wait_for()
        print(name,'PASS')
        web.close()
    hub.reload()
    assert hub.locator('article').count()==6 or hub.wait_for_selector('article:nth-of-type(6)')
    hub.select_option('#platform','Gemini')
    hub.fill('#input','sync first')
    hub.click('#channelManual')
    hub.check('#autoSync')
    with ctx.expect_page() as first:
        hub.click('#autoFill')
    web=first.value
    web.get_by_text('已填入',exact=False).wait_for()
    web.evaluate("""()=>{
        history.pushState({},'', '/app/thread1')
        const first=document.createElement('user-query')
        first.innerText=document.querySelector('[contenteditable]').innerText
        document.body.appendChild(first)
        document.body.insertAdjacentHTML('beforeend','<model-response>synced answer</model-response>')
    }""")
    hub.get_by_text('synced answer',exact=True).wait_for(timeout=14000)
    assert hub.locator('article').count()==8
    web.evaluate("""()=>document.body.insertAdjacentHTML('beforeend','<user-query>follow up</user-query><model-response>second reply</model-response>')""")
    hub.get_by_text('second reply',exact=True).wait_for(timeout=14000)
    assert hub.locator('article').count()==10
    web.evaluate("""()=>{history.pushState({},'', '/app/other');document.body.insertAdjacentHTML('beforeend','<model-response>wrong task</model-response>')}""")
    web.get_by_text('已离开关联会话',exact=False).wait_for()
    web.close()
    hub.reload()
    hub.wait_for_selector('article:nth-of-type(10)')
    hub.click('#record')
    hub.fill('#source','Qwen')
    hub.fill('#reply','external news')
    hub.click('#ok')
    hub.wait_for_selector('dialog',state='hidden')
    hub.fill('#input','resume')
    hub.click('#channelManual')
    hub.wait_for_function("document.querySelector('#mode').textContent.includes('仅补充')")
    delta=hub.input_value('#preview')
    assert 'external news' in delta and 'follow up' not in delta and 'wrong task' not in delta
    with ctx.expect_page() as second:
        hub.click('#autoFill')
    second.value.get_by_text('已填入',exact=False).wait_for()
    assert second.value.url.endswith('/app/thread1')
    print('Auto archive, isolation and resume PASS')
    hub.click('#advanced summary')
    hub.click('#collab')
    hub.fill('#sharedQ','compare me')
    for name in ['Gemini','ChatGPT Web']:
        hub.check('.participant[data-name="'+name+'"] .pick')
    hub.click('#goRun')
    for i,name in [(1,'ChatGPT Web'),(0,'Gemini')]:
        with ctx.expect_page() as dest:
            hub.locator('.resultCard').nth(i).get_by_text('网页填入').click()
        client=dest.value
        client.get_by_text('已填入',exact=False).wait_for()
        client.click('#read')
        client.click('#save')
        hub.locator('.resultCard').nth(i).get_by_text(name+' answer',exact=True).wait_for()
        client.close()
    hub.wait_for_selector('#reviewRun')
    assert hub.locator('article').count()==12
    print('Collaboration routing and late responses PASS')
    hub.click('#exitStudio')
    hub.on('dialog',lambda d:d.accept('https://chat.qwen.ai/c/recover') if d.type=='prompt' else d.accept())
    hub.click('#agents')
    hub.fill('#aGoal','检索资料')
    hub.get_by_text('本地拆分',exact=True).click()
    hub.get_by_text('启动任务',exact=True).click()
    with ctx.expect_page() as dest:
        hub.get_by_text('网页填入并回传',exact=True).click()
    client=dest.value
    client.get_by_text('已填入',exact=False).wait_for()
    client.click('#read')
    client.click('#save')
    expect(hub.locator('#agentAnswer')).to_have_value('Gemini answer')
    hub.bring_to_front()
    hub.reload()
    hub.wait_for_selector('article')
    hub.click('#agents')
    assert hub.input_value('#agentAnswer')=='Gemini answer'
    hub.get_by_text('提交并继续',exact=True).click()
    hub.locator('#agentDesk .pill').filter(has_text="1/1").wait_for(timeout=15000)
    print('Agent extension handoff, staged reply after reload and confirmation PASS')
    hub.click('#agentClose')
    hub.click('#transfer')
    hub.select_option('#targetPlatform','ChatGPT Web')
    hub.fill('#nextRequest','check new workflow')
    hub.check('#transferManual')
    with ctx.expect_page() as dest:
        hub.click('#ok')
    client=dest.value
    client.get_by_text('已填入',exact=False).wait_for()
    assert 'check new workflow' in client.inner_text('#prompt-textarea')
    client.click('#read')
    client.click('#save')
    client.get_by_text('回答已保存到原任务。').wait_for()
    hub.click('#transfer')
    assert '已收到回复' in hub.text_content('#transferHistory')
    print('Transfer center to Chrome and back PASS')
    hub.click('#cancel')
    hub.select_option('#platform','ChatGPT Web')
    hub.fill('#input','direct question')
    fixtures['ChatGPT Web']="""<div id="prompt-textarea" contenteditable="true"></div>
    <button data-testid="send-button" onclick="submitMessage()">Send</button>
    <script>function submitMessage(){
      history.pushState({},'', '/c/thread1')
      const q=document.createElement('div')
      q.dataset.messageAuthorRole='user'
      q.innerText=document.querySelector('#prompt-textarea').innerText
      document.body.append(q)
      document.body.insertAdjacentHTML('beforeend','<div data-message-author-role="assistant">direct result</div>')
    }</script>"""
    hub.bring_to_front()
    active_tab="async()=>(await chrome.tabs.query({active:true,currentWindow:true}))[0].id"
    active=ctx.service_workers[0].evaluate(active_tab)
    with ctx.expect_page() as dest:
        hub.click('#send')
    direct=dest.value
    assert ctx.service_workers[0].evaluate(active_tab)==active
    direct.get_by_text('已点击发送',exact=False).wait_for()
    hub.get_by_text('direct result',exact=True).wait_for(timeout=16000)
    assert hub.get_by_text('direct question',exact=True).count()==1
    assert direct.locator('[data-message-author-role="user"]').count()==1
    expect(hub.locator('#send')).to_be_enabled()
    print('Web direct send and auto archive PASS')
    hub.bring_to_front()
    hub.select_option('#platform','Qwen')
    hub.fill('#input','leave draft intact')
    fixtures['Qwen']+='<button aria-label="发送" onclick="document.title=123">Send</button>'
    with ctx.expect_page() as dest:
        hub.click('#send')
    draft=dest.value
    draft.get_by_text('已有草稿',exact=False).wait_for()
    assert draft.locator('body textarea').input_value()=='draft' and draft.title()!='123'
    hub.click('#webRelease')
    expect(hub.locator('#input')).to_have_value('leave draft intact')
    print('Direct mode preserves draft and recovers request PASS')
    fixtures['Qwen']='''<button onclick="document.querySelector('dialog').showModal()">新建项目</button>
    <dialog role="dialog">项目<input><button onclick="document.querySelector('h1').innerText=document.querySelector('input').value;document.querySelector('dialog').close()">创建</button></dialog>
    <main><h1></h1></main><textarea placeholder="Ask" hidden></textarea>
    <textarea class="message-input-textarea"></textarea>
    <div class="message-input-right-button-send"><button class="send-button" aria-label="发送" onmousedown="this.dataset.ready=1" onclick="if(this.dataset.ready)submitQ()">Send</button></div>
    <script>function submitQ(){
      const el=document.querySelector('.message-input-textarea')
      const user=document.createElement('div')
      user.className='qwen-chat-message-user'
      user.innerText=el.value
      el.value=''
      document.body.append(user)
      document.body.insertAdjacentHTML('beforeend','<div class="qwen-chat-message-assistant"><div class="qwen-markdown">qwen result</div>Copy</div>')
      history.pushState({},'', '/c/qwen1')
    }</script>'''
    hub.fill('#input','qwen question')
    with ctx.expect_page() as dest:
        hub.click('#send')
    hub.get_by_text('qwen result',exact=True).wait_for(timeout=20000)
    assert dest.value.locator('h1').inner_text()==hub.evaluate('p.name')
    assert dest.value.locator('.qwen-chat-message-user').count()==1
    assert hub.get_by_text('qwen question',exact=True).count()==1
    print('Qwen web push and return PASS')
    import html
    expected=hub.evaluate("planContext(p,t,'lost',t.policy).prompt")
    recovery='<div class="user-message">'+html.escape(expected)+'<button>展开</button></div><div class="assistant-message">returned reply</div>'
    hub.evaluate("t.web.Qwen={id:crypto.randomUUID(),active:true,delivery:{question:'lost',confirmed:false}};render()")

    hub.click('#qwenRecover')
    hub.get_by_text('returned reply',exact=True).wait_for(timeout=18000)
    assert hub.get_by_text('lost',exact=True).count()==1
    print('Qwen recover PASS')
    ctx.close()
    server.shutdown()
