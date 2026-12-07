# -*- coding: utf-8 -*-
# 复制器核心：把源库中选中的项目（含全部历史快照）追加为目标库的新项目。
#
# 纯函数式设计，不依赖 GUI，方便测试。
# 规则：
# - 只新增，绝不修改/删除目标库任何已有数据
# - 项目与快照在目标库获得全新 id；快照的 snapshot_at/内容原样保留
# - 复制携带完整历史；"当前状态"指向时间最新的那条快照

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pm_workbench.core.db as _db
from pm_workbench.core.db import Database


def list_projects(db: Database) -> list[dict]:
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


def check_compatible(db_a: Database, db_b: Database) -> tuple[bool, str]:
    need = set(_db.SNAPSHOT_FIELDS)
    cols_b = {r[1] for r in db_b.conn.execute(
        "PRAGMA table_info(snapshots)")}
    missing = need - cols_b
    if missing:
        return False, f"目标库缺少字段列：{sorted(missing)}（两库配置不一致）"
    return True, ""


def copy_projects(db_a: Database, db_b: Database,
                  pids: list[str]) -> tuple[int, int]:
    n_proj = n_snap = 0
    cols = _db.SNAPSHOT_FIELDS
    with db_b.conn:
        for pid in pids:
            p = db_a.get_project(pid)
            snaps = db_a.get_snapshots(pid)
            if not snaps:
                continue
            # v5.2.0：复制 = 目标库里的新项目（新 uuid），快照 ID 按新项目
            # 重算内容哈希，保持"同一项目内按内容去重"的语义
            new_pid = _db.new_id()
            db_b.conn.execute(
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
                db_b.conn.execute(
                    f"INSERT INTO snapshots(id, project_id, snapshot_at, "
                    f"parent_id, {','.join(cols)}, changed_by, "
                    f"change_summary) "
                    f"VALUES (?, ?, ?, ?, {','.join('?' * len(cols))}, ?, ?)",
                    [sid, new_pid, s["snapshot_at"], last_sid]
                    + [fields[c] for c in cols]
                    + [s["changed_by"], s["change_summary"]])
                _db.record_parents(db_b.conn, sid, [last_sid])
                last_sid = sid
                n_snap += 1
            # 当前状态 = 时间最新的快照（最后插入的那条）
            db_b.conn.execute(
                "UPDATE projects SET current_id=? WHERE id=?",
                (last_sid, new_pid))
            n_proj += 1
        # v6.19.2：上面是裸 INSERT，不走 db._insert_snapshot，索引得整表补一次，
        # 否则复制进来的项目在 --fts 搜索里查不到（且静默）。
        # 必须在同一个事务里——放到 with 外面就等于没提交，关库就回滚了。
        if n_snap:
            _db.rebuild_fts_index(db_b.conn)
    return n_proj, n_snap
