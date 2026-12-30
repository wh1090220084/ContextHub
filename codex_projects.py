"""Native Codex projects via the local app-server JSON-RPC protocol."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import uuid


@contextmanager
def server():
    cmd = shutil.which("codex.cmd")
    if not cmd:
        raise ValueError("未找到 Codex CLI")
    js = Path(cmd).parent / "node_modules/@openai/codex/bin/codex.js"
    proc = subprocess.Popen(["node", str(js), "app-server"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    timer = threading.Timer(45, proc.kill)
    timer.start()
    seq = 0

    def rpc(method, **params):
        nonlocal seq
        seq += 1
        msg = dict(jsonrpc="2.0",method=method,params=params)
        if method!="initialized":
            msg["id"]=seq
        proc.stdin.write(json.dumps(msg).encode()+b"\n")
        proc.stdin.flush()
        if method=="initialized":
            return
        for line in proc.stdout:
            res=json.loads(line)
            if res.get("id")!=seq or "method" in res:
                continue
            if "error" in res:
                raise ValueError(method+" · "+res["error"]["message"][:180])
            return res["result"]
        raise ValueError("本机 Codex 项目接口不可用")
    try:
        rpc("initialize",clientInfo=dict(name="ContextHub",version="1.0.0"),
            capabilities=dict(experimentalApi=True))
        rpc("initialized")
        yield rpc
    finally:
        timer.cancel()
        proc.stdin.close()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()


def projects(rpc):
    cursor=None
    while True:
        result=rpc("project/list",cursor=cursor,limit=100)
        yield from result["data"]
        cursor=result.get("nextCursor")
        if not cursor:
            break


def ensure(folder, thread=None):
    folder=Path(folder).resolve(strict=True)
    with server() as rpc:
        matched=[p for p in projects(rpc) if any(Path(r["path"])==folder for r in p["roots"])]
        if len(matched)>1:
            raise ValueError("多个 Codex 项目使用同一路径，请先确认目标")
        if thread:
            info=rpc("thread/read",threadId=thread,includeTurns=False)["thread"]
            if Path(info["cwd"]).resolve()!=folder:
                raise ValueError("会话工作目录不同，未更改归属")
            if info.get("projectId") and (not matched or info["projectId"]!=matched[0]["id"]):
                raise ValueError("会话已有其他项目归属，未移动")
        if not matched:
            key=str(uuid.uuid5(uuid.NAMESPACE_URL,"ContextHub:"+os.path.normcase(str(folder))))
            rpc("project/create",name=folder.name,roots=[dict(path=str(folder))],idempotencyKey=key)
            matched=[p for p in projects(rpc) if any(Path(r["path"])==folder for r in p["roots"])]
            if len(matched)!=1:
                raise ValueError("未确认 Codex 原生项目")
        project=matched[0]
        if thread:
            if info.get("projectId")!=project["id"]:
                rpc("thread/metadata/update",threadId=thread,projectId=project["id"])
            check=rpc("thread/read",threadId=thread,includeTurns=False)["thread"]
            if check.get("projectId")!=project["id"]:
                raise ValueError("会话已存在，但未确认归组")
        return dict(id=project["id"],name=project["name"],cwd=str(folder),thread=thread)
