# -*- coding: utf-8 -*-
"""三方合并的执行层（v5.11.0）：快进 / 合并快照 / 回写同步 / 删除裁决。

强性质（方案 §10.1）在这里逐条断言：两边快照集合相同、current 相同、墓碑一致、
合并快照两个父都走得通。
"""
import os
import shutil

import pytest

import pm_workbench.core.db as db_mod
from pm_workbench.tools.db_merge import judge_core as judge
from pm_workbench.tools.db_merge import merge_core as core


def _fork(tmp_path):
    """A 库建项目 -> 复制成 B -> 返回 (A, B, pid)。"""
    a = db_mod.Database(str(tmp_path / "A.db"))
    pid = a.create_project(customer="甲", product="A型", amount=100)
    a.close()
    shutil.copy2(tmp_path / "A.db", tmp_path / "B.db")
    a = db_mod.Database(str(tmp_path / "A.db"))
    b = db_mod.Database(str(tmp_path / "B.db"))
    return a, b, pid


def _plan(a, b, tmp_path):
    return core.build_plan_3way(a, b, str(tmp_path / "A.db"),
                                str(tmp_path / "B.db"))


def _decide_all(plan, **over):
    """默认：字段冲突取 target、删除冲突同意；可按键覆盖。"""
    for act in plan["actions"]:
        if act["auto"]:
            continue
        if act["type"] == "field_conflict":
            act["resolution"] = over.get(act["id"], "target")
        else:
            act["approve"] = over.get(act["id"], True)
    return plan


def _assert_same(a, b, pid):
    """方案 §10.1 的强性质：两边该项目的快照集合与 current 完全一致。"""
    sa, sb = a.get_snapshots(pid), b.get_snapshots(pid)
    assert [x["id"] for x in sa] == [x["id"] for x in sb]
    assert a.get_current(pid)["id"] == b.get_current(pid)["id"]
    for row in sa:
        assert a.parents_of(row["id"]) == b.parents_of(row["id"])


def test_fast_forward_source(cfg, tmp_path):
    """target 领先：source 快进，**不产生合并快照**。"""
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        n_before = len(b.get_snapshots(pid))
        core.apply_plan_3way(_decide_all(_plan(a, b, tmp_path)), a, b)
        assert len(b.get_snapshots(pid)) == n_before + 1
        _assert_same(a, b, pid)
    finally:
        a.close()
        b.close()


def test_fast_forward_target(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        b.add_snapshot(pid, product="B型")
        core.apply_plan_3way(_decide_all(_plan(a, b, tmp_path)), a, b)
        _assert_same(a, b, pid)
    finally:
        a.close()
        b.close()


def test_merge_creates_two_parent_snapshot(cfg, tmp_path):
    """分叉：生成合并快照，第一父 = target 原 HEAD，第二父 = source 原 HEAD。"""
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120, note="target 改金额")
        b.add_snapshot(pid, product="C型", note="source 改产品")
        head_t = a.get_current(pid)["id"]
        head_s = b.get_current(pid)["id"]
        plan = _decide_all(_plan(a, b, tmp_path))
        result = core.apply_plan_3way(plan, a, b)

        merge = a.get_current(pid)
        assert a.parents_of(merge["id"]) == [head_t, head_s]
        assert merge["changed_by"] == "合并"
        assert "合并" in merge["change_summary"]
        # 字段各自取自己改的那边
        assert merge["amount"] == 120.0
        assert merge["product"] == "C型"
        _assert_same(a, b, pid)
        # 第二父那条线还在，能走回 source 原来的历史
        assert head_s in [r["id"] for r in
                          a.snapshot_ancestors(head_s)]
        assert len(result["done"]) >= 1
    finally:
        a.close()
        b.close()


def test_field_conflict_take_source(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        plan = _plan(a, b, tmp_path)
        conf = [x for x in plan["actions"] if x["type"] == "field_conflict"][0]
        _decide_all(plan, **{conf["id"]: "source"})
        core.apply_plan_3way(plan, a, b)
        assert a.get_current(pid)["amount"] == 150.0
        _assert_same(a, b, pid)
    finally:
        a.close()
        b.close()


def test_field_conflict_manual_value_is_coerced(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        plan = _plan(a, b, tmp_path)
        conf = [x for x in plan["actions"] if x["type"] == "field_conflict"][0]
        _decide_all(plan, **{conf["id"]: "135"})
        core.apply_plan_3way(plan, a, b)
        assert a.get_current(pid)["amount"] == 135.0     # 字符串按 float 落库
        _assert_same(a, b, pid)
    finally:
        a.close()
        b.close()


def test_manual_value_rejected_when_invalid(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        plan = _plan(a, b, tmp_path)
        conf = [x for x in plan["actions"] if x["type"] == "field_conflict"][0]
        _decide_all(plan, **{conf["id"]: "不是数字"})
        with pytest.raises(core.MergeError):
            core.apply_plan_3way(plan, a, b)
    finally:
        a.close()
        b.close()


def test_unresolved_conflict_blocks_apply(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        with pytest.raises(core.MergeError):
            core.apply_plan_3way(_plan(a, b, tmp_path), a, b)
    finally:
        a.close()
        b.close()


def test_tampered_plan_is_rejected(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        plan = _decide_all(_plan(a, b, tmp_path))
        plan["actions"][0]["detail"]["base"] = "改一下"
        with pytest.raises(core.MergeError):
            core.apply_plan_3way(plan, a, b)
    finally:
        a.close()
        b.close()


def test_changed_db_is_rejected(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        plan = _decide_all(_plan(a, b, tmp_path))
        a.add_snapshot(pid, note="计划生成后又改了一条")
        with pytest.raises(core.MergeError):
            core.apply_plan_3way(plan, a, b)
    finally:
        a.close()
        b.close()


def test_deletion_conflict_approve_deletes_in_source(cfg_rec, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.delete_project(pid)
        plan = _decide_all(_plan(a, b, tmp_path))
        core.apply_plan_3way(plan, a, b)
        assert b.get_project(pid) is None
        assert pid in {d[0] for d in b.list_deletions()}
    finally:
        a.close()
        b.close()


def test_deletion_conflict_skip_changes_nothing(cfg_rec, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.delete_project(pid)
        plan = _plan(a, b, tmp_path)
        for act in plan["actions"]:
            act["approve"] = False           # 明确不同意
        result = core.apply_plan_3way(plan, a, b)
        assert b.get_project(pid) is not None
        assert result["skipped"]
    finally:
        a.close()
        b.close()


def test_source_deleted_approve_revives(cfg_rec, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        b.delete_project(pid)
        plan = _decide_all(_plan(a, b, tmp_path))
        core.apply_plan_3way(plan, a, b)
        assert b.get_project(pid) is not None
        assert pid not in {d[0] for d in b.list_deletions()}
        _assert_same(a, b, pid)
    finally:
        a.close()
        b.close()


def test_import_both_directions(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        only_s = b.create_project(customer="只在 B")
        only_t = a.create_project(customer="只在 A")
        plan = _decide_all(_plan(a, b, tmp_path))
        core.apply_plan_3way(plan, a, b)
        assert a.get_project(only_s) is not None
        assert b.get_project(only_t) is not None
        _assert_same(a, b, only_s)
        _assert_same(a, b, only_t)
        _assert_same(a, b, pid)
    finally:
        a.close()
        b.close()


def test_backups_are_created(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        result = core.apply_plan_3way(_decide_all(_plan(a, b, tmp_path)), a, b)
        assert result["backup_target"] and result["backup_source"]
        for bak in (result["backup_target"], result["backup_source"]):
            assert os.path.exists(bak)          # 备份真的落盘了
    finally:
        a.close()
        b.close()


def test_merge_snapshot_is_marked_for_timeline(cfg, tmp_path):
    """合并快照要被 merge_snapshot_ids 认出来，普通快照不能误报。"""
    a, b, pid = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, product="C型")
        core.apply_plan_3way(_decide_all(_plan(a, b, tmp_path)), a, b)
        merged = a.merge_snapshot_ids(pid)
        assert merged == {a.get_current(pid)["id"]}
        ordinary = [x["id"] for x in a.get_snapshots(pid)
                    if x["id"] not in merged]
        assert len(ordinary) == 3                  # 建项目 1 + 两条跟进
        # 只查本项目：别的项目不能带出来
        other = a.create_project(customer="另一个")
        assert a.merge_snapshot_ids(other) == set()
    finally:
        a.close()
        b.close()


# ---------- v5.13.0：收藏夹是"本机状态"，库内不许丢；回收站副本要并齐 ----------

def _fav_names(db):
    return sorted(r[0] for r in db.conn.execute(
        "SELECT c.name FROM collection_items i "
        "JOIN collections c ON c.id = i.collection_id"))


def test_recycle_copies_are_unioned_on_delete_approve(cfg_rec_fav, tmp_path):
    """批准"target 删了"之后，两边回收站里的该项目副本要并成一份。

    否则 source 后来记的那几条只在一侧的回收站里，用户在哪台机器上清空回收站
    都可能永久丢数据。
    """
    a, b, pid = _fork(tmp_path)
    try:
        a.delete_project(pid)
        b.add_snapshot(pid, note="B 后来还记了一条")
        n_live_b = len(b.get_snapshots(pid))     # B 删之前一共几条
        assert n_live_b == 2
        plan = _decide_all(_plan(a, b, tmp_path))
        core.apply_plan_3way(plan, a, b)
        ids_a = sorted(r[0] for r in a.conn.execute(
            "SELECT id FROM recycled_snapshots WHERE project_id=?", (pid,)))
        ids_b = sorted(r[0] for r in b.conn.execute(
            "SELECT id FROM recycled_snapshots WHERE project_id=?", (pid,)))
        assert ids_a == ids_b
        assert len(ids_a) == n_live_b         # 并成一份：B 那 2 条，A 那边补齐
        assert b.get_project(pid) is None
    finally:
        a.close()
        b.close()


def test_revive_restores_local_favorites(cfg_rec_fav, tmp_path):
    """批准"source 删了"复活项目时，本机原来的收藏要回到主表，不能凭空消失。

    前提是开着回收站：关闭时删除是物理删除，收藏索引随项目一起没了（与
    "物理删除"的语义一致），复活只能拿回数据、拿不回本地收藏。
    """
    a, b, pid = _fork(tmp_path)
    try:
        cid = b.create_collection("B 的本机重点")
        b.collection_add(cid, [pid])
        assert _fav_names(b) == ["B 的本机重点"]
        b.delete_project(pid)
        assert _fav_names(b) == []            # 删除把索引搬进了回收站

        plan = _decide_all(_plan(a, b, tmp_path))
        core.apply_plan_3way(plan, a, b)
        assert b.get_project(pid) is not None
        assert _fav_names(b) == ["B 的本机重点"]     # 复活后回来了
        assert b.conn.execute(
            "SELECT COUNT(*) FROM recycled_collection_items").fetchone()[0] == 0
    finally:
        a.close()
        b.close()


def test_overwrite_history_keeps_dst_favorites(cfg_fav, tmp_path):
    """整段重写项目（复活走的正是这段代码）不能把本库收藏夹清空——
    collection_items 对 projects 是 ON DELETE CASCADE，先记下来再补回。"""
    a, b, pid = _fork(tmp_path)
    try:
        cid = b.create_collection("B 的本机重点")
        b.collection_add(cid, [pid])
        a.add_snapshot(pid, note="A 推进")
        core._overwrite_history(b, a, pid)
        assert _fav_names(b) == ["B 的本机重点"]
        # 历史确实被换成了 a 的那一份
        assert [r["id"] for r in b.get_snapshots(pid)] ==             [r["id"] for r in a.get_snapshots(pid)]
    finally:
        a.close()
        b.close()
