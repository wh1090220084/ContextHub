"""One foreground-independent Windows UI Automation operation per request."""
import hashlib
import time
import json
import re
import subprocess
import sys
import threading
from pathlib import Path

_LOCK = threading.Lock()
_TAG = re.compile(r"\[ContextHub [0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\]")


def handle(data):
    action = data.get("action")
    tag = data.get("tag", "")
    previous = data.get("previous") or ""
    prompt = data.get("prompt", "")
    project = data.get("project", "")
    if project and (not isinstance(project,str) or len(project)>100 or project.strip(" .")!=project
                    or re.search(r'[<>:"/\\|?*\x00-\x1f]',project)
                    or re.match(r'(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)',project)):
        raise ValueError("请使用有效的本地项目名，不能含有路径或特殊字符")
    if (action not in ("poll", "send", "sessions") or (action!="sessions" and not _TAG.fullmatch(tag))
            or (previous and not _TAG.fullmatch(previous))
            or (action == "send" and (not prompt.strip() or tag in prompt))):
        raise ValueError("无效的 Qwen 桌面请求")
    if sys.platform != "win32":
        return dict(status="unsent", problem="Qwen 桌面发送需要 Windows")
    script = Path(__file__).with_suffix(".ps1")
    payload = dict(action=action, tag=tag, previous=previous, prompt=prompt, project=project)
    if project and action=="send":
        from hub_runtime import DATA
        folder = DATA/"qwen-projects"/project
        if folder.resolve() != DATA.resolve()/"qwen-projects"/project:
            raise ValueError("Qwen 目录已重定向，请检查项目路径")
        payload["folder"] = str(folder)
    if action=="sessions":
        payload.update(sid=data.get("sid"),open=bool(data.get("open")))
    with _LOCK:
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(script)],
                input=json.dumps(payload).encode(), capture_output=True, timeout=45,
                creationflags=subprocess.CREATE_NO_WINDOW, check=True)
            return json.loads(result.stdout.decode("utf-8-sig"))
        except (OSError, subprocess.SubprocessError, ValueError):
            return dict(status="unknown", problem="无法核对 Qwen 桌面状态，请检查客户端和 PowerShell 权限。不会自动重发。")


def sessions(sid=None, cursor=None, tail=False):
    result = handle({"action":"sessions","sid":sid,"open":sid is not None and cursor is None})
    client = "Qwen 桌面版"
    if not sid and result.get("catalog"):
        catalog = result["catalog"]
        return [dict(client=client,id=row["id"],name=row["name"],session=row["project"] or "所有对话",
                     cwd="",modified=0,selected=row["active"]) for row in catalog]
    rows = result.get("messages") or []
    if not rows:
        if sid:
            raise ValueError(result.get("problem") or "请在 Qwen 打开已关联的对话")
        return []
    client = "Qwen 桌面版"
    messages = [dict(source=client, role=r["role"], text=r["text"]) for r in rows]
    def fingerprint(n):
        return hashlib.sha256(json.dumps(messages[:n],ensure_ascii=False).encode()).hexdigest()
    key = sid if sid and sid.startswith("QwenUI:") else "Qwen:" + fingerprint(2)
    if not sid:
        return [dict(client=client,id=key,name=messages[0]["text"][:50],session="当前窗口可见对话",
                     cwd="",modified=int(time.time()*1000))]
    offset = (cursor or {}).get("offset",0)
    if key != sid or (offset and (offset>len(messages) or fingerprint(offset)!=cursor.get("anchor"))):
        raise ValueError("当前 Qwen 对话或可见历史已变化，请重新打开原对话")
    return dict(messages=[] if tail else messages[offset:],cursor=dict(offset=len(messages),anchor=fingerprint(len(messages))))
