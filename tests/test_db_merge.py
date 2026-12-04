# -*- coding: utf-8 -*-
"""跨库合并的入口层（v5.23.0 起只剩三方合并）。

这里守三件事：plan 阶段只读、字段指纹的稳定与敏感、**旧覆盖式计划文件
（format=1）被明确拒绝**——那套语义会丢 source 历史，v5.23.0 已连实现一起删掉。
三方合并的行为本身在 test_merge_plan_v2 / test_merge_apply_v2 / test_merge_approve_v2。
"""
import hashlib
import json
import os

import pytest

import db as db_mod
from config import Config
from db_merge import merge_core as core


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


def test_fields_fingerprint_is_stable_and_sensitive(tmp_path):
    """字段指纹：同配置稳定；数据定义段一变就变（合并据此判断两边是不是一个产品）。"""
    from conftest import minimal_config_data
    base = minimal_config_data()

    def fp(data):
        stamp = hashlib.md5(
            json.dumps(data, ensure_ascii=False).encode("utf-8")).hexdigest()
        path = tmp_path / f"fields_{stamp}.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return core.fields_fingerprint(Config(path=str(path)))

    fp_a = fp(base)
    assert fp_a == fp(base)
    assert len(fp_a) == 16

    changed = json.loads(json.dumps(base))
    changed["fields"][0]["type"] = "int" if changed["fields"][0]["type"] != "int" \
        else "text"
    assert fp(changed) != fp_a


def _write_plan(path, fmt):
    path.write_text(json.dumps({
        "format": fmt,
        "tool_version": "5.4.0",
        "created_at": "2026-01-01 00:00:00",
        "target": {"path": "A.db", "fields_fp": "x"},
        "source": {"path": "B.db", "fields_fp": "x"},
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

    # render_review 也不能给老计划渲染出一份"看着能执行"的 md
    with pytest.raises(core.MergeError):
        core.render_review({"format": core.FORMAT_V1})


def test_unknown_plan_format_is_rejected(tmp_path):
    plan_path = _write_plan(tmp_path / "weird.json", 99)
    with pytest.raises(core.MergeError) as ei:
        core.load_plan(plan_path)
    assert "格式不支持" in str(ei.value)
