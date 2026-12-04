# -*- coding: utf-8 -*-
"""跨库合并的入口层（v5.23.0 起只剩三方合并）。

守四件事：plan 阶段只读、**合并前先校对两个库的列与 fields.json 对不对得上**、
旧覆盖式计划文件（format=1）被明确拒绝、未知格式被拒绝。
三方合并的行为本身在 test_merge_plan_v2 / test_merge_apply_v2 / test_merge_approve_v2。
"""
import hashlib
import json
import os
import sqlite3

import pytest

import pm_workbench.core.db as db_mod
from pm_workbench.core.config import Config
from pm_workbench.tools.db_merge import merge_core as core


@pytest.fixture()
def two_dbs(tmp_path):
    """两个库：target=甲，source=乙，各自带数据。"""
    t = db_mod.Database(str(tmp_path / "A.db"))
    s = db_mod.Database(str(tmp_path / "B.db"))
    yield t, s
    t.close()
    s.close()


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _rebuild_snapshots(path, change):
    """按 change(列名, 声明类型) 改写 snapshots 表的列定义，模拟另一个形态的库。"""
    conn = sqlite3.connect(path)
    try:
        cols = [(r[1], r[2]) for r in conn.execute("PRAGMA table_info(snapshots)")]
        keep = [(n, t) for n, t in cols if change(n, t)]
        with conn:
            conn.execute(f"CREATE TABLE snapshots_new ("
                         f"{', '.join(f'{n} {t}' for n, t in keep)})")
            names = ", ".join(n for n, _ in keep)
            conn.execute(f"INSERT INTO snapshots_new ({names}) "
                         f"SELECT {names} FROM snapshots")
            conn.execute("DROP TABLE snapshots")
            conn.execute("ALTER TABLE snapshots_new RENAME TO snapshots")
    finally:
        conn.close()


def test_plan_is_readonly(two_dbs, tmp_path):
    """plan 阶段绝不写库（两个文件 sha256 不变），并同时产出 .json 与 .md。"""
    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")
    a_path = str(tmp_path / "A.db")
    b_path = str(tmp_path / "B.db")
    before = (_sha(a_path), _sha(b_path))

    plan = core.build_plan_3way(t, s, target_path=a_path, source_path=b_path)
    json_path, md_path = core.write_plan(plan, str(tmp_path / "p.json"))

    assert (_sha(a_path), _sha(b_path)) == before
    assert os.path.exists(json_path) and os.path.exists(md_path)
    assert plan["format"] == core.FORMAT_V2
    assert plan["actions_fp"] and plan["preconditions"]["target_state_fp"]
    assert "历史不会丢" in open(md_path, encoding="utf-8").read()


# ---------- 能不能合，先看列（v5.23.1） ----------

def test_check_passes_when_both_dbs_match_config(cfg, two_dbs, tmp_path):
    """两个库都是这份配置建的：没有意见，且校对本身不改库文件。"""
    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")
    a_path, b_path = str(tmp_path / "A.db"), str(tmp_path / "B.db")
    before = (_sha(a_path), _sha(b_path))

    assert core.check_pair(a_path, b_path) == []
    assert (_sha(a_path), _sha(b_path)) == before      # mode=ro 打开，一个字节不动


def test_missing_column_blocks_merge(cfg, two_dbs, tmp_path):
    """source 少了配置要求的列 -> 报出库名与列名（不能被"开库补列"糊过去）。"""
    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")
    _rebuild_snapshots(str(tmp_path / "B.db"),
                       lambda n, _t: n != "amount")

    problems = core.check_pair(str(tmp_path / "A.db"), str(tmp_path / "B.db"))
    assert len(problems) == 1
    assert "B.db" in problems[0] and "amount" in problems[0]
    # 校对发生在开库之前：被指名的是 B.db，而 A.db 没有问题
    assert "A.db" not in problems[0]


def test_type_mismatch_blocks_merge(cfg, two_dbs, tmp_path):
    """同名列但类型不同（REAL vs TEXT）-> 报出列名与两边的类型。"""
    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")
    _rebuild_snapshots(str(tmp_path / "B.db"),
                       lambda n, _t: True)
    conn = sqlite3.connect(str(tmp_path / "B.db"))
    with conn:            # amount 改成 TEXT
        conn.execute("ALTER TABLE snapshots ADD COLUMN tmp_amount TEXT")
        conn.execute("UPDATE snapshots SET tmp_amount = amount")
        conn.execute("ALTER TABLE snapshots DROP COLUMN amount")
        conn.execute("ALTER TABLE snapshots RENAME COLUMN tmp_amount TO amount")
    conn.close()

    problems = core.check_pair(str(tmp_path / "A.db"), str(tmp_path / "B.db"))
    assert len(problems) == 1
    assert "amount" in problems[0]
    assert "TEXT" in problems[0] and "REAL" in problems[0]


def test_extra_column_is_not_a_problem(cfg, two_dbs, tmp_path):
    """库里有配置没提到的列（历史残留/别的产品）不算不一致——合并按配置取列。"""
    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")
    conn = sqlite3.connect(str(tmp_path / "A.db"))
    with conn:
        conn.execute("ALTER TABLE snapshots ADD COLUMN 老字段 TEXT")
    conn.close()
    assert core.check_pair(str(tmp_path / "A.db"), str(tmp_path / "B.db")) == []


def test_two_json_files_are_cross_checked(cfg, two_dbs, tmp_path):
    """各给一份 fields.json 时，两份自己的字段定义也要核一遍（工作流的约定）。"""
    from conftest import minimal_config_data

    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")

    def write(sub, data):
        path = tmp_path / sub / "fields.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return Config(path=str(path))

    cfg_a = write("a", minimal_config_data())
    raw_b = minimal_config_data()
    raw_b["fields"] = [f for f in raw_b["fields"] if f["name"] != "note"]
    for f in raw_b["fields"]:            # amount: float -> text
        if f["name"] == "amount":
            f["type"] = "text"
    cfg_b = write("b", raw_b)

    problems = core.check_pair(str(tmp_path / "A.db"), str(tmp_path / "B.db"),
                               cfg_a, cfg_b)
    joined = "\n".join(problems)
    assert "note" in joined              # 只在 target 的 json 里
    assert "amount" in joined            # 两份 json 类型不同


def test_check_command_exit_codes(cfg, two_dbs, tmp_path, capsys):
    """`python -m pm_workbench.tools.db_merge check`：能合返回 0，列对不上返回 1 并列出问题。"""
    from pm_workbench.tools.db_merge import __main__ as cli

    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")
    a_path, b_path = str(tmp_path / "A.db"), str(tmp_path / "B.db")
    assert cli.main(["check", "--target", a_path, "--source", b_path]) == 0
    assert "可以合并" in capsys.readouterr().out

    _rebuild_snapshots(b_path, lambda n, _t: n != "product")
    assert cli.main(["check", "--target", a_path, "--source", b_path]) == 1
    err = capsys.readouterr().err
    assert "不能合并" in err and "product" in err


def test_plan_command_refuses_before_opening(cfg, two_dbs, tmp_path, capsys):
    """`plan` 在开库之前就拒绝：缺列的库连一个字节都不会被补列改掉。"""
    from pm_workbench.tools.db_merge import __main__ as cli

    t, s = two_dbs
    t.create_project(customer="甲")
    s.create_project(customer="乙")
    a_path, b_path = str(tmp_path / "A.db"), str(tmp_path / "B.db")
    _rebuild_snapshots(b_path, lambda n, _t: n != "qty")
    before = _sha(b_path)

    code = cli.main(["plan", "--target", a_path, "--source", b_path,
                     "--out", str(tmp_path / "p.json")])
    assert code == 1
    assert "qty" in capsys.readouterr().err
    assert _sha(b_path) == before                 # 没被开库补列


# ---------- 旧计划文件 ----------

def _write_plan(path, fmt):
    path.write_text(json.dumps({
        "format": fmt,
        "tool_version": "5.4.0",
        "created_at": "2026-01-01 00:00:00",
        "target": {"path": "A.db"},
        "source": {"path": "B.db"},
        "summary": [],
        "preconditions": {"target_state_fp": "x", "source_state_fp": "x"},
        "actions": [],
        "actions_fp": "x",
    }), encoding="utf-8")
    return str(path)


def test_old_overwrite_plan_is_rejected(tmp_path):
    """v5.11.0 之前的老计划（format=1）必须被明确拒绝，并告诉人怎么重来。"""
    plan_path = _write_plan(tmp_path / "old.json", core.FORMAT_V1)
    with pytest.raises(core.MergeError) as ei:
        core.load_plan(plan_path)
    msg = str(ei.value)
    assert "v5.11.0" in msg and "重新生成计划" in msg

    with pytest.raises(core.MergeError):
        core.render_review({"format": core.FORMAT_V1})


def test_unknown_plan_format_is_rejected(tmp_path):
    plan_path = _write_plan(tmp_path / "weird.json", 99)
    with pytest.raises(core.MergeError) as ei:
        core.load_plan(plan_path)
    assert "格式不支持" in str(ei.value)
