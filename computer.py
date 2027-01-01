"""Short-lived, single-use Windows control snapshots."""
import json
import base64
import atexit
import hashlib
import ctypes
import io
import os
import secrets
import subprocess
import threading
import time
from pathlib import Path

_views = {}
_lock = threading.Lock()
_epoch = 0
_hotkey = False
_active = None
_guard = threading.Lock()
_deadline = None


def _close_worker():
    """Caller holds _guard. Never replay a write after a pipe failure."""
    global _active,_deadline
    if _deadline:
        _deadline.cancel()
        _deadline = None
    proc,_active = _active,None
    if proc is not None:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()


def _arm(seconds):
    global _deadline
    if _deadline:
        _deadline.cancel()
    def expire():
        with _guard:
            if _deadline is timer:
                _close_worker()
    timer = threading.Timer(seconds,expire)
    timer.daemon=True
    _deadline=timer
    timer.start()


def stop():
    global _epoch
    with _guard:
        _epoch += 1
        _close_worker()
    with _lock:
        _views.clear()


atexit.register(stop)


def shortcuts(open_panel):
    from ctypes import wintypes
    global _hotkey
    user = ctypes.windll.user32
    _hotkey = bool(user.RegisterHotKey(None,1,0x4003,0x77))  # Ctrl+Alt+F8
    user.RegisterHotKey(None,2,0x4003,0x76)
    msg = wintypes.MSG()
    while user.GetMessageW(ctypes.byref(msg),None,0,0)>0:
        if msg.message == 0x312:
            if msg.wParam==1:
                stop()
            elif msg.wParam==2:
                open_panel()


def windows():
    import win32gui
    import win32process
    result = []

    def collect(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return
            title = win32gui.GetWindowText(hwnd)
            pid = win32process.GetWindowThreadProcessId(hwnd)[1]
            if (title and pid != os.getpid() and "contexthub" not in title.lower()
                    and win32gui.GetClassName(hwnd) not in ("Progman","WorkerW","Shell_TrayWnd")):
                result.append(dict(hwnd=hwnd,pid=pid,title=title))
        except win32gui.error:
            pass  # Window closed during enumeration.

    win32gui.EnumWindows(collect,None)
    return result


def automation(payload,epoch):
    global _active
    script = Path(__file__).with_suffix(".ps1")
    try:
        with _guard:
            if epoch!=_epoch:
                raise ValueError("已停止")
            if _active is None or _active.poll() is not None:
                _close_worker()
                _active = subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-File",str(script)],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            proc = _active
            _arm(18)
        # handle() serializes requests under _lock. Leave _guard free for emergency stop.
        proc.stdin.write(json.dumps(payload).encode("ascii")+b"\n")
        proc.stdin.flush()
        result = json.loads(proc.stdout.readline().decode("utf-8-sig"))
        with _guard:
            if epoch!=_epoch or proc is not _active:
                raise ValueError("已停止")
            _arm(60)
    except (OSError,ValueError,subprocess.SubprocessError):
        with _guard:
            _close_worker()
        raise ValueError("窗口无响应或系统不支持此操作，请核对执行结果后重新读取") from None
    if result.get("error"):
        raise ValueError("窗口或控件已变化，或应用拒绝操作。请核对目标后重新读取")
    return result


def frame(target):
    """Print only the requested HWND. Never fall back to desktop capture."""
    import win32gui
    import win32ui
    from PIL import Image
    from contextlib import ExitStack
    hwnd = target["hwnd"]
    user = ctypes.windll.user32
    user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    previous = user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        with ExitStack() as stack:
            x,y,right,bottom = win32gui.GetWindowRect(hwnd)
            w,h = right-x,bottom-y
            if min(w,h)<1 or w*h>16000000:
                raise ValueError("请调整窗口大小后重试")
            dc = win32gui.GetWindowDC(hwnd)
            stack.callback(win32gui.ReleaseDC,hwnd,dc)
            source = win32ui.CreateDCFromHandle(dc)
            surface = source.CreateCompatibleDC()
            stack.callback(surface.DeleteDC)
            bmp = win32ui.CreateBitmap()
            bmp.CreateCompatibleBitmap(source,w,h)
            stack.callback(win32gui.DeleteObject,bmp.GetHandle())
            old = surface.SelectObject(bmp)
            stack.callback(surface.SelectObject,old)
            if not user.PrintWindow(ctypes.c_void_p(hwnd),ctypes.c_void_p(surface.GetSafeHdc()),2):
                raise ValueError("该应用不支持窗口预览")
            img = Image.frombytes("RGB",(w,h),bmp.GetBitmapBits(True),"raw","BGRX")
        img.thumbnail((1280,800))
        buf = io.BytesIO()
        img.save(buf,"JPEG",quality=82)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    finally:
        if previous:
            user.SetThreadDpiAwarenessContext(ctypes.c_void_p(previous))


def handle(d):
    if os.name != "nt":
        raise ValueError("电脑操作目前仅支持 Windows")
    if d["action"] == "status":
        return dict(epoch=_epoch,hotkey=_hotkey)
    if d["action"] == "stop":
        stop()
        return True
    if d["action"] == "windows":
        return windows()
    if d["action"] == "frame":
        with _lock:
            view = _views.get(d["ticket"])
            if not view or view[0]<=time.monotonic() or view[1] not in windows():
                raise ValueError("窗口变化或预览已过期，请重新读取")
        picture = frame(view[1])
        with _lock:
            if _views.get(d["ticket"]) is not view or view[1] not in windows():
                raise ValueError("预览已停止")
        return picture
    with _lock:
        epoch = _epoch
        if d.get("epoch",epoch)!=epoch:
            raise ValueError("操作已停止，请重新打开面板")
        now = time.monotonic()
        for key in list(_views):
            if _views[key][0] < now:
                del _views[key]
        if d["action"] == "inspect":
            target = d["target"]
            if target not in windows():
                raise ValueError("窗口已关闭、最小化或改名，请刷新窗口列表")
            rows = automation(dict(target=target),epoch)["rows"]
            ticket = secrets.token_urlsafe()
            if len(_views) >= 16:
                del _views[next(iter(_views))]
            _views[ticket] = (time.monotonic()+180,target,rows,epoch)
            return dict(ticket=ticket,rows=[dict(id=i,kind=r["kind"],name=r["name"],op=r["op"],rect=r.get("rect"),
                                            ref=hashlib.sha256(r["identity"].encode()).hexdigest()[:24])
                                            for i,r in enumerate(rows)])
        if d["action"] == "discard":
            _views.pop(d["ticket"],None)
            return True
        if d["action"] != "execute" or d.get("confirmed") is not True:
            raise ValueError("请先确认单步操作")
        view = _views.pop(d["ticket"],None)
        if not view:
            raise ValueError("预览已使用或过期，请重新读取窗口")
        _,target,rows,created = view
        if created!=epoch:
            raise ValueError("操作已停止")
        i = d["id"]
        if type(i) is not int or not 0 <= i < len(rows) or not rows[i]["op"] or target not in windows():
            raise ValueError("窗口或操作目标无效，请重新读取")
        value = d.get("value","")
        if not isinstance(value,str) or len(value)>2000 or any(ord(c)<32 for c in value):
            raise ValueError("请填写不超过 2000 字的单行文字")
        empty_only=d.get("emptyOnly") is True
        if empty_only and (rows[i]["op"]!="fill" or not value):
            raise ValueError("连续填写仅支持空输入框")
        return automation(dict(target=target,expected=rows[i],value=value,index=i,emptyOnly=empty_only),epoch)
