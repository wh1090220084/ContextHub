"""Project-scoped local text extraction, vector retrieval and evidence locators."""
import base64
import hashlib
import io
import json
import re
import sqlite3
import sys
import threading
import zipfile
from contextlib import closing
from pathlib import Path

import project_index

ROOT=Path(__file__).resolve().parent
from hub_runtime import DATA
MODELS=DATA/"bge"
sys.path.append(str(DATA/"kblib"))
LOCK=threading.RLock()
MODEL=None
READER=None
MAX_FILE=20*1024*1024
EXTENSIONS={".pdf",".docx",".xlsx",".png",".jpg",".jpeg",".webp",".txt",".md",".csv",".py",".log",".json",".yaml",".yml",".tex"}
MODEL_TAG="bge-small-zh-v1.5:q8"
HASHES={
    "tokenizer.json":"48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    "model_quantized.onnx":"15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc"
}


def vector_model():
    global MODEL
    if MODEL is not None: return MODEL
    if not all((MODELS/file).is_file() for file in HASHES): return None
    try:
        import onnxruntime as ort
        from tokenizers import Tokenizer
    except ImportError: return None
    for name,expected in HASHES.items():
        if hashlib.sha256((MODELS/name).read_bytes()).hexdigest()!=expected:
            raise ValueError("模型校验失败，请重新安装知识库模型")
    tok=Tokenizer.from_file(str(MODELS/"tokenizer.json"))
    tok.enable_truncation(max_length=512)
    tok.enable_padding(pad_id=0,pad_token="[PAD]")
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=3
    session=ort.InferenceSession(str(MODELS/"model_quantized.onnx"),sess_options=opts,providers=["CPUExecutionProvider"])
    MODEL=tok,session
    return MODEL


def vectors(texts):
    model=vector_model()
    if not model:return [None]*len(texts)
    import numpy as np
    tok,session=model
    results=[]
    for i in range(0,len(texts),8):
        rows=tok.encode_batch(texts[i:i+8])
        inputs={x.name:np.asarray([getattr(row,{"input_ids":"ids","attention_mask":"attention_mask",
            "token_type_ids":"type_ids"}[x.name]) for row in rows],dtype=np.int64) for x in session.get_inputs()}
        value=session.run(None,inputs)[0]
        if value.ndim==3:value=value[:,0,:]
        value=value/np.maximum(np.linalg.norm(value,axis=1,keepdims=True),1e-9)
        results.extend(v.astype("<f4").tobytes() for v in value)
    return results


def ocr(image):
    global READER
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    if READER is None:READER=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
    rows,_=READER(np.array(image.convert("RGB"))[:,:,::-1].copy())
    return "\n".join(row[1] for row in rows or [])


def extract(ext,raw):
    source=io.BytesIO(raw)
    if ext in (".docx",".xlsx"):
        with zipfile.ZipFile(source) as archive:
            if sum(item.file_size for item in archive.infolist())>100*1024**2:
                raise ValueError("Office 文件解压后超过 100 MB，请拆分后导入")
        source.seek(0)
    if ext==".pdf":
        import fitz
        with fitz.open(stream=raw,filetype="pdf") as document:
            if document.needs_pass:raise ValueError("请先解除 PDF 密码保护")
            if len(document)>500:raise ValueError("每份 PDF 最多 500 页")
            for page in document:
                text=page.get_text("text",sort=True).strip()
                label=f"第 {page.number+1} 页"
                if not text:
                    from PIL import Image
                    scale=min(2,2000/max(1,page.rect.width,page.rect.height))
                    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),colorspace=fitz.csRGB,alpha=False)
                    text=ocr(Image.frombytes("RGB",(pix.width,pix.height),pix.samples))
                    label+=" · OCR"
                yield label,text
    elif ext==".docx":
        from docx import Document
        document=Document(source)
        for i,para in enumerate(document.paragraphs,1):
            yield f"段落 {i}",para.text
        for n,table in enumerate(document.tables,1):
            for i,row in enumerate(table.rows,1):
                yield f"表 {n} · 行 {i}"," | ".join(c.text for c in row.cells)
    elif ext==".xlsx":
        import openpyxl
        sheetbook=openpyxl.load_workbook(source,read_only=True,data_only=True,keep_links=False)
        try:
            for sheet in sheetbook.worksheets:
                if sheet.sheet_state!="visible": continue
                if (sheet.max_column or 0)>1024 or (sheet.max_row or 0)>50000:
                    raise ValueError("工作表过大，请先拆分")
                header=[]
                for n,row in enumerate(sheet.iter_rows(values_only=True),1):
                    if not any(v is not None for v in row):continue
                    if not header:
                        header=[str(v) if v is not None else "" for v in row]
                        text=" | ".join(header)
                    else:
                        text=" | ".join((header[i]+"=" if i<len(header) and header[i] else "")+str(v)
                                        for i,v in enumerate(row) if v is not None)
                    yield f"{sheet.title} · 行 {n}",text
        finally:sheetbook.close()
    elif ext in (".png",".jpg",".jpeg",".webp"):
        from PIL import Image,ImageOps
        with Image.open(source) as image:
            if image.width*image.height>24000000:raise ValueError("图片超过 2400 万像素")
            image.thumbnail((2400,2400))
            yield "图片 · OCR",ocr(ImageOps.exif_transpose(image))
    else:
        try:text=raw.decode("utf-8-sig")
        except UnicodeDecodeError:raise ValueError("文本文件请使用 UTF-8 编码")
        lines=text.splitlines()
        for n in range(0,len(lines),12):
            yield f"行 {n+1}–{min(n+12,len(lines))}","\n".join(lines[n:n+12])


def chunks(ext,raw):
    result=[]
    for place,text in extract(ext,raw):
        text=text.replace("\0","").strip()
        if not text:continue
        for start in range(0,len(text),380):
            part=text[start:start+440].strip()
            if part:result.append((place+(f" · 片段 {1+start//380}" if len(text)>440 else ""),part))
            if len(result)>4000:raise ValueError("超过 4000 个片段，请拆分资料")
            if start+440>=len(text):break
    if not result:raise ValueError("没有识别出文字，请检查内容或扫描清晰度")
    return result


def connect(data):
    data.mkdir(exist_ok=True)
    c=sqlite3.connect(data/"knowledge.db",timeout=30)
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,owner TEXT,name TEXT,model TEXT);
    CREATE TABLE IF NOT EXISTS passages(doc TEXT REFERENCES documents(id) ON DELETE CASCADE,
        position INTEGER, locator TEXT, body TEXT, embedding BLOB, PRIMARY KEY(doc,position));
    CREATE INDEX IF NOT EXISTS owner_index ON documents(owner);
    """)
    return c


def ingest(c,d):
    name=Path(d["name"]).name
    ext=Path(name).suffix.lower()
    if ext not in EXTENSIONS:raise ValueError("暂不支持该文件格式")
    raw=base64.b64decode(d["content"],validate=True)
    if len(raw)>MAX_FILE:raise ValueError("单份资料不能超过 20 MB")
    key=hashlib.sha256(d["owner"].encode()+b"\0"+raw).hexdigest()
    existing=c.execute("SELECT name,model FROM documents WHERE id=?",(key,)).fetchone()
    tag=MODEL_TAG if vector_model() else "keyword"
    if existing and existing[1]==tag:return dict(duplicate=True,name=existing[0])
    rows=chunks(ext,raw)
    vecs=vectors([body for _,body in rows])
    c.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?)",(key,d["owner"],name,tag))
    c.executemany("INSERT INTO passages VALUES(?,?,?,?,?)",((key,i,loc,body,v) for i,((loc,body),v) in enumerate(zip(rows,vecs))))
    return dict(count=len(rows),name=name)


def terms(query):
    words=re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]+",query.lower())
    tokens=[]
    for w in words:
        if len(w)>2 and "\u4e00"<=w[0]<="\u9fff":tokens.extend(w[i:i+2] for i in range(len(w)-1))
        else:tokens.append(w)
    return set(tokens)


def search(c,data,d):
    q=d["query"].strip()[:500]
    scope=d["scope"]
    if not q or not scope:return []
    tokens=terms(q)
    query=vectors(["为这个句子生成表示以用于检索相关文章："+q])[0] if d.get("semantic",True) else None
    if query:
        import numpy as np
        v=np.frombuffer(query,dtype="<f4")
    results=[]
    def add(owner,kind,name,loc,text,vec=None,doc=None,position=None):
        content=(name+" "+text).lower()
        exact=q.lower() in content
        lexical=sum(w in content for w in tokens)/max(1,len(tokens))
        semantic=float(np.dot(v,np.frombuffer(vec,dtype="<f4"))) if query and vec else 0
        if not exact and not lexical and semantic<0.37:return
        score=0.55*lexical+0.45*semantic+0.4*exact
        results.append(dict(owner=owner,kind=kind,name=name,loc=loc,text=text,doc=doc,position=position,score=round(score,4)))
    for owner in scope:
        rows=c.execute("""SELECT d.name,p.locator,p.body,p.embedding,p.doc,p.position FROM documents d
            JOIN passages p ON p.doc=d.id WHERE d.owner=?""",(owner,))
        for name,loc,text,vec,doc,pos in rows:add(owner,"文档",name,loc,text,vec,doc,pos)
    roots=d.get("roots",{})
    allowed=[roots[o] for o in scope if roots.get(o)]
    if allowed and (data/"index.db").exists():
        found=project_index.handle(data,dict(action="search",q=q,roots=allowed,suggest=True))
        for row in found:
            owner=next(o for o in scope if roots.get(o)==row["root"])
            add(owner,"工程",row["path"],"行 "+str(row["line"]),row["snippet"])
    for item in d.get("memory",[]):
        if item["owner"] in scope:
            add(item["owner"],"记忆",item["name"],item["loc"],item["text"][:600])
    results.sort(key=lambda x:-x["score"])
    return [r for r in results if d.get("kind","全部来源") in ("全部来源",r["kind"])][:30]


def handle(data,d):
    with LOCK,closing(connect(data)) as c,c:
        try:
            action=d["action"]
            if action=="list":
                rows=c.execute("SELECT id,name,model,count(*) FROM documents JOIN passages ON doc=id WHERE owner=? GROUP BY id ORDER BY name",(d["owner"],))
                return dict(semantic=bool(vector_model()),items=[dict(id=i,name=n,model=m,count=k) for i,n,m,k in rows])
            if action=="ingest":return ingest(c,d)
            if action=="remove":
                c.execute("DELETE FROM documents WHERE owner=? AND id=?",(d["owner"],d["id"]))
                return True
            if action=="search":return search(c,data,d)
            if action=="view":
                rows=c.execute("SELECT position,locator,body FROM passages JOIN documents ON doc=id WHERE owner=? AND doc=? ORDER BY position",(d["owner"],d["id"]))
                return [dict(position=i,loc=loc,text=text) for i,loc,text in rows]
            raise ValueError("未知资料操作")
        except ImportError as error:
            raise ValueError("缺少知识库组件 "+str(error.name)+"，请运行知识库安装脚本")
        except ValueError:raise
        except Exception as exc:
            raise ValueError("知识库处理失败，请检查文件格式或依赖（"+type(exc).__name__+"）")
