"""Exercise the real scheduler with offline providers."""
import tempfile
import threading
import time
from pathlib import Path

import agents
import app

with tempfile.TemporaryDirectory() as tmp:
    app.DATA=Path(tmp)
    app.route("/save",dict(rev=0,state=dict(projects=[dict(kbId="p",tasks=[dict(uid="t")])])))
    def call(action,**args):
        return app.route("/agents",dict(owner="p",task="t",action=action,confirmed=True,keys={"OpenAI":"fake","Gemini":"other"},**args))
    def start(steps,**args):
        return call("start",steps=steps,goal="demo",base="start",**args)["id"]
    def wait(ident,status):
        for _ in range(300):
            job=call("read",id=ident)
            if job["status"]==status:
                return job
            time.sleep(.02)
        raise AssertionError(job)
    def denied(fn):
        try:
            fn()
        except ValueError:
            return
        raise AssertionError("expected rejection")
    def node(name,deps,**opts):
        return dict(agent=name,instruction=name,role="testing",model="mock",route="OpenAI API",deps=deps,**opts)
    gate=threading.Barrier(2,timeout=2)
    logs=[]
    def fake(d):
        content=d["prompt"]
        name=content.split("本步交付要求\n")[1].splitlines()[0]
        logs.append((name,d["provider"],content))
        if name in ("A","B"):
            gate.wait()
        if name=="F" and d["provider"]=="OpenAI":
            raise ValueError("provider offline")
        return dict(text="result-"+name,inputs=42,outputs=10)
    app.generate=fake
    denied(lambda:start([node("X",[0])]))
    denied(lambda:start([node("X",[],condition="x")]))
    denied(lambda:start([node("X",[],rounds=4)]))
    job=wait(start([node("A",[]),node("B",[]),node("C",[0],condition="result-A"),
                    node("D",[1],condition="result-B",negate=True),node("E",[2,3]),
                    node("F",[0,1],retries=1,fallback=dict(route="Gemini API",model="backup")),
                    node("G",[5],rounds=2)]),"done")
    assert job["cursor"]==7 and job["steps"][3]["state"]=="skipped"
    assert job["steps"][5]["attempts"]==3 and job["steps"][5]["actual"]=="Gemini API"
    assert job["steps"][6]["usage"][1]["inputs"]==42
    for name,provider,content in logs:
        if name in ("A","B"):
            assert "result-" not in content
        if name=="E":
            assert "result-A" in content and "result-C" in content and "result-B" not in content
        if name=="F":
            assert "result-A" in content and "result-B" in content
    assert "result-G" in [c for n,p,c in logs if n=="G"][-1]
    print("PASS fan-out, join, isolation, conditional skipping, retries, fallback and iterations")
    manual=dict(node("web",[]),route="Gemini")
    ident=start([manual,manual,node("join",[0,1])])
    job=wait(ident,"waiting")
    call("answer",id=ident,index=1,cursor=0,answer="second")
    job=wait(ident,"waiting")
    assert job["cursor"]==1
    denied(lambda:call("answer",id=ident,index=1,cursor=1,answer="duplicate"))
    call("answer",id=ident,index=0,cursor=1,answer="first")
    wait(ident,"done")
    assert "first" in logs[-1][2] and "second" in logs[-1][2]
    ident=start([node("later",[])],runAt=agents.now()+60000)
    wait(ident,"scheduled")
    call("stop",id=ident,cursor=0)
    assert ident not in agents.SCHEDULED
    ident=start([node("delayed",[])],runAt=agents.now()+200)
    wait(ident,"scheduled")
    wait(ident,"done")
    print("PASS out-of-order manual replies, duplicate rejection, scheduled start and cancellation")
    job=wait(start([node("finish",[],until="result-finish",rounds=3)]),"done")
    assert job["steps"][0]["attempts"]==1
    denied(lambda:start([node("X",[])],repeat=2))
    start([node("repeat",[])],repeat=3,runAt=agents.now()+60000)
    future=[r for r in call("monitor") if r["status"]=="scheduled"]
    dates=sorted(r["runAt"] for r in future)
    assert len(dates)==3 and dates[-1]-dates[0]==172800000
    for row in future:
        call("stop",id=row["id"],cursor=0)
    assert not agents.SCHEDULED
    denied(lambda:start([node("invalid",[])],repeat=2,intervalHours=0,runAt=agents.now()+60000))
    denied(lambda:start([node("late",[])],repeat=7,intervalHours=168,runAt=agents.now()+60000))
    start([node("hourly",[])],repeat=2,intervalHours=1,runAt=agents.now()+60000)
    hourly=[r for r in call("monitor") if r["status"]=="scheduled"]
    assert len(hourly)==2 and abs(hourly[0]["runAt"]-hourly[1]["runAt"])==3600000
    for row in hourly:
        call("stop",id=row["id"],cursor=0)
    print("PASS bounded repeat, project monitor and early acceptance")
