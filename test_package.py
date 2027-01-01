"""Exercise the packaged processes without using the current user's workspace or clients."""
import json, os, re, shutil, socket, subprocess, tempfile, time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, ProxyHandler, build_opener
from migration import import_databases
from desktop_app import VERSION

http = build_opener(ProxyHandler({}))


class LocalModel(BaseHTTPRequestHandler):
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body["model"]=="offline":
            self.send_error(503)
            return
        self.send_response(200)
        self.end_headers()
        reply=json.dumps(dict(answer="packaged-"+body["model"]))
        self.wfile.write(json.dumps(dict(choices=[dict(message=dict(content=reply))])).encode())


def test_backend(api):
    with ThreadingHTTPServer(("127.0.0.1",0),LocalModel) as model:
        threading.Thread(target=model.serve_forever,daemon=True).start()
        keys={"自定义":dict(baseUrl=f"http://127.0.0.1:{model.server_port}/v1",token="mock")}
        def command(action,**kw):
            return api("agents",owner="test",task="task",action=action,confirmed=True,**kw)
        job=command("delegate",workspaceRev=1,route="自定义 API",model="offline",
                    base="demo",goal="verify",keys=keys)
        for expected in ("error","done"):
            for _ in range(50):
                row=command("read",id=job["id"])
                if row["status"]==expected:break
                time.sleep(.05)
            assert row["status"]==expected,row["status"]
            if expected=="error":
                command("resume",id=row["id"],cursor=0,version=row["updated"],keys=keys,
                        switch=dict(route="自定义 API",model="fallback"))
        messages=api("state")["state"]["projects"][0]["tasks"][0]["messages"]
        assert len(messages)==2 and messages[-1]["text"]=="packaged-fallback"
        model.shutdown()
        print("PASS packaged Agent Harness recovery and model switch")


def check(app, local, portable):
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port = str(s.getsockname()[1])
    url = "http://127.0.0.1:"+port
    env = dict(os.environ, LOCALAPPDATA=str(local), HUB_PORT=port,
               PATH=os.environ["SystemRoot"]+r"\System32", ProgramFiles=str(local))
    data = (app if portable else local/"ContextHub")/"data"
    p = subprocess.Popen([app/"ContextHub.exe","--smoke-test","--no-open"],cwd=app,env=env,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(60):
            try:
                with http.open(url+"/",timeout=1) as response:
                    html = response.read().decode()
                    assert f"<small>{VERSION}</small>" in html
                    assert response.headers["X-ContextHub-Mode"]==("portable" if portable else "installed")
                break
            except OSError:
                assert p.poll() is None, p.returncode
                time.sleep(.15)
        else: raise RuntimeError("No HTTP server")
        token = re.search('name="hub" content="([^"]+)"',html)[1]
        def api(name,**kwargs):
            return json.load(http.open(Request(url+"/"+name,json.dumps(kwargs).encode(),{"X-Hub":token}),timeout=3))
        for asset in re.findall(r'(?:src|href)="([^"]+\.(?:js|css))"',html):
            assert http.open(url+"/"+asset.lstrip("/"),timeout=2).read()
        assert api("state")["rev"]==0
        api("save",state={"projects":[dict(name="包装测试",kbId="test",tasks=[dict(uid="task",messages=[])])]},rev=0)
        assert api("state")["rev"]==1 and (data/"hub.db").exists()
        test_backend(api)
        ext = Path(api("extension-path"))
        for group in json.loads((ext/"manifest.json").read_text("utf8"))["content_scripts"]:
            assert all((ext/script).is_file() for script in group["js"])
        assert (ext.parent/"assets"/"ContextHub.ico").is_file()
        assert http.open(url+"/assets/context-hub.svg").read().startswith(b"<svg")
        for icon in json.loads((ext/"manifest.json").read_text("utf8"))["icons"].values():
            assert (ext/icon).is_file()
        assert (ext.parent/"qwen_desktop.ps1").is_file()
        assert (ext.parent/"computer.ps1").is_file()
        assert (ext/"controls.js").is_file()
        assert api("computer",action="status")["epoch"]==0
        assert 'Qwen 桌面版' in html
        def worker(args,msg):
            return json.loads(subprocess.check_output([app/"ContextHubWorker.exe",*args],
                input=json.dumps(msg).encode()+b"\n",env=env,timeout=8,creationflags=subprocess.CREATE_NO_WINDOW))
        assert worker(["hub_tools","--stdio",str(data),"test"],dict(id=1,method="tools/list"))["result"]["tools"]
        assert not worker(["workbuddy_window"],dict(action="check"))["ok"]
        assert p.wait(timeout=18)==0
        print("PASS", "portable" if portable else "installed")
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait()
    return data


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        app = root/"中文路径"/"ContextHub"
        shutil.copytree("dist/ContextHub",app)
        local = root/"local"
        old = check(app,local,False)
        (app/"portable.flag").touch()
        new = check(app,local,True)
        import_databases(old,root/"migrated")
        try: import_databases(old,new)
        except ValueError: pass
        else: raise AssertionError("overwrote existing workspace")
        print("PASS migration and overwrite protection")
