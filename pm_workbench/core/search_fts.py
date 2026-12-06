# -*- coding: utf-8 -*-
# 全文检索（v6.14.1）：FTS5 trigram 索引 + 未索引列的 LIKE 并集，**只看当前快照**。
# 对外入口：has_fts(db)、deep_search(db, keywords, like_fields=None, limit=None)。
# 依赖：core.db（SNAPSHOT_FIELDS）、标准库 sqlite3。
# 约束：只读；没有 FTS5 时整体回落 LIKE（结果一样，只是慢）。
import sqlite3
from typing import Any


def has_fts(db: Any) -> bool:
    from pm_workbench.core.config import CFG
    if not getattr(CFG, "fts_enabled", True):
        return False                 # 配置关掉：就当没有索引，整体走 LIKE
    row = db.conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name='snapshots_fts'").fetchone()
    return row is not None


def _like_ids(db: Any, keywords: list, fields: list) -> set:
    if not keywords or not fields:
        return set()
    where, args = [], []
    for kw in keywords:
        ors = [f"LOWER(CAST(cur.{f} AS TEXT)) LIKE ?" for f in fields]
        args += ["%" + kw.casefold() + "%"] * len(fields)
        where.append("(" + " OR ".join(ors) + ")")
    # 只看**当前快照**（v6.14.1 改回去：搜索不含历史，与列表其它筛选同一口径）
    sql = ("SELECT p.id FROM projects p JOIN snapshots cur "
           "ON cur.id = p.current_id WHERE " + " AND ".join(where))
    return {r[0] for r in db.conn.execute(sql, args)}


def _fts_ids(db: Any, keywords: list) -> set:
    if not keywords:
        return set()
    query = " AND ".join('"' + k.replace('"', '""') + '"' for k in keywords)
    try:
        rows = db.conn.execute(
            "SELECT p.id FROM snapshots_fts f "
            "JOIN snapshots s ON s.rowid = f.rowid "
            "JOIN projects p ON p.current_id = s.id "
            "WHERE snapshots_fts MATCH ?", (query,)).fetchall()
    except sqlite3.OperationalError:
        return set()
    return {r[0] for r in rows}


def deep_search(db: Any, keywords: list, like_fields: "list | None" = None,
                limit: "int | None" = None) -> dict:
    from pm_workbench.core.db import SNAPSHOT_FIELDS
    if not keywords:
        return {"ids": [], "fts": set(), "like": set(), "used_fts": False}
    fts = _fts_ids(db, keywords) if has_fts(db) else set()
    try:
        cols = {r[0] for r in db.conn.execute(
            "SELECT name FROM pragma_table_info('snapshots_fts')")}
    except sqlite3.OperationalError:
        cols = set()
    from pm_workbench.core.config import CFG
    indexed = set(cols) or set(getattr(CFG, "fts_fields", None) or [])
    like_cols = [f for f in (like_fields or list(SNAPSHOT_FIELDS))
                 if f in SNAPSHOT_FIELDS and f not in indexed]
    like = _like_ids(db, keywords, like_cols)
    ids = list(fts | like)
    ids.sort()
    if limit:
        ids = ids[:limit]
    return {"ids": ids, "fts": fts, "like": like, "used_fts": bool(has_fts(db))}
