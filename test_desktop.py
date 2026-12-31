"""V0.4 local sessions and UI, no external accounts or model calls."""
import json
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
import app
import desktop

def append(path,*rows):
    with path.open("a",encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row)+"\n")

def question(value):
    return dict(type="message",role="user",providerData=dict(startsNewUserRequest=True),
                content=[dict(type="input_text",text="<system-reminder>internal</system-reminder><user_query>"+value+"</user_query>")])

def reply(value,status="completed"):
    return dict(type="message",role="assistant",status=status,content=[dict(type="output_text",text=value)])

def event(role,text):
    return dict(type="event_msg",payload=dict(type=role+"_message",message=text))

with tempfile.TemporaryDirectory() as folder,sync_playwright() as pw:
    root=Path(folder)
    app.HOME=root/"codex"
    app.DATA=root/"data"
    uid="12345678-1234-1234-1234-123456789abc"
    log=app.HOME/"sessions"/("rollout-2026-12-05-"+uid+".jsonl")
    log.parent.mkdir(parents=True)
    append(log,event("user","original codex"))
    for client in desktop.ROOTS:
        desktop.ROOTS[client]=root/client
        file=root/client/"demo"/(uid+".jsonl")
        file.parent.mkdir(parents=True)
        append(file,dict(type="ai-title",aiTitle="Demo "+client,cwd="local"),
               question("original"),dict(type="reasoning",text="internal"),
               reply("incomplete",status="incomplete"),reply("welcome"))
        sid=desktop.catalog(client)[0]["id"]
        result=desktop.read(client,sid)
        assert [m["text"] for m in result["messages"]]==["original","welcome"]
        tail=desktop.read(client,sid,tail=True)
        assert not tail["messages"]
        append(file,question("continue"))
        assert [m["text"] for m in desktop.read(client,sid,tail["cursor"])["messages"]]==["continue"]
    def mock_model(data):
        assert data["resume"]==log.stem and "original codex" not in data["prompt"]
        append(log,event("user",data["prompt"]),event("agent","codex completed"))
        assert data["bind"] and "buddy completed" in data["prompt"]
        return {"text":"codex completed"}
    with patch.object(app.codex_chat,'run',return_value=(uid,'ok')) as run:
        assert app.generate(dict(provider='Codex',prompt='test',resume=log.stem))=='ok'
        assert run.call_args.kwargs['resume']==uid
    app.generate=mock_model
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    b=pw.chromium.launch(channel='chrome')
    page=b.new_page(permissions=['clipboard-read','clipboard-write'],viewport=dict(width=1440,height=900))
    page.set_default_timeout(5000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    page.wait_for_selector('#startBuddy')
    for width in [390,960,1280,1440]:
        page.set_viewport_size(dict(width=width,height=890))
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
    click=page.click
    def done():
        click('#ok')
        page.wait_for_selector('dialog',state='hidden')
    click('#startBuddy')
    expect(page.locator('#clients .active')).to_have_text('WorkBuddy')
    assert not page.is_checked('#newtask')
    done()
    expect(page.locator('article')).to_have_count(3)
    assert 'internal' not in page.inner_text('section')
    page.select_option('#platform','WorkBuddy')
    page.fill('#input','question')
    click('#buddyManual')
    content=page.input_value('#preview')
    page.uncheck('#launch')
    done()
    append(root/'WorkBuddy'/'demo'/(uid+'.jsonl'),question(content),reply("buddy completed"))
    page.evaluate("pollCodex()")
    page.get_by_text('buddy completed',exact=True).wait_for()
    expect(page.locator('article')).to_have_count(5)
    click('#import')
    page.locator('#clients').get_by_text('WorkBuddy AI',exact=True).click()
    page.wait_for_selector('#clients .active:text("WorkBuddy AI")')
    page.check('#tail')
    page.uncheck('#newtask')
    done()
    append(file,reply("AI completed"))
    page.evaluate("pollCodex()")
    page.get_by_text('AI completed',exact=True).wait_for()
    expect(page.locator('article')).to_have_count(6)
    click('#buddyManual')
    expect(page.locator('#fields p').first).to_contain_text('仅补充新增记录')
    delta=page.input_value('#preview')
    assert 'AI completed' in delta and 'buddy completed' not in delta and 'welcome' not in delta
    click('#cancel')
    click('#import')
    page.wait_for_selector('#clients .active:text("Codex")')
    page.uncheck('#newtask')
    done()
    page.fill('#input','original thread request')
    page.get_by_text('设为发送目标',exact=True).click()
    expect(page.locator('#platform')).to_have_value('Codex CLI')
    expect(page.locator('#input')).to_have_value('original thread request')
    expect(page.locator('article')).to_have_count(7)
    click('#send')
    page.get_by_text('codex completed',exact=True).wait_for()
    expect(page.locator('article')).to_have_count(9)
    page.reload()
    expect(page.locator('article')).to_have_count(9)
    assert not errors,errors
    b.close()
    server.shutdown()
    print('Desktop sources, privacy, echo deduplication, Codex resume and responsive widths PASS')
