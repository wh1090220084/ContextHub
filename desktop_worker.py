"""Console entry point for child processes with redirected pipes."""
import sys
from pathlib import Path

if __name__ == "__main__":
    if sys.argv[1:2] == ["workbuddy_window"] and len(sys.argv) == 2:
        import workbuddy_window
        sys.stdin.reconfigure(encoding="utf-8")
        workbuddy_window.main()
    elif sys.argv[1:3] == ["hub_tools", "--stdio"] and len(sys.argv) == 5:
        import hub_tools
        hub_tools.serve(Path(sys.argv[3]), sys.argv[4])
    else:
        sys.exit(2)
