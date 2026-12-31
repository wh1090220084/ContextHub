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
def server(timeout=45):
    cmd = shutil.which("codex.cmd")
    if not cmd:
        raise ValueError("未找到 Codex CLI")
    js = Path(cmd).parent / "node_modules/@openai/codex/bin/codex.js"
    proc = subprocess.Popen(["node", str(js), "app-server"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    seq = 0

    pending = []

    def receive():
        for line in proc.stdout:
            res=json.loads(line)
            if "method" in res and "id" in res:
                # Never grant an interactive approval on behalf of the user.
                denial=dict(id=res["id"],error=dict(code=-32601,message="Interactive request unavailable"))
                proc.stdin.write(json.dumps(denial).encode()+b"\n")
                proc.stdin.flush()
                continue
            yield res
        raise ValueError("Codex 连接中断或超时，请先核对原会话，避免重复发送")

    def events():
        yield from pending
        pending.clear()
        yield from receive()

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
        for res in receive():
            if "method" in res and timeout>45:
                pending.append(res)
            if res.get("id")!=seq or "method" in res:
                continue
            if "error" in res:
                raise ValueError(method+" · "+res["error"]["message"][:180])
            return res["result"]
        raise ValueError("本机 Codex 项目接口不可用")
    try:
        rpc.events=events
        rpc("initialize",clientInfo=dict(name="ContextHub",version="1.2.1"),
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


def original_folder(thread):
    """Verify the original rollout when Desktop assigned a projectless working directory."""
    if str(uuid.UUID(thread)) != thread:
        return None
    root = Path.home()/".codex"/"sessions"
    files = list(root.rglob(f"rollout-*-{thread}.jsonl"))
    if len(files) != 1 or not files[0].resolve().is_relative_to(root.resolve()):
        return None
    with files[0].open("rb") as stream:
        row = json.loads(stream.readline(1048576))
    info = row.get("payload", {})
    if row.get("type") == "session_meta" and info.get("id") == thread and info.get("cwd"):
        return Path(info["cwd"]).resolve()


def open_workspace(folder):
    """Ask Desktop to open the verified folder. CLI success is not sidebar confirmation."""
    cmd = shutil.which("codex.cmd")
    if not cmd:
        return False
    js = Path(cmd).parent/"node_modules/@openai/codex/bin/codex.js"
    try:
        result = subprocess.run(["node",str(js),"app",str(folder)],capture_output=True,
                                timeout=15,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return result.returncode == 0
    except (OSError,subprocess.TimeoutExpired):
        return False


def listing(rpc, project, thread):
    try:
        rows=rpc("thread/list",projectId=project,includedThreadIds=[thread],limit=100)["data"]
        return any(row["id"]==thread for row in rows)
    except (ValueError, OSError, KeyError):
        return None


def inspect_thread(thread):
    if str(uuid.UUID(thread)) != thread:
        raise ValueError("无效的会话编号")
    with server() as rpc:
        info=rpc("thread/read",threadId=thread,includeTurns=False)["thread"]
        project=next((p for p in projects(rpc) if p["id"]==info.get("projectId")),None)
        if not project:
            raise ValueError("未确认原生项目归属")
        return dict(id=project["id"],name=project["name"],thread=thread,
                    listed=listing(rpc,project["id"],thread),
                    cwdMatches=any(Path(r["path"]).resolve()==Path(info["cwd"]).resolve()
                                   for r in project["roots"]))


def ensure(folder, thread=None, name=None):
    folder=Path(folder).resolve(strict=True)
    with server() as rpc:
        matched=[p for p in projects(rpc) if any(Path(r["path"])==folder for r in p["roots"])]
        if len(matched)>1:
            raise ValueError("多个 Codex 项目使用同一路径，请先确认目标")
        if thread:
            info=rpc("thread/read",threadId=thread,includeTurns=False)["thread"]
            if Path(info["cwd"]).resolve()!=folder and original_folder(thread)!=folder:
                raise ValueError("会话工作目录不同，未更改归属")
            if info.get("projectId") and (not matched or info["projectId"]!=matched[0]["id"]):
                raise ValueError("会话已有其他项目归属，未移动")
        if not matched:
            key=str(uuid.uuid5(uuid.NAMESPACE_URL,"ContextHub:"+os.path.normcase(str(folder))))
            try:
                rpc("project/create",name=name or folder.name,roots=[dict(path=str(folder))],idempotencyKey=key)
            except ValueError as exc:
                if not str(exc).startswith("project/create · idempotency key refers to deleted project:"):
                    raise
                # A removed project permanently reserves its original creation key.
                if not any(Path(r["path"])==folder for p in projects(rpc) for r in p["roots"]):
                    rpc("project/create",name=name or folder.name,roots=[dict(path=str(folder))],idempotencyKey=str(uuid.uuid4()))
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
        result=dict(id=project["id"],name=project["name"],cwd=str(folder),thread=thread)
        if thread:
            result.update(listed=listing(rpc,project["id"],thread),
                          cwdMatches=Path(check["cwd"]).resolve()==folder)
        return result
