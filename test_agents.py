"""Offline Agent workflow tests with a real HTTP server and isolated workspace."""
import json
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
import app
import agents

def wait(job, phase):
    for _ in range(200):
        current = call("read",id=job["id"])
        if current["status"] == phase:
            return current
        time.sleep(.05)
    raise AssertionError(current)

def denied(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected rejection")

with tempfile.TemporaryDirectory() as folder:
    app.DATA = Path(folder)
    project = dict(name="demo",kbId="one",memory="",files=[],tasks=[
        dict(name=k,uid=k,status="active",notes="",platform="Gemini",messages=[]) for k in ["test","other"]])
    app.route("/save",dict(rev=0,state=dict(projects=[project],models={},i=0,j=0)))
    def call(action, task="other",**data):
        return app.route("/agents",dict(action=action,owner="one",task=task,**data))
    def grant(enabled):
        return app.route("/tools",dict(action="grant",owner="one",tool="text_stats",server="local",enabled=enabled))
    ready,release=threading.Event(),threading.Event()
    calls=[]
    def fake(d):
        if d["prompt"].startswith("请将目标"):
            return json.dumps([dict(agent="研究员",instruction="检查证据")])
        calls.append(d["prompt"])
        if len(calls)==1:
            ready.set()
            assert release.wait(5)
        if len(calls)==2:
            raise ValueError("offline")
        return "output "+str(len(calls))
    app.generate=fake
    s=dict(agent="A",role="review",instruction="test",memory="unique",route="OpenAI API",model="fake")
    args=dict(goal="goal",base="snapshot",steps=[s,dict(s,memory="",tool="text_stats",query="你好")],
              keys={"OpenAI":"ephemeral_secret"},confirmed=True)
    denied(lambda:call("start",**args))
    grant(True)
    denied(lambda:call("start",**dict(args,confirmed=False)))
    denied(lambda:call("start",**dict(args,steps=[dict(s,tool="external")])))
    job=call("start",**args)
    ident=job["id"]
    assert ready.wait(3)
    denied(lambda:call("read",task="test",id=ident))
    call("pause",id=ident)
    release.set()
    assert wait(job,"paused")["cursor"]==1
    grant(False)
    def resume():
        call("resume",id=ident,cursor=1,confirmed=True,keys=args["keys"])
    resume()
    assert "授权" in wait(job,"error")["error"]
    grant(True)
    resume()
    assert wait(job,"error")["error"]=="offline"
    resume()
    out=wait(job,"done")
    assert len(calls)==3 and "output 1" in calls[2] and "unique" not in calls[2] and "characters" in calls[2]
    assert b"ephemeral_secret" not in (app.DATA/"agents.db").read_bytes()
    assert len(app.route("/tools",dict(action="history",owner="one")))==1
    out.update(id="restart",status="running",cursor=1)
    agents.save(app.DATA,out)
    assert call("read",id="restart")["status"]=="paused"
    assert call("stop",id="restart",cursor=1,confirmed=True)["status"]=="stopped"
    denied(lambda:call("resume",id="restart",cursor=1,confirmed=True))
    print("PASS backend isolation, pause, revocation, restart, retry and ephemeral credentials")
    http=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome")
        page=browser.new_page()
        page.set_default_timeout(5500)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("dialog",lambda d:d.accept("learned" if "保存角色分工" in d.message else "demo") if d.type=="prompt" else d.accept())
        page.goto(f"http://127.0.0.1:{http.server_port}/")
        click=page.click
        def pick(name):
            page.locator("#agentDesk").get_by_text(name,exact=True).click()
        def open_desk():
            page.wait_for_selector("#startImport")
            click("#agents")
            page.wait_for_selector("#agentMain")
        click("#advanced summary")
        open_desk()
        nodes=page.locator(".flowNode")
        nodes.first.drag_to(nodes.nth(1))
        assert "工程师" in nodes.first.inner_text()
        nodes.first.drag_to(nodes.nth(1))
        assert "研究员" in nodes.first.inner_text()
        pick("并行分析 → 交叉评审")
        with page.expect_download() as export:
            pick("导出当前编排")
        bundle=app.DATA/"workflow.json"
        export.value.save_as(bundle)
        pick("本地拆分")
        expect(nodes).to_have_count(1)
        page.set_input_files("#flowImport",str(bundle))
        expect(page.locator(".flowMap path")).to_have_count(3)
        pick("启动任务")
        replies=page.locator(".agentStep textarea")
        expect(replies).to_have_count(2)
        replies.first.fill("unsubmitted draft")
        replies.last.fill("branch two")
        page.get_by_text("提交并继续",exact=True).last.click()
        expect(page.locator(".agentStep.current textarea")).to_have_count(1)
        assert page.input_value("#agentAnswer")=="unsubmitted draft"
        pick("提交并继续")
        page.locator(".current pre").filter(has_text="branch two").wait_for(state="attached")
        page.fill("#agentAnswer","结论【需修改】")
        pick("提交并继续")
        page.locator(".flowNode.skipped").wait_for()
        assert page.locator(".flowNode.done").count()==3
        pick("从本轮学习编排")
        page.wait_for_function("p.pipelines.some(x=>x.name==='learned'&&x.steps[2].deps.length===2)")
        page.get_by_text("提炼为项目记忆",exact=True).first.click()
        page.wait_for_function("p.memory.includes('demo')")
        pick("项目监控")
        page.get_by_text("查看记录",exact=True).first.wait_for()
        print("PASS portable workflow and project monitor")
        print("PASS drag, parallel manual steps, draft retention and review gate")
        pick("角色与记忆")
        page.fill("#aMemory","research notes")
        page.select_option("#aRoute","Qwen")
        pick("保存角色")
        pick("任务编排")
        page.fill("#aGoal","论文调研；实现代码")
        pick("本地拆分")
        expect(page.locator(".agentStep")).to_have_count(2)
        assert "Qwen" in page.locator(".agentStep select").first.evaluate("e=>e.selectedOptions[0].text")
        pick("保存当前步骤为模板")
        page.get_by_text("demo",exact=True).first.wait_for()
        pick("启动任务")
        page.wait_for_selector("#agentAnswer")
        page.reload()
        open_desk()
        page.fill("#agentAnswer","first evidence")
        pick("提交并继续")
        page.locator(".current pre").filter(has_text="first evidence").wait_for(state="attached")
        page.fill("#agentAnswer","second result")
        pick("提交并继续")
        page.locator(".pill").filter(has_text="2/2").wait_for()
        page.locator("#agentDesk select[aria-label^=评价]").last.select_option("5")
        page.locator("#agentDesk").get_by_text("加入对话",exact=True).last.click()
        expect(page.locator("article")).to_contain_text("second result")
        page.set_viewport_size({"width":390,"height":750})
        pick("任务编排")
        page.fill("#aGoal","综合任务")
        pick("本地拆分")
        assert "工程师" in page.locator(".agentStep select").first.evaluate("e=>e.selectedOptions[0].text")
        pick("demo")
        expect(page.locator(".agentStep")).to_have_count(2)
        assert page.locator("#agentMain").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        pick("角色与记忆")
        page.select_option("#aRoute","OpenAI API")
        page.fill("#aModel","mock")
        pick("保存角色")
        click("#agentClose")
        page.set_viewport_size({"width":1280,"height":800})
        click("#settings")
        page.fill("#model","mock")
        page.fill("#key","fake")
        click("#ok")
        click("#agents")
        pick("用模型拆分")
        expect(page.locator(".agentStep")).to_have_count(1)
        pick("启动任务")
        page.locator("#agentDesk .pill").filter(has_text="1/1").wait_for()
        assert not errors, errors
        print("PASS browser roles, routing, templates, handoff, reload, adoption, mobile and model planner")
        browser.close()
    http.shutdown()
