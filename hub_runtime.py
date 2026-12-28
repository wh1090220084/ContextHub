"""Writable storage is independent of the bundled program resources."""
import os
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
BASE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
PORTABLE = FROZEN and (BASE / "portable.flag").is_file()
HOME = Path(os.environ["LOCALAPPDATA"]) / "ContextHub" if FROZEN and not PORTABLE else BASE
DATA = HOME / "data"


def worker(script):
    if FROZEN:
        return [str(BASE / "ContextHubWorker.exe"), script.stem]
    return [sys.executable, str(script)]
