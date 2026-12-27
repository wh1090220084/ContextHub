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

VERSION="1.0.0"
PORT=int(os.environ.get("HUB_PORT","8765"))
URL=f"http://127.0.0.1:{PORT}/"
RELEASES="https://github.com/wh1090220084/ContextHub/releases"


def window():
    chrome=shutil.which("chrome.exe")
    for name in ("ProgramFiles","ProgramFiles(x86)","LOCALAPPDATA"):
        path=Path(os.environ.get(name,""))/"Google/Chrome/Application/chrome.exe"
        if path.is_file():
            chrome=str(path)
            break
    if chrome:
        subprocess.Popen([chrome,"--app="+URL])
    else:
        webbrowser.open(URL)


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
    from PyQt5.QtGui import QColor,QIcon,QPainter,QPixmap
    from PyQt5.QtWidgets import QApplication,QMenu,QMessageBox,QSystemTrayIcon

    qt=QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None,"ContextHub","系统托盘不可用，请使用 start.bat 启动。")
        return 1
    try:
        server=app.ThreadingHTTPServer(("127.0.0.1",PORT),app.Handler)
    except OSError:
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(URL,timeout=2) as r:
                if r.geturl()!=URL or b"ContextHub" not in r.read(16000):
                    raise ValueError()
            window()
            return 0
        except Exception:
            QMessageBox.warning(None,"ContextHub","本机端口被占用，请确认服务状态。")
            return 1
    try:
        app.workspace.recover(app.DATA)
    except Exception:
        server.server_close()
        QMessageBox.critical(None,"ContextHub","无法完成中断的恢复。请保留 data 目录并检查备份。")
        return 1
    threading.Thread(target=server.serve_forever,daemon=True).start()
    pix=QPixmap(64,64)
    pix.fill(QColor("#106657"))
    painter=QPainter(pix)
    painter.setPen(QColor("white"))
    font=painter.font()
    font.setPixelSize(42)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(15,47,"C")
    painter.end()
    tray=QSystemTrayIcon(QIcon(pix),qt)
    tray.setToolTip("ContextHub "+VERSION)
    menu=QMenu()
    menu.addAction("打开 ContextHub",window)
    menu.addAction("浏览器中打开",lambda:webbrowser.open(URL))
    menu.addSeparator()
    class Signals(QObject):
        result=pyqtSignal(str)
    signals=Signals()
    check=menu.addAction("检查 GitHub 更新")
    def report(text):
        check.setEnabled(True)
        tray.showMessage("ContextHub",text)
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
