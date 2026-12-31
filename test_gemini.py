"""Offline Chromium integration with the shipping extension and local ContextHub."""
import os
import tempfile
import threading
from pathlib import Path

import app
os.environ['PLAYWRIGHT_BROWSERS_PATH']=str(app.ROOT/'.testlib/browsers')
from playwright.sync_api import sync_playwright, expect

page_html="""<main>
<div contenteditable="true" aria-label="问问 Gemini" id="edit"></div>
<button aria-label="发送消息" id="submit">Send</button>
<script>
window.sends=0
const edit=document.querySelector('#edit')
edit.addEventListener('paste', async event=>{
 event.preventDefault()
 const file=event.clipboardData.files[0]
 window.fileText=await file.text()
 const remove=document.createElement('button')
 remove.ariaLabel='移除“'+file.name+'”'
 document.body.append(remove)
 const progress=document.createElement('progress')
 document.body.append(progress)
 setTimeout(()=>progress.remove(),1800)
})
document.querySelector('#submit').onclick=()=>{
 window.sends++
 window.premature=!!document.querySelector('progress')
 history.pushState({},'', '/app/result'+(window.fileText?'long':'short'))
 const user=document.createElement('section')
 user.innerText=edit.innerText
 edit.innerText=''
 user.insertAdjacentHTML('beforeend','<button aria-label="复制提示"></button>')
 document.body.append(user)
 document.body.insertAdjacentHTML('beforeend','<section aria-label="Gemini"><p>partial</p><button aria-label="停止回答"></button></section>')
 setTimeout(()=>{
  document.querySelector('section[aria-label]').innerHTML='<p>finished</p><h3>如需继续推进该项目，可选择以下方向：</h3><button>suggestion</button><button aria-label="复制回答"></button>'
 },4100)
}
</script></main>"""

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    app.DATA=Path(tmp)/'data'
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    ext=Path(tmp)/'extension'
    ext.mkdir()
    for f in Path('extension').iterdir():
        if f.is_file():
            raw=f.read_bytes()
            if f.suffix=='.js':
                raw=raw.replace(b'8765',str(server.server_port).encode())
            (ext/f.name).write_bytes(raw)
    ctx=pw.chromium.launch_persistent_context(str(Path(tmp)/'profile'),channel='chromium',headless=True,
        args=[f'--disable-extensions-except={ext}',f'--load-extension={ext}'])
    def route(r):
        if r.request.url.startswith('http://127.0.0.1:'):
            return r.continue_()
        if r.request.url==app.SITES['Gemini']:
            return r.fulfill(content_type='text/html; charset=utf-8',body=page_html)
        return r.abort()
    ctx.route('**/*',route)
    hub=ctx.pages[0]
    hub.goto(f'http://127.0.0.1:{server.server_port}/')
    hub.wait_for_selector('#startImport')
    for mode in ('short','long','draft'):
        if mode=='draft':
            page_html=page_html.replace('id="edit">','id="edit">existing draft')
        hub.evaluate("""async key=>{
          const a=task(key)
          a.policy={mode:'full',budget:180000}
          if(key==='long')a.messages.push({role:'user',text:'x'.repeat(123000)})
          p.tasks.push(a)
          await select(state.i,p.tasks.length-1)
        }""",mode)
        hub.fill('#input','verify '+mode)
        prompt=hub.evaluate("planContext(p,t,input.value,t.policy).prompt")
        with ctx.expect_page() as opened:
            hub.click('#send')
        web=opened.value
        if mode=='draft':
            web.get_by_text('已有草稿',exact=False).wait_for(timeout=8000)
            assert web.evaluate('sends')==0 and web.inner_text('#edit')=='existing draft'
        else:
            hub.get_by_text('finished',exact=True).wait_for(timeout=20000)
            assert web.evaluate('sends===1&&!premature')
            assert hub.evaluate("t.messages.filter(m=>m.role==='assistant').length===1&&!t.web.Gemini.delivery")
            if mode=='long':
                assert web.evaluate('fileText')==prompt and len(prompt)>123000
        web.close()
        print('Gemini',mode,'PASS')
    ctx.close()
    server.shutdown()
