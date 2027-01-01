"""Real Python process interruption, isolated SQLite databases and synthetic providers."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import app
import agents
import hub_tools


def call(action,**d):
    return app.route("/agents",dict(owner="p",task="t",action=action,confirmed=True,**d))


def tools(action,**d):
    return app.route("/tools",dict(action=action,owner="p",**d))


def launch():
    return call("delegate",goal="test",base="shared evidence",route="OpenAI API",model="first",
                keys={"OpenAI":"fake-private"},tools=["text_stats"],limit=12)


def wait(ident):
    for _ in range(500):
        job=call("read",id=ident)
        if job["status"] not in ("running","pausing"):
            return job
        time.sleep(.03)
    raise AssertionError("worker timeout")


def resume(job,**extra):
    return call("resume",id=job["id"],version=job["updated"],cursor=job["cursor"],
                switch=dict(route="自定义 API",model="second"),
                keys={"自定义":dict(baseUrl="https://test.invalid/v1",token="fake-target")},**extra)


def deny(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("unexpected success")


def request(n=1):
    return json.dumps(dict(plan=["read","verify"],tool="text_stats",args=dict(text=str(n))))


def fixture(folder):
    app.DATA=Path(folder)
    state=dict(projects=[dict(kbId="p",tasks=[dict(uid="t",messages=[])])])
    app.route("/save",dict(rev=0,state=state))
    tools("grant",server="local",tool="text_stats",enabled=True)


def crash(folder,phase):
    app.DATA=Path(folder)
    original=hub_tools.handle
    def interrupt(*args,**kw):
        result=original(*args,**kw)
        if kw.get("receipt") and phase=="receipt":
            os._exit(43)
        return result
    def generate(d):
        if json.loads(d["messages"][1]["content"])["observations"]:
            os._exit(44)
        return request()
    with patch.object(app,"generate",generate),patch.object(hub_tools,"handle",interrupt):
        wait(launch()["id"])
    raise AssertionError("did not interrupt")


def switched(d):
    assert d["model"]=="second" and d["provider"]=="自定义"
    assert d["key"]["token"]=="fake-target"
    payload=json.loads(d["messages"][1]["content"])
    assert payload["context"]=="shared evidence" and payload["plan"]==["read","verify"]
    assert len(payload["observations"])==1 and "characters" in payload["observations"][0]["result"]
    return '{"answer":"verified"}'


if __name__=="__main__":
    if len(sys.argv)>1:
        crash(*sys.argv[1:])
    for phase,rc in [("receipt",43),("model",44)]:
        with tempfile.TemporaryDirectory() as folder:
            fixture(folder)
            child=subprocess.run([sys.executable,__file__,folder,phase],timeout=24)
            assert child.returncode==rc
            ident=call("list")[0]["id"]
            paused=call("read",id=ident)
            assert paused["status"]=="paused" and len(tools("history"))==1
            deny(lambda:call("resume",id=ident,cursor=0))
            with patch.object(app,"generate",switched):
                resume(paused)
                final=wait(ident)
            assert final["status"]=="done" and final["steps"][0]["result"]=="verified"
            assert len(tools("history"))==1 and len(final["switches"])==1
            deny(lambda:resume(paused))
            for file in Path(folder).glob("*.db"):
                assert b"fake-private" not in file.read_bytes() and b"fake-target" not in file.read_bytes()
            print("PASS process exit at",phase,"checkpoint, model switch, no duplicate read or saved key")
    with tempfile.TemporaryDirectory() as folder:
        fixture(folder)
        def many(d):
            n=len(json.loads(d["messages"][1]["content"])["observations"])
            return request(n) if n<6 else '{"answer":"complete"}'
        with patch.object(app,"generate",many):
            final=wait(launch()["id"])
            assert final["status"]=="done" and final["harness"]["calls"]==7
        print("PASS seven consecutive model requests with six separate observations")
        def graph(d):
            if d["model"]=="second":
                assert "first-result" in d["prompt"]
                return "second-result"
            if "first-result" in d["prompt"]:
                raise ValueError("offline")
            return "first-result"
        with patch.object(app,"generate",graph):
            step=dict(agent="worker",role="review",route="OpenAI API",model="first",instruction="verify")
            job=call("start",goal="demo",base="base",steps=[step,step],keys={"OpenAI":"fake"})
            failed=wait(job["id"])
            assert failed["status"]=="error"
            resume(failed)
            final=wait(job["id"])
            assert final["status"]=="done" and final["steps"][0]["attempts"]==1
            assert final["steps"][1]["result"]=="second-result"
        print("PASS pipeline rebind skips completed steps")
