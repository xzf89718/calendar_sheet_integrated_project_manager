# -*- coding: utf-8 -*-
"""三方合并的裁决层（v5.12.0）：approve_plan_3way 的参数语义与报错。

CLI 的 --all / --only / --skip / --take-target / --take-source / --set 都落到
这一个函数上，所以在这里钉死它的行为。
"""
import shutil

import pytest

import pm_workbench.core.db as db_mod
from pm_workbench.tools.db_merge import merge_core as core


def _fork(tmp_path):
    a = db_mod.Database(str(tmp_path / "A.db"))
    pid = a.create_project(customer="甲", amount=100)
    a.close()
    shutil.copy2(tmp_path / "A.db", tmp_path / "B.db")
    a = db_mod.Database(str(tmp_path / "A.db"))
    b = db_mod.Database(str(tmp_path / "B.db"))
    return a, b, pid


def _plan_with_conflict(tmp_path, a, b):
    """造一个字段冲突（金额两边各改一个值）。"""
    a.add_snapshot(a.list_projects()[0]["id"], amount=120)
    b.add_snapshot(b.list_projects()[0]["id"], amount=150)
    return core.build_plan_3way(a, b, str(tmp_path / "A.db"),
                                str(tmp_path / "B.db"))


def _conflict_id(plan):
    return [x["id"] for x in plan["actions"]
            if x["type"] == "field_conflict"][0]


def test_all_does_not_resolve_field_conflicts(cfg, tmp_path):
    """--all 只同意删除/不相干这类，**不替人决定字段值**。"""
    a, b, pid = _fork(tmp_path)
    try:
        plan = _plan_with_conflict(tmp_path, a, b)
        cid = _conflict_id(plan)
        core.approve_plan_3way(plan, all_ok=True)
        assert plan["actions"][[x["id"] for x in plan["actions"]].index(cid)][
            "resolution"] is None
        assert core.unresolved_actions(plan) == [cid]
    finally:
        a.close()
        b.close()


def test_take_target_and_take_source(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        plan = _plan_with_conflict(tmp_path, a, b)
        cid = _conflict_id(plan)
        core.approve_plan_3way(plan, take_target=[cid])
        got = [x for x in plan["actions"] if x["id"] == cid][0]
        assert got["resolution"] == "target"
        core.approve_plan_3way(plan, take_source=[cid])
        got = [x for x in plan["actions"] if x["id"] == cid][0]
        assert got["resolution"] == "source"
        assert core.unresolved_actions(plan) == []
    finally:
        a.close()
        b.close()


def test_set_coerces_and_validates(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        plan = _plan_with_conflict(tmp_path, a, b)
        cid = _conflict_id(plan)
        core.approve_plan_3way(plan, sets=[f"{cid}=135"])
        got = [x for x in plan["actions"] if x["id"] == cid][0]
        assert got["resolution"] == 135.0        # 按字段类型转好了
        with pytest.raises(core.MergeError):
            core.approve_plan_3way(plan, sets=[f"{cid}=不是数字"])
        with pytest.raises(core.MergeError):
            core.approve_plan_3way(plan, sets=["没有等号"])
    finally:
        a.close()
        b.close()


def test_unknown_id_is_rejected(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        plan = _plan_with_conflict(tmp_path, a, b)
        with pytest.raises(core.MergeError):
            core.approve_plan_3way(plan, only=["A99"])
        with pytest.raises(core.MergeError):
            core.approve_plan_3way(plan, take_target=["A99"])
    finally:
        a.close()
        b.close()


def test_wrong_type_is_rejected(cfg, tmp_path):
    """字段冲突不能用 --only，删除冲突不能用 --take-target。"""
    a, b, pid = _fork(tmp_path)
    try:
        plan = _plan_with_conflict(tmp_path, a, b)
        cid = _conflict_id(plan)
        merge_id = [x["id"] for x in plan["actions"]
                    if x["type"] == "merge_project"][0]
        with pytest.raises(core.MergeError):
            core.approve_plan_3way(plan, only=[cid])          # 用错参数
        with pytest.raises(core.MergeError):
            core.approve_plan_3way(plan, take_target=[merge_id])   # 自动动作
    finally:
        a.close()
        b.close()


def test_all_cannot_combine_with_others(cfg, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        plan = _plan_with_conflict(tmp_path, a, b)
        cid = _conflict_id(plan)
        with pytest.raises(core.MergeError):
            core.approve_plan_3way(plan, all_ok=True, take_target=[cid])
    finally:
        a.close()
        b.close()


def test_deletion_conflict_only_and_skip(cfg_rec, tmp_path):
    a, b, pid = _fork(tmp_path)
    try:
        a.delete_project(pid)
        plan = core.build_plan_3way(a, b, str(tmp_path / "A.db"),
                                    str(tmp_path / "B.db"))
        did = [x["id"] for x in plan["actions"]
               if x["type"] == "deletion_conflict"][0]
        core.approve_plan_3way(plan, only=[did])
        got = [x for x in plan["actions"] if x["id"] == did][0]
        assert got["approve"] is True
        core.approve_plan_3way(plan, skip=[did])
        got = [x for x in plan["actions"] if x["id"] == did][0]
        assert got["approve"] is False
        assert core.unresolved_actions(plan) == []
    finally:
        a.close()
        b.close()
