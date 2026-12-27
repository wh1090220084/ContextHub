"""Exclusive, recoverable local backups and opt-in Windows credentials."""
import io
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path

import agents

try:
    import win32cred
    import win32crypt
except ImportError:
    win32cred = win32crypt = None

DATABASES = ("hub.db", "knowledge.db", "index.db", "agents.db", "tools.db")
LIMIT = 256*1024*1024
GATE = threading.Lock()
REQUESTS = 0
EXCLUSIVE = False
TICKETS = {}


@contextmanager
def access(exclusive=False):
    global REQUESTS, EXCLUSIVE
    with GATE:
        if EXCLUSIVE or (exclusive and REQUESTS):
            raise ValueError("工作空间正在处理其他请求，请稍后再试")
        REQUESTS += 1
        EXCLUSIVE = exclusive
    try:
        yield
    finally:
        with GATE:
            REQUESTS -= 1
            if exclusive:
                EXCLUSIVE = False


def vault(d, providers):
    provider = d["provider"]
    if provider not in providers or win32cred is None:
        raise ValueError("当前环境无法使用 Windows 凭据管理器")
    name = "ContextHub/API/"+provider
    action = d["action"]
    if d.get("confirmed") is not True:
        raise ValueError("请先确认凭据操作")
    try:
        if action == "store":
            key = d["key"].strip()
            if not key or len(key.encode("utf-16-le"))>2500 or key.startswith("vault:"):
                raise ValueError("请填写有效的 API Key")
            win32cred.CredWrite(dict(Type=win32cred.CRED_TYPE_GENERIC,TargetName=name,
                UserName=provider,CredentialBlob=key.encode("utf-16-le"),Persist=win32cred.CRED_PERSIST_LOCAL_MACHINE),0)
        elif action == "forget":
            win32cred.CredDelete(name,win32cred.CRED_TYPE_GENERIC,0)
        elif action != "use":
            raise ValueError("未知凭据操作")
        if action != "forget":
            win32cred.CredRead(name,win32cred.CRED_TYPE_GENERIC,0)
    except Exception as exc:
        if isinstance(exc,ValueError):
            raise
        raise ValueError("未找到凭据或 Windows 拒绝操作，请检查当前用户")
    if action == "forget":
        TICKETS.pop(provider,None)
        return True
    return TICKETS.setdefault(provider,"vault:"+secrets.token_urlsafe())


def resolve(provider,key):
    if not key.startswith("vault:"):
        return key
    if TICKETS.get(provider)!=key:
        raise ValueError("凭据授权已失效，请重新启用")
    try:
        entry=win32cred.CredRead("ContextHub/API/"+provider,win32cred.CRED_TYPE_GENERIC,0)
        return entry["CredentialBlob"].decode("utf-16-le")
    except Exception:
        raise ValueError("无法读取 Windows 凭据，请重新保存")


def copy_db(source,target):
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)


def check(path):
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA quick_check").fetchone()!=("ok",):
            raise ValueError("数据库完整性检查失败")


def revision(path):
    with closing(sqlite3.connect(path)) as c:
        rev,body=c.execute("SELECT rev,body FROM workspace WHERE id=1").fetchone()
        state=json.loads(body)
        if not state or not state.get("projects"):
            raise ValueError("请先保存至少一个项目")
        return rev


def create(data):
    folder=data/"backups"
    folder.mkdir(exist_ok=True)
    name=time.strftime("%Y%m%d-%H%M%S-")+secrets.token_hex(4)+".chb"
    if sum((data/f).stat().st_size for f in DATABASES if (data/f).exists())>LIMIT:
        raise ValueError("本地数据库合计超过 256 MiB，请停服后备份 data 目录")
    buf=io.BytesIO()
    with tempfile.TemporaryDirectory(dir=data) as tmp, zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for f in DATABASES:
            if (data/f).exists():
                path=Path(tmp)/f
                copy_db(data/f,path)
                check(path)
                z.write(path,f)
    blob=win32crypt.CryptProtectData(buf.getvalue(),"ContextHub 1",None,None,None,1)
    pending=folder/(name+".tmp")
    pending.write_bytes(blob)
    os.replace(pending,folder/name)
    return name


def unpack(data,name,stage):
    if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}\.chb",name):
        raise ValueError("备份名称无效")
    try:
        desc,blob=win32crypt.CryptUnprotectData((data/"backups"/name).read_bytes(),None,None,None,1)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            if desc!="ContextHub 1" or "hub.db" not in z.namelist() or sum(f.file_size for f in z.infolist())>LIMIT:
                raise ValueError()
            for f in DATABASES:
                target=stage/f
                if f in z.namelist():
                    target.write_bytes(z.read(f))
                    check(target)
        revision(stage/"hub.db")
    except Exception:
        raise ValueError("备份损坏或不属于当前 Windows 用户，未执行恢复")


def apply(data,stage,rev):
    path=stage/"hub.db"
    with closing(sqlite3.connect(path)) as c, c:
        c.execute("UPDATE workspace SET rev=? WHERE id=1",(rev,))
    for f in reversed(DATABASES):
        if (stage/f).exists() or (data/f).exists():
            # An absent database in the snapshot replaces later data with an empty SQLite database.
            copy_db(stage/f,data/f)
    (data/".restore").unlink()


def recover(data):
    marker=data/".restore"
    if marker.exists():
        info=json.loads(marker.read_text("utf8"))
        with tempfile.TemporaryDirectory(dir=data) as tmp:
            unpack(data,info["name"],Path(tmp))
            apply(data,Path(tmp),info["rev"])


def handle(data,d):
    folder=data/"backups"
    if d["action"]=="list":
        return dict(available=bool(win32crypt),items=[dict(name=f.name,size=f.stat().st_size,at=int(f.stat().st_mtime*1000))
            for f in sorted(folder.glob("*.chb"),reverse=True)])
    if not win32crypt:
        raise ValueError("需要 Windows 和 pywin32")
    with agents.LOCK:
        if agents.ACTIVE or agents.SCHEDULED:
            raise ValueError("请先暂停运行中的工作流并取消预约")
        rev=revision(data/"hub.db")
        if d.get("rev")!=rev:
            raise ValueError("数据已变化，请刷新后重试")
        if d["action"]=="create":
            return create(data)
        if d["action"]!="restore" or d.get("confirmed") is not True:
            raise ValueError("请确认恢复")
        with tempfile.TemporaryDirectory(dir=data) as tmp:
            stage=Path(tmp)
            unpack(data,d["name"],stage)
            before=create(data)
            next_rev=max(rev,revision(stage/"hub.db"))+1
            marker=data/".restore"
            pending=stage/"intent"
            pending.write_text(json.dumps(dict(name=d["name"],rev=next_rev)),"utf8")
            os.replace(pending,marker)
            try:
                apply(data,stage,next_rev)
            except Exception:
                raise ValueError("恢复中断，请重启 ContextHub 完成恢复")
            return before
