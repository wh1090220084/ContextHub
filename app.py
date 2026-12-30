import json, os, secrets, shutil, sqlite3, subprocess, sys, tempfile, threading, urllib.request, urllib.error, webbrowser
import hashlib
import uuid
import project_index
import desktop
import codex_projects
import qwen_desktop
import knowledge
import hub_tools
import agents
import workspace
import buddy_inbox
import zlib
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
from hub_runtime import DATA, FROZEN, PORTABLE
HOME = Path.home() / ".codex"
TOKEN = secrets.token_urlsafe()
APPS = {"Qwen 桌面版":"com.qwen.chat","ChatGPT":"OpenAI.Codex_2p2nqsd0c76g0!App","WorkBuddy":"WorkBuddy.WorkBuddy","WorkBuddy AI":"WorkBuddy.WorkBuddyAI"}
SITES = {"Gemini":"https://gemini.google.com/app","Qwen":"https://chat.qwen.ai/","ChatGPT Web":"https://chatgpt.com/"}
ENDPOINTS = {"OpenAI":"https://api.openai.com/v1","Gemini":"https://generativelanguage.googleapis.com/v1beta/openai","Qwen":"https://dashscope.aliyuncs.com/compatible-mode/v1"}
def db():
    DATA.mkdir(exist_ok=True)
    con = sqlite3.connect(DATA/"hub.db")
    con.execute("CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY, rev INTEGER, body TEXT)")
    con.execute("INSERT OR IGNORE INTO workspace VALUES(1,0,'null')")
    con.commit()
    return con

def workspace_dir(f):
    try:
        with f.open("rb") as stream:
            row=json.loads(stream.readline(1048576))
            return row.get("payload",{}).get("cwd","") if row.get("type")=="session_meta" else ""
    except (OSError,ValueError): return ""

def sessions(sid=None,cursor=None,client="Codex",tail=False):
    if client=="Qwen 桌面版": return qwen_desktop.sessions(sid,cursor,tail)
    if client in desktop.ROOTS:
        return desktop.catalog(client) if sid is None else desktop.read(client,sid,cursor,tail)
    if client!="Codex": raise ValueError("未知客户端")
    names = {}
    index = HOME/"session_index.jsonl"
    if sid is None and index.exists():
        for line in index.read_text("utf8").splitlines():
            try:
                r = json.loads(line)
                names[r["id"]] = r.get("thread_name")
            except (ValueError,KeyError): pass
    files = sorted((HOME/"sessions").rglob("rollout-*.jsonl"),reverse=True)
    if sid is None:
        return [dict(id=f.stem,name=names.get(f.stem[-36:]) or f.stem[8:27],cwd=workspace_dir(f),
                     client="Codex",session=f.stem[-36:],modified=int(f.stat().st_mtime*1000)) for f in files]
    f = next((f for f in files if f.stem == sid),None)
    if not f: raise ValueError("未找到会话")
    if tail: return desktop.tail_cursor(f)
    out,items = [],[]
    cursor=cursor or {}
    offset=cursor.get("offset",0)
    with f.open("rb") as stream:
        def anchor(pos):
            stream.seek(max(0,pos-512))
            return hashlib.sha256(stream.read(min(pos,512))).hexdigest()
        if offset and (f.stat().st_size<offset or anchor(offset)!=cursor.get("anchor")):
            raise ValueError("源文件已重写，请核对后重新关联")
        stream.seek(offset)
        while True:
            line=stream.readline()
            if not line: break
            try: r = json.loads(line)
            except ValueError:
                if not line.endswith(b"\n"): break
                offset=stream.tell()
                continue
            offset=stream.tell()
            p = r.get("payload",{})
            if r.get("type")=="event_msg" and p.get("type")=="item_completed":
                item = p.get("item",{})
                if item.get("type") in ("UserMessage","AgentMessage"):
                    text = "\n".join(c["text"] for c in item.get("content",[]) if c.get("text"))
                    if text:
                        items.append(dict(role="user" if item["type"]=="UserMessage" else "assistant",source="Codex",text=text))
            if r.get("type")=="event_msg" and p.get("type") in ("user_message","agent_message") and p.get("message"):
                out.append(dict(role="user" if p["type"]=="user_message" else "assistant",source="Codex",text=p["message"]))
        mode="items" if items else cursor.get("mode","legacy")
        return dict(messages=items if mode=="items" else out,
                    cursor=dict(offset=offset,anchor=anchor(offset),mode=mode))

def migration_folder(source):
    client=source.get("client")
    if client not in desktop.ROOTS:
        raise ValueError("请选择 WorkBuddy 本机会话")
    row=next((s for s in desktop.catalog(client) if s["id"]==source.get("id")),None)
    if not row or row["cwd"]!=source.get("cwd"):
        raise ValueError("源会话或工作目录已变化")
    folder=Path(row["cwd"])
    if not folder.is_absolute() or not folder.name or str(folder).startswith("\\\\") or not folder.is_dir():
        raise ValueError("原项目目录不可用")
    return folder.resolve()


def open_project(d):
    folder=migration_folder(d["source"])
    return codex_projects.ensure(folder,d.get("thread"))


def generate(d):
    prompt = d["prompt"]
    if d["provider"]=="Codex":
        cmd = shutil.which("codex.cmd")
        if not cmd: raise ValueError("未找到 codex.cmd")
        js = Path(cmd).parent/"node_modules/@openai/codex/bin/codex.js"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/"answer.txt"
            args=["node",str(js),"exec","--skip-git-repo-check","--sandbox","read-only","-o",str(out)]
            cwd=tmp
            if d.get("bind"):
                root=DATA.resolve()
                if d.get("migrationSource"):
                    folder=migration_folder(d["migrationSource"])
                    codex_projects.ensure(folder)
                else:
                    folder=root/"codex-projects"/str(uuid.UUID(d["project"]))
                    if not folder.resolve().is_relative_to(root):
                        raise ValueError("工作目录无效")
                    folder.mkdir(parents=True,exist_ok=True)
                cwd=str(folder)
                args.append("--json")
            if d.get("resume"):
                sid=d["resume"]
                if not desktop.UUID.fullmatch(sid[-36:]) or not any(
                        f.stem==sid for f in (HOME/"sessions").rglob("rollout-*.jsonl")):
                    raise ValueError("未找到对应的 Codex 会话")
                args.extend(["resume",sid[-36:]])
            proc = subprocess.run([*args,"-"],
                cwd=cwd,input=prompt.encode(),capture_output=True,timeout=300,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if proc.returncode or not out.exists(): raise ValueError("Codex 调用失败，请检查 CLI 登录、网络与安装路径")
            if d.get("bind"):
                text=out.read_text("utf8")
                thread=next((r.get("thread_id") for r in map(desktop.record,proc.stdout.splitlines())
                             if r.get("type")=="thread.started"),None)
                if d.get("resume"):
                    if thread and thread!=sid[-36:]:
                        raise ValueError("Codex 返回了其他会话，已暂停归档")
                    return dict(text=text)
                row=next((r for r in sessions() if thread and r["session"]==thread),None)
                if row:
                    row.update(active=True,cursor=sessions(row["id"],tail=True)["cursor"])
                result=dict(text=text,source=row)
                if d.get("migrationSource") and row:
                    try:
                        row["nativeProject"]=codex_projects.ensure(folder,thread)
                    except Exception as error:
                        result["groupError"]=str(error)
                return result
            return out.read_text("utf8")
    base = ENDPOINTS[d["provider"]]
    body = dict(model=d["model"],messages=d["messages"])
    req = urllib.request.Request(base+"/chat/completions",json.dumps(body).encode(),
        {"Authorization":"Bearer "+workspace.resolve(d["provider"],d["key"]),"Content-Type":"application/json"})
    try:
        with urllib.request.build_opener(urllib.request.HTTPRedirectHandler()).open(req,timeout=150) as res:
            payload=json.load(res)
            answer=payload["choices"][0]["message"]["content"]
        if not isinstance(answer,str) or not answer.strip(): raise ValueError("模型未返回文字")
        if d.get("collaboration"):
            usage=payload.get("usage") or {}
            return dict(text=answer,inputs=usage.get("prompt_tokens"),outputs=usage.get("completion_tokens"))
        return answer
    except urllib.error.HTTPError as e:
        raise ValueError(f"API 返回 {e.code}，请检查密钥、模型名称、区域和额度")

def route(path,d):
    with workspace.access(path=="/backups" and d.get("action")!="list"):
        if (DATA/".restore").exists():
            raise ValueError("工作空间恢复尚未完成，请重启服务")
        return dispatch(path,d)

def dispatch(path,d):
    if path=="/open-project": return open_project(d)
    if path=="/qwen": return qwen_desktop.handle(d)
    if path=="/channels": return desktop.discover(APPS)
    if path=="/extension-path": return str(ROOT/"extension")
    if path=="/backups": return workspace.handle(DATA,d)
    if path=="/vault": return workspace.vault(d,ENDPOINTS)
    if path=="/agents": return agents.handle(DATA,d,generate)
    if path=="/tools": return hub_tools.handle(DATA,d)
    if path=="/knowledge": return knowledge.handle(DATA,d)
    if path=="/index": return project_index.handle(DATA,d)
    if path=="/snapshots":
        with db() as c:
            c.execute("CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY, owner TEXT, title TEXT, created TEXT, body BLOB)")
            owner=d["owner"]
            if d["action"]=="create":
                payload=zlib.compress(json.dumps(d["task"],ensure_ascii=False).encode())
                return c.execute("INSERT INTO snapshots(owner,title,created,body) VALUES(?,?,datetime('now'),?)",
                                 (owner,d["title"],payload)).lastrowid
            if d["action"]=="list":
                return [dict(id=i,title=title,created=date) for i,title,date in c.execute(
                    "SELECT id,title,created FROM snapshots WHERE owner=? ORDER BY id DESC",(owner,))]
            if d["action"]=="read":
                row=c.execute("SELECT body FROM snapshots WHERE owner=? AND id=?",(owner,d["id"])).fetchone()
                if row: return json.loads(zlib.decompress(row[0]))
            raise ValueError("未找到快照")
    if path=="/state":
        with db() as c:
            rev,body = c.execute("SELECT rev,body FROM workspace").fetchone()
            return dict(rev=rev,state=json.loads(body))
    if path=="/save":
        with db() as c:
            if not c.execute("UPDATE workspace SET body=?,rev=rev+1 WHERE rev=?",(json.dumps(d["state"],ensure_ascii=False),d["rev"])).rowcount:
                raise ValueError("其他窗口已修改数据，请复制未保存内容后刷新")
            return d["rev"]+1
    if path=="/sessions": return sessions(d.get("id"),d.get("cursor"),d.get("client","Codex"),d.get("tail",False))
    if path=="/generate": return generate(d)
    if path=="/launch":
        name = d["name"]
        if name in APPS:
            subprocess.Popen(["explorer.exe","shell:AppsFolder\\"+APPS[name]])
        elif name in SITES:
            subprocess.Popen([r"C:\Program Files\Google\Chrome\Application\chrome.exe",SITES[name]])
        else: raise ValueError("未知客户端")
        return True
    raise ValueError("请求无效")

class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        if sys.stderr is not None:
            super().log_message(fmt,*args)

    def reply(self,body,kind="application/json",code=200):
        self.send_response(code)
        if FROZEN:
            self.send_header("X-ContextHub-Mode","portable" if PORTABLE else "installed")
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
        kind={"/":"text/html","/app.js":"text/javascript","/sync.js":"text/javascript","/memory.js":"text/javascript","/planner.js":"text/javascript","/library.js":"text/javascript","/style.css":"text/css","/desktop.js":"text/javascript","/workspace.css":"text/css"}.get(self.path)
        if self.path=="/collab.js": kind="text/javascript"
        if self.path=="/collab.css": kind="text/css"
        if self.path=="/knowledge.js": kind="text/javascript"
        if self.path=="/knowledge.css": kind="text/css"
        if self.path=="/toolbox.js": kind="text/javascript"
        if self.path=="/toolbox.css": kind="text/css"
        if self.path=="/agents.js": kind="text/javascript"
        if self.path=="/workflow.js": kind="text/javascript"
        if self.path=="/agents.css": kind="text/css"
        if self.path=="/transfer.js": kind="text/javascript"
        if self.path=="/transfer.css": kind="text/css"
        if self.path=="/workbuddy.js": kind="text/javascript"
        if self.path=="/channels.js": kind="text/javascript"
        if self.path=="/assets/context-hub.svg": kind="image/svg+xml"
        if not self.valid() or not kind: return self.send_error(404)
        self.reply((ROOT/(self.path[1:] or "index.html")).read_bytes().replace(b"__TOKEN__",TOKEN.encode()),kind)
    def do_POST(self):
        if not self.valid() or self.headers.get("X-Hub")!=TOKEN: return self.send_error(403)
        try:
            size=int(self.headers["Content-Length"])
            if size>32000000: raise ValueError("工作区超出 32 MB 限制")
            data=json.loads(self.rfile.read(size))
            res=buddy_inbox.handle(db,data,self.server.server_port) if self.path=="/workbuddy" else route(self.path,data)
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
    workspace.recover(DATA)
    print(address,flush=True)
    if "--no-open" not in sys.argv:
        threading.Timer(.4,webbrowser.open,args=(address,)).start()
    server.serve_forever()
