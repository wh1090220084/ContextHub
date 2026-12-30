# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PIL import Image, ImageDraw
from PyInstaller.utils.win32.versioninfo import VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct
import re

root = Path(SPECPATH)
icon = Path(workpath) / 'ContextHub.ico'
icon.parent.mkdir(parents=True, exist_ok=True)
im = Image.new('RGBA', (256,256))
pen = ImageDraw.Draw(im)
pen.rounded_rectangle((0,0,255,255), radius=56, fill='#106657')
pen.arc((42,42,214,214), 44,316,fill='white',width=29)
for x,y in [(128,128),(202,128)]:
    pen.ellipse((x-18,y-18,x+18,y+18), fill='#81f7cd')
pen.line((128,128,202,128),fill='#81f7cd',width=12)
im.save(icon, sizes=[(n,n) for n in (16,24,32,48,64,128,256)])
version = re.search(r'VERSION="([0-9.]+)"',(root/'desktop_app.py').read_text('utf8'))[1]
v = tuple(map(int,version.split('.')))+(0,)
assets = [(str(icon),'.'),('index.html','.'),('extension','extension'),('workbuddy_ocr.ps1','.'),('qwen_desktop.ps1','.')]
assets += [(str(f),'.') for suffix in ('*.css','*.js') for f in root.glob(suffix) if not f.name.startswith('test_')]

def program(entry,name,console):
    a = Analysis([entry],datas=[] if console else assets,excludes=['tkinter','pytest','numpy','onnxruntime'])
    info = VSVersionInfo(ffi=FixedFileInfo(filevers=v,prodvers=v),kids=[
        StringFileInfo([StringTable('040904B0',[StringStruct(k,value) for k,value in
        [('FileDescription',name),('FileVersion',version),('ProductName','ContextHub'),('ProductVersion',version),('OriginalFilename',name+'.exe')]])]),
        VarFileInfo([VarStruct('Translation',[1033,1200])])])
    exe = EXE(PYZ(a.pure),a.scripts,[],exclude_binaries=True,name=name,console=console,icon=str(icon),version=info,upx=False)
    return exe,a.binaries,a.datas

main = program('desktop_app.py','ContextHub',False)
child = program('desktop_worker.py','ContextHubWorker',True)
bundle = COLLECT(*main,*child,name='ContextHub',upx=False)
