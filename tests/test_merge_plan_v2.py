# -*- coding: utf-8 -*-
"""三方合并的计划层（v5.10.0，FORMAT_V2）：动作分类、冲突三列值、md 呈现。

造数据的方式和 test_merge_judge 一样：把库文件复制成两份，两边各自往前推。
apply 层还没接（S4），这里只验证"计划说得对不对"。
"""
import json
import shutil

import pm_workbench.core.db as db_mod
from pm_workbench.tools.db_merge import judge_core as judge
from pm_workbench.tools.db_merge import merge_core as core


def _fork(tmp_path):
    """A 库建两个项目 -> 复制成 B -> 返回 (A, B, 主项目 id, 备项目 id)。"""
    a = db_mod.Database(str(tmp_path / "A.db"))
    pid = a.create_project(customer="甲", product="A型", amount=100)
    pid2 = a.create_project(customer="乙", product="B型")
    a.close()
    shutil.copy2(tmp_path / "A.db", tmp_path / "B.db")
    a = db_mod.Database(str(tmp_path / "A.db"))
    b = db_mod.Database(str(tmp_path / "B.db"))
    return a, b, pid, pid2


def _plan(a, b, tmp_path):
    return core.build_plan_3way(a, b, str(tmp_path / "A.db"),
                                str(tmp_path / "B.db"))


def _by_type(plan, kind):
    return [x for x in plan["actions"] if x["type"] == kind]


def test_plan_format_and_actions(cfg, tmp_path):
    a, b, pid, pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)          # 分叉
        b.add_snapshot(pid, product="C型")
        a.add_snapshot(pid2, note="只有 target 推进")   # 快进 source
        b.create_project(customer="丙")               # source 独有
        plan = _plan(a, b, tmp_path)
        assert plan["format"] == core.FORMAT_V2
        kinds = {x["type"] for x in plan["actions"]}
        assert kinds == {"merge_project", "fast_forward_source", "import_project"}
        assert all(x["auto"] for x in plan["actions"])   # 这组场景没有冲突
        assert len(plan["summary"]) >= 3
    finally:
        a.close()
        b.close()


def test_same_project_produces_no_action(cfg, tmp_path):
    a, b, _pid, _pid2 = _fork(tmp_path)
    try:
        plan = _plan(a, b, tmp_path)
        assert plan["actions"] == []
    finally:
        a.close()
        b.close()


def test_deleted_on_target_is_conflict_not_import(cfg_rec, tmp_path):
    """target 删了、source 还活：必须是删除冲突，**不能**当成"source 独有的项目"。

    这条曾经写错过：判据用了"两边都有这个项目"，而删除后项目行已经没了，
    于是它掉进 import_project，会把已删除的项目偷偷搬回 target。
    """
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.delete_project(pid)
        plan = _plan(a, b, tmp_path)
        assert _by_type(plan, "import_project") == []
        conf = _by_type(plan, "deletion_conflict")
        assert len(conf) == 1
        assert conf[0]["detail"]["side"] == "target_deleted"
        assert conf[0]["auto"] is False
        assert conf[0]["approve"] is None
    finally:
        a.close()
        b.close()


def test_deleted_on_source_is_conflict(cfg_rec, tmp_path):
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        b.delete_project(pid)
        plan = _plan(a, b, tmp_path)
        conf = _by_type(plan, "deletion_conflict")
        assert [x["detail"]["side"] for x in conf] == ["source_deleted"]
        assert _by_type(plan, "import_to_source") == []
    finally:
        a.close()
        b.close()


def test_field_conflict_carries_three_values(cfg, tmp_path):
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        plan = _plan(a, b, tmp_path)
        merges = _by_type(plan, "merge_project")
        confs = _by_type(plan, "field_conflict")
        assert len(merges) == 1 and len(confs) == 1
        c = confs[0]
        assert c["detail"]["field"] == "amount"
        assert (c["detail"]["base"], c["detail"]["target"],
                c["detail"]["source"]) == (100.0, 120.0, 150.0)
        assert c["resolution"] is None
        assert c["of"] == merges[0]["id"]      # 挂在哪个合并动作上
        assert c["auto"] is False
        # 合并动作本身仍然是 auto：它的可执行性由冲突的裁决决定
        assert merges[0]["auto"] is True
    finally:
        a.close()
        b.close()


def test_merge_project_reports_history_from_source(cfg, tmp_path):
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, product="C型")
        b.add_snapshot(pid, product="D型")        # source 领先两条
        plan = _plan(a, b, tmp_path)
        merge = _by_type(plan, "merge_project")[0]
        assert merge["detail"]["new_from_source"] == 2
        assert merge["detail"]["base"]
        assert judge.effective_values  # 只是别让 import 被 lint 判成没用
    finally:
        a.close()
        b.close()


def test_fingerprint_ignores_resolution(cfg, tmp_path):
    """裁决结果不参与动作指纹：裁决不该让计划失效，改动作内容才该。"""
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        plan = _plan(a, b, tmp_path)
        before = core.actions_fingerprint(plan)
        for act in plan["actions"]:
            if act["type"] == "field_conflict":
                act["resolution"] = "source"
        assert core.actions_fingerprint(plan) == before
        plan["actions"][0]["detail"]["base"] = "改一下"
        assert core.actions_fingerprint(plan) != before
    finally:
        a.close()
        b.close()


def test_markdown_shows_conflict_table(cfg, tmp_path):
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        md = core.render_review(_plan(a, b, tmp_path))
        assert "三方合并" in md
        assert "| 动作 | 项目 | 字段 | base | target | source | 裁决 |" in md
        assert "| 100.0 | 120.0 | 150.0 | 未裁决 |" in md
        assert "历史不会丢" in md
        assert "--take-target" in md and "--set" in md
    finally:
        a.close()
        b.close()


def test_write_and_load_plan_roundtrip(cfg, tmp_path):
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        plan = _plan(a, b, tmp_path)
        json_path, md_path = core.write_plan(plan, str(tmp_path / "p.json"))
        loaded = core.load_plan(json_path)
        assert loaded["format"] == core.FORMAT_V2
        assert loaded["actions_fp"] == plan["actions_fp"]
        assert json.loads(open(json_path, encoding="utf-8").read())["format"] == 2
        assert open(md_path, encoding="utf-8").read().startswith("# 合并计划")
    finally:
        a.close()
        b.close()


# ---------- v5.20.2：动作编号要能看出类型 ----------

def test_action_ids_carry_type_prefix(cfg, tmp_path):
    """id 不是 A01/A02 那种纯序号，而是 类型前缀-序号，用户一眼能懂。"""
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        b.create_project(customer="只在 B")
        plan = _plan(a, b, tmp_path)
        ids = {x["type"]: x["id"] for x in plan["actions"]}
        assert ids["import_project"].startswith("IMP-")
        assert ids["merge_project"].startswith("MRG-")
        assert ids["field_conflict"].startswith("FLD-")
        # 同一类型内序号从 01 起、互不重复
        for kind in ("IMP", "MRG", "FLD"):
            same = [x["id"] for x in plan["actions"]
                    if x["id"].startswith(kind + "-")]
            assert same == sorted(same)
            assert len(set(same)) == len(same)
    finally:
        a.close()
        b.close()


def test_action_labels_are_chinese(cfg, tmp_path):
    """每个动作类型都有中文名，GUI/终端不显示 fast_forward_source 这种。"""
    for kind in core.ACTION_PREFIX:
        assert core.ACTION_LABELS.get(kind), kind
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, note="往前一步")     # 让 source 落后 -> FFS
        plan = _plan(a, b, tmp_path)
        md = core.render_review(plan)
        assert "source 快进" in md
        assert "fast_forward_source" not in md   # 表格里只给中文
        assert "动作编号 = 类型前缀" in md       # 顶部有编号说明
    finally:
        a.close()
        b.close()


def test_old_style_ids_still_approved(cfg, tmp_path):
    """老计划文件里的 A01 这类 id 仍然能裁决——只按字符串匹配，不强制重生成。"""
    a, b, pid, _pid2 = _fork(tmp_path)
    try:
        a.add_snapshot(pid, amount=120)
        b.add_snapshot(pid, amount=150)
        plan = _plan(a, b, tmp_path)
        for act in plan["actions"]:                 # 手工改回旧形态
            act["id"] = "A" + act["id"].split("-")[1]
        core.approve_plan_3way(plan, all_ok=True)
        for act in plan["actions"]:
            if act["type"] == "field_conflict":
                core.approve_plan_3way(plan, take_target=[act["id"]])
        assert core.unresolved_actions(plan) == []
    finally:
        a.close()
        b.close()
