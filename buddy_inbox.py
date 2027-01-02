"""WorkBuddy receipts survive page closure. Only the workspace UI edits task history."""
from contextlib import closing
import json
import threading
import time

import workbuddy
import workspace

_workers={}
_guard=threading.Lock()


def receipt(db,req,*,message=None,result=None,remove=False):
    with workspace.access(),closing(db()) as con,con:
        con.execute("""CREATE TABLE IF NOT EXISTS buddy_inbox(
            identity TEXT, request_id TEXT, message TEXT, result TEXT, created INTEGER,
            PRIMARY KEY(identity,request_id))""")
        key=(req["identity"],req["id"])
        where=" WHERE identity=? AND request_id=?"
        if remove:
            con.execute("DELETE FROM buddy_inbox"+where,key)
            return
        if message:
            con.execute("INSERT OR IGNORE INTO buddy_inbox VALUES(?,?,?,NULL,?)",(*key,message,int(time.time())))
        if result:
            con.execute("UPDATE buddy_inbox SET result=?"+where+
                        " AND message=? AND (result IS NULL OR json_extract(result,'$.status')='waiting')",
                        (json.dumps(result),*key,req["message"]))
        row=con.execute("SELECT message,result FROM buddy_inbox"+where,key).fetchone()
        if row:
            if req.get("message") and req["message"]!=row[0]:
                raise ValueError("WorkBuddy 回执与当前请求不一致")
            return dict(message=row[0],**(json.loads(row[1]) if row[1] else {"status":"waiting"}))


def collect(db,req,key,event):
    deadline=time.monotonic()+(3600 if req["client"]=="WorkBuddy AI" else 600)
    notified=False
    try:
        while not event.is_set() and time.monotonic()<deadline:
            try:
                data=workbuddy.handle(dict(req,action="poll"))
            except ValueError as error:
                data=dict(status="paused",reason=str(error))
            if data["status"]=="waiting" and data.get("session") and not notified:
                if not event.is_set():
                    receipt(db,req,result=data)
                notified=True
            if data["status"]!="waiting":
                if not event.is_set():
                    receipt(db,req,result=data)
                return
            event.wait(2.2)
    finally:
        with _guard:
            if _workers.get(key) is event:
                del _workers[key]


def handle(db,d,port,reserve=None):
    action=d["action"]
    if action not in ("send","poll","release","retry"):
        return workbuddy.handle(d,port)
    key=(d["identity"],d["id"])
    req=dict(identity=key[0],id=key[1],client=workbuddy.client_of(d))
    if d.get("message"):
        req["message"]=d["message"]
    with _guard:
        record=receipt(db,req)
        if action=="release":
            if key in _workers:
                _workers.pop(key).set()
            receipt(db,req,remove=True)
            return True
        if not record and action=="send":
            try:
                workbuddy.compose(d,db)
                message=workbuddy.prepare(d)
            except ValueError as error:
                return dict(status="unsent",reason=str(error))
            # Reserve before interacting with the window. An ambiguous delivery is never repeated.
            if reserve and d.get("deliveryId"):
                reserve(req["id"])
            record=receipt(db,req,message=message)
            try:
                workbuddy.deliver(d,db)
            except workbuddy.Unsent as error:
                receipt(db,req,remove=True)
                return dict(status="unsent",reason=str(error))
        if not record:
            return dict(status="unknown")
        req["message"]=record["message"]
        if action=="retry" and record["status"] in ("permission","paused"):
            receipt(db,req,remove=True)
            record=receipt(db,req,message=req["message"])
        if not record["message"].startswith("desktop:"):
            return dict(status="paused",reason="旧连接已停用，请停止收取并改用本机客户端")
        if record["status"]=="waiting" and key not in _workers and not d.get("expired"):
            event=_workers[key]=threading.Event()
            threading.Thread(target=collect,args=(db,req,key,event),daemon=True).start()
        return record
