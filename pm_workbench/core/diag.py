# -*- coding: utf-8 -*-
# 职责：诊断——把异常写成可直接发给作者的日志文件，并提供自检用的目录/依赖探测。
#   客户报障时只需要 `logs/error-*.log` 一个文件，比截图强。
# 对外入口：log_dir()、write_exception_log()、selfcheck()。
# 依赖：core.config（BASE_DIR / CFG）、core.db_migrate（版本探测）、标准库。
# 约束：只写 `BASE_DIR/logs/`，不碰库文件；写日志本身失败绝不掩盖原始异常。
import os
import platform
import sys
import traceback
from datetime import datetime
from typing import Any

from pm_workbench.core import config
from pm_workbench.core import db_migrate


# 装成包时版本写在包元数据里（pyproject 的 version）；源码直跑拿不到就给"未知"
def _app_version() -> str:
    try:
        from importlib.metadata import version
        return version("pm-workbench")
    except Exception:
        return "未知"


# 日志目录（不存在就建）。建不出来返回 None，调用方自行降级
def log_dir() -> "str | None":
    path = os.path.join(config.BASE_DIR, "logs")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return None
    return path


# 把一次异常写成日志：文件头带环境信息（版本/系统/解释器/库路径），
# 正文是完整 traceback。返回日志路径；写不出去返回 None
def write_exception_log(exc_type: Any, exc_value: Any, exc_tb: Any,
                        context: "dict | None" = None) -> "str | None":
    folder = log_dir()
    if folder is None:
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(folder, f"error-{stamp}.log")
    lines = [
        "# pm_workbench 错误日志（发给作者即可定位问题）",
        f"时间：{datetime.now().isoformat(sep=' ', timespec='seconds')}",
        f"版本：{_app_version()}",
        f"系统：{platform.platform()}",
        f"解释器：{sys.version.split()[0]}（{sys.executable}）",
        f"基础目录：{config.BASE_DIR}",
        f"冻结运行：{bool(getattr(sys, 'frozen', False))}",
    ]
    for key, value in (context or {}).items():
        lines.append(f"{key}：{value}")
    lines += ["", "## traceback", ""]
    lines += "".join(traceback.format_exception(
        exc_type, exc_value, exc_tb)).rstrip().split("\n")
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        return None
    return path


# 库里的列与当前 fields.json 是否对得上（缺列会挡住启动；多余列只提示）
def _column_problems(path: str) -> list:
    from pm_workbench.core import db as db_mod
    import sqlite3
    ctx = {
        "fields_with_types": [(f["name"], f["type"]) for f in config.CFG.fields],
        "sql_types": db_mod.SQL_TYPES,
        "base_columns": db_mod.BASE_SNAPSHOT_COLUMNS,
    }
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as e:
        return [f"数据库打不开：{path}（{e}）"]
    try:
        gaps = db_migrate.missing_columns(conn, ctx)
        extras = db_migrate.extra_columns(conn, ctx)
    finally:
        conn.close()
    out = []
    if gaps:
        out.append(
            f"数据库缺少当前 fields.json 要求的 {len(gaps)} 个字段列："
            + "、".join(f for _t, f, _s in gaps)
            + chr(10)
            + f'  先跑：python -m pm_workbench.core.db_migrate upgrade "{path}"')
    if extras:
        out.append(f"数据库里有配置已不再使用的列（可能是字段改名，"
                   f"旧数据还在那一列里）：{'、'.join(extras)}")
    return out


# 自检：把"装完能不能正常用"要看的都过一遍，返回 (问题清单, 提示清单)。
# 只读，不动任何文件（日志目录会尝试创建，建不出来也算一条问题）
def selfcheck(db_name: str = "") -> tuple:
    problems: list = []
    notes: list = []

    # 1) 基础目录可写
    probe = os.path.join(config.BASE_DIR, ".write_probe")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        notes.append(f"基础目录可写：{config.BASE_DIR}")
    except OSError as e:
        problems.append(f"基础目录不可写：{config.BASE_DIR}（{e}）")

    # 2) 日志目录
    if log_dir() is None:
        problems.append(
            f"建不了日志目录：{os.path.join(config.BASE_DIR, 'logs')}")
    else:
        notes.append(f"日志目录：{os.path.join(config.BASE_DIR, 'logs')}")

    # 3) 数据库与版本
    target = os.path.join(config.BASE_DIR, db_name or config.CFG.db_name)
    if not os.path.exists(target):
        notes.append(f"数据库还没建（首次启动会自动创建）：{target}")
    else:
        import sqlite3
        try:
            conn = sqlite3.connect(target)
            try:
                version, todo = db_migrate.plan(conn)
            finally:
                conn.close()
        except sqlite3.Error as e:
            problems.append(f"数据库打不开：{target}（{e}）")
        else:
            if todo:
                problems.append(
                    f"数据库是旧结构（v{version} → v{db_migrate.CURRENT_VERSION}）："
                    f"{target}\n  "
                    f"先跑：python -m pm_workbench.core.db_migrate upgrade "
                    f"\"{target}\"")
            else:
                notes.append(f"数据库结构是当前版本（v{version}）：{target}")
                problems += _column_problems(target)

    # 4) 可选依赖（缺了只是功能降级，不算问题）
    for mod, what in (("openpyxl", "Excel 导入导出"),
                      ("tkinter", "图形界面"),
                      ("windows_toasts", "Windows 通知"),
                      ("matplotlib", "饼图 PNG")):
        try:
            __import__(mod)
        except ImportError:
            notes.append(f"可选依赖缺失：{mod}（{what}不可用）")
        else:
            notes.append(f"依赖就绪：{mod}")

    return problems, notes
