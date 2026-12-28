"""First-run import from a stopped, trusted ContextHub installation."""
from pathlib import Path
import tempfile
import workspace


def import_databases(source, target):
    source, target = Path(source).resolve(), Path(target).resolve()
    if not (source / "hub.db").is_file() or (source / ".restore").exists():
        raise ValueError("请选择已停止服务且恢复完成的旧版 data 目录")
    if target.exists() and any(target.iterdir()):
        raise ValueError("目标数据目录非空，已取消导入")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "data"
        stage.mkdir()
        for name in workspace.DATABASES:
            if (source / name).is_file():
                workspace.copy_db(source / name, stage / name)
                workspace.check(stage / name)
        workspace.revision(stage / "hub.db")
        if target.exists():
            target.rmdir()  # Only an empty directory can be removed.
        stage.rename(target)
