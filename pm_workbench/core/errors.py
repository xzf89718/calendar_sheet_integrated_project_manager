# -*- coding: utf-8 -*-
# 职责：给人看的错误出口——`UserError`（一句话 + 怎么办）与命令行统一兜底。
#   任何异常都不许把 traceback 甩给用户：traceback 只进 `logs/error-*.log`，
#   终端上永远只有"问题 / 怎么办"两行。
# 对外入口：UserError、render()、translate()、run_main()。
# 依赖：core.diag（写日志）、标准库；不 import tkinter。
# 约束：run_main 只包"命令行入口"，GUI 的错误出口在 ui/dialogs.py；
#   SystemExit 原样透传（argparse 的退出码不能被吞）。
import errno
import os
import sys
from typing import Any, Callable

import pm_workbench.core.diag as diag


class UserError(Exception):
    """给人看的错误。detail 只进日志，不打印；code 是稳定错误码（可检索）。"""

    def __init__(self, message: str, hint: str = "",
                 detail: str = "", code: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.detail = detail
        self.code = code


# 统一的"问题 / 怎么办"两行；hint 为空就只印一行
def render(err: UserError) -> str:
    # 带错误码时放在问题那一行末尾：客户报障只要说"MAIL-REQUIRED"就能定位
    tail = f"  [{err.code}]" if getattr(err, "code", "") else ""
    lines = ["问题：" + err.message + tail]
    if err.hint:
        lines.append("怎么办：" + err.hint)
    return "\n".join(lines)


# 常见异常 → 人话。猜不到就返回 None，由调用方兜成"内部错误 + 日志路径"
def translate(exc: BaseException) -> "UserError | None":
    from pm_workbench.core import db_migrate

    if isinstance(exc, UserError):
        return exc
    if isinstance(exc, db_migrate.NeedMigration):
        return UserError("这个库需要先升级（数据没有动）",
                         db_migrate.hint(exc), detail=str(exc),
                         code="DB-MIGRATE")
    if isinstance(exc, db_migrate.NeedSetup):
        return UserError("这个库缺列，需要先补齐结构",
                         db_migrate.hint(exc), detail=str(exc),
                         code="DB-SETUP")
    if isinstance(exc, FileNotFoundError):
        name = exc.filename or str(exc)
        return UserError(f"找不到文件：{name}",
                         "检查路径拼写；或先用 --help 看缺哪个参数",
                         detail=str(exc), code="IO-NOTFOUND")
    if isinstance(exc, PermissionError):
        name = exc.filename or str(exc)
        return UserError(f"没有权限读写：{name}",
                         "关掉占用它的程序（或换个目录）再试",
                         detail=str(exc), code="IO-DENIED")
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return UserError("磁盘满了，写不进去",
                         "清理磁盘或换到空间更大的目录后重试",
                         detail=str(exc), code="IO-DISK")
    if isinstance(exc, IsADirectoryError):
        return UserError(f"这是个目录，不是文件：{exc.filename}",
                         "选具体文件而不是文件夹", detail=str(exc), code="IO-ISDIR")
    return None


# 命令行参数脱敏：`--password xxx` / `--token=xxx` 这类值不能进日志与诊断包
_SECRET_FLAGS = ("password", "token", "secret", "key", "授权码", "口令")


def sanitize_argv(argv: "list[str] | None" = None) -> str:
    items = list(sys.argv[1:] if argv is None else argv)
    out: list = []
    hide_next = False
    for item in items:
        if hide_next:
            out.append("***")
            hide_next = False
            continue
        low = item.lower()
        if any(flag in low for flag in _SECRET_FLAGS):
            if "=" in item:
                name, _, _value = item.partition("=")
                out.append(name + "=***")
            else:
                out.append(item)
                hide_next = True
            continue
        out.append(item)
    return " ".join(out)


# 命令行统一出口：把 main(argv) 包起来，返回退出码（0 成功 / 1 业务错误）
def run_main(fn: Callable[..., Any], argv: "list | None" = None) -> int:
    try:
        rc = fn(argv)
        return int(rc) if isinstance(rc, int) else 0
    except SystemExit:
        raise
    except KeyboardInterrupt:
        print("已取消。", file=sys.stderr)
        return 130
    except Exception as exc:
        known = translate(exc)
        if known is not None:
            # 可预期错误也进日志（带 -expected 后缀），用户不必看，
            # 但排查"他到底怎么点的"时能翻到
            diag.write_exception_log(
                type(exc), exc, exc.__traceback__,
                context={"说明": "可预期错误（用户可自行处理）",
                         "错误码": getattr(known, "code", ""),
                         "命令行": sanitize_argv(),
                         "怎么办": known.hint,
                         "详情": known.detail}, kind="expected")
            print(render(known), file=sys.stderr)
            return 1
        path = diag.write_exception_log(
            type(exc), exc, exc.__traceback__,
            context={"说明": "未预期的异常", "命令行": sanitize_argv()},
            kind="unexpected")
        where = (f"细节已写入：{os.path.relpath(path)}" if path
                 else "日志目录写不出去，请把这段报错整段发给作者")
        print("问题：程序内部出错了，数据没有改动\n"
              f"怎么办：把下面这行连同一句话发给作者；{where}\n"
              f"（{type(exc).__name__}: {exc}）", file=sys.stderr)
        return 1
