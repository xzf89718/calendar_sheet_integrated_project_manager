# -*- coding: utf-8 -*-
"""v5.7.0 快照父指针（parent_id）的守门测试。

钉住四件事：
1. 新建项目的首条快照 parent 为 NULL，之后每条挂在前一条上；
2. 父指针不进内容哈希——同一条快照的 id 与 v5.6.0 时代完全一致；
3. 跨库（复制 / 追加 / 回收站恢复 / 合并）搬家后链仍然完整，不指空；
4. 迁移 v3 能把没有 parent_id 的老库按时间序补成一条链。
"""
import sqlite3

import pm_workbench.core.db as db_mod
import pm_workbench.tools.db_append.append_core as append_core
import pm_workbench.tools.db_copy.copy_core as copy_core
import pm_workbench.core.db_migrate as db_migrate
import pm_workbench.tools.db_recycled.recycled_core as recycled_core


def _chain(database, project_id):
    """按 parent 指针把链走一遍，返回从首条到当前的 id 列表。"""
    rows = database.get_snapshots(project_id)
    by_id = {r["id"]: r for r in rows}
    cur = database.get_current(project_id)
    out = []
    while cur is not None:
        out.append(cur["id"])
        parent = cur["parent_id"]
        assert parent is None or parent in by_id, "父指针指向了同项目的另一条"
        cur = by_id[parent] if parent else None
    return list(reversed(out))


def test_first_snapshot_has_no_parent(cfg, tmp_path):
    d = db_mod.Database(str(tmp_path / "p.db"))
    try:
        pid = d.create_project(customer="甲")
        snap = d.get_current(pid)
        assert snap["parent_id"] is None
    finally:
        d.close()


def test_followups_chain_in_order(cfg, tmp_path):
    d = db_mod.Database(str(tmp_path / "p.db"))
    try:
        pid = d.create_project(customer="甲")
        s1 = d.get_current(pid)["id"]
        d.add_snapshot(pid, note="第二条")
        s2 = d.get_current(pid)["id"]
        d.add_snapshot(pid, note="第三条")
        s3 = d.get_current(pid)["id"]

        assert d.get_snapshot(s2)["parent_id"] == s1
        assert d.get_snapshot(s3)["parent_id"] == s2
        assert _chain(d, pid) == [s1, s2, s3]
        assert [r["id"] for r in d.snapshot_ancestors(s3)] == [s3, s2, s1]
    finally:
        d.close()


def test_parent_is_not_part_of_fingerprint(cfg, tmp_path):
    """两条内容时间完全相同、只是挂在不同父上的快照，id 必须一样。

    换句话说：parent_id 是结构信息，不能改变内容寻址的结果——否则 v5.7.0
    一升级，所有老快照 id 全变，跨库复制/去重全乱。
    """
    d = db_mod.Database(str(tmp_path / "p.db"))
    try:
        a = d.create_project(customer="甲")
        b = d.create_project(customer="乙")          # 不同项目，id 不同
        stamp = "2026-01-01 00:00:00.000000"
        fields = {"customer": "丙"}
        sid_a = db_mod.snapshot_fingerprint(a, stamp, fields)
        sid_b = db_mod.snapshot_fingerprint(b, stamp, fields)
        assert sid_a != sid_b
        assert db_mod.snapshot_fingerprint(a, stamp, fields) == sid_a
    finally:
        d.close()


def test_copy_rebuilds_chain(cfg, tmp_path):
    a = db_mod.Database(str(tmp_path / "a.db"))
    b = db_mod.Database(str(tmp_path / "b.db"))
    try:
        pid = a.create_project(customer="甲")
        a.add_snapshot(pid, note="二")
        a.add_snapshot(pid, note="三")
        copy_core.copy_projects(a, b, [pid])

        new_pid = b.list_projects()[0]["id"]
        assert new_pid != pid
        chain = _chain(b, new_pid)
        assert len(chain) == 3
        assert b.get_snapshots(new_pid)[0]["parent_id"] is None
    finally:
        a.close()
        b.close()


def test_append_rebuilds_chain(cfg, tmp_path):
    src = db_mod.Database(str(tmp_path / "s.db"))
    tgt = db_mod.Database(str(tmp_path / "t.db"))
    try:
        pid = src.create_project(customer="甲")
        src.add_snapshot(pid, note="二")
        append_core.copy_projects(src, tgt, [pid])

        new_pid = tgt.list_projects()[0]["id"]
        chain = _chain(tgt, new_pid)
        assert len(chain) == 2
        for snap_id in chain[1:]:
            assert tgt.get_snapshot(snap_id)["parent_id"] == chain[0]
    finally:
        src.close()
        tgt.close()


def test_recycled_restore_rebuilds_chain(cfg_rec, tmp_path):
    d = db_mod.Database(str(tmp_path / "rec.db"))
    try:
        pid = d.create_project(customer="甲")
        d.add_snapshot(pid, note="二")
        d.add_snapshot(pid, note="三")
        d.delete_project(pid)
        assert recycled_core.list_recycled(d)

        new_pid, _changed = recycled_core.restore_project(d, pid)
        chain = _chain(d, new_pid)
        assert len(chain) == 3
        assert d.get_snapshot(chain[0])["parent_id"] is None
        assert d.get_snapshot(chain[2])["parent_id"] == chain[1]
    finally:
        d.close()


def test_recycled_restore_drops_dangling_parent(cfg_rec, tmp_path):
    """回收站里的父快照号在新库查不到时，落 NULL，不猜一个错的挂上。"""
    d = db_mod.Database(str(tmp_path / "rec.db"))
    try:
        pid = d.create_project(customer="甲")
        d.add_snapshot(pid, note="二")
        d.delete_project(pid)
        # 人为把回收表里的父指针改成一个不存在的号
        with d.conn:
            d.conn.execute(
                "UPDATE recycled_snapshots SET parent_id='不存在的快照号' "
                "WHERE project_id=?", (pid,))
        new_pid, _changed = recycled_core.restore_project(d, pid)
        rows = d.get_snapshots(new_pid)
        assert [r["parent_id"] for r in rows] == [None, None]
    finally:
        d.close()


def test_merge_remaps_dangling_parent(cfg, tmp_path):
    """合并时 source 最新快照的父在两边都不存在 -> 挂到 target 现有历史的尾巴上。

    这条守的是"链不许指空"：悬空父指针会让时间线/回溯读到不存在的快照，
    所以搬过去的那条只能接在 target 现有历史后面。
    """
    import pm_workbench.tools.db_merge.merge_core as merge_core

    t = db_mod.Database(str(tmp_path / "A.db"))
    s = db_mod.Database(str(tmp_path / "B.db"))
    try:
        pid = t.create_project(customer="甲")
        base = t.get_current(pid)["id"]
        cols = ["id", "project_id", "snapshot_at", "parent_id"] \
            + db_mod.SNAPSHOT_FIELDS
        s.conn.execute(
            "INSERT INTO projects(id, title, status, current_id, created_at) "
            "VALUES (?, ?, 'open', NULL, '2026-01-01 00:00:00')", (pid, "甲"))
        s.conn.execute(
            f"INSERT INTO snapshots({','.join(cols)}) "
            f"VALUES ({','.join('?' * len(cols))})",
            [t.get_current(pid)[c] for c in cols])
        s.conn.execute("UPDATE projects SET current_id=? WHERE id=?",
                       (base, pid))
        s.conn.commit()
        s.add_snapshot(pid, note="source 独有")
        latest = s.get_current(pid)["id"]
        with s.conn:            # 人为制造悬空父（父只存在于更早的 fork 里）
            s.conn.execute(
                "UPDATE snapshots SET parent_id='不存在的快照' WHERE id=?",
                (latest,))

        plan = merge_core.build_plan_3way(t, s,
                                          target_path=str(tmp_path / "A.db"),
                                          source_path=str(tmp_path / "B.db"))
        merge_core.approve_plan_3way(plan, all_ok=True)
        merge_core.apply_plan_3way(plan, t, s)

        assert t.get_snapshot(latest)["parent_id"] == base
        assert t.parents_of(latest) == [base]
    finally:
        t.close()
        s.close()


def test_migration_v3_backfills_chain(tmp_path):
    """没有 parent_id 的库（v5.6.0 及以前）升上来后，链按时间序补好。"""
    path = tmp_path / "old.db"
    d = db_mod.Database(str(path), migrate=True)
    pid = d.create_project(customer="甲")
    d.add_snapshot(pid, note="二")
    d.add_snapshot(pid, note="三")
    ids = [r["id"] for r in d.get_snapshots(pid)]
    d.close()

    # 退化成 v5.6.0 的样子：去掉列与版本号
    conn = sqlite3.connect(str(path))
    with conn:
        conn.execute("DROP INDEX IF EXISTS idx_snap_parent")
        conn.execute("ALTER TABLE snapshots DROP COLUMN parent_id")
        conn.execute("PRAGMA user_version=2")
    conn.close()

    d = db_mod.Database(str(path), migrate=True)
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        rows = d.get_snapshots(pid)
        assert [r["id"] for r in rows] == ids
        assert [r["parent_id"] for r in rows] == [None, ids[0], ids[1]]
        assert d.get_current(pid)["parent_id"] == ids[1]
    finally:
        d.close()


# ---------- v5.8.0：snapshot_parents 全量父指针表 ----------

def test_parents_table_mirrors_first_parent(cfg, tmp_path):
    """单父快照：表里 seq=0 那一行必须与 snapshots.parent_id 同值；根没有行。"""
    d = db_mod.Database(str(tmp_path / "p.db"))
    try:
        pid = d.create_project(customer="甲")
        d.add_snapshot(pid, note="二")
        d.add_snapshot(pid, note="三")
        snaps = d.get_snapshots(pid)
        assert d.parents_of(snaps[0]["id"]) == []          # 根：没有父
        for prev, cur in zip(snaps, snaps[1:]):
            assert d.parents_of(cur["id"]) == [prev["id"]]
            assert d.parents_of(cur["id"])[0] == cur["parent_id"]
        # 表里没有多余的行
        assert d.conn.execute(
            "SELECT COUNT(*) FROM snapshot_parents").fetchone()[0] == 2
    finally:
        d.close()


def test_parents_table_survives_recycle_and_restore(cfg_rec, tmp_path):
    """回收（快照搬到回收表）再到恢复（重编 id）：父指针表要跟着重建。"""
    d = db_mod.Database(str(tmp_path / "rec.db"))
    try:
        pid = d.create_project(customer="甲")
        d.add_snapshot(pid, note="二")
        d.add_snapshot(pid, note="三")
        old_ids = [s["id"] for s in d.get_snapshots(pid)]

        d.delete_project(pid)
        # 回收期间这些快照不在活表里，索引也不该留着
        assert d.conn.execute(
            "SELECT COUNT(*) FROM snapshot_parents WHERE snapshot_id IN "
            "(?,?,?)", old_ids).fetchone()[0] == 0

        new_pid, _changed = recycled_core.restore_project(d, pid)
        snaps = d.get_snapshots(new_pid)
        assert d.parents_of(snaps[0]["id"]) == []
        assert d.parents_of(snaps[1]["id"]) == [snaps[0]["id"]]
        assert d.parents_of(snaps[2]["id"]) == [snaps[1]["id"]]
    finally:
        d.close()


def test_parents_table_cleaned_on_physical_delete(cfg, tmp_path):
    """回收站关闭时删除是物理删除：父指针表不许留下指向已删快照的行。"""
    d = db_mod.Database(str(tmp_path / "p.db"))
    try:
        pid = d.create_project(customer="甲")
        d.add_snapshot(pid, note="二")
        d.delete_project(pid)
        assert d.conn.execute(
            "SELECT COUNT(*) FROM snapshot_parents").fetchone()[0] == 0
    finally:
        d.close()


def test_copy_and_append_record_parents(cfg, tmp_path):
    src = db_mod.Database(str(tmp_path / "s.db"))
    tgt = db_mod.Database(str(tmp_path / "t.db"))
    copy = db_mod.Database(str(tmp_path / "c.db"))
    try:
        pid = src.create_project(customer="甲")
        src.add_snapshot(pid, note="二")
        for fn, dst in ((copy_core.copy_projects, copy),
                        (append_core.copy_projects, tgt)):
            fn(src, dst, [pid])
            new_pid = dst.list_projects()[0]["id"]
            snaps = dst.get_snapshots(new_pid)
            assert dst.parents_of(snaps[0]["id"]) == []
            assert dst.parents_of(snaps[1]["id"]) == [snaps[0]["id"]]
    finally:
        for x in (src, tgt, copy):
            x.close()


def test_migration_v4_backfills_parents_table(tmp_path):
    """v5.7.0 的库（有 parent_id、没有 snapshot_parents）升上来后表要补齐。"""
    path = tmp_path / "old.db"
    d = db_mod.Database(str(path), migrate=True)
    pid = d.create_project(customer="甲")
    d.add_snapshot(pid, note="二")
    ids = [s["id"] for s in d.get_snapshots(pid)]
    d.close()

    conn = sqlite3.connect(str(path))
    with conn:
        conn.execute("DROP TABLE snapshot_parents")
        conn.execute("PRAGMA user_version=3")
    conn.close()

    d = db_mod.Database(str(path), migrate=True)
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        assert d.parents_of(ids[0]) == []
        assert d.parents_of(ids[1]) == [ids[0]]
    finally:
        d.close()
