# -*- coding: utf-8 -*-
# 职责：诊断——把异常写成可直接发给作者的日志文件，并提供自检用的目录/依赖探测。
#   客户报障时只需要 `logs/error-*.log` 一个文件，比截图强。
# 对外入口：log_dir()、write_exception_log()、selfcheck()、write_doctor_bundle()（--doctor 的诊断包）。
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


# 对外版本号（runlog 记启动时要写）
def app_version() -> str:
    return _app_version()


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
# 两类错误共用一套日志，靠文件名后缀 + 首行"类型"区分，方便 grep：
#   expected   = 可预期（路径写错、库待升级、没权限……），用户自己能解决
#   unexpected = 未预期（程序缺陷），要报给作者
KINDS = {
    "expected": "可预期（配置 / 路径 / 环境问题，按「怎么办」处理即可）",
    "unexpected": "未预期（程序缺陷，请连同这个文件一起发给作者）",
}


def write_exception_log(exc_type: Any, exc_value: Any, exc_tb: Any,
                        context: "dict | None" = None,
                        kind: str = "unexpected") -> "str | None":
    folder = log_dir()
    if folder is None:
        return None
    kind = kind if kind in KINDS else "unexpected"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    path = os.path.join(folder, f"error-{stamp}-{kind}.log")
    lines = [
        "# pm_workbench 错误日志（发给作者即可定位问题）",
        f"类型：{KINDS[kind]}",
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
# 全文索引状态与体积估算（v6.17.2）。没有 DBSTAT 虚拟表（Python 自带 SQLite 通常没编），
# 用 FTS5 影子表 snapshots_fts_data 里 blob 的总字节数估算，量级够用、零依赖。
# 体积人话：<1 MB 用 KB，避免小库显示"0.0 MB"
def fmt_size(n: int) -> str:
    if n >= 1048576:
        return f"{n / 1048576:.1f} MB"
    return f"{max(1, n // 1024)} KB"


def fts_status(db_name: str = "") -> str:
    import sqlite3
    path = os.path.join(config.BASE_DIR, db_name or config.CFG.db_name)
    if not os.path.exists(path):
        return "库还没建"
    if not getattr(config.CFG, "fts_enabled", True):
        return "配置已关闭（search.fts=false），搜索走 LIKE"
    try:
        conn = sqlite3.connect(path)
        try:
            has = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='snapshots_fts'").fetchone()
            if not has:
                return "未建（跑一次 db_migrate upgrade）"
            n = conn.execute("SELECT count(*) FROM snapshots_fts").fetchone()[0]
            blob = 0
            try:
                blob = conn.execute(
                    "SELECT COALESCE(SUM(length(block)), 0) "
                    "FROM snapshots_fts_data").fetchone()[0] or 0
            except sqlite3.Error:
                blob = 0
            # v6.19.2：条数对了不代表索引对——查覆盖率（缺失行会导致搜索漏结果）
            cov = None
            try:
                from pm_workbench.core import db_migrate as _mig
                cov = _mig.fts_coverage(conn)
            except sqlite3.Error:
                cov = None
        finally:
            conn.close()
    except sqlite3.Error as e:
        return f"读不出来：{e}"
    tail = ""
    if cov is not None and not cov["unsupported"] and not cov["no_index"]:
        if cov["ok"]:
            tail = f"，覆盖 {cov['indexed']}/{cov['content']} 行"
        else:
            tail = (f"，**缺 {cov['content'] - cov['indexed']} 行**"
                    "（搜不到复制/追加/恢复进来的项目，跑 db_migrate reindex）")
    total = os.path.getsize(path)
    if not blob or not total:
        return f"已建，索引 {n} 条{tail}"
    pct = 100.0 * blob / total
    return (f"已建，索引 {n} 条{tail}，约 {fmt_size(blob)}（占库 {pct:.0f}%；"
            f"关掉 search.fts 可省这部分，搜索会慢 60 倍）")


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
    # keyring 是必装依赖（v6.22.0）：邮箱授权码靠它存，缺了邮件功能用不了
    try:
        import keyring
        backend = keyring.get_keyring()
        notes.append("依赖就绪：keyring（凭据存储，后端 "
                     f"{type(backend).__name__}）")
    except Exception as e:
        problems.append(f"系统凭据存储不可用（keyring）：{e}；"
                        "邮件模块要靠它保存授权码；重装依赖或装系统凭据后端")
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


# ---------- 诊断包（--doctor） ----------
# 客户报障时最省事的办法：把自检、日志、配置摘要、库结构打成一个 zip，
# 发一个文件就够。**只放计数与结构，不放任何业务行内容**（配置也只放
# 字段名/类型/label 摘要，模板正文与 ui 细节不进去）。
def _fields_summary() -> str:
    import json
    cfg = config.CFG
    data = {
        "product_name": cfg.product_name,
        "db_name": cfg.db_name,
        "fields": [{"name": f["name"], "label": cfg.labels.get(f["name"], ""),
                    "type": f["type"]} for f in cfg.fields],
        "calendar_dates": [{"key": k, "field": f, "label": lb}
                           for k, f, lb, _c in cfg.calendar_dates],
        "name_fields": list(cfg.name_fields),
        "favorites_enabled": cfg.favorites_enabled,
        "recycle_bin_enabled": cfg.recycle_bin_enabled,
        "default_view": cfg.default_view,
    }
    return json.dumps(data, ensure_ascii=False, indent=2)


def _db_schema_summary() -> str:
    import sqlite3
    target = os.path.join(config.BASE_DIR, config.CFG.db_name)
    lines = [f"数据库：{target}"]
    if not os.path.exists(target):
        lines.append("（还没有建库）")
        return "\n".join(lines)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        lines.append(f"user_version：{version}（程序支持到 "
                     f"{db_migrate.CURRENT_VERSION}）")
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        lines.append("表与行数：")
        for t in tables:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            lines.append(f"  {t}: {cnt}")
        cols = [(r[1], (r[2] or "").upper()) for r in conn.execute(
            "PRAGMA table_info(snapshots)")]
        lines.append("snapshots 列：" + "、".join(f"{n} {t}".strip()
                                                 for n, t in cols))
        ctx = {
            "fields_with_types": [(f["name"], f["type"])
                                  for f in config.CFG.fields],
            "base_columns": _base_columns(),
        }
        gaps = db_migrate.missing_columns(conn, ctx)
        extras = db_migrate.extra_columns(conn, ctx)
        lines.append("缺列：" + ("、".join(f for _t, f, _s in gaps) or "无"))
        lines.append("多余列：" + ("、".join(extras) or "无"))
    except sqlite3.Error as e:
        lines.append(f"（读库出错：{e}）")
    finally:
        conn.close()
    backups = sorted(n for n in os.listdir(config.BASE_DIR)
                     if ".backup_" in n and n.endswith(".db"))
    lines.append("备份文件数：" + str(len(backups)))
    for n in backups[-5:]:
        lines.append(f"  {n}")
    return "\n".join(lines)


def _base_columns() -> list:
    from pm_workbench.core import db as db_mod
    return list(db_mod.BASE_SNAPSHOT_COLUMNS)


# 把所有诊断信息打成 zip，返回路径；写不出去返回 None
def write_doctor_bundle(out: "str | None" = None) -> "str | None":
    import zipfile
    folder = log_dir()
    if folder is None:
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = out or os.path.join(folder, f"doctor-{stamp}.zip")
    problems, notes = selfcheck()
    report = ["# 自检", f"版本：{_app_version()}",
              f"系统：{platform.platform()}",
              f"解释器：{sys.version.split()[0]}（{sys.executable}）",
              f"基础目录：{config.BASE_DIR}",
              f"冻结运行：{bool(getattr(sys, 'frozen', False))}", "",
              "## 结论"]
    report += [f"  ! {p}" for p in problems] or ["  自检通过：没有发现问题"]
    report += ["", "## 明细"] + [f"  · {n}" for n in notes]
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("selfcheck.txt", "\n".join(report) + "\n")
            z.writestr("fields-summary.json", _fields_summary())
            z.writestr("db-schema.txt", _db_schema_summary())
            logs = sorted((n for n in os.listdir(folder)
                           if n.startswith("error-") and n.endswith(".log")),
                          reverse=True)[:3]
            for n in logs:
                z.write(os.path.join(folder, n), f"logs/{n}")
            # 最近一次失败的"复现线索"（v6.29.0）：错误日志头部 + 脱敏后的命令行。
            # 客户贴别的都没用，这两样最容易让我复现。
            if logs:
                try:
                    with open(os.path.join(folder, logs[0]), encoding="utf-8") as f:
                        head = "".join(f.readlines()[:60])
                    z.writestr("last-failure.txt", head)
                except OSError:          # 没有历史错误日志也不影响诊断包
                    pass
    except (OSError, zipfile.BadZipFile):
        return None
    return path


# ---------- 异常退出标记（v6.8.0） ----------
# 正常关窗口时写一个时间戳；下次启动若发现"最近的 error-*.log 比它新"，
# 说明上次是崩着退的，提示一句"日志在哪"，别让崩溃悄无声息。
_CLEAN_MARK = "last_exit.txt"


def mark_clean_exit() -> None:
    folder = log_dir()
    if folder is None:
        return
    try:
        with open(os.path.join(folder, _CLEAN_MARK), "w",
                  encoding="utf-8") as f:
            f.write(datetime.now().isoformat(sep=" ", timespec="seconds"))
    except OSError:
        pass


def last_clean_exit() -> "float | None":
    folder = log_dir()
    if folder is None:
        return None
    try:
        return os.path.getmtime(os.path.join(folder, _CLEAN_MARK))
    except OSError:
        return None


# 上次异常退出返回那条日志的路径（没有就返回 None）
def crash_since_last_exit() -> "str | None":
    folder = log_dir()
    if folder is None:
        return None
    clean = last_clean_exit()
    newest, newest_mtime = None, 0.0
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    for name in names:
        if not (name.startswith("error-") and name.endswith(".log")):
            continue
        path = os.path.join(folder, name)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if mtime > newest_mtime:
            newest, newest_mtime = path, mtime
    if newest is None:
        return None
    if clean is not None and newest_mtime <= clean:
        return None
    return newest
