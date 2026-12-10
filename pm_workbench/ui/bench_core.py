# -*- coding: utf-8 -*-
# 职责：workbench_ui 的纯逻辑层——把主窗口全部 GUI 能力做成 CLI 内核（列表、
#   查看、新建、跟进、导入导出、周报、备份、收藏夹）。
# 对外入口：BenchError 与各 cmd_* 函数（由 __main__.py 分派）。
# 依赖：运行时取 config.CFG / db 模块属性（不用 from 绑定，避免冻结量）。
# 约束：不 import tkinter；库路径锚定 fields.json 同目录（不出 --db）；
#   业务错误统一 BenchError。

import csv
import os
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pm_workbench.core.config as _config
import pm_workbench.core.db as _db
import pm_workbench.core.exporter as _exporter
import pm_workbench.core.importer as _importer
# 业务错误异常。
#
# workbench_ui 纯逻辑层抛出的所有可预期错误（字段不存在、日期非法、
# 模板缺失等）一律是 BenchError；消息面向用户，由 ``__main__.py`` 统一
# 打印到 stderr 并以退出码 1 结束进程。
class BenchError(Exception):
    pass


short_id = _db.short_id        # 界面/命令行只显示前 8 位


def _cfg() -> Any:
    return _config.CFG


def _rg(row: Any, key: str, default: Any = "") -> Any:
    try:
        v = row[key]
    except (KeyError, IndexError):
        return default
    return default if v is None else v


def open_db() -> "_db.Database":
    import pm_workbench.core.db_migrate as db_migrate
    try:
        return _db.Database(os.path.join(_config.BASE_DIR, _cfg().db_name))
    except db_migrate.NeedMigration as e:
        raise BenchError(db_migrate.hint(e)) from None
    except db_migrate.MigrationError as e:
        raise BenchError(str(e)) from None


# ---------- where / 筛选 ----------

def parse_where(items: list[str] | None) -> dict[str, Any]:
    filters: dict[str, Any] = {}
    errors: list[str] = []
    cfg = _cfg()
    names = set(cfg.names)
    for it in items or []:
        field, sep, val = it.partition("=")
        field, val = field.strip(), val.strip()
        if not sep or not field:
            errors.append(f"--where 格式应为 字段=值：{it!r}")
            continue
        if field not in names:
            errors.append(f"不存在的字段：{field}"
                          f"（可用：{' / '.join(cfg.names)}）")
            continue
        if "~" in val:
            if field not in cfg.date_fields:
                errors.append(f"字段 {field} 不是日期字段，不能用 ~ 区间")
                continue
            a, _, b = val.partition("~")
            d1 = _db.normalize_date(a.strip()) if a.strip() else ""
            d2 = _db.normalize_date(b.strip()) if b.strip() else ""
            if a.strip() and not d1:
                errors.append(f"区间起点不是有效日期：{a.strip()!r}")
                continue
            if b.strip() and not d2:
                errors.append(f"区间终点不是有效日期：{b.strip()!r}")
                continue
            filters[field] = (d1, d2)
        else:
            # 同字段多次 --where 取并集（v3.8.5，与 db_analysis 一致）；
            # 与区间混用时后写覆盖
            cur = filters.get(field)
            if isinstance(cur, set):
                cur.add(val)
            else:
                filters[field] = {val}
    if errors:
        raise BenchError("\n".join(errors))
    return filters


def _search_fields() -> list[str]:
    return list(_cfg().search_fields)


# ---------- list ----------

def list_columns() -> tuple[list[str], dict[str, str]]:
    cfg = _cfg()
    cols, heads = ["id"], {"id": "id"}
    for n, h in cfg.display_cols:
        if n != "id" and n not in heads:
            cols.append(n)
            heads[n] = h
    return cols, heads


def cmd_list(db: "_db.Database", closed: bool = False,
             search: str | None = None, where: list[str] | None = None,
             sort: str | None = None, desc: bool = False,
             limit: int | None = None, offset: int = 0,
             fav: str | None = None, deep: bool = False) -> tuple[list, int]:
    cfg = _cfg()
    filters = parse_where(where)
    used = None
    if deep and search:
        from pm_workbench.core import search_fts
        hit = search_fts.deep_search(db, list(search))
        used = hit
        base = set(hit["ids"])
        if filters.get("id") is not None:
            base &= {str(x) for x in filters["id"]}
        filters["id"] = base
        search = None            # 关键词已由并集处理，别再叠一层 LIKE
    if fav is not None:
        cid = _find_collection(db, fav)
        filters["id"] = set(db.collection_projects(cid))
    if sort is None:
        sort = cfg.default_sort["column"]
        desc = cfg.default_sort["desc"]
    elif sort != "id" and sort not in cfg.names:
        raise BenchError(f"排序列不存在：{sort}"
                         f"（可用：id / {' / '.join(cfg.names)}）")
    rows, total = db.query_projects(
        filters=filters, keywords=list(search or []),
        search_fields=_search_fields(),
        sort=sort, sort_desc=desc,
        include_closed=closed, offset=offset, limit=limit)
    if fav is not None:
        memb: dict = {}
        for cid, name, _n in db.list_collections():
            for pid, _t in db.collection_items_detail(cid):
                memb.setdefault(pid, []).append(name)
        for r in rows:
            r["fav"] = "、".join(memb.get(r["id"], []))
    return rows, total


# ---------- show / new / follow ----------

# 项目 id 允许只写前几位（最少 4 位）：resolve 出完整 uuid，找不到/有歧义都转成
# BenchError 给命令行看。**调用方必须用返回的完整 id**——拿原样前缀去查会查不到
def _resolve_pid(db: "_db.Database", pid: str) -> str:
    try:
        return db.resolve_project_id(pid)
    except ValueError as e:
        raise BenchError(str(e)) from None


def _require_project(db: "_db.Database", pid: str) -> tuple:
    pid = _resolve_pid(db, pid)
    row = db.get_current(pid)
    if row is None:
        raise BenchError(f"项目 {pid} 不存在")
    return pid, row


def cmd_show(db: "_db.Database", pid: str,
             hist: int | None = None) -> dict:
    pid, cur = _require_project(db, pid)
    title = _rg(db.get_project(pid), "title")
    snaps = db.get_snapshots(pid)          # 时间正序
    if hist is not None:
        if not 1 <= hist <= len(snaps):
            raise BenchError(
                f"项目 {pid} 共有 {len(snaps)} 条历史，没有第 {hist} 条")
        return {"current": cur, "title": title, "hist_index": hist,
                "hist": snaps[len(snaps) - hist], "total": len(snaps)}
    return {"current": cur, "title": title, "snaps": list(reversed(snaps))}


def _parse_sets(sets: list[str]) -> dict:
    cfg = _cfg()
    out, errors = {}, []
    for it in sets or []:
        field, sep, val = it.partition("=")
        field = field.strip()
        if not sep or not field:
            errors.append(f"--set 格式应为 字段=值：{it!r}")
            continue
        if field not in cfg.names:
            errors.append(f"不存在的字段：{field}"
                          f"（可用：{' / '.join(cfg.names)}）")
            continue
        out[field] = val
    if errors:
        raise BenchError("\n".join(errors))
    return out


def _validate_or_raise(fields: dict) -> dict:
    cleaned, errors = _db.validate_snapshot_fields(fields)
    if errors:
        raise BenchError("输入校验未通过：\n- " + "\n- ".join(errors))
    errors = _db.check_date_bounds(cleaned)
    if errors:
        raise BenchError("日期范围检查未通过：\n- " + "\n- ".join(errors)
                         + "\n（检查器可在 fields.json 的 date_check 段关闭）")
    return cleaned


def cmd_new(db: "_db.Database", sets: list[str],
            note: str | None = None) -> tuple[str, object]:
    cfg = _cfg()
    given = _parse_sets(sets)
    if note and "followup_note" in cfg.names:
        given.setdefault("followup_note", note)
    fields = {}
    for f in cfg.names:
        if f in given:
            fields[f] = given[f]
        elif f in cfg.field_defaults:
            fields[f] = str(cfg.field_defaults[f])
        elif f in cfg.choice_fields or f == cfg.status_field:
            opts = (cfg.choice_fields.get(f) or cfg.status_options)
            fields[f] = (opts or [""])[0]
        else:
            fields[f] = ""
    cleaned = _validate_or_raise(fields)
    pid = db.create_project(**cleaned)
    return pid, db.get_project(pid)["title"]


def cmd_follow(db: "_db.Database", pid: str, sets: list[str],
               note: str | None = None) -> tuple[str, object]:
    cfg = _cfg()
    pid, _cur = _require_project(db, pid)
    given = _parse_sets(sets)
    if note and "followup_note" in cfg.names:
        given.setdefault("followup_note", note)
    cur = db.get_current(pid)
    fields = {f: ("" if cur is None or cur[f] is None else str(cur[f]))
              for f in cfg.names}
    fields.update(given)
    cleaned = _validate_or_raise(fields)
    sid = db.add_snapshot(pid, **cleaned)   # summary 由 diff_summary 自动生成
    snap = db.conn.execute(
        "SELECT change_summary FROM snapshots WHERE id=?",
        (sid,)).fetchone()
    return sid, snap["change_summary"]


# ---------- import / export / weekly ----------

def _find_template(name: str | None,
                   for_weekly: bool = False) -> dict | None:
    cfg = _cfg()
    if name is None:
        tpls = [t for t in cfg.templates
                if for_weekly == (t.get("kind") == "weekly")]
        if len(tpls) == 1:
            return tpls[0]
        if not tpls:
            return None
        raise BenchError(
            "有多个模板，请用 --template 指定："
            + " / ".join(t["name"] for t in tpls))
    for t in cfg.templates:
        if t["name"] == name and for_weekly == (t.get("kind") == "weekly"):
            return t
    raise BenchError(f"模板不存在：{name}")


def cmd_import(db: "_db.Database", path: str,
               template: str | None = None,
               csv: bool = False
               ) -> tuple[int, list[int], list[str], list[tuple[int, str]]]:
    tpl = _find_template(template)
    if not os.path.exists(path):
        raise BenchError(f"文件不存在：{path}")
    fmt = "csv" if csv else "excel"
    def progress(done: int, line: int) -> None:
        print(f"  已导入 {done} 条（读到第 {line} 行）…")

    try:
        created, skipped, unmapped, bad_rows = _importer.import_file(
            db, path, template=tpl, fmt=fmt, progress=progress)
    except Exception as e:
        raise BenchError(f"导入失败：{e}")
    return created, skipped, unmapped, bad_rows


# ---------- 导出路径自动命名（v3.9.0：接口仿照 db_analysis） ----------

def _safe(s: str) -> str:
    for ch in '<>:"/\\|?*':
        s = s.replace(ch, "_")
    return s.strip(" .") or "x"


def _resolve_out_dir(base: str, cmd: str = "export") -> Path:
    if base is None:
        dest = Path(_config.BASE_DIR) / "exports"
    else:
        base = str(base)
        if os.path.isfile(base) or (not os.path.isdir(base)
                                    and os.path.splitext(base)[1]):
            raise BenchError(
                f"输出只支持目录（文件名自动命名）：{base}\n"
                f"用法：{cmd} [目录] [--csv]；缺省目录 = exports/")
        dest = Path(base)
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def _cond_summary(closed: bool = False, search: str | None = None,
                  where: list[str] | None = None) -> str:
    parts = list(where or [])
    if search:
        kw = ",".join(search) if isinstance(search, (list, tuple)) \
            else str(search)
        parts.append(f"搜索={kw}")
    if closed:
        parts.append("含归档")
    return _safe("_".join(parts)) if parts else "全量"


def _sort_seg(sort: str | None, desc: bool = False) -> str:
    if not sort:
        return ""
    return _safe("sort-" + sort + ("_desc" if desc else ""))


def _export_path(dest: Path, stem: str, conds: str,
                 sort: str | None, desc: bool, ext: str) -> Path:
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    segs = [s for s in (stem, conds, _sort_seg(sort, desc), ts) if s]
    return dest / ("_".join(segs) + ext)


def cmd_export(db: "_db.Database", out_dir: str,
               template: str | None = None, closed: bool = False,
               search: str | None = None, where: list[str] | None = None,
               sort: str | None = None, desc: bool = False,
               csv: bool = False) -> tuple[int, str]:
    dest = _resolve_out_dir(out_dir)
    rows, _ = cmd_list(db, closed=closed, search=search, where=where,
                       sort=sort, desc=desc, limit=None)
    tpl = _find_template(template)
    if tpl is None:
        raise BenchError("没有可用模板（fields.json 的 templates 段）")
    path = _export_path(dest, f"export_{_safe(tpl['name'])}", _cond_summary(
        closed, search, where), sort, desc, ".csv" if csv else ".xlsx")
    try:
        if csv:
            n = _exporter.export_csv(rows, str(path), tpl)
        else:
            n = _exporter.export_with_template(rows, str(path), tpl)
    except Exception as e:
        raise BenchError(f"导出失败：{e}")
    return n, str(path)


def _default_week_bounds() -> tuple[str, str, str, str]:
    today = date.today()
    mon = today - timedelta(days=today.weekday())
    d = lambda x: x.strftime("%Y-%m-%d")
    return d(mon), d(mon + timedelta(days=6)), \
        d(mon + timedelta(days=7)), d(mon + timedelta(days=13))


def cmd_weekly(db: "_db.Database", out_dir: str, d1: str | None = None,
               d2: str | None = None, p1: str | None = None,
               p2: str | None = None,
               csv: bool = False) -> tuple[int, int, str]:
    dest = _resolve_out_dir(out_dir, cmd="weekly")
    dd1, dd2, pp1, pp2 = _default_week_bounds()
    d1, d2, p1, p2 = d1 or dd1, d2 or dd2, p1 or pp1, p2 or pp2
    for label, v in (("from", d1), ("to", d2),
                     ("plan-from", p1), ("plan-to", p2)):
        if not _db.normalize_date(v):
            raise BenchError(f"--{label} 不是有效日期：{v!r}")
    tpl = _find_template(None, for_weekly=True)
    if tpl is None:
        tpl = {"kind": "weekly", "columns": [
            ("日期", "__date__", None), ("项目", "__name__", None),
            ("跟进记录", "followup_note", None),
            ("改动说明", "change_summary", None)]}
    rows_f = db.snapshots_between(d1, d2)
    rows_p = db.weekly_plan(p1, p2, include_closed=False)
    path = _export_path(dest, f"weekly_{d1}~{d2}_{p1}~{p2}",
                        "", None, False, ".csv" if csv else ".xlsx")
    try:
        if csv:
            nf, np_ = _exporter.export_weekly_csv(rows_f, rows_p, tpl,
                                                  str(path))
        else:
            nf, np_ = _exporter.export_weekly(rows_f, rows_p, tpl,
                                              str(path))
    except Exception as e:
        raise BenchError(f"导出失败：{e}")
    return nf, np_, str(path)


# ---------- backup / notify ----------

def _safe_ident(s: str) -> str:
    for ch in '<>:"/\\|?*':
        s = s.replace(ch, "_")
    return s.strip(" .") or "备份"


def backup_database(db: "_db.Database", db_path: str) -> tuple[str, str | None]:
    import shutil
    import sys
    cfg = _cfg()
    dest = Path(cfg.backup.get("path", "backups")).expanduser()
    if not dest.is_absolute():
        dest = Path(_config.BASE_DIR) / dest
    dest.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    ident = _safe_ident(str(cfg.backup.get("identifier", "备份")))
    target = dest / f"{ts}-{ident}-{Path(db_path).name}"
    tgt = sqlite3.connect(str(target))
    try:
        db.conn.backup(tgt)                   # 官方在线备份，一致性快照
    finally:
        tgt.close()
    # v3.10.0：同一备份事件内追加复制 fields.json，与库备份同前缀
    # 同时戳，肉眼可配对。源路径取 config 的 _CFG_PATH（含冻结模式
    # 向上找一级的规则），不自己重算。
    json_target = None
    src = Path(getattr(_config, "_CFG_PATH",
                       Path(_config.BASE_DIR) / "fields.json"))
    if src.is_file():
        json_target = dest / f"{ts}-{ident}-fields.json"
        shutil.copy2(str(src), str(json_target))
    else:
        print(f"提示：未找到 fields.json（{src}），本次仅备份数据库",
              file=sys.stderr)
    return str(target), (str(json_target) if json_target else None)


# 待跟进（v6.4.0）：逾期 / 今天 / 本周 / 未排期。today 可注入便于测试。
def cmd_due(db: "_db.Database", today: "str | None" = None) -> dict:
    return db.due_projects(today)


# 终端打印用的纯文本：三档各列明细，末尾补"未排期"计数
def due_text(due: dict) -> str:
    if not due.get("field"):
        return "这个产品的配置里没有「下一个跟进日期」字段，无法统计待跟进。"
    lines = [f"待跟进（{due['field']}，今天 {due['today']}，本周到 "
             f"{due['week_end']}）"]
    for key, head in (("overdue", "逾期"), ("today_items", "今天"),
                      ("week_items", "本周")):
        items = due.get(key) or []
        lines.append(f"\n[{head}] {len(items)} 个")
        for it in items[:20]:
            extra = (f"（逾期 {it['days_overdue']} 天）"
                     if key == "overdue" else "")
            lines.append(f"- {short_id(it['id'])}  {it['title']}  "
                         f"{it['due']}{extra}")
        if len(items) > 20:
            lines.append(f"  …另有 {len(items) - 20} 个")
    if due.get("unscheduled"):
        lines.append(f"\n[未排期] {due['unscheduled']} 个（没填下一个跟进日期）")
    return "\n".join(lines)


def today_notify_text(db: "_db.Database") -> str:
    import pm_workbench.core.notifier as notifier
    title, lines = notifier.build_due_message(db.due_projects())
    return title + "\n" + "\n".join("- " + ln for ln in lines)


def _find_collection(db: "_db.Database", name: str) -> int:
    for cid, cname, _n in db.list_collections():
        if cname == name:
            return cid
    raise BenchError(f"收藏夹不存在：{name}")


# 列出收藏夹：动态夹的成员实时算（detail 只为静态夹准备）
def cmd_fav_list(db: "_db.Database") -> list[tuple]:
    rules = db.collection_rules()
    out = []
    for cid, name, n in db.list_collections():
        rule = rules.get(cid) or ""
        if rule:
            ids = db.rule_members(rule)
            out.append((name, len(ids), ids, rule))
        else:
            out.append((name, n,
                        [r[0] for r in db.collection_items_detail(cid)], ""))
    return out


def cmd_fav_new(db: "_db.Database", name: str) -> int:
    for _cid, cname, _n in db.list_collections():
        if cname == name:
            raise BenchError(f"收藏夹已存在：{name}")
    return db.create_collection(name)


def cmd_fav_rename(db: "_db.Database", old: str, new: str) -> None:
    db.collection_rename(_find_collection(db, old), new)


def cmd_fav_delete(db: "_db.Database", name: str) -> None:
    db.delete_collection(_find_collection(db, name))


def cmd_fav_add(db: "_db.Database", name: str, ids: list[str]) -> None:
    cid = _find_collection(db, name)
    resolved = [_require_project(db, pid)[0] for pid in ids]
    try:
        db.collection_add(cid, resolved)
    except ValueError as e:
        raise BenchError(str(e)) from None


def cmd_fav_remove(db: "_db.Database", name: str, ids: list[str]) -> None:
    cid = _find_collection(db, name)
    for pid in ids:
        try:
            db.collection_remove(cid, _resolve_pid(db, pid))
        except ValueError as e:
            raise BenchError(str(e)) from None


# ---------- cal（只读打印） ----------

def cmd_cal(db: "_db.Database", year: int, month: int | None = None,
            day: int | None = None) -> list[tuple]:
    cfg = _cfg()
    labels = {k: l for k, _f, l, _c in cfg.calendar_dates}
    months = [month] if month else range(1, 13)
    out = []
    for m in months:
        for e in db.calendar_entries(year, m):
            if day and int(e["date"][8:10]) != day:
                continue
            out.append((e["date"], labels.get(e["kind"], e["kind"]),
                        e["text"], e["project_id"]))
    out.sort()
    return out


# ---------- 输出格式 ----------

def _disp_w(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
               for ch in s)


def _pad(s: str, w: int) -> str:
    return s + " " * max(0, w - _disp_w(s))


def format_table(rows: list, cols: list[str],
                 heads: dict[str, str]) -> str:
    matrix = [["" if r.get(c) is None else str(r.get(c, ""))
               for c in cols] for r in rows]
    widths = [_disp_w(heads[c]) for c in cols]
    for row in matrix:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], _disp_w(cell))
    lines = ["  ".join(_pad(heads[c], widths[i])
                        for i, c in enumerate(cols))]
    lines.append("  ".join("-" * w for w in widths))
    for row in matrix:
        lines.append("  ".join(_pad(cell, widths[i])
                               for i, cell in enumerate(row)))
    return "\n".join(lines)


def format_csv(rows: list, cols: list[str], heads: dict[str, str]) -> str:
    import io as _io
    buf = _io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([heads[c] for c in cols])
    for r in rows:
        writer.writerow(["" if r.get(c) is None else r.get(c, "")
                         for c in cols])
    return buf.getvalue().rstrip("\n")
