"""Build and verify both Windows distributions. Run inside an isolated build venv."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

from desktop_app import VERSION

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist" / "ContextHub"
OUT = ROOT / "release"


def compiler():
    candidates = [os.getenv("ISCC"), shutil.which("ISCC.exe"), ROOT/".buildenv/Inno/ISCC.exe"]
    for directory in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        for version in (6,7):
            base = Path(os.environ.get(directory,"."))
            if directory == "LOCALAPPDATA":
                base /= "Programs"
            candidates.append(base/f"Inno Setup {version}/ISCC.exe")
    for path in candidates:
        if path and Path(path).is_file():
            return str(path)
    raise SystemExit("Install Inno Setup 6 or set ISCC to ISCC.exe")


def package():
    out = OUT/f"ContextHub-Setup-v{VERSION}-x64.exe"
    subprocess.run([compiler(),"/Q",f"/DHubVersion={VERSION}","installer.iss"],check=True)
    portable = OUT/f"ContextHub-Portable-v{VERSION}-x64.zip"
    with ZipFile(portable,"w",ZIP_DEFLATED,compresslevel=5) as z:
        for path in sorted(DIST.rglob("*")):
            if path.is_file():
                z.write(path,path.relative_to(DIST.parent))
        z.writestr("ContextHub/portable.flag","1\n")
    ext = ROOT/"extension"
    ext_version = json.loads((ext/"manifest.json").read_text("utf8"))["version"]
    chrome = OUT/f"ContextHub-Chrome-v{ext_version}.zip"
    with ZipFile(chrome,"w",ZIP_DEFLATED) as z:
        for path in sorted(ext.iterdir()):
            if path.suffix in (".json",".js",".png"):
                z.write(path,path.name)
    lines = []
    for path in (out,portable,chrome):
        if path.suffix==".zip":
            with ZipFile(path) as z:
                if z.testzip() is not None:
                    raise ValueError("Corrupt archive")
        lines.append(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.name+"\n")
    (OUT/"SHA256SUMS.txt").write_text("".join(lines),encoding="ascii")
    print("".join(lines))


if __name__=="__main__":
    os.chdir(ROOT)
    if sys.platform!="win32" or struct.calcsize("P")!=8:
        raise SystemExit("Use Windows x64 and 64-bit Python")
    if (DIST/"data").exists() or (DIST/"portable.flag").exists():
        raise SystemExit("Move your portable workspace out of dist before building")
    compiler()
    subprocess.run([sys.executable,"-m","PyInstaller","--noconfirm","ContextHub.spec"],check=True)
    subprocess.run([sys.executable,"test_package.py"],check=True)
    package()
