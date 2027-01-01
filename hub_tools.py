"""Project-scoped local tools and a short-lived MCP stdio client/server."""
import asyncio
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

import knowledge
import project_index
import remote_mcp

VERSION="2025-06-18"
VERSIONS=(VERSION,"2025-03-26","2024-11-05","2025-11-25")
HERE=Path(__file__).resolve()
SKILL_ROOTS=[Path.home()/".codex"/"skills",Path.home()/".agents"/"skills"]
BUILTIN="local"
LIMIT=24000


def spec(name,description,key=None):
    schema={"type":"object","additionalProperties":False,"properties":{}}
    if key:
        schema["properties"][key]={"type":"string","minLength":1,"maxLength":6000}
        schema["required"]=[key]
    return dict(name=name,description=description,inputSchema=schema,annotations={"readOnlyHint":True})


TOOLS=[
    spec("knowledge_search","在本项目已导入的文档中检索，返回前五条原文及位置。","query"),
    spec("project_search","在已关联的项目索引内查找文件和代码片段。","query"),
    spec("git_status","查看当前项目分支、提交和索引内的文件改动。"),
    spec("project_memory","读取项目共享记忆及各任务手写进度。"),
    spec("text_stats","计算文字字符数、行数、中文字符和英文单词数量。","text"),
]


def project(data,owner):
    with closing(sqlite3.connect(data/"hub.db",timeout=10)) as c:
        row=c.execute("SELECT body FROM workspace WHERE id=1").fetchone()
    for p in (json.loads(row[0]) or {}).get("projects",[]):
        if owner and p.get("kbId")==owner:return p
    raise ValueError("项目不存在，请刷新工作空间")


def connect(data):
    c=sqlite3.connect(data/"tools.db",timeout=15)
    c.row_factory=sqlite3.Row
    c.executescript("""
        CREATE TABLE IF NOT EXISTS servers(owner TEXT,id TEXT,name TEXT,argv TEXT,tools TEXT,
            PRIMARY KEY(owner,id), UNIQUE(owner,name));
        CREATE TABLE IF NOT EXISTS grants(owner TEXT,server TEXT,tool TEXT,PRIMARY KEY(owner,server,tool));
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,owner TEXT,task TEXT,server TEXT,tool TEXT,
            ts INTEGER,elapsed INTEGER,ok INTEGER,result TEXT);
        CREATE INDEX IF NOT EXISTS by_project ON runs(owner,ts);
    """)
    return c


def allowed(c,owner,server,tool):
    return bool(c.execute("SELECT 1 FROM grants WHERE owner=? AND server=? AND tool=?",(owner,server,tool)).fetchone())


def local_call(data,owner,name,args):
    p=project(data,owner)
    with closing(connect(data)) as c:
        if not allowed(c,owner,BUILTIN,name):raise ValueError("当前项目未授权该工具")
    query=args.get("query","")
    if name=="knowledge_search":
        rows=knowledge.handle(data,dict(action="search",query=query,scope=[owner],kind="文档"))
        return [dict(name=r["name"],location=r["loc"],text=r["text"]) for r in rows[:5]]
    if name in ("project_search","git_status"):
        if not p.get("root"):raise ValueError("请先关联项目目录")
        if name=="git_status":return project_index.handle(data,dict(action="git",root=p["root"]))
        return project_index.handle(data,dict(action="search",roots=[p["root"]],q=query))[:8]
    if name=="project_memory":
        return dict(memory=p.get("memory",""),tasks=[dict(name=t["name"],notes=t.get("notes","")) for t in p["tasks"]])
    if name=="text_stats":
        s=args["text"]
        return dict(characters=len(s),lines=len(s.splitlines()),chinese=len(re.findall(r"[\u4e00-\u9fff]",s)),words=len(re.findall("[A-Za-z]+",s)))
    raise ValueError("未知工具")


def serve(data,owner):
    for raw in sys.stdin.buffer:
        request={}
        try:
            request=json.loads(raw)
            if "id" not in request: continue
            method=request.get("method")
            params=request.get("params",{})
            if method=="initialize":
                version=params.get("protocolVersion")
                result=dict(protocolVersion=version if version in VERSIONS else VERSION,
                    capabilities={"tools":{}},serverInfo={"name":"ContextHub","version":"1.2.1"})
            elif method=="ping":result={}
            elif method=="tools/list":result=dict(tools=TOOLS)
            elif method=="tools/call":
                try:
                    data_out=local_call(data,owner,params["name"],params.get("arguments",{}))
                    result=dict(content=[dict(type="text",text=json.dumps(data_out,ensure_ascii=False,indent=2))])
                except Exception as exc:
                    result=dict(isError=True,content=[dict(type="text",text=str(exc) if isinstance(exc,ValueError) else "本地工具未完成")])
            else:raise ValueError("未知方法")
            response={"result":result}
        except Exception:
            response={"error":{"code":-32601,"message":"Unsupported request"}}
        response.update(jsonrpc="2.0",id=request.get("id"))
        sys.stdout.buffer.write((json.dumps(response,ensure_ascii=False)+"\n").encode())
        sys.stdout.buffer.flush()


async def protocol(rpc,method,params):
    init=await rpc(1,"initialize",dict(protocolVersion=VERSION,capabilities={},clientInfo=dict(name="ContextHub",version="1.2.1")))
    if init.get("protocolVersion") not in VERSIONS or "tools" not in init.get("capabilities",{}):
        raise ValueError("服务未声明兼容版本或工具能力")
    await rpc(None,"notifications/initialized",{})
    if method=="tools/list":
        tools=[]
        cursor=None
        for i in range(20):
            page=await rpc(i+2,method,dict(cursor=cursor) if cursor else {})
            tools.extend(page["tools"])
            cursor=page.get("nextCursor")
            if not cursor:return tools
        raise ValueError("工具清单超过 20 页")
    result=await rpc(2,method,params)
    pieces=[item["text"] for item in result.get("content",[]) if item.get("type")=="text"]
    text="\n".join(pieces)
    if not text and "structuredContent" in result:text=json.dumps(result["structuredContent"],ensure_ascii=False,indent=2)
    if result.get("isError"):raise ValueError(text[:500] or "MCP 工具返回错误")
    return text or "工具已完成，无文本结果。"


async def exchange(argv,method,params,timeout=45,token=""):
    if argv[0].startswith("https://"):
        session=remote_mcp.Session(argv[0],timeout,token)
        async def remote(number,name,options):
            return await asyncio.to_thread(session.request,number,name,options)
        try:
            return await asyncio.wait_for(protocol(remote,method,params),timeout)
        except (asyncio.TimeoutError,OSError):
            raise ValueError("远程 MCP 连接失败或超时")
    # No shell, no API keys or other credentials inherited from the parent environment.
    env={key:os.environ[key] for key in ("PATH","SystemRoot","TEMP","TMP","HOME","USERPROFILE","LOCALAPPDATA","APPDATA","LANG") if key in os.environ}
    env["PYTHONUTF8"]="1"
    proc=await asyncio.create_subprocess_exec(*argv,cwd=str(Path(argv[0]).parent),env=env,
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),limit=2*1024*1024)
    async def write(payload):
        proc.stdin.write((json.dumps(dict(jsonrpc="2.0",**payload),ensure_ascii=False)+"\n").encode())
        await proc.stdin.drain()
    async def rpc(number,method,params):
        if number is None:
            return await write(dict(method=method))
        await write(dict(id=number,method=method,params=params))
        while True:
            raw=await proc.stdout.readline()
            if not raw:raise ValueError("MCP 服务提前退出，请检查启动文件和参数")
            reply=json.loads(raw)
            if "method" in reply:
                if "id" in reply:
                    await write(dict(id=reply["id"],**({"result":{}} if reply["method"]=="ping" else
                        {"error":{"code":-32601,"message":"Not supported"}})))
                continue
            if reply.get("id")!=number:continue
            if "error" in reply:raise ValueError(str(reply["error"].get("message","MCP 请求失败"))[:300])
            return reply["result"]
    try:
        return await asyncio.wait_for(protocol(rpc,method,params),timeout)
    except asyncio.TimeoutError:raise ValueError("MCP 等待超时，已终止服务进程")
    finally:
        proc.stdin.close()
        try:await asyncio.wait_for(proc.wait(),1.5)
        except asyncio.TimeoutError:
            if proc.returncode is None:proc.kill()
            await proc.wait()


def fingerprint(path):
    return hashlib.sha256(str(path).encode()).hexdigest()


def skills():
    for root in SKILL_ROOTS:
        for f in sorted(root.glob("*/SKILL.md")):
            if f.parent.name.startswith("."):continue
            try:
                if f.resolve().parent.parent!=root.resolve() or f.stat().st_size>131072:continue
                yield fingerprint(f),f
            except OSError:continue


def command(config):
    if config.get("url"):
        url=config["url"].strip()
        if not url.startswith("https://"):raise ValueError("远程服务需要 https:// 地址")
        remote_mcp.endpoint(url)
        return [url]
    path=Path(config.get("path",""))
    args=config.get("args",[])
    if not path.is_absolute() or str(path).startswith(("\\\\","//")) or not path.is_file():
        raise ValueError("请选择可信的本地文件绝对路径")
    if not isinstance(args,list) or len(args)>40 or not all(isinstance(s,str) and len(s)<=2048 for s in args):
        raise ValueError("参数应为 JSON 字符串数组，最多 40 项")
    path=path.resolve()
    if path.suffix.lower()==".py":
        python=shutil.which("python.exe") if getattr(sys,"frozen",False) else sys.executable
        if not python:raise ValueError("外部 Python MCP 工具需要单独安装 Python")
        prefix=[python]
    elif path.suffix.lower() in (".js",".mjs",".cjs"):
        node=shutil.which("node")
        if not node:raise ValueError("未找到 Node.js")
        prefix=[node]
    elif path.suffix.lower()==".exe":prefix=[]
    else:raise ValueError("支持 .py、.js、.mjs、.cjs 和 .exe 入口")
    return prefix+[str(path)]+args


def catalog(c,owner,data):
    from hub_runtime import worker
    local=dict(id=BUILTIN,name="ContextHub · 本地",tools=TOOLS,
               argv=worker(HERE)+["--stdio",str(data.resolve()),owner])
    servers=[local]
    for row in c.execute("SELECT * FROM servers WHERE owner=?",(owner,)):
        servers.append(dict(id=row["id"],name=row["name"],argv=json.loads(row["argv"]),tools=json.loads(row["tools"])))
    for s in servers:
        s["remote"]=s["argv"][0].startswith("https://")
        s["granted"]=[r[0] for r in c.execute("SELECT tool FROM grants WHERE owner=? AND server=?",(owner,s["id"]))]
    return servers


def validate(schema,arguments):
    if not isinstance(arguments,dict):raise ValueError("参数必须为 JSON 对象")
    if len(json.dumps(arguments,ensure_ascii=False))>32000:raise ValueError("单次工具参数过长")
    def check(value):
        if isinstance(value,dict):
            if any(k in value for k in ("$ref","$dynamicRef","$recursiveRef")):
                raise ValueError("请使用展开的参数结构，不支持外部或递归引用")
            for child in value.values():check(child)
        elif isinstance(value,list):
            for child in value:check(child)
    check(schema)
    try:
        import jsonschema
        jsonschema.validate(arguments,schema)
    except ImportError:raise ValueError("请安装 jsonschema 以校验工具参数")
    except jsonschema.ValidationError as exc:raise ValueError("参数不符合工具定义："+str(exc.message)[:240])
    except jsonschema.SchemaError:raise ValueError("服务的参数定义无效")


def handle(data,d,*,receipt=None):
    action=d["action"]
    if action=="capabilities":
        return dict(codex=bool(shutil.which("codex.cmd") and shutil.which("node")),node=bool(shutil.which("node")))
    if action=="skills":
        return [dict(id=i,name=f.parent.name,location=f.parent.parent.parent.name) for i,f in skills()]
    if action=="skill":
        for i,f in skills():
            if i==d["id"]:return f.read_text(encoding="utf-8-sig")
        raise ValueError("没有找到该 Skill")
    owner=d["owner"]
    project(data,owner)
    with closing(connect(data)) as c,c:
        servers=catalog(c,owner,data)
        if action=="list":return servers
        if action=="history":
            return [dict(r) for r in c.execute("SELECT * FROM runs WHERE owner=? ORDER BY ts DESC LIMIT 100",(owner,))]
        if action=="register":
            name=d["name"].strip()
            if not name or len(name)>60 or any(s["name"]==name for s in servers):raise ValueError("请填写未使用的服务名称")
            argv=command(d)
            c.execute("INSERT INTO servers VALUES(?,?,?,?,?)",(owner,uuid.uuid4().hex,name,json.dumps(argv),"[]"))
            return True
        srv=next((s for s in servers if s["id"]==d["server"]),None)
        if not srv:raise ValueError("当前项目没有该服务")
        ident=srv["id"]
        if action=="remove" and ident!=BUILTIN:
            c.execute("DELETE FROM grants WHERE owner=? AND server=?",(owner,ident))
            c.execute("DELETE FROM servers WHERE owner=? AND id=?",(owner,ident))
            return True
        if action=="discover" and ident!=BUILTIN:
            if d.get("confirmed") is not True:raise ValueError("请确认启动服务")
            found=asyncio.run(exchange(srv["argv"],"tools/list",{},token=d.get("token","")))
            names=[t.get("name","") for t in found]
            if len(found)>200 or len(set(names))!=len(found) or not all(isinstance(n,str) and n for n in names):
                raise ValueError("工具名重复、缺失或数量超过 200")
            if len(json.dumps(found))>1000000:raise ValueError("工具定义超过大小限制")
            c.execute("UPDATE servers SET tools=? WHERE owner=? AND id=?",(json.dumps(found),owner,ident))
            c.execute("DELETE FROM grants WHERE owner=? AND server=?",(owner,ident))
            return len(found)
        tool=next((item for item in srv["tools"] if item["name"]==d.get("tool")),None)
        if not tool:raise ValueError("工具不存在，请重新发现")
        key=(owner,ident,tool["name"])
        if action=="grant":
            if d["enabled"] is True:c.execute("INSERT OR IGNORE INTO grants VALUES(?,?,?)",key)
            else:c.execute("DELETE FROM grants WHERE owner=? AND server=? AND tool=?",key)
            return True
        if action!="call" or d.get("confirmed") is not True or not allowed(c,*key):
            raise ValueError("请先在当前项目授权并确认调用")
        if receipt:
            previous=c.execute("SELECT * FROM runs WHERE id=? AND owner=? AND task=? AND tool=?",
                (receipt,owner,d["task"],tool["name"])).fetchone()
            if previous:
                return dict(previous)
        start=time.monotonic()
        try:
            validate(tool.get("inputSchema",{"type":"object"}),d["args"])
            result=asyncio.run(exchange(srv["argv"],"tools/call",dict(name=tool["name"],arguments=d["args"]),token=d.get("token","")))
            ok=True
        except Exception as exc:
            result=str(exc) if isinstance(exc,ValueError) else "工具启动或通信失败，请核对服务配置"
            ok=False
        if len(result)>LIMIT:result=result[:LIMIT]+"\n[输出已截断]"
        row=dict(id=receipt or uuid.uuid4().hex,owner=owner,task=d["task"],server=srv["name"],tool=tool["name"],
                 ts=int(time.time()*1000),elapsed=int((time.monotonic()-start)*1000),ok=ok,result=result)
        c.execute("INSERT INTO runs VALUES(:id,:owner,:task,:server,:tool,:ts,:elapsed,:ok,:result)",row)
        return row


if __name__=="__main__" and len(sys.argv)==4 and sys.argv[1]=="--stdio":
    serve(Path(sys.argv[2]),sys.argv[3])
