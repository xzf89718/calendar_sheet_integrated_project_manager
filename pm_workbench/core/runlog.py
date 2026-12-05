# -*- coding: utf-8 -*-
# 职责：运行日志——按天一个文件的流水账（`logs/run-YYYYMMDD.log`），
#   记"什么时候做了什么、影响了多少条"，不记业务内容（客户名之类的绝不落盘）。
# 对外入口：log()、startup()、shutdown()、path_for()、recent()、prune()。
# 依赖：core.diag（日志目录）、标准库。
# 约束：写日志失败一律静默——日志坏了不能连累主流程；只保留最近 KEEP_DAYS 天。
import os
from datetime import date, datetime, timedelta
from typing import Any

import pm_workbench.core.diag as diag

KEEP_DAYS = 14
_PREFIX = "run-"


# 当天（或指定日期）的日志路径；日志目录不可写时返回 None
def path_for(day: "date | None" = None) -> "str | None":
    folder = diag.log_dir()
    if folder is None:
        return None
    d = day or date.today()
    return os.path.join(folder, f"{_PREFIX}{d.strftime('%Y%m%d')}.log")


# 值里不许出现换行（一条一行的流水账，换行会把格式搞乱）
def _clean(value: Any) -> str:
    text = str(value)
    return text.replace("\r", " ").replace("\n", " ").strip()


# 写一行：时间 级别 事件 k=v ...
def log(event: str, level: str = "INFO", **fields: Any) -> None:
    path = path_for()
    if path is None:
        return
    parts = [datetime.now().strftime("%Y-%m-%d %H:%M:%S"), level, _clean(event)]
    for key, value in fields.items():
        if value is None or value == "":
            continue
        parts.append(f"{key}={_clean(value)}")
    try:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(" ".join(parts) + "\n")
    except OSError:
        pass


# 启动记一笔（含版本、库、项目数、启动耗时），顺手清理过期日志
def startup(version: str, db_name: str, projects: "int | None",
            view: str, elapsed_ms: "int | None" = None) -> None:
    log("启动", version=version, db=db_name, projects=projects, view=view,
        elapsed_ms=elapsed_ms)
    prune()


# 关闭记一笔
def shutdown(seconds: float) -> None:
    log("关闭", seconds=round(seconds, 1))


# 删掉超过 keep_days 的 run-*.log，返回删了几个
def prune(keep_days: int = KEEP_DAYS) -> int:
    folder = diag.log_dir()
    if folder is None:
        return 0
    cutoff = date.today() - timedelta(days=keep_days)
    removed = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for name in names:
        if not (name.startswith(_PREFIX) and name.endswith(".log")):
            continue
        stamp = name[len(_PREFIX):-4]
        try:
            day = datetime.strptime(stamp, "%Y%m%d").date()
        except ValueError:
            continue
        if day < cutoff:
            try:
                os.remove(os.path.join(folder, name))
                removed += 1
            except OSError:
                continue
    return removed


# 最近 days 天的日志内容（给 --doctor 打包用；文件不存在就跳过）
def recent(days: int = 3) -> list:
    out = []
    for offset in range(days):
        path = path_for(date.today() - timedelta(days=offset))
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                out.append(f.read())
        except OSError:
            continue
    return out
