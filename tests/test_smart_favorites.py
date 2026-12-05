# -*- coding: utf-8 -*-
"""B 批（v6.5.0）：智能收藏夹——收藏夹加 rule 列，预置 今日/本周/逾期。

规则夹的成员**实时算**（按「下一个跟进日期」），不写 collection_items：
所以"今日待跟进"永远跟着日期走，也不需要后台刷新。
"""
import sqlite3

import pytest

import pm_workbench.core.db as db_mod
from pm_workbench.core import db_migrate
from pm_workbench.ui import bench_core as bc


def _mk(d, cust, due):
    pid = d.create_project(customer=cust)
    if due:
        d.add_snapshot(pid, next_followup=due)
    return pid


def test_presets_exist_on_fresh_db(cfg_fav, tmp_path):
    d = db_mod.Database(str(tmp_path / "fav.db"))
    try:
        rules = d.collection_rules()
        assert sorted(rules.values()) == ["due:overdue", "due:today", "due:week"]
        names = {name for _cid, name, _n in d.list_collections()}
        assert {"逾期未跟进", "今日待跟进", "本周待跟进"} <= names
    finally:
        d.close()


def test_rule_members_follow_due_buckets(cfg_fav, tmp_path):
    d = db_mod.Database(str(tmp_path / "fav2.db"))
    try:
        over = _mk(d, "逾期", "2026-12-01")
        today = _mk(d, "今天", "2026-12-05")
        week = _mk(d, "本周", "2026-12-06")
        _mk(d, "下周", "2026-12-20")
        by_rule = {r: cid for cid, r in d.collection_rules().items()}
        assert d.collection_members(by_rule["due:overdue"],
                                    "2026-12-05") == [over]
        assert d.collection_members(by_rule["due:today"],
                                    "2026-12-05") == [today]
        assert d.collection_members(by_rule["due:week"],
                                    "2026-12-05") == [week]
    finally:
        d.close()


def test_rule_collection_rejects_manual_edit(cfg_fav, tmp_path):
    d = db_mod.Database(str(tmp_path / "fav3.db"))
    try:
        pid = d.create_project(customer="甲")
        cid = next(c for c, r in d.collection_rules().items()
                   if r == "due:today")
        with pytest.raises(ValueError):
            d.collection_add(cid, [pid])
        with pytest.raises(ValueError):
            d.collection_remove(cid, pid)
    finally:
        d.close()


def test_static_collection_still_works(cfg_fav, tmp_path):
    d = db_mod.Database(str(tmp_path / "fav4.db"))
    try:
        pid = d.create_project(customer="甲")
        cid = d.create_collection("我的重点")
        d.collection_add(cid, [pid])
        assert d.collection_members(cid) == [pid]
        d.collection_remove(cid, pid)
        assert d.collection_members(cid) == []
    finally:
        d.close()


def test_fav_cli_marks_dynamic(cfg_fav, tmp_path):
    d = db_mod.Database(str(tmp_path / "fav5.db"))
    try:
        _mk(d, "今天", "2026-12-05")
        rows = bc.cmd_fav_list(d)
        dyn = [r for r in rows if r[3]]
        assert len(dyn) == 3
        assert all(r[3].startswith("due:") for r in dyn)
        text = bc.due_text(d.due_projects("2026-12-05"))
        assert "今天" in text
    finally:
        d.close()


def test_migration_v5_adds_rule_column_and_seeds(cfg_fav, tmp_path):
    """v4 库（没有 rule 列）升到 v5：加列、预置三条、老夹原样保留。"""
    path = str(tmp_path / "old.db")
    d = db_mod.Database(path)
    cid = d.create_collection("老夹子")
    pid = d.create_project(customer="甲")
    d.collection_add(cid, [pid])
    d.close()

    conn = sqlite3.connect(path)
    with conn:
        # 模拟 v4：删掉预置的规则夹，再撤掉 rule 列
        conn.execute("DELETE FROM collections WHERE rule IS NOT NULL")
        conn.execute("ALTER TABLE collections DROP COLUMN rule")
        conn.execute("PRAGMA user_version=4")
    conn.close()

    with pytest.raises(db_migrate.NeedMigration):
        db_mod.Database(path)                 # 不带 migrate：只提示、不改库
    d = db_mod.Database(path, migrate=True)   # 迁移工具内部路径
    try:
        rules = d.collection_rules()
        assert sorted(rules.values()) == ["", "due:overdue", "due:today",
                                          "due:week"]
        assert d.collection_members(cid) == [pid]      # 老夹成员还在
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
    finally:
        d.close()


# ---------------- 快捷键（v6.5.1） ----------------

def test_hotkey_static_numbers_skip_dynamic():
    """Ctrl+1..9 只编号静态夹；动态规则夹不占号（保持老手感）。"""
    from pm_workbench.ui.app import fav_hotkey_target

    rows = [(1, "逾期未跟进", 0), (2, "今日待跟进", 0), (3, "本周待跟进", 0),
            (4, "我的重点", 2), (5, "二期", 1)]
    rules = {1: "due:overdue", 2: "due:today", 3: "due:week", 4: "", 5: ""}
    assert fav_hotkey_target(1, False, rows, rules) == ("static", 4)
    assert fav_hotkey_target(2, False, rows, rules) == ("static", 5)
    assert fav_hotkey_target(3, False, rows, rules) == ("none", None)
    assert fav_hotkey_target(0, False, rows, rules) == ("exit", None)


def test_hotkey_ctrl_alt_numbers_target_rules():
    """Ctrl+Alt+1/2/3 进入三条动态规则夹（顺序同列表：逾期/今日/本周）。"""
    from pm_workbench.ui.app import fav_hotkey_target

    rows = [(1, "逾期未跟进", 0), (2, "今日待跟进", 0), (3, "本周待跟进", 0),
            (4, "我的重点", 2)]
    rules = {1: "due:overdue", 2: "due:today", 3: "due:week", 4: ""}
    assert fav_hotkey_target(1, True, rows, rules) == ("rule", 1)
    assert fav_hotkey_target(2, True, rows, rules) == ("rule", 2)
    assert fav_hotkey_target(3, True, rows, rules) == ("rule", 3)
    assert fav_hotkey_target(4, True, rows, rules) == ("none", None)
    # Ctrl+Alt+0 不接管"退出"（退出只留给 Ctrl+0）
    assert fav_hotkey_target(0, True, rows, rules) == ("none", None)
