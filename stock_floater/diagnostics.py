"""异常日志：把崩溃与 Tk 回调异常写入文件，不弹窗打扰用户。"""

import sys
import threading
import traceback
from datetime import datetime
from typing import Any

from .config import CONFIG_PATH

LOG_PATH = CONFIG_PATH.parent / "error.log"
_MAX_BYTES = 512 * 1024


def log_exception(
    exc_type: Any, exc: BaseException, tb: Any, source: str = "python"
) -> None:
    """Append one exception record to the log file. Never raises."""
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > _MAX_BYTES:
            LOG_PATH.write_text("", encoding="utf-8")
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        detail = "".join(traceback.format_exception(exc_type, exc, tb)).rstrip()
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] [{source}]\n{detail}\n\n")
    except Exception:
        pass


def setup_exception_logging() -> None:
    """Install process-wide hooks that write uncaught errors to the log."""

    def _hook(exc_type: Any, exc: BaseException, tb: Any) -> None:
        log_exception(exc_type, exc, tb, "python")
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _hook

    def _thread_hook(args: Any) -> None:
        log_exception(args.exc_type, args.exc_value, args.exc_traceback, "thread")

    threading.excepthook = _thread_hook
