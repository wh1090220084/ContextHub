"""Install optional local knowledge dependencies; verify model files before use."""
import hashlib
import subprocess
import sys
import time
import urllib.request
from knowledge import HASHES, MODELS

def valid(file, checksum):
    return file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest()==checksum

def install_model():
    MODELS.mkdir(parents=True,exist_ok=True)
    for filename, checksum in HASHES.items():
        dest=MODELS/filename
        if valid(dest,checksum):continue
        temp=dest.with_suffix(".part")
        path=("onnx/" if filename.endswith(".onnx") else "")+filename
        for attempt in range(3):
            print("Downloading",filename,flush=True)
            try:
                url="https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/resolve/master/"+path
                offset=temp.stat().st_size if temp.exists() else 0
                req=urllib.request.Request(url,headers={"Range":"bytes=%d-"%offset} if offset else {})
                with urllib.request.urlopen(req,timeout=100) as response:
                    append=response.status==206 and response.headers.get("Content-Range","").startswith("bytes %d-"%offset)
                    with temp.open("ab" if append else "wb") as out:
                        while True:
                            block=response.read(65536)
                            if not block:break
                            out.write(block)
                if not valid(temp,checksum):raise ValueError("Model checksum mismatch")
                temp.replace(dest)
                print("Verified",filename,flush=True)
                break
            except (OSError,ValueError) as exc:
                if attempt==2:raise
                print(type(exc).__name__,"retrying",flush=True)
                time.sleep(3)

if __name__=="__main__":
    if "--model-only" not in sys.argv:
        subprocess.check_call([sys.executable,"-m","pip","install","--target",str(MODELS.parent/"kblib"),
            "--only-binary=:all:","numpy<2","onnxruntime>=1.17","tokenizers>=0.20","PyMuPDF>=1.24",
            "rapidocr-onnxruntime==1.4.4","opencv-python<4.12","python-docx>=1.1","openpyxl>=3.1","Pillow>=10"])
    install_model()
