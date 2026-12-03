# -*- coding: utf-8 -*-
# 职责：让命令行里的中文在 Windows 的 Git Bash / mintty 里也显示正常。
# 对外入口：needs_utf8()、enable_utf8()。
# 依赖：仅标准库。
# 约束：只在"终端是 pty 但 Python 按本地代码页（GBK）输出"这一种情况下动手；
#   真实控制台（conhost / Windows Terminal）、管道、测试里的 stdout 捕获一律不碰
#   ——那些地方 Python 自己就是对的，改了反而会乱。
#
# 判定与动作都做成了可传参的纯函数（stream / env / osname），这样测试可以直接
# 递假对象，不必去 patch 全局 sys.stdout（pytest 的 capture 会把 sys.stdout 抢
# 回去，patch 它测不稳）。

import os
import sys
from typing import Any

# Git Bash / MSYS2 / mintty 系列会设这些；它们的终端按 UTF-8 解释字节
_PTY_ENV = ("MSYSTEM", "MINGW_PREFIX", "MINTTY_SHORTCUT")


# 要不要把某个输出流切成 UTF-8
def needs_utf8(stream: Any = None, env: Any = None,
               osname: str = "") -> bool:
    source = os.environ if env is None else env
    name = osname or os.name
    if name != "nt":                    # 非 Windows 一般跟着 locale，不动
        return False
    out = sys.stdout if stream is None else stream
    if out is None:
        return False
    try:
        if not out.isatty():            # 管道 / 文件 / 测试捕获：保持原样
            return False
    except (AttributeError, ValueError):
        return False
    enc = (getattr(out, "encoding", "") or "").replace("-", "").lower()
    if enc in ("utf8", "utf8mb4"):      # 已经是 UTF-8（含真实控制台）
        return False
    if any(source.get(k) for k in _PTY_ENV):
        return True
    return "xterm" in (source.get("TERM") or "").lower()


# 动手：把两个流切成 UTF-8（编不出来时用 ? 代替，绝不因一个字符崩掉）
def enable_utf8(streams: Any = None) -> bool:
    if not needs_utf8():
        return False
    done = False
    for stream in (streams or (sys.stdout, sys.stderr)):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
            done = True
        except (ValueError, OSError):
            continue
    return done
