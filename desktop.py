"""Read-only desktop session discovery. No writes to external clients."""
import hashlib
import json
import re
import subprocess
import shutil
import sys
import time
from pathlib import Path

ROOTS = {"WorkBuddy": Path.home()/".workbuddy"/"projects",
         "WorkBuddy AI": Path.home()/".workbuddy-ai"/"projects"}
UUID = re.compile(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}")
QUERY = re.compile(r"<user_query>(.*?)</user_query>", re.S)

_discovery=(0,{})

def discover(apps):
    global _discovery
    if time.monotonic()<_discovery[0]:
        return _discovery[1]
    result={"Codex CLI":{"installed":bool(shutil.which("codex.cmd"))}}
    if sys.platform=="win32":
        script="""$ErrorActionPreference='Stop'
        Get-Process | Where-Object {$_.ProcessName -in 'ChatGPT','WorkBuddy-app','WorkBuddyAI-app','Qwen'} | Select-Object -ExpandProperty ProcessName -Unique
        Get-StartApps | Where-Object {$_.Name -in 'ChatGPT','WorkBuddy','WorkBuddy AI','Qwen'} | Select-Object -ExpandProperty AppID"""
        try:
            names=subprocess.check_output(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                creationflags=subprocess.CREATE_NO_WINDOW,timeout=10,stderr=subprocess.DEVNULL).decode("ascii","ignore").splitlines()
            for name,process in {"Qwen 桌面版":"Qwen","ChatGPT":"ChatGPT","WorkBuddy":"WorkBuddy-app","WorkBuddy AI":"WorkBuddyAI-app"}.items():
                result[name]=dict(installed=apps[name] in names or process in names,running=process in names)
        except (OSError,subprocess.SubprocessError):
            pass
    _discovery=(time.monotonic()+55,result)
    return result


def files(client):
    root = ROOTS[client]
    if not root.is_dir():
        return
    for file in root.glob("*/*.jsonl"):
        if not UUID.fullmatch(file.stem):
            continue
        try:
            if file.is_symlink() or file.resolve().parent.parent != root.resolve():
                continue
            stat = file.stat()
            if not file.is_file() or not stat.st_size:
                continue
            sid = client + ":" + hashlib.sha256(str(file).encode()).hexdigest()
            yield sid, file, stat
        except OSError:
            continue


def record(line):
    try:
        value = json.loads(line)
        return value if isinstance(value,dict) else {}
    except ValueError:
        return {}


def catalog(client):
    results = []
    for sid,file,stat in files(client):
        title = cwd = ""
        try:
            with file.open("rb") as stream:
                for _ in range(64):
                    line = stream.readline(1024*1024)
                    if not line or stream.tell()>2*1024*1024:
                        break
                    row = record(line)
                    if row.get("type") not in ("message","ai-title"):
                        continue
                    cwd = cwd or row.get("cwd","")
                    if row.get("type")=="ai-title":
                        title = row.get("aiTitle","")
                        break
            results.append(dict(id=sid,name=title or client+" · "+file.stem[:8],
                                client=client,cwd=cwd,modified=int(stat.st_mtime*1000),session=file.stem))
        except OSError:
            continue
    return sorted(results,key=lambda r:r["modified"],reverse=True)


def message(row,client):
    if row.get("type")!="message":
        return
    role=row.get("role")
    content=row.get("content")
    if not isinstance(content,list):
        return
    def parts(kind):
        return [item["text"] for item in content if isinstance(item,dict)
                and item.get("type")==kind and isinstance(item.get("text"),str)]
    if role=="user":
        if (row.get("providerData") or {}).get("startsNewUserRequest") is not True:
            return
        queries=QUERY.findall("\n".join(parts("input_text")))
        text="\n".join(queries).strip()
    elif role=="assistant" and row.get("status")=="completed":
        text="\n".join(parts("output_text")).strip()
    else:
        return
    if text:
        return dict(role=role,source=client,text=text)


def tail_cursor(file):
    with file.open("rb") as stream:
        offset=stream.seek(0,2)
        stream.seek(max(0,offset-512))
        return dict(messages=[],cursor=dict(offset=offset,anchor=hashlib.sha256(stream.read(min(512,offset))).hexdigest()))


def read(client,sid,cursor=None,tail=False):
    file=next((f for key,f,_ in files(client) if key==sid),None)
    if not file:
        raise ValueError("会话已移动或不存在，请重新关联")
    if tail:
        return tail_cursor(file)
    start=(cursor or {}).get("offset",0)
    messages=[]
    with file.open("rb") as stream:
        def marker(pos):
            stream.seek(max(0,pos-512))
            return hashlib.sha256(stream.read(min(pos,512))).hexdigest()
        if start and (file.stat().st_size<start or marker(start)!=cursor.get("anchor")):
            raise ValueError("源文件已重写，请核对后重新关联")
        offset=start
        stream.seek(start)
        for line in stream:
            row=record(line)
            if not row and not line.endswith(b"\n"):
                break
            offset=stream.tell()
            item=message(row,client)
            if item:
                messages.append(item)
        return dict(messages=messages,cursor=dict(offset=offset,anchor=marker(offset)))
