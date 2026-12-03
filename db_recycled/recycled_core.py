# -*- coding: utf-8 -*-
# 回收站核心（v3.1.0）：查看 / 恢复 / 彻底删除。
#
# 纯函数式设计，不依赖 GUI，CLI 与 GUI 共用。
# 主程序只管"删除 = 搬进回收站"（db.py delete_project 分支）；
# 本模块负责回收站里的一切。
#
# 恢复语义：项目原 id 空闲则原样放回（收藏夹索引一并带回）；id 已被
# 新项目占用才发新 id，收藏夹索引指向新 id。快照 id 一律重新分配
# （回收期间主表可能已增长），projects.current_id 同步修正。
# 彻底删除 = 物理销毁。
#
# 注意：SNAPSHOT_FIELDS 通过 _db 动态取 —— db.py 在 import 时
# 按 fields.json 冻结它，测试/多形态下会被替换，绑定死会拿到错配置。

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db as _db                             # noqa: E402


def list_recycled(db: "_db.Database") -> list:
    return db.conn.execute(
        "SELECT r.id, r.title, r.recycled_at,"
        "       (SELECT COUNT(*) FROM recycled_snapshots s"
        "         WHERE s.project_id = r.id)"
        " FROM recycled_projects r ORDER BY r.recycled_at DESC, r.id"
    ).fetchall()


def snapshots_of(db: "_db.Database", project_id: str) -> list:
    return db.conn.execute(
        "SELECT * FROM recycled_snapshots WHERE project_id=? "
        "ORDER BY snapshot_at, id", (project_id,)).fetchall()


def restore_project(db: "_db.Database",
                    project_id: str) -> tuple[str, bool]:
    """把回收站里的项目恢复到主表。

    v5.2.0：id 是 uuid，几乎总能原位放回。若目标 id 已被占用（同一项目被
    恢复过一次又删了新的），按用户定的方案 (a) **重新生成一个新 uuid**，
    原来的 id 与新 id 的对应关系由调用方打印出来（"由 X 改为 Y"）。
    快照 id 按新项目 id 重算内容哈希——同一项目内仍然是内容寻址。

    :param db: 数据库连接。
    :type db: Database
    :param project_id: 回收站里的项目 id。
    :type project_id: str
    :return: (恢复后的项目 id, 是否换了 id)。
    :rtype: tuple[str, bool]
    :raises ValueError: 回收站里没有该项目。
    """
    rp = db.conn.execute(
        "SELECT * FROM recycled_projects WHERE id=?",
        (project_id,)).fetchone()
    if rp is None:
        raise ValueError(f"回收站里没有项目 {project_id}")
    snaps = snapshots_of(db, project_id)
    items = db.conn.execute(
        "SELECT collection_id, position FROM recycled_collection_items "
        "WHERE project_id=?", (project_id,)).fetchall()
    with db.conn:
        id_changed = db.conn.execute(
            "SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone()             is not None
        new_id = _db.new_id() if id_changed else project_id
        db.conn.execute(
            "INSERT INTO projects(id, title, status, created_at)"
            " VALUES (?, ?, ?, ?)",
            (new_id, rp["title"], rp["status"], rp["created_at"]))
        # 快照按新项目 id 重算内容哈希，维护 old_id -> new_id 映射
        sid_map = {}
        cols = ["id", "project_id", "snapshot_at", "changed_by",
                "change_summary"] + _db.SNAPSHOT_FIELDS
        for s in snaps:
            fields = {f: s[f] for f in _db.SNAPSHOT_FIELDS}
            sid = _db.snapshot_fingerprint(new_id, s["snapshot_at"], fields)
            vals = [sid, new_id, s["snapshot_at"], s["changed_by"],
                    s["change_summary"]] + [fields[f]
                                            for f in _db.SNAPSHOT_FIELDS]
            db.conn.execute(
                f"INSERT INTO snapshots({','.join(cols)}) "
                f"VALUES ({','.join('?' * len(cols))})", vals)
            sid_map[s["id"]] = sid
        db.conn.execute(
            "UPDATE projects SET current_id=? WHERE id=?",
            (sid_map.get(rp["current_id"]), new_id))
        if items and db._table_exists("collection_items"):
            for cid, pos in items:
                db.conn.execute(
                    "INSERT OR IGNORE INTO collection_items"
                    "(collection_id, project_id, position) VALUES(?,?,?)",
                    (cid, new_id, pos))
        _drop_recycled_rows(db, project_id)
    db.clear_deletion(project_id)   # v5.4.0：恢复 = 撤销删除，清墓碑
    return new_id, id_changed


def purge_project(db: "_db.Database", project_id: str) -> None:
    _drop_recycled_rows(db, project_id)


def empty_recycle(db: "_db.Database") -> None:
    with db.conn:
        db.conn.execute("DELETE FROM recycled_snapshots")
        db.conn.execute("DELETE FROM recycled_collection_items")
        db.conn.execute("DELETE FROM recycled_projects")


def _drop_recycled_rows(db: "_db.Database", project_id: str) -> None:
    with db.conn:
        db.conn.execute(
            "DELETE FROM recycled_snapshots WHERE project_id=?",
            (project_id,))
        db.conn.execute(
            "DELETE FROM recycled_collection_items WHERE project_id=?",
            (project_id,))
        db.conn.execute(
            "DELETE FROM recycled_projects WHERE id=?", (project_id,))
