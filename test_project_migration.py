"""Windows integration test using temporary transcripts and a fake Codex CLI."""
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch
import uuid
from playwright.sync_api import sync_playwright, expect
import app
import desktop

calls=[]

def generate(args, **opts):
    assert Path(opts["cwd"])==folder and "read-only" in args
    calls.append(opts["input"])
    Path(args[args.index("-o")+1]).write_text("ok","utf8")
    sid=str(uuid.uuid4())
    (app.HOME/"sessions"/("rollout-"+sid+".jsonl")).write_text(
        json.dumps(dict(type="session_meta",payload=dict(cwd=str(folder))))+"\n","utf8")
    return SimpleNamespace(returncode=0,stdout=json.dumps(dict(type="thread.started",thread_id=sid)).encode())


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root=Path(tmp)
    app.DATA=root/"data"
    app.HOME=root/"home"
    (app.HOME/"sessions").mkdir(parents=True)
    folder=root/"mdnice"
    folder.mkdir()
    client="WorkBuddy AI"
    desktop.ROOTS[client]=root/"logs"
    logs=root/"logs"/"group"
    logs.mkdir(parents=True)
    for i in range(3):
        row=dict(type="message",role="user",cwd=str(folder if i<2 else root/"other"/"mdnice"),
                 providerData=dict(startsNewUserRequest=True),
                 content=[dict(type="input_text",text=f"<user_query>test{i}</user_query>")])
        (logs/(str(uuid.uuid4())+".jsonl")).write_text(json.dumps(row)+"\n","utf8")
    browser=pw.chromium.launch(channel="chrome")
    page=browser.new_page()
    page.on("dialog",lambda d:d.accept())
    server=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with patch.object(app.subprocess,"run",generate),patch.object(app.shutil,"which",return_value="codex.cmd"),patch.object(desktop,"discover",return_value={}),patch.object(app.codex_projects,"ensure",side_effect=lambda path,thread=None:dict(name=path.name,cwd=str(path),id="test",thread=thread)):
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.wait_for_selector("#startContext")
        for _ in range(2):
            page.evaluate("async path=>{await importClient('WorkBuddy AI');const rows=await api('sessions',{client:'WorkBuddy AI'});await migrateProject(rows.find(r=>r.cwd===path))}",str(folder))
            assert page.evaluate("p.name==='mdnice'&&p.tasks.length===2&&p.tasks.every(a=>a.codex[a.codexDestination].nativeProject.id==='test')")
        assert len(calls)==2 and not any(b'test2' in text for text in calls)
    browser.close()
    server.shutdown()
    print("PASS project migration")
