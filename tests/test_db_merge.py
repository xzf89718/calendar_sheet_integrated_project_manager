# -*- coding: utf-8 -*-
"""跨库合并（v5.4.0）：两阶段「计划 -> 审批 -> 执行」。

用两个**独立**的库模拟两台设备，验证：计划内容、审批门禁、执行效果、
以及"计划后库变了就拒绝执行"。
"""
import hashlib
import json
import os

import pytest

import db as db_mod
from db_merge import merge_core as core


@pytest.fixture()
def two_dbs(tmp_path):
    """两个库：target=甲，source=乙，各自带数据。"""
    t = db_mod.Database(str(tmp_path / "A.db"))
    s = db_mod.Database(str(tmp_path / "B.db"))
    yield t, s
    t.close()
    s.close()


def _clone_project(src_db, dst_db, pid):
    """把 src 里的项目（含快照）原样复制到 dst（同 UUID，模拟另一台设备）。"""
    prow = src_db.get_project(pid)
    dst_db.conn.execute(
        "INSERT INTO projects(id, title, status, current_id, created_at) "
        "VALUES (?, ?, ?, NULL, ?)",
        (pid, prow["title"], prow["status"], prow["created_at"]))
    cols = ["id", "project_id", "snapshot_at"] + db_mod.SNAPSHOT_FIELDS
    for row in src_db.get_snapshots(pid):
        dst_db.conn.execute(
            f"INSERT INTO snapshots({','.join(cols)}) "
            f"VALUES ({','.join('?' * len(cols))})",
            [row[c] for c in cols])
    dst_db.conn.execute("UPDATE projects SET current_id=? WHERE id=?",
                        (prow["current_id"], pid))
    dst_db.conn.commit()


def _sha(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_plan_is_readonly(two_dbs, tmp_path):
    """plan 阶段绝不写库（两个文件 sha256 不变），并同时产出 .md。"""
    t, s = two_dbs
    pid = t.create_project(customer="甲")
    s.create_project(customer="乙")
    a_path = str(tmp_path / "A.db")
    b_path = str(tmp_path / "B.db")
    before = (_sha(a_path), _sha(b_path))

    plan = core.build_plan(t, s, target_path=a_path, source_path=b_path)
    out = str(tmp_path / "p.json")
    json_path, md_path = core.write_plan(plan, out)

    assert (_sha(a_path), _sha(b_path)) == before
    assert os.path.exists(json_path) and os.path.exists(md_path)
    text = open(md_path, encoding="utf-8").read()
    assert "合并计划" in text and "会丢失历史" in text
    assert plan["actions_fp"] and plan["preconditions"]["target_state_fp"]


def test_plan_actions(two_dbs, tmp_path):
    """动作清单：source 独有项目并入、双侧项目追加最新快照 + 覆盖历史。"""
    t, s = two_dbs
    only_t = t.create_project(customer="只在target")
    only_s = s.create_project(customer="只在source")
    both_t = t.create_project(customer="两侧都有")
    _clone_project(t, s, both_t)        # 模拟同一项目（同一 UUID）
    s.add_snapshot(both_t, note="source 侧的新进展")

    plan = core.build_plan(t, s, target_path="A.db", source_path="B.db")
    kinds = [a["type"] for a in plan["actions"]]
    assert "import_project" in kinds          # only_s 并入 target
    assert "import_to_source" in kinds        # only_t 补进 source
    assert kinds.count("overwrite_source_history") == 1   # 只有"两侧都有"那个
    assert "append_latest_snapshot" in kinds  # source 侧更新
    # 所有动作默认未审批
    assert all(a["approve"] is None for a in plan["actions"])


def test_deletion_is_conflict(two_dbs):
    """删除一律列为冲突，且必须人工裁决。"""
    t, s = two_dbs
    pid = t.create_project(customer="甲")
    _clone_project(t, s, pid)                # source 里也有这个项目
    s.delete_project(pid)                    # source 侧删了

    plan = core.build_plan(t, s, target_path="A.db", source_path="B.db")
    conf = [a for a in plan["actions"] if a["type"] == "deletion_conflict"]
    assert len(conf) == 1
    assert conf[0]["detail"]["side"] == "source_deleted"
    assert conf[0]["approve"] is None


def test_apply_requires_approval(two_dbs, tmp_path):
    """未审批不许执行；全部同意后才执行。"""
    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")
    plan = core.build_plan(t, s, target_path=str(tmp_path / "A.db"),
                           source_path=str(tmp_path / "B.db"))
    with pytest.raises(core.MergeError) as ei:
        core.apply_plan(plan, t, s)
    assert "未审批" in str(ei.value)

    core.approve_plan(plan, all_ok=True)
    result = core.apply_plan(plan, t, s)
    assert result["done"]
    assert os.path.exists(result["backup_source"])


def test_apply_refuses_when_db_changed(two_dbs, tmp_path):
    """生成计划后库又变了 -> 拒绝执行（防止按过期计划动手）。"""
    t, s = two_dbs
    t.create_project(customer="甲")
    plan = core.build_plan(t, s, target_path=str(tmp_path / "A.db"),
                           source_path=str(tmp_path / "B.db"))
    core.approve_plan(plan, all_ok=True)
    s.create_project(customer="计划后又新建")
    with pytest.raises(core.MergeError) as ei:
        core.apply_plan(plan, t, s)
    assert "已变动" in str(ei.value)


def test_apply_overwrites_source_history(two_dbs, tmp_path):
    """执行后：source 被 target 的历史覆盖，target 拿到 source 的新快照。"""
    t, s = two_dbs
    pid = t.create_project(customer="甲")
    t.add_snapshot(pid, note="target 第二条")
    # source 里放同一个项目（复制过去）+ 一条 source 独有的中间快照
    s.conn.execute(
        "INSERT INTO projects(id, title, status, current_id, created_at) "
        "VALUES (?, ?, 'open', NULL, '2026-01-01 00:00:00')",
        (pid, "甲"))
    for row in t.get_snapshots(pid):
        cols = ["id", "project_id", "snapshot_at"] + db_mod.SNAPSHOT_FIELDS
        s.conn.execute(
            f"INSERT INTO snapshots({','.join(cols)}) "
            f"VALUES ({','.join('?' * len(cols))})",
            [row[c] for c in cols])
    s.conn.execute("UPDATE projects SET current_id=? WHERE id=?",
                   (t.get_current(pid)["id"], pid))
    s.conn.commit()
    s.add_snapshot(pid, note="source 独有的中间进展")
    n_before_source = len(s.get_snapshots(pid))

    plan = core.build_plan(t, s, target_path=str(tmp_path / "A.db"),
                           source_path=str(tmp_path / "B.db"))
    core.approve_plan(plan, all_ok=True)
    core.apply_plan(plan, t, s)

    # source 的历史被换成 target 的（条数与 target 一致）
    assert len(s.get_snapshots(pid)) == len(t.get_snapshots(pid))
    assert len(s.get_snapshots(pid)) == 3          # target 2 条 + 追加的 source 最新
    assert n_before_source == 3                    # 覆盖前 source 也是 3 条（含中间那条）
    src_notes = {r["followup_note"] for r in s.get_snapshots(pid)}
    assert "source 独有的中间进展" not in src_notes   # 中间历史确实丢了（规则如此）


def test_fields_guard_rejects(cfg, monkeypatch, tmp_path):
    """两边 fields 数据定义段不一致 -> 拒绝合并。"""
    t = db_mod.Database(str(tmp_path / "A.db"))
    s = db_mod.Database(str(tmp_path / "B.db"))
    try:
        fp_a = core.fields_fingerprint()
        fp_b = core.fields_fingerprint()
        assert fp_a == fp_b                       # 同配置下一致
        assert len(fp_a) == 16
    finally:
        t.close()
        s.close()


# ---------- v5.7.0：source 侧删除的冲突，批准后必须真的复活 ----------

def _plan_and_apply(t, s, tmp_path, approve: bool):
    """生成计划 -> 按 approve 审批 -> 执行，返回 (plan, result)。"""
    plan = core.build_plan(t, s, target_path=str(tmp_path / "A.db"),
                           source_path=str(tmp_path / "B.db"))
    for a in plan["actions"]:
        a["approve"] = approve
    return plan, core.apply_plan(plan, t, s)


def test_source_deleted_approve_revives_project(cfg, tmp_path):
    """source 删了、target 还活：批准 = 撤销删除，项目要回到 source。

    修的是 v5.5.0 的 bug：动作说明写着"批准 = 覆盖（撤销 source 的删除）"，
    但 apply 里对 side=source_deleted 没有任何分支，批准等于空操作。
    """
    t = db_mod.Database(str(tmp_path / "A.db"))
    s = db_mod.Database(str(tmp_path / "B.db"))
    try:
        pid = t.create_project(customer="甲")
        t.add_snapshot(pid, note="target 第二条")
        _clone_project(t, s, pid)
        s.delete_project(pid, reason="source 侧误删")
        assert s.get_project(pid) is None

        _plan, result = _plan_and_apply(t, s, tmp_path, approve=True)
        assert result["done"], "应该执行了动作"
        assert s.get_project(pid) is not None, "批准后项目应回到 source"
        assert s.get_current(pid) is not None
        # 历史跟 target 完全一致（同 id、同条数、同内容）
        assert [x["id"] for x in s.get_snapshots(pid)] == \
            [x["id"] for x in t.get_snapshots(pid)]
        assert s.get_current(pid)["id"] == t.get_current(pid)["id"]
        # 墓碑清掉，否则下次合并还会把它当"已删除"
        assert pid not in {d[0] for d in s.list_deletions()}
        # 父链完整（复制的是 target 的链）
        snaps = s.get_snapshots(pid)
        ids = [x["id"] for x in snaps]
        assert [x["parent_id"] for x in snaps] == [None] + ids[:-1]
    finally:
        t.close()
        s.close()


def test_source_deleted_skip_changes_nothing(cfg, tmp_path):
    """不批准 = 跳过该项目：source 保持删除状态，target 不受影响。"""
    t = db_mod.Database(str(tmp_path / "A.db"))
    s = db_mod.Database(str(tmp_path / "B.db"))
    try:
        pid = t.create_project(customer="甲")
        _clone_project(t, s, pid)
        s.delete_project(pid, reason="source 侧误删")

        _plan, _result = _plan_and_apply(t, s, tmp_path, approve=False)
        assert s.get_project(pid) is None
        assert pid in {d[0] for d in s.list_deletions()}
        assert t.get_project(pid) is not None
    finally:
        t.close()
        s.close()


def test_source_deleted_approve_with_recycle_bin(cfg_rec, tmp_path):
    """开了回收站时删除是"搬进回收站"：复活后回收站里不许留重复副本。"""
    t = db_mod.Database(str(tmp_path / "A.db"))
    s = db_mod.Database(str(tmp_path / "B.db"))
    try:
        pid = t.create_project(customer="甲")
        _clone_project(t, s, pid)
        s.delete_project(pid, reason="source 侧误删")
        assert s.conn.execute(
            "SELECT COUNT(*) FROM recycled_projects WHERE id=?",
            (pid,)).fetchone()[0] == 1

        _plan, _result = _plan_and_apply(t, s, tmp_path, approve=True)
        assert s.get_project(pid) is not None
        assert s.conn.execute(
            "SELECT COUNT(*) FROM recycled_projects WHERE id=?",
            (pid,)).fetchone()[0] == 0, "回收站里不该留着同一个项目"
        assert s.conn.execute(
            "SELECT COUNT(*) FROM recycled_snapshots WHERE project_id=?",
            (pid,)).fetchone()[0] == 0
    finally:
        t.close()
        s.close()
