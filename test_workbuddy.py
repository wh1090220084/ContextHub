"""Offline desktop dispatch, attached-session matching and browser recovery."""
import json
import tempfile
import threading
import time
import uuid
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright, expect
import app
import buddy_inbox
import desktop
import workbuddy as wb

sent=[]
sid=str(uuid.uuid4())

def append(row):
    with log.open("a",encoding="utf8") as f:
        f.write(json.dumps(row)+"\n")


def fake(action,**kw):
    if action=="send":
        assert kw["background"] is True
        if not online:
            raise wb.Unsent("窗口已离线")
        assert kw["session"]==sid and kw['title']=="demo"
        sent.append(kw['prompt'])
        append(dict(type="message",role="user",providerData=dict(startsNewUserRequest=True),
                    content=[dict(type="input_text",text="<user_query>"+kw["prompt"]+"</user_query>")]))
    return dict(detail="ready")


with tempfile.TemporaryDirectory() as tmp,patch.object(wb,"control",fake),sync_playwright() as pw:
    app.DATA=app.HOME=Path(tmp)
    desktop.ROOTS["WorkBuddy"]=Path(tmp)/"projects"
    log=desktop.ROOTS["WorkBuddy"]/"demo"/(sid+".jsonl")
    log.parent.mkdir(parents=True)
    append(dict(type="ai-title",aiTitle="demo"))
    source=desktop.catalog("WorkBuddy")[0]
    source.update(active=True,cursor=desktop.tail_cursor(log)["cursor"])
    task=dict(name="unit",platform="WorkBuddy",notes="",status="进行中",messages=[],
              codex={source["id"]:source,"codex":dict(client="Codex",id="codex",name="other",active=False)})
    state=dict(projects=[dict(name="project",memory="x"*2000,files=[],tasks=[task])],i=0,j=0,models={})
    app.route("/save",dict(state=state,rev=0))
    server=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    b=pw.chromium.launch(channel="chrome")
    page=b.new_page()
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    url=f"http://127.0.0.1:{server.server_port}/"
    page.goto(url)
    expect(page.locator("#buddyState")).to_contain_text("demo")
    expect(page.locator("#buddyMode")).to_have_value("background")
    expect(page.locator("#buddyOpen")).to_be_visible()
    page.click("#sync")
    page.get_by_text("在原会话续聊",exact=True).click()
    page.wait_for_selector("dialog",state="hidden")
    online=False
    page.fill("#input","unit-test")
    page.click("#send")
    expect(page.locator("#buddyState")).to_contain_text("离线")
    assert not sent and page.input_value("#input")=="unit-test"
    online=True
    page.click("#send")
    expect(page.locator("article")).to_have_count(1)
    expect(page.locator("#input")).to_have_value("")
    req=page.evaluate("t.wbRequest")
    assert req["session"]==sid and len(sent)==1 and "unit-test" in sent[0]
    path=app.DATA/"workbuddy-context"/(req["id"]+".txt")
    assert str(path.resolve()).lower() in sent[0].lower() and "x"*2000 in path.read_text("utf8"),(sent[0][:145],str(path))
    assert buddy_inbox.handle(app.db,dict(req,action="send"),0)["message"]==req["message"]
    page.close()
    append(dict(type="message",role="assistant",status="completed",content=[dict(type="output_text",text="local reply")]))
    for _ in range(70):
        if buddy_inbox.receipt(app.db,req)["status"]=="reply":
            break
        time.sleep(.1)
    else:
        raise AssertionError("no background reply")
    page=b.new_page()
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(url)
    expect(page.locator("article")).to_have_count(2,timeout=9000)
    page.evaluate("pullCodex(t,Object.values(t.codex)[0])")
    expect(page.locator("article")).to_have_count(2)
    expect(page.locator("article").last).to_contain_text("local reply")
    assert len(sent)==1 and not errors,errors
    b.close()
    server.shutdown()
    print("Local WorkBuddy PASS")
