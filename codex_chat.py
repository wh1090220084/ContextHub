"""Codex App Server turns, scoped to one thread and one request."""
from contextlib import contextmanager
import threading
import uuid

import codex_projects

_lock = threading.Lock()
_active = {}
_threads = set()


def status(request):
    with _lock:
        return dict(_active.get(request, {}))


@contextmanager
def reserve(request, thread):
    with _lock:
        if request in _active or thread and thread in _threads:
            raise ValueError("Codex 会话已有任务，未重复发送")
        _active[request] = {}
        if thread:
            _threads.add(thread)
    try:
        yield
    finally:
        with _lock:
            _active.pop(request, None)
            _threads.discard(thread)


def consume(events, thread, turn, report):
    answer = ""
    partial = {}
    for event in events:
        method = event.get("method")
        params = event.get("params", {})
        if params.get("threadId") != thread:
            continue
        if method == "turn/completed":
            result = params["turn"]
            if result.get("id") != turn:
                continue
            if result.get("status") != "completed":
                error = result.get("error") or {}
                raise ValueError("Codex 未完成本轮：" + str(error.get("message") or result.get("status"))[:180])
            if not answer.strip():
                raise ValueError("本轮没有最终文字回答，请核对原会话")
            return answer
        if params.get("turnId") != turn:
            continue
        if method == "item/agentMessage/delta":
            key = params["itemId"]
            partial[key] = (partial.get(key, "") + params["delta"])[-240:]
            report(partial[key])
        elif method == "item/completed":
            item = params["item"]
            if item.get("type") == "agentMessage":
                text = item.get("text", "")
                if text.startswith("::"):
                    continue
                report(text)
                if item.get("phase") in (None, "final_answer"):
                    answer = text
    raise ValueError("未收到 Codex 完成事件，请检查原会话")


def run(prompt, cwd, resume=None, project=None, request=None, title=None, ephemeral=False):
    request = request or str(uuid.uuid4())
    with reserve(request, resume), codex_projects.server(timeout=300) as rpc:
        opts = dict(sandbox="read-only", approvalPolicy="never")
        if cwd:
            opts["cwd"] = str(cwd)
        if resume:
            info = rpc("thread/read", threadId=resume, includeTurns=False)["thread"]
            if info.get("status", {}).get("type") == "active":
                raise ValueError("原会话正在执行任务，请等待完成")
            result = rpc("thread/resume", threadId=resume, excludeTurns=True, **opts)
        else:
            result = rpc("thread/start", ephemeral=ephemeral, projectId=project, **opts)
        thread = result["thread"]
        tid = thread["id"]
        if (resume and resume != tid) or (project and thread.get("projectId") != project):
            raise ValueError("Codex 会话或项目归属不匹配，未发送")
        if title and not resume and not ephemeral:
            rpc("thread/name/set", threadId=tid, name=title[:100])
        turn = rpc("turn/start", threadId=tid, input=[dict(type="text", text=prompt)])["turn"]["id"]

        def report(text):
            with _lock:
                _active[request] = dict(confirmed=True, latest=text[-240:])

        report("")
        return tid, consume(rpc.events(), tid, turn, report)
