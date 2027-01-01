"""Chrome + local read-only tools. No online models or existing workspace."""
import json
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
import app


started=threading.Event()
release=threading.Event()
tool_calls=[]
background=threading.Event()
complete=threading.Event()
switch_now=threading.Event()
next_step=threading.Event()


def fake(data):
    payload=json.loads(data["messages"][-1]["content"])
    goal=payload["goal"]
    if goal=="background":
        background.set()
        assert complete.wait(12)
        return json.dumps(dict(answer="后台答复"))
    if goal=="handoff":
        if data["provider"]=="OpenAI":
            switch_now.set()
            assert next_step.wait(12)
            return json.dumps(dict(tool="text_stats",args={"text":"demo"}))
        assert data["provider"]=="Qwen" and data["model"]=="new-model"
        assert len(payload["observations"])==1
        return json.dumps(dict(answer="交接完成"))
    if goal=="slow":
        started.set()
        release.wait(6)
        return '{"answer":"late answer"}'
    if goal=="forbidden":
        assert payload["tools"]==[]
        return '{"tool":"text_stats","args":{"text":"never"}}'
    assert [x["name"] for x in payload["tools"]]==["text_stats"]
    if not payload["observations"] or goal=="duplicate":
        return json.dumps(dict(plan=["统计文字","复核结果"],tool="text_stats",args={"text":"测试ABC"}))
    assert "characters" in payload["observations"][0]["result"]
    tool_calls.append(goal)
    return json.dumps(dict(answer="检索完成"))


with tempfile.TemporaryDirectory() as tmp,patch.object(app,"generate",fake), \
        app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler) as hub,sync_playwright() as pw:
    app.DATA=Path(tmp)
    project=dict(name="demo",kbId="fixture",memory="",files=[],tasks=[
        dict(name="one",platform="OpenAI API",notes="",status="进行中",messages=[])])
    app.route("/save",dict(rev=0,state=dict(projects=[project],models={},i=0,j=0)))
    def tools(action,**kw):
        return app.route("/tools",dict(owner="fixture",action=action,**kw))
    tools("grant",server="local",tool="text_stats",enabled=True)
    threading.Thread(target=hub.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(channel="chrome")
    page=browser.new_page()
    page.set_default_timeout(8000)
    errors=[]
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.goto(f"http://127.0.0.1:{hub.server_port}/")
    page.wait_for_selector(".task")
    page.click("#settings")
    page.fill("#key","synthetic-secret")
    page.fill("#model","dummy")
    page.click("#ok")
    page.wait_for_selector("dialog[open]",state="hidden")
    def launch(goal,allow=True):
        page.fill("#input",goal)
        expect(page.locator("#input")).to_have_value(goal)
        page.click("#delegate")
        page.wait_for_selector("#agentRead0")
        if allow:page.check("#agentRead0")
        page.click("#ok")
    launch("lookup")
    expect(page.locator("article.assistant").last).to_contain_text("检索完成",timeout=15000)
    assert tool_calls==["lookup"] and len(tools("history"))==1
    launch("forbidden",False)
    expect(page.locator("article.assistant").last).to_contain_text("未获本轮授权")
    assert len(tools("history"))==1
    launch("duplicate")
    expect(page.locator("article.assistant").last).to_contain_text("重复了同一查询",timeout=15000)
    assert len(tools("history"))==2
    launch("slow",False)
    assert started.wait(3)
    page.click("#agentProgress button")
    expect(page.locator("article.assistant")).to_have_count(4)
    release.set()
    expect(page.locator("article.assistant").last).to_contain_text("已停止")
    expect(page.locator("#saved")).to_have_text("已保存到本机")
    page.reload()
    expect(page.locator(".agentTrace")).to_have_count(4)
    state=str(app.route("/state",{}))
    assert "synthetic-secret" not in state and "late answer" not in state
    def configure(name):
        page.click("#settings")
        page.select_option("#service",name)
        page.fill("#key","synthetic-secret")
        page.fill("#model","dummy")
        page.click("#ok")
        page.wait_for_selector("dialog[open]",state="hidden")
    configure("OpenAI")
    url=page.url
    launch("background",False)
    assert background.wait(4)
    page.wait_for_selector("#agentProgress",state="visible")
    page.close()
    complete.set()
    for _ in range(100):
        data=app.route("/state",{})["state"]["projects"][0]["tasks"][0]
        if data["messages"][-1]["text"]=="后台答复":break
        threading.Event().wait(.05)
    assert data["messages"][-1]["text"]=="后台答复"
    page=browser.new_page()
    page.set_default_timeout(10000)
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.goto(url)
    expect(page.locator("article.assistant").last).to_contain_text("后台答复")
    configure("Qwen")
    configure("OpenAI")
    launch("handoff")
    assert switch_now.wait(4)
    page.get_by_text("暂停并切换模型",exact=True).click()
    expect(page.locator("#agentProgress")).to_contain_text("正在保存检查点")
    next_step.set()
    page.select_option("#agentProgress select","Qwen")
    page.fill("#agentProgress input[type=text],#agentProgress input:not([type])","new-model")
    page.on("dialog",lambda d:d.accept())
    page.get_by_text("从检查点继续",exact=True).click()
    expect(page.locator("article.assistant").last).to_contain_text("交接完成",timeout=15000)
    page.reload()
    expect(page.locator("article.assistant")).to_have_count(6)
    assert len(tools("history"))==3
    print("PASS closed-tab execution, delivery, paused tool decision and model switch")
    assert not errors,errors
    browser.close()
    hub.shutdown()
    print("PASS agent plan, real local read, scope, duplicate query, stop and saved trace")
