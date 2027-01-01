"""Exercise the packaged processes without using the current user's workspace or clients."""
import json, os, re, shutil, socket, subprocess, tempfile, time
from pathlib import Path
from urllib.request import Request, ProxyHandler, build_opener
from migration import import_databases
from desktop_app import VERSION

http = build_opener(ProxyHandler({}))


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
        api("save",state={"projects":[{"name":"包装测试"}]},rev=0)
        assert api("state")["rev"]==1 and (data/"hub.db").exists()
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
