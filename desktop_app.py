"""Windows tray launcher. Chrome app windows keep the existing browser profile and extension."""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from contextlib import closing
from pathlib import Path

import app
from hub_runtime import FROZEN, PORTABLE
from migration import import_databases

VERSION="1.3.0"
PORT=int(os.environ.get("HUB_PORT","8765"))
URL=f"http://127.0.0.1:{PORT}/"
RELEASES="https://github.com/wh1090220084/ContextHub/releases"


def window(fragment=""):
    address=URL+(fragment if isinstance(fragment,str) else "")
    chrome=shutil.which("chrome.exe")
    for name in ("ProgramFiles","ProgramFiles(x86)","LOCALAPPDATA"):
        path=Path(os.environ.get(name,""))/"Google/Chrome/Application/chrome.exe"
        if path.is_file():
            chrome=str(path)
            break
    if chrome:
        subprocess.Popen([chrome,"--app="+address])
    else:
        webbrowser.open(address)


def install():
    import win32com.client
    shell=win32com.client.Dispatch("WScript.Shell")
    path=Path(shell.SpecialFolders("Desktop"))/"ContextHub.lnk"
    link=shell.CreateShortcut(str(path))
    launcher=Path(__file__).resolve()
    if path.exists() and str(launcher) not in link.Arguments:
        raise ValueError("已有同名快捷方式，请先重命名")
    link.TargetPath=str(Path(sys.executable).with_name("pythonw.exe"))
    link.Arguments='"'+str(launcher)+'"'
    link.WorkingDirectory=str(app.ROOT)
    link.Description="ContextHub · 共享工作空间"
    link.Save()
    print(path)


def jobs():
    path=app.DATA/"agents.db"
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.2)) as db:
        return {ident:(phase,updated) for ident,phase,updated in db.execute(
            "SELECT id,json_extract(body,'$.status'),json_extract(body,'$.updated') FROM jobs ORDER BY started DESC LIMIT 100")}


def changes(old,current):
    messages={"done":"工作流已完成","waiting":"工作流正在等待回传","error":"工作流执行失败"}
    return [messages[phase] for key,(phase,stamp) in current.items()
            if phase in messages and old.get(key)!=(phase,stamp)]


def version_message(tag):
    if not re.fullmatch(r"v?\d+\.\d+\.\d+",tag):
        return "未识别版本号，请查看发布页"
    parts=lambda v:tuple(map(int,v.lstrip("v").split(".")))
    return "可用新版本 "+tag if parts(tag)>parts(VERSION) else "当前版本 "+VERSION+"，没有更新的正式版本"


def main():
    from PyQt5.QtCore import QObject, QTimer, pyqtSignal
    from PyQt5.QtGui import QIcon
    from PyQt5.QtWidgets import QApplication,QMenu,QMessageBox,QSystemTrayIcon,QFileDialog

    qt=QApplication(sys.argv)
    if FROZEN and not PORTABLE:
        import win32event
        mutex=win32event.CreateMutex(None,False,r"Local\ContextHubInstalled")
    qt.setQuitOnLastWindowClosed(False)
    qt.setWindowIcon(QIcon(str(app.ROOT/"assets"/"ContextHub.ico")))
    if not QSystemTrayIcon.isSystemTrayAvailable() and "--smoke-test" not in sys.argv:
        QMessageBox.warning(None,"ContextHub","系统托盘不可用，请使用 start.bat 启动。")
        return 1
    try:
        server=app.ThreadingHTTPServer(("127.0.0.1",PORT),app.Handler)
    except OSError:
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(URL,timeout=2) as r:
                if r.geturl()!=URL or b"ContextHub" not in r.read(16000):
                    raise ValueError()
                if FROZEN and r.headers.get("X-ContextHub-Mode")!=("portable" if PORTABLE else "installed"):
                    if "--no-open" not in sys.argv:
                        QMessageBox.warning(None,"ContextHub","请先从系统托盘退出其他版本的 ContextHub，再启动当前版本。")
                    return 1
            if "--no-open" not in sys.argv:
                window()
            return 0
        except Exception:
            QMessageBox.warning(None,"ContextHub","本机端口被占用，请确认服务状态。")
            return 1
    try:
        if FROZEN and not app.DATA.exists() and "--no-open" not in sys.argv:
            choice=QMessageBox.question(None,"ContextHub · 首次使用",
                "从旧版本导入项目和聊天数据库吗？请先停止旧服务，只选择自己信任的 data 文件夹。原文件会保留。选择否将创建空工作空间。",
                QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel,QMessageBox.No)
            if choice==QMessageBox.Cancel:
                server.server_close()
                return 0
            if choice==QMessageBox.Yes:
                source=QFileDialog.getExistingDirectory(None,"选择旧版本的 data 文件夹")
                if not source:
                    server.server_close()
                    return 0
                import_databases(source,app.DATA)
        if FROZEN and "--no-open" in sys.argv and not app.DATA.exists() and "--smoke-test" not in sys.argv:
            server.server_close()
            return 0
        app.DATA.mkdir(parents=True,exist_ok=True)
        app.workspace.recover(app.DATA)
    except Exception:
        server.server_close()
        QMessageBox.critical(None,"ContextHub","数据目录无法写入或导入、恢复失败。请检查权限和原数据库。")
        return 1
    threading.Thread(target=server.serve_forever,daemon=True).start()
    tray=QSystemTrayIcon(qt.windowIcon(),qt)
    tray.setToolTip("ContextHub "+VERSION)
    menu=QMenu()
    menu.addAction("打开 ContextHub",window)
    if "--smoke-test" not in sys.argv:
        from PyQt5.QtWidgets import QPushButton
        from PyQt5.QtCore import Qt
        def panel():
            window("#computer")
        bubble=QPushButton("CH")
        bubble.setWindowTitle("ContextHub 助手")
        bubble.setWindowFlags(Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
        bubble.setFixedSize(48,48)
        bubble.setStyleSheet("background:#106c5d;color:white;font:bold 16px 'Segoe UI';border:2px solid white;border-radius:24px")
        bubble.setAttribute(Qt.WA_TranslucentBackground)
        bubble.setToolTip("电脑操作 Ctrl+Alt+F7 · 急停 Ctrl+Alt+F8")
        screen=qt.primaryScreen().availableGeometry()
        bubble.move(screen.right()-72,screen.center().y())
        bubble.clicked.connect(panel)
        toggle=menu.addAction("电脑助手悬浮球")
        toggle.setCheckable(True)
        toggle.toggled.connect(bubble.setVisible)
        menu.addAction("停止电脑操作",app.computer.stop)
        threading.Thread(target=app.computer.shortcuts,args=(panel,),daemon=True).start()
    menu.addAction("浏览器中打开",lambda:webbrowser.open(URL))
    menu.addAction("打开数据目录",lambda:os.startfile(app.DATA))
    menu.addAction("打开 Chrome 扩展目录",lambda:os.startfile(app.ROOT/"extension"))
    menu.addSeparator()
    class Signals(QObject):
        result=pyqtSignal(str)
    signals=Signals()
    check=menu.addAction("检查 GitHub 更新")
    def report(text):
        check.setEnabled(True)
        tray.showMessage("ContextHub",text)
        if FROZEN and text.startswith("可用新版本 "):
            tag=text.split()[1]
            if QMessageBox.question(None,"ContextHub",text+"。下载更新包？请先备份数据并退出旧版本再升级。")==QMessageBox.Yes:
                kind="Portable" if PORTABLE else "Setup"
                suffix="zip" if PORTABLE else "exe"
                webbrowser.open(f"{RELEASES}/download/{tag}/ContextHub-{kind}-v{tag.lstrip('v')}-x64.{suffix}")
    signals.result.connect(report)
    def latest():
        try:
            with urllib.request.urlopen("https://api.github.com/repos/wh1090220084/ContextHub/releases/latest",timeout=8) as response:
                signals.result.emit(version_message(json.load(response)["tag_name"]))
        except Exception:
            signals.result.emit("暂时无法检查更新，请查看 GitHub 发布页。")
    def update():
        check.setEnabled(False)
        threading.Thread(target=latest,daemon=True).start()
    check.triggered.connect(update)
    menu.addAction("查看发布页",lambda:webbrowser.open(RELEASES))
    def quit_server():
        if QMessageBox.question(None,"ContextHub","停止本机服务？请先保存未提交的浏览器草稿。")==QMessageBox.Yes:
            try:
                with app.workspace.access(True),app.agents.LOCK:
                    if app.agents.ACTIVE or app.agents.SCHEDULED:
                        raise ValueError()
                    server.shutdown()
                    server.server_close()
                    tray.hide()
                    qt.quit()
            except ValueError:
                tray.showMessage("ContextHub","有任务或请求待处理，请先暂停任务、取消预约后再退出。")
    menu.addSeparator()
    menu.addAction("退出并停止服务",quit_server)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason:window() if reason==QSystemTrayIcon.DoubleClick else None)
    if "--smoke-test" in sys.argv:
        QTimer.singleShot(12000,qt.quit)
    else:
        tray.show()
    previous=None
    def notify():
        nonlocal previous
        if app.workspace.EXCLUSIVE:
            return
        try:
            current=jobs()
        except sqlite3.Error:
            return
        if previous is not None:
            events=changes(previous,current)
            if events:
                tray.showMessage("ContextHub","、".join(dict.fromkeys(events))+"。请打开 Agent 中心查看。")
        previous=current
    notify()
    timer=QTimer(qt)
    timer.timeout.connect(notify)
    timer.start(5000)
    if "--no-open" not in sys.argv:
        window()
    return qt.exec_()


if __name__=="__main__":
    if "--install" in sys.argv:
        install()
    else:
        sys.exit(main())
