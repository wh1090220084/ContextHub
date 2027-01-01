# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.win32.versioninfo import VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct
import re

root = Path(SPECPATH)
icon = root / 'assets' / 'ContextHub.ico'
version = re.search(r'VERSION="([0-9.]+)"',(root/'desktop_app.py').read_text('utf8'))[1]
v = tuple(map(int,version.split('.')))+(0,)
assets = [('assets','assets'),('index.html','.'),('extension','extension'),('workbuddy_ocr.ps1','.'),('qwen_desktop.ps1','.')]
assets.append(('computer.ps1','.'))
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
