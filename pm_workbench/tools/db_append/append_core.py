# -*- coding: utf-8 -*-
# 多库追加核心：把若干个源库的项目（含全部历史快照）依次追加进目标库。
#
# 纯函数式设计，不依赖 GUI。与 db_copy 同一套复制语义：
# - 只新增，绝不修改/删除目标库已有数据
# - 快照时间/内容原样保留；当前状态指向最新一条
# - 每个源库一个事务，失败回滚该源、已完成的源保留
# 前提：所有库使用同一份 fields.json（团队统一格式）。

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pm_workbench.core.db as _db
from pm_workbench.core.db import Database


def list_projects(db: Database) -> list:
    fields = ", ".join(f"cur.{f} AS {f}" for f in _db.SNAPSHOT_FIELDS)
    sql = f"""
    SELECT p.id, p.title, {fields},
           agg.cnt AS snap_count, agg.mx AS last_at
    FROM projects p
    LEFT JOIN snapshots cur ON cur.id = p.current_id
    LEFT JOIN (SELECT project_id, COUNT(*) AS cnt,
                      MAX(snapshot_at) AS mx
               FROM snapshots GROUP BY project_id) agg
           ON agg.project_id = p.id
    ORDER BY p.id
    """
    return db.conn.execute(sql).fetchall()


def check_compatible(db_src: Database,
                     db_target: Database) -> tuple[bool, str]:
    need = set(_db.SNAPSHOT_FIELDS)
    cols = {r[1] for r in db_target.conn.execute(
        "PRAGMA table_info(snapshots)")}
    missing = need - cols
    if missing:
        return False, f"目标库缺少字段列：{sorted(missing)}（配置不一致）"
    return True, ""


def copy_projects(db_src: Database, db_target: Database,
                  pids: list[str]) -> tuple[int, int]:
    n_proj = n_snap = 0
    cols = _db.SNAPSHOT_FIELDS
    with db_target.conn:
        for pid in pids:
            p = db_src.get_project(pid)
            snaps = db_src.get_snapshots(pid)
            if not snaps:
                continue
            # v5.2.0：复制 = 目标库里的新项目（新 uuid），快照 ID 按新项目
            # 重算内容哈希，保持"同一项目内按内容去重"的语义
            new_pid = _db.new_id()
            db_target.conn.execute(
                "INSERT INTO projects(id, title, status, created_at) "
                "VALUES (?, ?, ?, ?)",
                (new_pid, p["title"], p["status"], p["created_at"]))
            # 父指针按复制顺序重挂：首条落 NULL（= 根），之后指向上一轮的
            # 新快照 id——旧父 id 在新库里不存在，照抄会指空
            last_sid = None
            for s in snaps:
                fields = {c: s[c] for c in cols}
                sid = _db.snapshot_fingerprint(
                    new_pid, s["snapshot_at"], fields)
                db_target.conn.execute(
                    f"INSERT INTO snapshots(id, project_id, snapshot_at, "
                    f"parent_id, {','.join(cols)}, changed_by, "
                    f"change_summary) "
                    f"VALUES (?, ?, ?, ?, {','.join('?' * len(cols))}, ?, ?)",
                    [sid, new_pid, s["snapshot_at"], last_sid]
                    + [fields[c] for c in cols]
                    + [s["changed_by"], s["change_summary"]])
                _db.record_parents(db_target.conn, sid, [last_sid])
                last_sid = sid
                n_snap += 1
            db_target.conn.execute(
                "UPDATE projects SET current_id=? WHERE id=?",
                (last_sid, new_pid))
            n_proj += 1
        # v6.19.2：裸 INSERT 不走 db._insert_snapshot，索引得整表补一次；
        # 必须在同一个事务里，否则关库回滚
        if n_snap:
            _db.rebuild_fts_index(db_target.conn)
    return n_proj, n_snap


def append_sources(db_target: Database,
                   db_sources: list[Database]) -> tuple[int, int, list]:
    total_p = total_s = 0
    details = []
    for src in db_sources:
        fname = src.conn.execute("PRAGMA database_list").fetchone()[2]
        fname = os.path.basename(fname) if fname else "?"
        pids = [r["id"] for r in list_projects(src)]
        np_, ns = copy_projects(src, db_target, pids)
        total_p += np_
        total_s += ns
        details.append((fname, np_, ns))
    return total_p, total_s, details
