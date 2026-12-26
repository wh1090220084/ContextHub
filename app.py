import json, os, secrets, shutil, sqlite3, subprocess, sys, tempfile, threading, urllib.request, urllib.error, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
HOME = Path.home() / ".codex"
TOKEN = secrets.token_urlsafe()
APPS = {"ChatGPT":"OpenAI.Codex_2p2nqsd0c76g0!App","WorkBuddy":"WorkBuddy.WorkBuddy"}
SITES = {"Gemini":"https://gemini.google.com/app","Qwen":"https://chat.qwen.ai/","ChatGPT Web":"https://chatgpt.com/"}
ENDPOINTS = {"OpenAI":"https://api.openai.com/v1","Gemini":"https://generativelanguage.googleapis.com/v1beta/openai","Qwen":"https://dashscope.aliyuncs.com/compatible-mode/v1"}
def db():
    DATA.mkdir(exist_ok=True)
    con = sqlite3.connect(DATA/"hub.db")
    con.execute("CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY, rev INTEGER, body TEXT)")
    con.execute("INSERT OR IGNORE INTO workspace VALUES(1,0,'null')")
    con.commit()
    return con

def sessions(sid=None):
    names = {}
    index = HOME/"session_index.jsonl"
    if index.exists():
        for line in index.read_text("utf8").splitlines():
            try:
                r = json.loads(line)
                names[r["id"]] = r.get("thread_name")
            except (ValueError,KeyError): pass
    files = sorted((HOME/"sessions").rglob("rollout-*.jsonl"),reverse=True)
    if sid is None:
        return [dict(id=f.stem,name=names.get(f.stem[-36:]) or f.stem[8:27]) for f in files]
    f = next((f for f in files if f.stem == sid),None)
    if not f: raise ValueError("未找到会话")
    out,items = [],[]
    with f.open(encoding="utf8") as stream:
        for line in stream:
            try: r = json.loads(line)
            except ValueError: continue
            p = r.get("payload",{})
            if r.get("type")=="event_msg" and p.get("type")=="item_completed":
                item = p.get("item",{})
                if item.get("type") in ("UserMessage","AgentMessage"):
                    text = "\n".join(c["text"] for c in item.get("content",[]) if c.get("text"))
                    if text:
                        items.append(dict(role="user" if item["type"]=="UserMessage" else "assistant",source="Codex",text=text))
            if r.get("type")=="event_msg" and p.get("type") in ("user_message","agent_message") and p.get("message"):
                out.append(dict(role="user" if p["type"]=="user_message" else "assistant",source="Codex",text=p["message"]))
    if items: return items
    if not out: raise ValueError("没有可导入的文字消息")
    return out

def generate(d):
    prompt = d["prompt"]
    if d["provider"]=="Codex":
        cmd = shutil.which("codex.cmd")
        if not cmd: raise ValueError("未找到 codex.cmd")
        js = Path(cmd).parent/"node_modules/@openai/codex/bin/codex.js"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/"answer.txt"
            proc = subprocess.run(["node",str(js),"exec","--skip-git-repo-check","--sandbox","read-only","-o",str(out),"-"],
                cwd=tmp,input=prompt.encode(),capture_output=True,timeout=300)
            if proc.returncode or not out.exists(): raise ValueError("Codex 调用失败，请检查 CLI 登录、网络与安装路径")
            return out.read_text("utf8")
    base = ENDPOINTS[d["provider"]]
    body = dict(model=d["model"],messages=d["messages"])
    req = urllib.request.Request(base+"/chat/completions",json.dumps(body).encode(),
        {"Authorization":"Bearer "+d["key"],"Content-Type":"application/json"})
    try:
        with urllib.request.build_opener(urllib.request.HTTPRedirectHandler()).open(req,timeout=150) as res:
            answer = json.load(res)["choices"][0]["message"]["content"]
        if not answer: raise ValueError("模型未返回文字")
        return answer
    except urllib.error.HTTPError as e:
        raise ValueError(f"API 返回 {e.code}，请检查密钥、模型名称、区域和额度")

def route(path,d):
    if path=="/state":
        with db() as c:
            rev,body = c.execute("SELECT rev,body FROM workspace").fetchone()
            return dict(rev=rev,state=json.loads(body))
    if path=="/save":
        with db() as c:
            if not c.execute("UPDATE workspace SET body=?,rev=rev+1 WHERE rev=?",(json.dumps(d["state"],ensure_ascii=False),d["rev"])).rowcount:
                raise ValueError("其他窗口已修改数据，请复制未保存内容后刷新")
            return d["rev"]+1
    if path=="/sessions": return sessions(d.get("id"))
    if path=="/generate": return generate(d)
    if path=="/launch":
        name = d["name"]
        if name in APPS:
            subprocess.Popen(["explorer.exe","shell:AppsFolder\\"+APPS[name]])
        else:
            subprocess.Popen([r"C:\Program Files\Google\Chrome\Application\chrome.exe",SITES[name]])
        return True
    raise ValueError("请求无效")

class Handler(BaseHTTPRequestHandler):
    def reply(self,body,kind="application/json",code=200):
        self.send_response(code)
        self.send_header("Content-Type",kind+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def valid(self):
        return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
    def do_GET(self):
        kind={"/":"text/html","/app.js":"text/javascript","/style.css":"text/css"}.get(self.path)
        if not self.valid() or not kind: return self.send_error(404)
        self.reply((ROOT/(self.path[1:] or "index.html")).read_bytes().replace(b"__TOKEN__",TOKEN.encode()),kind)
    def do_POST(self):
        if not self.valid() or self.headers.get("X-Hub")!=TOKEN: return self.send_error(403)
        try:
            size=int(self.headers["Content-Length"])
            if size>32000000: raise ValueError("工作区超出 32 MB 限制")
            res=route(self.path,json.loads(self.rfile.read(size)))
            self.reply(json.dumps(res).encode())
        except Exception as e:
            self.reply(json.dumps({"error":str(e) if isinstance(e,ValueError) else "操作失败，请检查网络、本地文件或客户端配置"}).encode(),code=400)

if __name__=="__main__":
    port=int(os.environ.get("HUB_PORT","8765"))
    address=f"http://127.0.0.1:{port}/"
    try: server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    except OSError:
        print("Port busy:",address)
        sys.exit(1)
    print(address,flush=True)
    if "--no-open" not in sys.argv:
        threading.Timer(.4,webbrowser.open,args=(address,)).start()
    server.serve_forever()
