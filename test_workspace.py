"""Run on isolated data. Never access live credentials or send user material."""
import json
import sqlite3
import tempfile
import threading
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright,expect
import app
import workspace


def denied(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Should reject")


with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    app.DATA=root/"data"
    def task(name,text):
        return dict(name=name,platform="Gemini",notes="进度",status="进行中",messages=[
            dict(role="user",source="Codex",text="WFUSE task"),
            dict(role="assistant",source="Codex",text=text)])
    pr=dict(name="infrared",tasks=[task("WFUSE code","决定使用 A。决定使用 B。"),task("WFUSE report","下一步检索 WFUSE")],
            files=[dict(name="paper.txt",text="local paper")],memory="our memory")
    state=dict(i=0,j=0,projects=[pr],models={})
    rev=app.route("/save",dict(rev=0,state=state))
    def backup(action,**more):
        return app.route("/backups",dict(action=action,rev=rev,**more))
    if workspace.win32crypt:
        with closing(sqlite3.connect(app.DATA/"knowledge.db")) as c,c:
            c.execute("CREATE TABLE demo(x)")
            c.execute("INSERT INTO demo VALUES(12)")
        snap=backup("create")
        path=app.DATA/"backups"/snap
        original=path.read_bytes()
        path.write_bytes(original[:-12])
        denied(lambda:backup("restore",name=snap,confirmed=True))
        path.write_bytes(original)
        denied(lambda:backup("restore",name="../hub.db",confirmed=True))
        denied(lambda:backup("restore",name=snap))
        with closing(sqlite3.connect(app.DATA/"knowledge.db")) as c,c:
            c.execute("UPDATE demo SET x=99")
        rev=app.route("/save",dict(rev=rev,state=dict(state,models={"test":"discard"})))
        before=backup("restore",name=snap,confirmed=True)
        assert before!=snap and app.route("/state",{})["state"]==state
        denied(lambda:app.route("/save",dict(rev=rev,state=state)))
        with closing(sqlite3.connect(app.DATA/"knowledge.db")) as c:
            assert c.execute("SELECT x FROM demo").fetchone()==(12,)
        rev=app.route("/state",{})["rev"]
        with patch.object(workspace,"apply",side_effect=OSError("interrupted")):
            denied(lambda:backup("restore",name=before,confirmed=True))
        denied(lambda:app.route("/state",{}))
        workspace.recover(app.DATA)
        assert app.route("/state",{})["state"]["models"]=={"test":"discard"}
        print("PASS encrypted backup, tampering, revision guard, recovery journal and rollback copy")
    with patch.object(workspace,"win32cred") as cred:
        cred.CredRead.return_value={"CredentialBlob":"dummy".encode("utf-16-le")}
        def vault(action):
            return app.route("/vault",dict(provider="OpenAI",action=action,confirmed=True,key="dummy"))
        ticket=vault("store")
        assert ticket!="dummy" and workspace.resolve("OpenAI",ticket)=="dummy"
        denied(lambda:workspace.resolve("Gemini",ticket))
        vault("forget")
        denied(lambda:workspace.resolve("OpenAI",ticket))
    print("PASS mocked provider-scoped credential operations")
    http=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome")
        page=browser.new_page()
        page.set_default_timeout(5000)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("dialog",lambda d:d.accept())
        page.goto(f"http://127.0.0.1:{http.server_port}/")
        page.wait_for_selector("article")
        click=page.click
        page.fill("#input","请评估创新性")
        click("#transfer")
        assert page.input_value("#nextRequest")=="请评估创新性"
        assert "请评估创新性" in page.input_value("#transferText")
        assert "决策" in page.inner_text("#transferInfo")
        page.select_option("#transferMode","lean")
        assert "paper.txt" in page.inner_text("#transferInfo")
        page.select_option("#transferMode","full")
        click("#suggestions summary")
        page.check("#suggestions input")
        assert "下一步检索" in page.input_value("#transferText")
        with page.expect_download() as file:
            page.get_by_text("导出任务包",exact=True).click()
        bundle=root/"transfer.json"
        file.value.save_as(bundle)
        assert "下一步检索" not in bundle.read_text("utf8")
        page.select_option("#targetPlatform","WorkBuddy")
        assert page.inner_text("#ok")=="发送"
        page.check("#transferManual")
        page.uncheck("#transferLaunch")
        click("#ok")
        page.wait_for_selector("#transferTitle",state="hidden")
        assert page.input_value("#platform")=="WorkBuddy"
        click("#transfer")
        assert "已复制" in page.text_content("#transferHistory")
        assert "请评估创新性" in page.input_value("#transferText")
        click("#cancel")
        click("#safe")
        page.set_input_files("#packageFile",str(bundle))
        page.get_by_text("导入为新项目",exact=True).click()
        expect(page.locator(".task")).to_have_count(3)
        expect(page.locator("article")).to_have_count(2)
        click("#settings")
        page.fill("#key","fake")
        page.fill("#model","mock")
        click("#ok")
        def fake(d):
            assert "local paper" in d["prompt"] and "our memory" in d["prompt"]
            return "delivered"
        app.generate=fake
        click("#transfer")
        click("#ok")
        page.get_by_text("delivered",exact=True).wait_for()
        assert not errors,errors
        browser.close()
    http.shutdown()
    print("PASS transfer coverage, related memory, copy, portable package and direct delivery")
