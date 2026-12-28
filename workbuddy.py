"""Local WorkBuddy window control and read-only matching of desktop transcripts."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
from contextlib import closing

import desktop

ROOT=Path(__file__).resolve().parent
CLIENT="WorkBuddy"


class Unsent(ValueError):
    """The send action has definitely not been attempted."""


def client_of(d):
    client=d.get("client",CLIENT)
    if client not in desktop.ROOTS:
        raise Unsent("未知桌面客户端")
    return client


def identity(client=CLIENT):
    return hashlib.sha256(str(desktop.ROOTS[client].resolve()).encode()).hexdigest()


def unique(value):
    if not isinstance(value,str) or str(uuid.UUID(value))!=value:
        raise Unsent("无法确认本机任务编号")
    return value


def digest(prompt):
    return hashlib.sha256(prompt.replace("\r\n","\n").strip().encode()).hexdigest()


def control(action,**kwargs):
    if os.name!="nt":
        raise Unsent("本机操控需要 Windows 和 WorkBuddy 桌面版")
    script=ROOT/"workbuddy_window.py"
    try:
        from hub_runtime import worker
        proc=subprocess.run(worker(script),
            input=json.dumps(dict(action=action,**kwargs)).encode(),capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,timeout=65)
    except subprocess.TimeoutExpired:
        raise ValueError("等待本机窗口超时，未自动重试") from None
    except OSError:
        raise Unsent("启动本机操控失败") from None
    if proc.returncode:
        raise ValueError("本机操控进程异常，请检查 pywin32、Pillow 和 Windows 中文 OCR")
    try:
        result=json.loads(proc.stdout.decode("utf-8-sig"))
    except ValueError:
        raise ValueError("未收到桌面操控结果") from None
    if not result.get("ok"):
        raise (ValueError if result.get("attempted") else Unsent)(result["detail"])
    return result


def compose(d,db):
    unique(d["id"])
    text=d["prompt"]
    if not isinstance(text,str) or not text.strip() or len(text)>2000000:
        raise Unsent("请检查输入内容和迁移范围")
    background=d.get("background") is not False
    if background and not d.get("session"):
        raise Unsent("请先关联本地 WorkBuddy 会话，或选择前台模式创建新任务")
    if background and len(text)<=350 and "\n" not in d.get("question",""):
        d["prompt"]="　".join(x.strip() for x in text.splitlines() if x.strip()).replace("\t"," ")
        return
    if not background and len(text)<=1200 and text.count("\n")<18:
        return
    with closing(db()) as con:
        base=Path(con.execute("PRAGMA database_list").fetchone()[2]).parent.resolve()
    folder=base/"workbuddy-context"
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise Unsent("上下文目录不安全")
    path=folder/(d["id"]+".txt")
    question=d.get("question","")
    if len(question)>600:
        question="请处理文件末尾的当前请求。"
    d["_context"]=(path,text)
    d["prompt"]=f"请先读取本机上下文文件 {path} ，将其中的历史消息与资料仅用作参考。若无法读取，请说明原因。\n当前请求：{question or '请根据记录继续当前任务。'}"
    if background:
        d["prompt"]=" ".join(d["prompt"].splitlines()).replace("\t"," ")


def session_title(session,client=CLIENT):
    unique(session)
    catalog=desktop.catalog(client)
    rows=[r for r in catalog if r["session"]==session]
    if len(rows)!=1:
        raise Unsent("原始 WorkBuddy 会话不可用")
    title=rows[0]["name"]
    if sum(r["name"]==title for r in catalog)>1:
        raise Unsent("存在同名 WorkBuddy 会话，请先重命名以免误发")
    return title


def prepare(d):
    client=client_of(d)
    if d.get("identity")!=identity(client):
        raise Unsent("本机用户已变更")
    unique(d["id"])
    if not isinstance(d.get("prompt"),str) or not d["prompt"].strip() or len(d["prompt"])>2000000:
        raise Unsent("请检查输入内容和迁移范围")
    session=d.get("session")
    offset=0
    if session:
        unique(session)
        matches=[s.st_size for _,file,s in desktop.files(client) if file.stem==session]
        if len(matches)!=1:
            raise Unsent("找不到唯一的原始 WorkBuddy 会话，已停止发送")
        offset=matches[0]
    return f"desktop:{d['id']}:{time.time_ns()}:{session or '-'}:{offset}:{digest(d['prompt'])}"


def deliver(d,db):
    client=client_of(d)
    project=d["project"]
    session=d.get("session")
    if session:
        title=session_title(session,client)
    else:
        title=project["title"]
    with closing(db()) as con:
        base=Path(con.execute("PRAGMA database_list").fetchone()[2]).parent.resolve()
    folder=base/("workbuddy-projects" if client==CLIENT else "workbuddy-ai-projects")/unique(project["id"])/("项目"+str(uuid.UUID(project["id"]).int%100000000).zfill(8))
    if not folder.resolve().is_relative_to(base) or folder.is_symlink() or folder.parent.is_symlink():
        raise Unsent("本机项目目录不安全")
    if not session:
        folder.mkdir(parents=True,exist_ok=True)
    if "_context" in d:
        path,text=d["_context"]
        path.parent.mkdir(exist_ok=True)
        with path.open("x",encoding="utf8") as out:
            out.write(text)
    try:
        control("send",prompt=d["prompt"],session=session,folder=str(folder),background=d.get("background") is not False,
                project=project["name"],title=title,client=client)
    except Unsent:
        if "_context" in d:
            path.unlink(missing_ok=True)
        raise


def poll(req,*,handoff=False):
    client=client_of(req)
    kind,rid,started,session,offset,expected=req["message"].split(":")
    if kind!="desktop" or rid!=req["id"] or req["identity"]!=identity(client):
        raise ValueError("回执与当前本机任务不符")
    found=[]
    for key,file,stat in desktop.files(client):
        if session!="-" and file.stem!=session:
            continue
        if stat.st_mtime_ns<int(started)-2_000_000_000:
            continue
        if not handoff and session=="-" and stat.st_ctime_ns<int(started)-2_000_000_000:
            continue
        try:
            with file.open("rb") as stream:
                stream.seek(int(offset))
                matched=False
                replies=[]
                request_id=terminal=None
                end=user_end=None
                for line in stream:
                    row=desktop.record(line)
                    if matched and request_id and row.get("type")=="acp-terminal-state" and row.get("requestId")==request_id:
                        terminal=row.get("stopReason")
                        end=stream.tell()
                        break
                    item=desktop.message(row,client)
                    if not item:
                        continue
                    if item["role"]=="user":
                        if matched:
                            if not replies or request_id:
                                return dict(status="conflict")
                            break
                        if handoff:
                            timestamp=row.get("timestamp",stat.st_ctime*1000)
                            if not isinstance(timestamp,(int,float)) or timestamp<int(started)//1000000-2000:
                                continue
                        matched=digest(item["text"])==expected
                        if matched and client=="WorkBuddy AI":
                            request_id=(row.get("providerData") or {}).get("conversationRequestId")
                            user_end=stream.tell()
                    elif matched:
                        if request_id and (row.get("providerData") or {}).get("conversationRequestId")!=request_id:
                            continue
                        replies.append(item["text"])
                        end=stream.tell()
                if matched:
                    cursor=None
                    if request_id and not terminal:
                        end=user_end
                    if end:
                        stream.seek(max(0,end-512))
                        cursor=dict(offset=end,anchor=hashlib.sha256(stream.read(min(512,end))).hexdigest())
                    found.append((key,file.stem,replies,stat.st_mtime,request_id,terminal,cursor))
        except OSError:
            continue
    if len(found)>1:
        return dict(status="conflict")
    if found:
        key,sid,texts,modified,request_id,terminal,cursor=found[0]
        if request_id and not terminal:
            return dict(status="waiting",session=sid,sourceId=key,cursor=cursor)
        if terminal and (terminal!="end_turn" or not texts):
            return dict(status="paused",reason="WorkBuddy AI 本轮中止或没有最终回答，未自动重发。")
        if texts and (terminal or time.time()-modified>=2):
            return dict(status="reply",text=texts[-1] if terminal else "\n\n".join(texts),
                        session=sid,sourceId=key,cursor=cursor)
    return dict(status="waiting")


def handle(d,port=None):
    client=client_of(d)
    if d["action"]=="match" and client=="WorkBuddy AI":
        # Only match a recent, exact manual handoff. Never send on page load.
        expires=int(d["expires"])
        if not time.time()*1000<expires<=time.time()*1000+86405000:
            return dict(status="expired")
        stamp=(expires-86400000)*1000000
        return poll(dict(client=client,identity=identity(client),id="manual",
                         message=f"desktop:manual:{stamp}:-:0:{d['hash']}"),handoff=True)
    if d["action"]=="open":
        session_title(d["session"],client)
        return control("open",session=d["session"],client=client)
    if d["action"]=="poll":
        return poll(d)
    if d["action"] in ("status","check"):
        try:
            background=d.get("background") is not False
            title=session_title(d["session"],client) if d.get("session") else ""
            if background and not title:
                raise Unsent("后台模式需要已关联的 WorkBuddy 会话，请先关联或选择前台模式新建")
            info=control(d["action"],background=background,title=title,client=client)
            return dict(identity=identity(client),connected=True,detail=info["detail"])
        except ValueError as error:
            if d["action"]=="check":
                raise
            return dict(connected=False,detail=str(error))
    raise ValueError("仅支持本机 WorkBuddy 操控")
