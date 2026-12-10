# -*- coding: utf-8 -*-
# 职责：原子写文件——先写同目录临时文件，成功后 os.replace 顶替目标。
#   报告/分析产物（CSV、PNG、HTML）中途失败时，不会留下"看着像成品、实际半截"
#   的文件；老文件也不会在失败时被截断。
# 对外入口：write_text()、write_bytes()、save_figure()。
# 依赖：标准库 os/tempfile；save_figure 只在调用方已装 matplotlib 时才用。
# 约束：临时文件必须与目标同目录（跨盘 replace 不原子）；失败时清掉临时文件。
import os
import tempfile


def _sibling(path: str, suffix: str) -> tuple[int, str]:
    folder = os.path.dirname(os.path.abspath(path)) or "."
    return tempfile.mkstemp(prefix=".tmp-", suffix=suffix, dir=folder)


def write_bytes(path: str, data: bytes) -> None:
    fd, tmp = _sibling(path, os.path.splitext(path)[1] or ".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:              # 临时文件清不掉也不影响结果
            pass
        raise


def write_text(path: str, text: str, encoding: str = "utf-8",
               newline: str = "\n") -> None:
    fd, tmp = _sibling(path, ".txt")
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline=newline) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:              # 临时文件清不掉也不影响结果
            pass
        raise


def save_figure(fig: object, path: str, **kw: object) -> None:
    suffix = os.path.splitext(path)[1] or ".png"
    fd, tmp = _sibling(path, suffix)
    os.close(fd)
    try:
        fig.savefig(tmp, **kw)             # type: ignore[attr-defined]
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:              # 临时文件清不掉也不影响结果
            pass
        raise
