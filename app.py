import json, os, secrets, shutil, sqlite3, subprocess, sys, tempfile, threading, urllib.request, urllib.error, webbrowser
import hashlib
from urllib.parse import urlsplit
import uuid
import worktrees
import project_index
import desktop
import codex_projects
import codex_chat
import qwen_desktop
import knowledge
import hub_tools
import computer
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
    result=codex_projects.ensure(folder,d.get("thread"))
    if d.get("desktop"):
        result["openRequested"]=codex_projects.open_workspace(folder)
    return result


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def custom_base(raw):
    raw = raw.strip().rstrip("/")
    if not raw or any(c in raw for c in "\\?#@") or any(ord(c)<33 or ord(c)>126 for c in raw):
        raise ValueError("请输入不含账号、密钥和查询参数的 API 地址")
    try:
        url = urlsplit(raw)
        if not url.hostname or url.port == 0 or "%" in url.netloc:
            raise ValueError
    except ValueError:
        raise ValueError("API 地址或端口无效") from None
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("localhost","127.0.0.1","::1")):
        raise ValueError("请使用 HTTPS 地址，仅本机允许 HTTP")
    path = url.path.removesuffix("/chat/completions").rstrip("/")
    return f"{url.scheme}://{url.netloc.lower()}{path or '/v1'}"


def custom_scope(base):
    return "custom-" + hashlib.sha256(base.encode()).hexdigest()


def model_request(provider, key, body=None):
    if provider == "自定义":
        base = custom_base(key["baseUrl"])
        token = workspace.resolve(custom_scope(base), key["token"])
    else:
        base = ENDPOINTS[provider]
        token = workspace.resolve(provider, key)
    if not token or any(ord(c)<33 or ord(c)>126 for c in token):
        raise ValueError("请填写有效的 Token，无需 Bearer 前缀")
    listing = body is None
    req = urllib.request.Request(base+("/models" if listing else "/chat/completions"),
        None if listing else json.dumps(body).encode(),
        {"Authorization":"Bearer "+token,"Content-Type":"application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=15 if listing else 150) as res:
            result = json.load(res)
            if isinstance(result,dict):
                return result
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            raise ValueError("接口发生重定向，请直接填写最终 API 地址")
        hint = {401:"请检查 Token",403:"请检查访问权限",429:"请检查限流和额度"}.get(e.code,
                "请检查接口地址，若不支持模型列表可手填模型 ID" if listing else "请检查接口地址、模型名称和额度")
        raise ValueError(f"API 返回 {e.code}，{hint}")
    except (OSError, urllib.error.URLError):
        raise ValueError("无法连接模型接口，请检查网络、地址和证书")
    except ValueError:
        pass
    raise ValueError("模型接口未返回有效的 JSON 对象，请检查 API 地址")


def custom_api(d):
    base = custom_base(d["baseUrl"])
    if d["action"] == "validate":
        return base
    if d["action"] == "list":
        rows = model_request("自定义",d).get("data")
        ids = sorted({row["id"] for row in rows if isinstance(row,dict)
                      and isinstance(row.get("id"),str) and 0<len(row["id"])<=160}) if isinstance(rows,list) else []
        if not ids:
            raise ValueError("没有可用的模型列表，请手动填写模型 ID")
        return ids
    scope = custom_scope(base)
    return workspace.vault(dict(d,provider=scope),[scope])


def generate(d):
    prompt = d["prompt"]
    if d["provider"]=="Codex":
        sid=d.get("resume")
        bind=d.get("bind")
        origin=d.get("migrationSource")
        resume=None
        native=None
        folder=None
        if sid:
            if not desktop.UUID.fullmatch(sid[-36:]):
                raise ValueError("无效的 Codex 会话")
            path=next((f for f in (HOME/"sessions").rglob("rollout-*.jsonl") if f.stem==sid),None)
            if not path:
                raise ValueError("未找到对应的 Codex 会话")
            resume=sid[-36:]
        if bind and origin:
            folder=migration_folder(origin)
            native=codex_projects.ensure(folder,resume)
        elif bind and not resume:
            root=DATA.resolve()
            folder=root/"codex-projects"/str(uuid.UUID(d["project"]))
            if not folder.resolve().is_relative_to(root):
                raise ValueError("工作目录无效")
            folder.mkdir(parents=True,exist_ok=True)
            native=codex_projects.ensure(folder,name=(d.get("projectName") or "")[:100])
        thread,text=codex_chat.run(prompt,folder,resume=resume,
            project=native["id"] if native else None,request=d.get("request"),
            title=d.get("title"),ephemeral=not (bind or resume))
        if not bind:
            return text
        result=dict(text=text)
        if resume:
            if native:
                result["nativeProject"]=native
            return result
        row=next((r for r in sessions() if r["session"]==thread),None)
        if row:
            row.update(active=True,cursor=sessions(row["id"],tail=True)["cursor"])
            if native:
                row["nativeProject"]=dict(native,thread=thread)
                if origin and not d.get("batch"):
                    row["nativeProject"]["openRequested"]=codex_projects.open_workspace(folder)
        result["source"]=row
        return result
    body = dict(model=d["model"],messages=d["messages"])
    payload = model_request(d["provider"],d["key"],body)
    try:
        answer=payload["choices"][0]["message"]["content"]
        if not isinstance(answer,str) or not answer.strip(): raise ValueError("模型未返回文字")
        if d.get("collaboration"):
            usage=payload.get("usage") or {}
            return dict(text=answer,inputs=usage.get("prompt_tokens"),outputs=usage.get("completion_tokens"))
        return answer
    except (KeyError,IndexError,TypeError):
        raise ValueError("未收到对话内容，请确认模型支持 Chat Completions")

def route(path,d):
    with workspace.access(path=="/backups" and d.get("action")!="list"):
        if (DATA/".restore").exists():
            raise ValueError("工作空间恢复尚未完成，请重启服务")
        return dispatch(path,d)

def reserve_delivery(value):
    # Commit before leaving the process. Never replay an ambiguous external action.
    if not isinstance(value,str) or len(value)!=36 or str(uuid.UUID(value))!=value:
        raise ValueError("请求编号无效")
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS delivery_guard(id TEXT PRIMARY KEY, created INTEGER)")
        if not con.execute("INSERT OR IGNORE INTO delivery_guard VALUES(?,strftime('%s','now'))",(value,)).rowcount:
            raise ValueError("本轮请求已登记，请核对原会话，不会重复发送")

def dispatch(path,d):
    if path=="/worktrees": return worktrees.handle(DATA,d,generate)
    if path=="/activity": return agents.activity(DATA)+worktrees.activity(DATA)
    if path=="/delivery-claim":
        reserve_delivery(d.get("deliveryId"))
        return True
    if "deliveryId" in d and (path=="/generate" or path=="/qwen" and d.get("action")=="send"):
        reserve_delivery(d["deliveryId"])
    if path=="/computer": return computer.handle(d)
    if path=="/open-project": return open_project(d)
    if path=="/qwen": return qwen_desktop.handle(d)
    if path=="/extension-path": return str(ROOT/"extension")
    if path=="/backups": return workspace.handle(DATA,d)
    if path=="/vault": return workspace.vault(d,ENDPOINTS)
    if path=="/custom-api": return custom_api(d)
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
            state=json.loads(body)
            agents.project_results(DATA,state)
            return dict(rev=rev,state=state)
    if path=="/save":
        with db() as c:
            if not c.execute("UPDATE workspace SET body=?,rev=rev+1 WHERE rev=?",(json.dumps(d["state"],ensure_ascii=False),d["rev"])).rowcount:
                raise ValueError("其他窗口已修改数据，请复制未保存内容后刷新")
            return d["rev"]+1
    if path=="/sessions": return sessions(d.get("id"),d.get("cursor"),d.get("client","Codex"),d.get("tail",False))
    if path=="/codex-progress": return codex_chat.status(d["request"])
    if path=="/codex-project-status": return codex_projects.inspect_thread(d["thread"])
    if path=="/generate": return generate(d)
    if path=="/launch":
        name = "ChatGPT" if d["name"]=="Codex CLI" else d["name"]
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
        if self.path=="/worktrees.js": kind="text/javascript"
        if self.path=="/worktrees.css": kind="text/css"
        if self.path=="/activity.js": kind="text/javascript"
        if self.path=="/activity.css": kind="text/css"
        if self.path=="/delivery_runtime.js": kind="text/javascript"
        if self.path=="/channels.js": kind="text/javascript"
        if self.path=="/computer.js": kind="text/javascript"
        if self.path=="/task_agent.js": kind="text/javascript"
        if self.path=="/assets/context-hub.svg": kind="image/svg+xml"
        if not self.valid() or not kind: return self.send_error(404)
        self.reply((ROOT/(self.path[1:] or "index.html")).read_bytes().replace(b"__TOKEN__",TOKEN.encode()),kind)
    def do_POST(self):
        if not self.valid() or self.headers.get("X-Hub")!=TOKEN: return self.send_error(403)
        try:
            size=int(self.headers["Content-Length"])
            if size>32000000: raise ValueError("工作区超出 32 MB 限制")
            data=json.loads(self.rfile.read(size))
            res=buddy_inbox.handle(db,data,self.server.server_port,reserve_delivery) if self.path=="/workbuddy" else route(self.path,data)
            self.reply(json.dumps(res).encode())
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            return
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
    if os.name=="nt":
        threading.Thread(target=computer.shortcuts,args=(lambda:webbrowser.open(address+"#computer"),),daemon=True).start()
    print(address,flush=True)
    if "--no-open" not in sys.argv:
        threading.Timer(.4,webbrowser.open,args=(address,)).start()
    server.serve_forever()
