"""Local project index and read-only Git inspection."""
import fnmatch
import os
import re
import sqlite3
import subprocess
import threading
from pathlib import Path

LOCK = threading.Lock()
LIMIT = 512 * 1024
SUFFIXES = set("py pyx pyi cpp h hpp c cc cu cuh cs java kt go rs rb php swift r m js jsx ts tsx vue html css scss sql sh ps1 bat md rst tex txt log json jsonl toml xml ini yaml yml cfg ipynb".split())
SKIP = set("node_modules data dataset datasets weights checkpoints models_cache outputs runs dist build target vendor venv env __pycache__".split())
PRIVATE = re.compile(r"secret|credential|password|passwd|private[_-]?key|api[_-]?key|token[s]?\.(?:json|txt|yaml)|^id_rsa|^auth\.", re.I)


def directory(raw):
    path = Path(raw)
    if not path.is_absolute() or str(path).startswith(("\\\\","//")):
        raise ValueError("请输入本地项目的绝对路径")
    try:
        root = path.resolve(strict=True)
    except OSError:
        raise ValueError("目录不存在或无法访问")
    if not root.is_dir() or root.parent == root or root == Path.home() or str(root).startswith("\\\\"):
        raise ValueError("请选择具体项目子目录")
    return root


def git(root, *args, stdin=None):
    try:
        result = subprocess.run(["git","--no-pager","--no-optional-locks","-c","core.fsmonitor=false",
            "-c","core.hooksPath=disabled","-C",str(root),*args],
            input=stdin,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=12,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except (OSError,subprocess.TimeoutExpired):
        return None
    return result.stdout.decode("utf8","replace") if result.returncode in (0,1) else None


def safe_entry(path,patterns,root):
    if path.name.startswith(".") or path.name.lower() in SKIP or PRIVATE.search(path.name):
        return False
    rel=path.relative_to(root).as_posix()
    if any(fnmatch.fnmatch(rel,pattern) or fnmatch.fnmatch(path.name,pattern) for pattern in patterns):
        return False
    try:
        return not (path.is_symlink() or getattr(path.lstat(),"st_file_attributes",0)&1024)
    except OSError:
        return False


def scan(root,patterns):
    found=[]
    skipped=0
    for folder,dirs,files in os.walk(root):
        parent=Path(folder)
        dirs[:]=[name for name in dirs if safe_entry(parent/name,patterns,root) and not (parent/name/".git").exists()]
        for name in files:
            f=parent/name
            if f.suffix.lower()[1:] not in SUFFIXES and name not in ("Dockerfile","Makefile"): continue
            if not safe_entry(f,patterns,root): continue
            try:
                st=f.stat()
                if not f.is_file() or st.st_size>LIMIT or st.st_nlink>1:
                    skipped+=1
                    continue
                found.append((f.relative_to(root).as_posix(),str(st.st_mtime_ns)+":"+str(st.st_size)))
            except OSError:
                skipped+=1
            if len(found)>10000:
                raise ValueError("超过 10,000 个候选文件，请缩小目录或增加排除规则")
    return found,skipped


def db(data):
    data.mkdir(exist_ok=True)
    c=sqlite3.connect(data/"index.db",timeout=30)
    c.execute("CREATE TABLE IF NOT EXISTS docs(root TEXT,path TEXT,stamp TEXT,body TEXT,PRIMARY KEY(root,path))")
    try:
        c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS lookup USING fts5(body,tokenize='trigram')")
        return c,True
    except sqlite3.OperationalError:
        return c,False


def remove(c,fts,rowid):
    if fts: c.execute("DELETE FROM lookup WHERE rowid=?",(rowid,))
    c.execute("DELETE FROM docs WHERE rowid=?",(rowid,))


def refresh(c,fts,d):
    root=directory(d["root"])
    key=str(root)
    if root in [Path(other) for other in d.get("occupied",[])]:
        raise ValueError("目录已关联其他项目")
    rules=[s.strip().rstrip("/") for s in d.get("exclude","").splitlines() if s.strip()]
    files,skipped=scan(root,rules)
    repo=git(root,"rev-parse","--is-inside-work-tree")
    if not repo and any((p/".git").exists() for p in [root,*root.parents]):
        raise ValueError("Git 仓库无法读取，已停止索引。请检查 Git 和目录权限")
    if repo and files:
        payload=("\0".join(path for path,_ in files)+"\0").encode()
        ignored=git(root,"check-ignore","--no-index","-z","--stdin",stdin=payload)
        if ignored is None: raise ValueError("无法检查 Git 忽略规则")
        blocked=set(ignored.split("\0"))
        files=[r for r in files if r[0] not in blocked]
    existing={p:(i,stamp) for i,p,stamp in c.execute("SELECT rowid,path,stamp FROM docs WHERE root=?",(key,))}
    changed=0
    for path,stamp in files:
        old=existing.pop(path,None)
        if old and old[1]==stamp and not d.get("force"): continue
        if old: remove(c,fts,old[0])
        f=root/path
        try:
            if f.resolve()!=f: continue
            with f.open("rb") as stream:
                body=stream.read(LIMIT+1)
            if len(body)>LIMIT or b"\0" in body:
                skipped+=1
                continue
            text=body.decode("utf-8-sig")
        except (OSError,UnicodeError):
            skipped+=1
            continue
        row=c.execute("INSERT INTO docs VALUES(?,?,?,?)",(key,path,stamp,text))
        if fts: c.execute("INSERT INTO lookup(rowid,body) VALUES(?,?)",(row.lastrowid,text))
        changed+=1
    for rowid,_ in existing.values(): remove(c,fts,rowid)
    count=c.execute("SELECT count(*) FROM docs WHERE root=?",(key,)).fetchone()[0]
    return dict(root=key,count=count,changed=changed,removed=len(existing),skipped=skipped,fts=fts)


def search(c,fts,d):
    q=d.get("q","").strip()[:200]
    tokens=re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]{2,}",q) if d.get("suggest") else [q]
    if d.get("suggest"):
        tokens+=[word[i:i+2] for word in tokens if re.fullmatch(r"[\u4e00-\u9fff]{3,}",word) for i in range(len(word)-1)]
    tokens=list(dict.fromkeys(tokens))[:14] or [""]
    hits={}
    for root in dict.fromkeys(d["roots"]):
        for term in tokens:
            args=(root,term)
            sql="SELECT path,body FROM docs WHERE root=? AND (instr(lower(path),lower(?)) OR "
            if not term:
                rows=c.execute("SELECT path,'' FROM docs WHERE root=? ORDER BY path LIMIT 100",(root,))
            elif fts and len(term)>=3:
                rows=c.execute(sql+"rowid IN (SELECT rowid FROM lookup WHERE lookup MATCH ?)) LIMIT 100",(*args,'"'+term.replace('"','""')+'"'))
            else:
                rows=c.execute(sql+"instr(lower(body),lower(?))) LIMIT 100",(*args,term))
            for path,text in rows:
                pos=max(0,text.lower().find(term.lower()))
                item=hits.setdefault((root,path),dict(root=root,path=path,score=0,
                    snippet=text[max(0,pos-40):pos+100],line=text.count("\n",0,pos)+1))
                item["score"]+=5 if term.lower() in path.lower() else 1
    return sorted(hits.values(),key=lambda r:(-r["score"],r["path"]))[:100]


def inspect_git(c,root,path=None):
    directory(root)
    def read(*args):
        return (git(root,*args) or "").strip()
    if read("rev-parse","--is-inside-work-tree")!="true":return dict(repo=False)
    if path:
        if not c.execute("SELECT 1 FROM docs WHERE root=? AND path=?",(root,path)).fetchone():
            raise ValueError("仅可查看已索引文件")
        options=["diff","--no-ext-diff","--no-textconv","--no-color","--",":(literal)"+path]
        diff=read(*options)
        staged=read("diff","--cached",*options[1:])
        return dict(diff=("暂存区\n"+staged+"\n\n工作区\n"+diff)[:100000] if staged or diff else "无可用差异（未跟踪文件请查看正文）")
    status=git(root,"status","--porcelain=v1","--no-renames","-z","--untracked-files=all","--",".") or ""
    prefix=read("rev-parse","--show-prefix")
    indexed={r[0] for r in c.execute("SELECT path FROM docs WHERE root=?",(root,))}
    changes=[]
    for row in status.split("\0"):
        path=row[3:].removeprefix(prefix)
        if path in indexed: changes.append(dict(path=path,status=row[:2]))
    return dict(repo=True,branch=read("branch","--show-current") or "HEAD",
        head=read("rev-parse","--short","HEAD"),log=read("log","-5","--format=%h %s","--","."),
        changes=changes[:100])


def handle(data,d):
    with LOCK:
        c,fts=db(data)
        try:
            with c:
                action=d["action"]
                if action=="refresh": return refresh(c,fts,d)
                if action=="search": return search(c,fts,d)
                if action=="git": return inspect_git(c,d["root"],d.get("path"))
                if action=="read":
                    row=c.execute("SELECT body FROM docs WHERE root=? AND path=?",(d["root"],d["path"])).fetchone()
                    if row:return row[0]
                    raise ValueError("文件已移除，请刷新索引")
                if action=="clear":
                    for row in c.execute("SELECT rowid FROM docs WHERE root=?",(d["root"],)).fetchall():
                        remove(c,fts,row[0])
                    return True
                raise ValueError("索引操作无效")
        finally:
            c.close()
