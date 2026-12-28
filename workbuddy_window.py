"""Targeted background input and optional foreground setup for WorkBuddy on Windows."""
import base64
import ctypes
import io
import json
import os
from pathlib import Path
import re
import subprocess
import time

import pythoncom
from PIL import Image
import win32api
import win32clipboard
import win32gui as gui
import win32process
import win32ui

from workbuddy import Unsent

ROOT=Path(__file__).resolve().parent
PROGRAMS=Path(os.environ.get("ProgramFiles",r"C:\Program Files"))
PRODUCTS={"WorkBuddy":("WorkBuddy","workbuddy"),"WorkBuddy AI":("WorkBuddyAI","workbuddy-ai")}
USER=ctypes.windll.user32


def wait_for(check,timeout=5):
    end=time.monotonic()+timeout
    while True:
        result=check()
        if result:
            return result
        if time.monotonic()>=end:
            raise Unsent("没有确认 WorkBuddy 的目标控件，未发送。请保持客户端登录、窗口可见且没有未完成的弹窗。")
        time.sleep(.18)


def main_window(product="WorkBuddy"):
    found=[]
    def visit(h,_):
        if gui.GetClassName(h)!="Chrome_WidgetWin_1" or gui.GetWindow(h,4):
            return
        handle=None
        try:
            handle=win32api.OpenProcess(0x1000,False,win32process.GetWindowThreadProcessId(h)[1])
            name=ctypes.create_unicode_buffer(2048)
            length=ctypes.c_uint(len(name))
            if not ctypes.windll.kernel32.QueryFullProcessImageNameW(int(handle),0,name,ctypes.byref(length)):
                return
            path=Path(name.value)
            if path.name.lower()==product.lower()+"-app.exe" and path.is_relative_to(PROGRAMS/product/"versions"):
                if gui.IsWindowVisible(h):
                    found.append(h)
        except Exception:
            return
        finally:
            if handle:
                handle.Close()
    gui.EnumWindows(visit,None)
    if len(found)>1:
        raise Unsent("检测到多个 WorkBuddy 窗口，请只保留一个主窗口")
    return found[0] if found else None


class Desktop:
    background=False
    product,scheme=PRODUCTS["WorkBuddy"]

    def __enter__(self):
        if not self.background:
            self.previous=gui.GetForegroundWindow()
            self.cursor=win32api.GetCursorPos()
        self.hwnd=None
        self.ocr=subprocess.Popen([str(Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"),
            "-NoProfile","-NonInteractive","-File",str(ROOT/"workbuddy_ocr.ps1")],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        return self

    def __exit__(self,*_):
        self.ocr.stdin.close()
        self.ocr.stdout.close()
        if self.ocr.poll() is None:
            self.ocr.terminate()
        self.ocr.wait()
        if not self.background and self.hwnd and self.previous!=self.hwnd and gui.GetForegroundWindow()==self.hwnd:
            try:
                win32api.SetCursorPos(self.cursor)
                gui.SetForegroundWindow(self.previous)
            except Exception:
                pass

    def focus(self):
        if gui.GetForegroundWindow()!=self.hwnd or gui.IsIconic(self.hwnd):
            raise Unsent("WorkBuddy 窗口失去焦点，已停止操作。请在发送时暂勿切换窗口。")

    def words(self,region=None,*,pixels=False):
        h=self.hwnd
        _,_,width,height=gui.GetClientRect(h)
        if width<620 or height<400 or width*height>24000000 or USER.IsHungAppWindow(h):
            raise Unsent("请恢复 WorkBuddy 窗口并等待客户端响应")
        src=gui.GetWindowDC(h)
        dc=win32ui.CreateDCFromHandle(src)
        mem=dc.CreateCompatibleDC()
        bitmap=win32ui.CreateBitmap()
        try:
            bitmap.CreateCompatibleBitmap(dc,width,height)
            mem.SelectObject(bitmap)
            if not USER.PrintWindow(h,mem.GetSafeHdc(),3):
                raise Unsent("无法读取 WorkBuddy 窗口")
            img=Image.frombytes("RGB",(width,height),bitmap.GetBitmapBits(True),"raw","BGRX")
        finally:
            mem.DeleteDC()
            dc.DeleteDC()
            gui.ReleaseDC(h,src)
            gui.DeleteObject(bitmap.GetHandle())
        if pixels:
            return img
        if region:
            img=img.crop(region)
            img=img.resize((img.width*5,img.height*5),Image.Resampling.LANCZOS)
        ratio=min(1,3800/max(img.size))
        if ratio<1:
            img=img.resize((int(img.width*ratio),int(img.height*ratio)))
        buf=io.BytesIO()
        img.save(buf,"PNG")
        self.ocr.stdin.write(base64.b64encode(buf.getvalue())+b"\n")
        self.ocr.stdin.flush()
        line=self.ocr.stdout.readline()
        if not line:
            raise Unsent("请检查 Windows 中文 OCR 语言包和本地脚本执行权限")
        return [(text,int((x+w/2)/ratio),int((y+h/2)/ratio)) for text,x,y,w,h in json.loads(line)]

    @staticmethod
    def locate(words,label):
        matches=[]
        for i,(part,x,y) in enumerate(words):
            if not label.startswith(part):
                continue
            text=""
            last=x
            for token,tx,ty in words[i:i+len(label)]:
                if abs(ty-y)>8 or tx-last>80 or tx<last-4:
                    break
                text+=token
                if text==label:
                    matches.append(((x+tx)//2,y))
                    break
                if not label.startswith(text):
                    break
                last=tx
        return matches[0] if len(matches)==1 else None

    def empty(self):
        words=self.words()
        point=self.locate(words,"今天帮你做些什么")
        if not point:
            label=self.locate(words,"添加上下文")
            if label and self.locate(words,"天帮你做些什么"):
                point=(label[0]-132,label[1])
        if point:
            return point,words

    def click(self,point):
        self.focus()
        pos=gui.ClientToScreen(self.hwnd,point)
        if gui.GetAncestor(gui.WindowFromPoint(pos),2)!=self.hwnd:
            raise Unsent("WorkBuddy 被遮挡，未点击")
        loc=win32api.MAKELONG(*point)
        gui.PostMessage(self.hwnd,512,0,loc)
        time.sleep(.15)
        self.focus()
        gui.PostMessage(self.hwnd,513,1,loc)
        time.sleep(.09)
        gui.PostMessage(self.hwnd,514,0,loc)
        time.sleep(.45)

    def select_folder(self,folder,point,words):
        def selected(items):
            for s,x,y in items:
                if s!="默" or not (85<y-point[1]<320 and abs(x-point[0])<320):
                    continue
                # AI has an extra permission icon between the folder and 默认权限.
                regions=[(152,57)]
                if self.product=="WorkBuddyAI":
                    regions=[(222,96),(225,86),*regions]
                for left,right in regions:
                    crop=self.words((x-left,y-17,x-right,y+16))
                    if folder.name=="".join(t for t,_,_ in crop).replace(" ",""):
                        return True
            return False
        if selected(words):
            return
        options=[(x,y) for s,x,y in words if s=="默" and 85<y-point[1]<320 and abs(x-point[0])<320]
        if len(options)!=1:
            raise Unsent("无法定位 WorkBuddy 分组栏，未发送")
        x,y=options[0]
        self.click((point[0]+5,y))
        menu=wait_for(lambda:self.locate(self.words(),"选择本地文件夹"),3)
        self.click(menu)
        def picker():
            h=gui.GetForegroundWindow()
            if gui.GetClassName(h)=="#32770" and gui.GetAncestor(h,3)==self.hwnd:
                return h
        win=wait_for(picker)
        edits=[]
        def child(h,_):
            if gui.IsWindowVisible(h) and gui.GetClassName(h)=="Edit" and gui.GetDlgCtrlID(h) in (1148,1152):
                edits.append(h)
        def ready():
            edits.clear()
            gui.EnumChildWindows(win,child,None)
            return len(edits)==1 and gui.GetDlgItem(win,1)
        wait_for(ready)
        if not picker():
            raise Unsent("无法确认本地文件夹选择框，未发送")
        USER.SendMessageW(edits[0],12,0,ctypes.c_wchar_p(str(folder)))
        path=ctypes.create_unicode_buffer(2048)
        USER.SendMessageW(edits[0],13,len(path),path)
        if path.value!=str(folder) or not picker():
            raise Unsent("文件夹路径未通过核对")
        gui.PostMessage(gui.GetDlgItem(win,1),245,0,0)
        wait_for(lambda:gui.GetForegroundWindow()==self.hwnd)
        wait_for(lambda:selected(self.words()),7)

    def edit(self,action):
        words=[(s,x//5,y//5) for s,x,y in self.words((0,0,340,32))]
        anchor=next(((x,y) for t,x,y in words if t=="辑" and y<35 and x<210),None)
        if not anchor:
            anchor=next(((x+13,y) for t,x,y in words if t=="编" and y<35 and x<210),None)
        if not anchor:
            raise Unsent("未识别本机编辑菜单，未发送")
        self.click(anchor)
        left=anchor[0]-32
        top=28 if self.scale()>1.25 else 0
        menu=self.words((left,top,left+120,round(235*self.scale())))
        def find(text):
            for i,(word,x,y) in enumerate(menu[:-1]):
                second,xx,yy=menu[i+1]
                if (word+second).replace("貼","贴")==text and abs(y-yy)<40:
                    return (left+(x+xx)//10,top+(y+yy)//10)
        control=find(action)
        if not control or not find("全选"):
            raise Unsent("无法验证 WorkBuddy 编辑菜单，未发送")
        self.click(control)

    def paste(self,prompt):
        # Keep clipboard data inside this short-lived process, never log it.
        from PyQt5.QtWidgets import QApplication
        from PyQt5.QtCore import QMimeData
        app=QApplication.instance() or QApplication([])
        cb=app.clipboard()
        backup=QMimeData()
        original=cb.mimeData()
        if original:
            for fmt in original.formats():
                backup.setData(fmt,original.data(fmt))
        def sequence():
            return USER.GetClipboardSequenceNumber()
        def write(text):
            def put():
                try:
                    win32clipboard.OpenClipboard()
                except Exception:
                    return False
                try:
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardText(text,13)
                finally:
                    win32clipboard.CloseClipboard()
                return True
            wait_for(put,2)
            return sequence()
        known=None
        try:
            self.focus()
            known=write(prompt)
            self.edit("粘贴")
            if known!=sequence():
                raise Unsent("剪贴板已变化，未发送")
            self.edit("全选")
            known=write("ContextHub-"+os.urandom(12).hex())
            self.edit("复制")
            wait_for(lambda:sequence()!=known,2)
            app.processEvents()
            win32clipboard.OpenClipboard()
            try:
                copied=win32clipboard.GetClipboardData(13)
            finally:
                win32clipboard.CloseClipboard()
            normalize=lambda s:s.replace("\\r\\n","\\n").replace("\\xa0"," ").strip()
            if not copied or normalize(copied)!=normalize(prompt):
                raise Unsent("输入内容未通过核对，未发送，请检查本机草稿")
            known=sequence()
        finally:
            if known is not None and known==sequence():
                if backup.formats()==["text/plain"]:
                    write(backup.text())
                else:
                    cb.setMimeData(backup)
                    app.processEvents()
                    try:
                        pythoncom.OleFlushClipboard()
                    except Exception:
                        pass

    def scale(self):
        return (USER.GetDpiForWindow(self.hwnd) or 96)/96

    def send_button(self):
        img=self.words(pixels=True)
        scale=self.scale()
        if scale!=1:
            img=img.resize((round(img.width/scale),round(img.height/scale)))
        pix=img.load()
        def blue(x,y):
            r,g,b=pix[x,y]
            return r<35 and 93<g<145 and b>170
        matches=set()
        editor_y=round(self.editor[1]/scale)
        for y in range(max(26,editor_y-30),min(img.height-29,editor_y+220)):
            for x in range(int(img.width*.60),img.width-26):
                if self.product=="WorkBuddyAI" and y+34<img.height:
                    # 32px dark circle with a white paper plane, in logical pixels.
                    if (max(pix[x,y])<55 and min(pix[x,y-2])>200
                        and all(max(pix[x+dx,y+dy])<55 for dx,dy in
                                [(0,4),(-12,16),(12,16),(0,26),(0,29)])
                        and all(min(pix[x+dx,y+dy])>200 for dx,dy in
                                [(0,13),(0,16),(-2,17),(2,17),(-18,16),(18,16),(0,34)])):
                        matches.add((x,y+16))
                    continue
                if not blue(x,y) or blue(x,y-1):
                    continue
                if not blue(x,y+29) or not blue(x-12,y+15) or not blue(x+12,y+15):
                    continue
                if min(pix[x,y+12])<230 or not blue(x,y+23):
                    continue
                if blue(x+18,y+15) or blue(x-18,y+15):
                    continue
                matches.add((x,y+15))
        if not matches:
            raise Unsent("未识别可用的发送按钮，草稿保留在 WorkBuddy")
        xs,ys=zip(*matches)
        if max(xs)-min(xs)>9 or max(ys)-min(ys)>9:
            raise Unsent("发送按钮不唯一，未发送")
        return round((min(xs)+max(xs))*scale/2),round((min(ys)+max(ys))*scale/2)

    def submit(self):
        self.click(self.send_button())

    def title_matches(self,title,words):
        def norm(s):
            return re.sub(r"\s+","",s).lower().replace("o","0").replace("十","+").replace("＋","+")
        scale=self.scale()
        text="".join(s for s,x,y in words if x>285*scale and 45*scale<y<80*scale)
        return bool(title) and norm(text).startswith(norm(title))

    def send(self,folder,prompt,session=None,title=""):
        os.startfile(self.scheme+("://chat/"+session if session else "://home"))
        self.hwnd=wait_for(lambda:main_window(self.product),10)
        if gui.IsIconic(self.hwnd):
            gui.ShowWindow(self.hwnd,9)
        if gui.GetForegroundWindow()!=self.hwnd:
            try:
                gui.SetForegroundWindow(self.hwnd)
            except Exception:
                pass
        wait_for(lambda:gui.GetForegroundWindow()==self.hwnd)
        time.sleep(.8)
        point,words=wait_for(self.empty,5)
        if session:
            if not self.title_matches(title,words):
                raise Unsent("标题与已关联会话不一致，未发送。请检查会话名称或窗口宽度。")
        else:
            if not any(s=="创" and y<point[1] and point[1]-y<100 for s,x,y in words):
                raise Unsent("无法确认新任务首页，未发送")
            self.select_folder(folder,point,words)
            point,words=wait_for(self.empty)
        self.editor=point
        self.click(point)
        self.paste(prompt)
        self.focus()
        if session and not self.title_matches(title,self.words()):
            raise Unsent("会话已切换，停止发送")
        self.submit()


class Background(Desktop):
    """Never launch, activate, restore, move or use the system clipboard."""
    background=True

    def guard(self):
        if not self.hwnd or not gui.IsWindowVisible(self.hwnd) or gui.IsIconic(self.hwnd):
            raise Unsent("请先打开 WorkBuddy 并保留目标会话在其他窗口后面，不要最小化或收进托盘")
        if gui.GetForegroundWindow()==self.hwnd or not gui.IsWindowEnabled(self.hwnd):
            raise Unsent("请将 WorkBuddy 留在其他窗口后面并关闭弹窗，再发送")
        if (not self.child or not gui.IsWindow(self.child) or
                gui.GetParent(self.child)!=self.hwnd or
                gui.GetClassName(self.child)!="Chrome_RenderWidgetHostHWND"):
            raise Unsent("WorkBuddy 编辑区已变化，未发送")

    def ready(self,title):
        self.hwnd=main_window(self.product)
        self.child=gui.FindWindowEx(self.hwnd,0,"Chrome_RenderWidgetHostHWND",None) if self.hwnd else None
        self.guard()
        empty=self.empty()
        if not empty:
            raise Unsent("未确认空白输入框，请检查是否有草稿或任务正在运行")
        self.editor,words=empty
        if not title or not self.title_matches(title,words):
            raise Unsent("WorkBuddy 当前会话不匹配，请先点「打开原会话」，然后返回本页")
        if self.editor[1]<gui.GetClientRect(self.hwnd)[3]*.55:
            raise Unsent("没有确认原会话的底部输入框，未发送")
        self.guard()

    def send_background(self,prompt,title):
        if not prompt.strip() or len(prompt)>1200 or any(ord(c)<32 for c in prompt):
            raise Unsent("后台输入需要单行文本，请缩短问题")
        self.ready(title)
        loc=win32api.MAKELONG(*self.editor)
        # The top-level Chrome widget activates on click. Address only the renderer.
        for code in (512,513,514):
            self.guard()
            gui.PostMessage(self.child,code,int(code==513),loc)
            time.sleep(.15)
        raw=prompt.encode("utf-16-le")
        for i in range(0,len(raw),2):
            self.guard()
            gui.PostMessage(self.child,258,int.from_bytes(raw[i:i+2],"little"),1)
            time.sleep(.012)
        time.sleep(.8)
        self.guard()
        words=self.words()
        if not self.title_matches(title,words) or self.locate(words,"今天帮你做些什么"):
            raise Unsent("未确认输入内容或会话已变化，未发送，请检查本机草稿")
        self.send_button()
        self.guard()
        gui.PostMessage(self.child,256,13,0x001c0001)
        gui.PostMessage(self.child,257,13,0xc01c0001)


def run(action,**kwargs):
    client=kwargs.get("client","WorkBuddy")
    product,scheme=PRODUCTS[client]
    if not (PROGRAMS/product/(product+".exe")).is_file():
        raise Unsent("找不到本机 "+client+" 桌面版")
    if action=="check":
        return dict(detail="本机 WorkBuddy 已安装")
    if action=="open":
        os.startfile(scheme+"://chat/"+kwargs["session"])
        return dict(detail="已请求打开原会话，返回 ContextHub 即可后台发送")
    if kwargs.get("background",True):
        with Background() as ui:
            ui.product,ui.scheme=product,scheme
            if action=="status":
                ui.ready(kwargs["title"])
                return dict(detail="后台已就绪 · 会话和空白输入框已确认")
            ui.send_background(kwargs["prompt"],kwargs["title"])
            return dict(detail="已向本机编辑区提交，等待回传")
    with Desktop() as ui:
        ui.product,ui.scheme=product,scheme
        if action=="status":
            ui.hwnd=main_window(product)
            ui.previous=ui.hwnd
            if not ui.hwnd:
                raise Unsent("WorkBuddy 未显示，发送时将打开客户端")
            return dict(detail="已识别本机 WorkBuddy 空白输入框" if ui.empty() else "已找到 WorkBuddy，未识别空白输入框")
        ui.send(Path(kwargs["folder"]),kwargs["prompt"],kwargs.get("session"),kwargs.get("title",""))
        return dict(detail="已操作 WorkBuddy，本机等待回复")


def main():
    import sys
    USER.SetProcessDPIAware()
    pythoncom.OleInitialize()
    try:
        result=dict(ok=True,**run(**json.load(sys.stdin)))
    except Unsent as e:
        result=dict(ok=False,attempted=False,detail=str(e))
    except Exception:
        result=dict(ok=False,attempted=True,detail="WorkBuddy 窗口未确认操作结果，请检查本机状态")
    print(json.dumps(result))

if __name__=="__main__":
    main()
