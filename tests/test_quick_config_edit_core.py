# -*- coding: utf-8 -*-
"""配置编辑器（方案 B）的纯逻辑：只改值、结构只读、写前校验、写前备份。

三条硬要求：
① 只改值：字段 name/type、status 字段、日历绑定一律拒绝；
② 写前校验：改完不合法就放弃保存，原文件一个字节不动；
③ 写前备份：成功保存会留 `<文件>.bak_时间戳`，并且只保留最近 N 份。
"""
import json
import os

import pytest

from pm_workbench.tools.quick_config import edit_core, init_core, lint_core

BASE = {
    "product_name": "旧产品",
    "db_name": "old.db",
    "_product_name说明": "这行注释必须活下来",
    "fields": [
        {"name": "customer", "label": "客户", "type": "text"},
        {"name": "start_date", "label": "开始日期", "type": "date"},
        {"name": "status", "label": "状态", "type": "status",
         "choices": ["进行中", "赢单"]},
    ],
    "status_closed": ["赢单"],
    "calendar_dates": [
        {"key": "start", "field": "start_date", "label": "开始",
         "color": "#2e7d32", "show_calendar": True},
        {"key": "followup", "field": "start_date", "label": "跟进",
         "color": "#1565c0"},
        {"key": "close", "field": "start_date", "label": "关闭",
         "color": "#c62828"},
        {"key": "append", "label": "追加", "color": "#6a1b9a"},
    ],
    "ui": {"show_icon": False, "default_view": "aggregate",
           "calendar": {"max_per_day": 1, "max_per_day_view": 3}},
}


def _text(data=None):
    return json.dumps(data or BASE, ensure_ascii=False, indent=1) + "\n"


def _model(tmp_path, data=None):
    p = tmp_path / "fields.json"
    p.write_text(_text(data), encoding="utf-8")
    return p, edit_core.build_model(p.read_text(encoding="utf-8"), str(p))


def test_model_lists_editable_parts(tmp_path):
    _p, m = _model(tmp_path)
    assert [t["path"] for t in m["top"]] == ["product_name", "db_name"]
    assert len(m["switches"]) == len(edit_core.EDITABLE_SWITCHES)
    assert [f["name"] for f in m["fields"]] == ["customer", "start_date",
                                                "status"]
    assert m["fields"][2]["editable"] is False        # status 只读
    assert [c["key"] for c in m["calendar"]] == ["start", "followup",
                                                 "close", "append"]
    assert m["calendar"][0]["line"] > 0               # 行号可用于定位


def test_apply_value_changes_keeps_comments_and_order(tmp_path):
    _p, m = _model(tmp_path)
    data = m["data"]
    edit_core.apply_changes(data, {
        "top": {"product_name": "新产品"},
        "switch": {"ui.show_icon": True, "ui.calendar.max_per_day": 2},
        "field": {0: {"label": "客户名"}},
        "calendar": {0: {"label": "立项", "color": "#000000",
                         "show_calendar": False}},
        "new_fields": [{"name": "budget", "label": "预算", "type": "float"}],
    })
    text = edit_core.render_text(data)
    assert data["product_name"] == "新产品"
    assert data["ui"]["calendar"]["max_per_day"] == 2
    assert data["calendar_dates"][0]["show_calendar"] is False
    assert [f["name"] for f in data["fields"]][-1] == "budget"
    assert '"_product_name说明"' in text or "_product_name说明" in text
    assert text.index("product_name") < text.index("db_name")   # 顺序不变
    assert lint_core.check_text(text)["ok"]


@pytest.mark.parametrize("changes,keyword", [
    ({"field": {0: {"name": "x"}}}, "name"),
    ({"field": {0: {"type": "int"}}}, "type"),
    ({"field": {2: {"label": "改状态"}}}, "status"),
    ({"calendar": {0: {"field": "customer"}}}, "field"),
    ({"switch": {"ui.nope": 1}}, "不提供编辑"),
    ({"top": {"db_name_2": "x"}}, "不提供编辑"),
])
def test_structural_edits_are_rejected(tmp_path, changes, keyword):
    _p, m = _model(tmp_path)
    with pytest.raises(ValueError) as ei:
        edit_core.apply_changes(m["data"], changes)
    assert keyword in str(ei.value)


def test_new_field_needs_unique_name_and_choice_values(tmp_path):
    _p, m = _model(tmp_path)
    with pytest.raises(ValueError):
        edit_core.apply_changes(m["data"], {"new_fields": [
            {"name": "customer", "type": "text"}]})     # 重名
    with pytest.raises(ValueError):
        edit_core.apply_changes(m["data"], {"new_fields": [
            {"name": "stage", "type": "choice"}]})      # choice 没给值
    with pytest.raises(ValueError):
        edit_core.apply_changes(m["data"], {"new_fields": [
            {"name": "x", "type": "status"}]})          # status 不开放


def test_out_of_range_value_rejected_before_save(tmp_path):
    """越界的值在"改"这一步就被拦住，根本走不到保存。"""
    _p, m = _model(tmp_path)
    with pytest.raises(ValueError) as ei:
        edit_core.apply_changes(m["data"],
                                {"switch": {"ui.calendar.max_per_day": 9}})
    assert "1~5" in str(ei.value)


def test_invalid_result_is_not_saved(tmp_path):
    """能改出来、但过不了校验的结果：save 必须放弃，原文件与备份都不动。"""
    p, m = _model(tmp_path)
    before = p.read_text(encoding="utf-8")
    data = m["data"]
    data["fields"].append({"name": "status2", "label": "状态2",
                           "type": "status"})     # 两个 status -> 校验会拒
    with pytest.raises(ValueError) as ei:
        edit_core.save(str(p), data)
    assert "已放弃保存" in str(ei.value)
    assert p.read_text(encoding="utf-8") == before    # 原文件没动
    assert not [f for f in os.listdir(tmp_path) if ".bak_" in f]


def test_save_writes_and_backs_up(tmp_path):
    p, m = _model(tmp_path)
    data = m["data"]
    edit_core.apply_changes(data, {"top": {"product_name": "新产品"}})
    path, backup = edit_core.save(str(p), data)
    assert "新产品" in p.read_text(encoding="utf-8")
    assert os.path.exists(backup)
    assert "旧产品" in open(backup, encoding="utf-8").read()
    assert not os.path.exists(str(p) + ".tmp")         # 临时文件不残留


def test_backups_are_pruned(tmp_path):
    p, m = _model(tmp_path)
    data = m["data"]
    for _ in range(edit_core.KEEP_BACKUPS + 3):
        edit_core.backup_file(str(p))
    left = [f for f in os.listdir(tmp_path) if ".bak_" in f]
    assert len(left) == edit_core.KEEP_BACKUPS       # 只留最近 N 份


def test_init_template_passes_check_and_refuses_overwrite(tmp_path):
    out = tmp_path / init_core.TEMPLATE_NAME
    path, lines = init_core.write_template(str(out))
    assert lines > 30
    text = out.read_text(encoding="utf-8")
    assert lint_core.check_text(text)["ok"]
    assert "_fields说明" in text and "calendar_dates" in text
    with pytest.raises(FileExistsError):
        init_core.write_template(str(out))
    # --force 才能覆盖
    init_core.write_template(str(out), force=True)


def test_init_template_is_editable_by_the_editor(tmp_path):
    """模板能被编辑器打开并直接改值——两边用的同一套模型。"""
    out = tmp_path / "t.json"
    init_core.write_template(str(out))
    m = edit_core.build_model(out.read_text(encoding="utf-8"), str(out))
    data = m["data"]
    edit_core.apply_changes(data, {"top": {"product_name": "模板改过的"}})
    assert lint_core.check_text(edit_core.render_text(data))["ok"]


# ---------- 缺省项要显示"默认值"，不能空白 ----------

def _model_without_default_view(tmp_path):
    data = json.loads(_text())
    data["ui"].pop("default_view", None)
    return _model(tmp_path, data)


def test_missing_switch_shows_documented_default(tmp_path):
    """ui.default_view 在 fields.json 里没写时，界面要显示默认 aggregate。"""
    _p, m = _model_without_default_view(tmp_path)
    row = [s for s in m["switches"] if s["path"] == "ui.default_view"][0]
    assert row["unset"] is True
    assert row["value"] == "aggregate"          # 与程序内置默认一致
    assert edit_core.SWITCH_DEFAULTS["ui.default_view"] == "aggregate"


def test_setting_a_missing_switch_writes_it(tmp_path):
    _p, m = _model_without_default_view(tmp_path)
    data = m["data"]
    assert "default_view" not in data["ui"]
    edit_core.apply_changes(data, {"switch": {"ui.default_view": "calendar"}})
    assert data["ui"]["default_view"] == "calendar"
    assert lint_core.check_text(edit_core.render_text(data))["ok"]


def test_max_lines_is_editable_and_removable(tmp_path):
    data = json.loads(_text())
    data["fields"][0]["max_lines"] = 5
    _p = tmp_path / "fields.json"
    _p.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                  encoding="utf-8")
    m = edit_core.build_model(_p.read_text(encoding="utf-8"), str(_p))
    assert m["fields"][0]["max_lines"] == 5
    d = m["data"]
    edit_core.apply_changes(d, {"field": {0: {"max_lines": 8}}})
    assert d["fields"][0]["max_lines"] == 8
    edit_core.apply_changes(d, {"field": {0: {"max_lines": 0}}})   # 0 = 单行
    assert "max_lines" not in d["fields"][0]
