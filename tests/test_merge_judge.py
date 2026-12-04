# -*- coding: utf-8 -*-
"""三方合并判定内核（v5.9.0）：关系判定 + 字段级三方比较。

用"库文件复制成两份、两边各自往前推"来造真实分叉（这正是用户的实际场景：
把 .db 拷到另一台机器，两边都记了跟进）。
"""
import shutil

import pm_workbench.core.db as db_mod
from pm_workbench.tools.db_merge import judge_core as judge


def _fork(tmp_path):
    """A 库建项目 -> 复制文件成 B -> 返回 (A, B, pid, 分叉点 id)。"""
    a = db_mod.Database(str(tmp_path / "A.db"))
    pid = a.create_project(customer="甲", product="A型", amount=100)
    base = a.get_current(pid)["id"]
    a.close()
    shutil.copy2(tmp_path / "A.db", tmp_path / "B.db")
    a = db_mod.Database(str(tmp_path / "A.db"))
    b = db_mod.Database(str(tmp_path / "B.db"))
    return a, b, pid, base


def test_classify_same(cfg, tmp_path):
    a, b, pid, _base = _fork(tmp_path)
    try:
        assert judge.classify(a, b, pid) == judge.SAME
    finally:
        a.close()
        b.close()


def test_classify_fast_forward_to_source(cfg, tmp_path):
    """只有 target 往前走：source 可以快进（不产生合并快照）。"""
    a, b, pid, _base = _fork(tmp_path)
    try:
        a.add_snapshot(pid, note="A 侧推进")
        assert judge.classify(a, b, pid) == judge.FF_TO_SOURCE
    finally:
        a.close()
        b.close()


def test_classify_fast_forward_to_target(cfg, tmp_path):
    """只有 source 往前走：target 可以快进。"""
    a, b, pid, _base = _fork(tmp_path)
    try:
        b.add_snapshot(pid, note="B 侧推进")
        assert judge.classify(a, b, pid) == judge.FF_TO_TARGET
    finally:
        a.close()
        b.close()


def test_classify_diverged_and_common_ancestor(cfg, tmp_path):
    a, b, pid, base = _fork(tmp_path)
    try:
        a.add_snapshot(pid, note="A 侧")
        b.add_snapshot(pid, note="B 侧")
        assert judge.classify(a, b, pid) == judge.DIVERGED
        assert judge.common_ancestor(
            a, a.get_current(pid)["id"], b, b.get_current(pid)["id"]) == base
    finally:
        a.close()
        b.close()


def test_classify_absent_sides(cfg, tmp_path):
    a = db_mod.Database(str(tmp_path / "A.db"))
    b = db_mod.Database(str(tmp_path / "B.db"))
    try:
        pid = a.create_project(customer="只有 A 有")
        assert judge.classify(a, b, pid) == judge.SOURCE_ABSENT
        pid2 = b.create_project(customer="只有 B 有")
        assert judge.classify(a, b, pid2) == judge.TARGET_ABSENT
    finally:
        a.close()
        b.close()


def test_effective_values_skips_partial_nulls(cfg, tmp_path):
    """部分快照的 NULL 是"没传"，不是"改成空"——求有效值时必须沿用上一个非空值。"""
    d = db_mod.Database(str(tmp_path / "p.db"))
    try:
        pid = d.create_project(customer="甲", product="A型", amount=100)
        d.add_snapshot(pid, amount=120)         # 只传 amount
        head = d.get_current(pid)["id"]
        assert d.get_snapshot(head)["product"] is None     # 原始行确实是 NULL
        vals = judge.effective_values(d, head, db_mod.SNAPSHOT_FIELDS)
        assert vals["product"] == "A型"                    # 有效值沿用上一条
        assert vals["amount"] == 120
    finally:
        d.close()


def test_three_way_decisions(cfg, tmp_path):
    fields = ["a", "b", "c", "d"]
    base = {"a": 1, "b": 1, "c": 1, "d": 1}
    target = {"a": 1, "b": 2, "c": 2, "d": 2}
    source = {"a": 1, "b": 1, "c": 2, "d": 3}
    got = {r["field"]: r["decision"] for r in
           judge.three_way(base, target, source, fields)}
    assert got == {"a": judge.FIELD_SAME,       # 三方相同
                   "b": judge.TAKE_TARGET,      # 只有 target 改
                   "c": judge.FIELD_SAME,       # 两边改成一样 -> 不算冲突
                   "d": judge.CONFLICT}         # 两边改得不一样


def test_three_way_keeps_zero_and_empty_distinct(cfg, tmp_path):
    """0 是合法值、空串与 NULL 同义：三方比较必须分清，不能靠 truthiness。"""
    got = {r["field"]: r for r in judge.three_way(
        {"x": 100.0, "y": "甲"}, {"x": 0.0, "y": "甲"},
        {"x": 100.0, "y": "乙"}, ["x", "y"])}
    assert got["x"]["decision"] == judge.TAKE_TARGET    # 100 -> 0 是真实修改
    assert got["y"]["decision"] == judge.TAKE_SOURCE


def test_judge_project_diverged_reports_base_and_fields(cfg, tmp_path):
    a, b, pid, base = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)                  # target 只改金额
        b.add_snapshot(pid, product="B型")               # source 只改产品
        out = judge.judge_project(a, b, pid)
        assert out["kind"] == judge.DIVERGED
        assert out["base"] == base
        decisions = {f["field"]: f["decision"] for f in out["fields"]}
        assert decisions["amount"] == judge.TAKE_TARGET
        assert decisions["product"] == judge.TAKE_SOURCE
        assert judge.CONFLICT not in decisions.values()
    finally:
        a.close()
        b.close()


def test_judge_project_field_conflict(cfg, tmp_path):
    a, b, pid, _base = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        out = judge.judge_project(a, b, pid)
        conflicts = [f for f in out["fields"] if f["decision"] == judge.CONFLICT]
        assert [f["field"] for f in conflicts] == ["amount"]
        assert conflicts[0]["base"] == 100.0
        assert conflicts[0]["target"] == 120.0
        assert conflicts[0]["source"] == 150.0
    finally:
        a.close()
        b.close()
