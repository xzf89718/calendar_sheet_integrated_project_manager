# -*- coding: utf-8 -*-
"""quick_config.lint_core（v5.15.0）：规则照旧，只多给"第几行 + 怎么改"。

规则一条没重写——问题全部来自 `config.validate_config_issues()`（启动路径用的
是同一份），这里只负责补行号、渲染片段。所以断言分两层：
① 行号指对了（拿行号去原文取那一行）；
② 消息文本与 `validate_config_data()` 完全一致（不会两套口径）。
"""
import json

import pm_workbench.core.config as _config
from pm_workbench.tools.quick_config import lint_core

VALID = """{
  "product_name": "测试",
  "fields": [
    {
      "name": "customer",
      "label": "客户",
      "type": "text"
    },
    {
      "name": "start_date",
      "label": "开始日期",
      "type": "date"
    },
    {
      "name": "status",
      "label": "状态",
      "type": "status",
      "choices": ["进行中"]
    }
  ],
  "status_closed": [],
  "calendar_dates": [
    {"key": "start", "field": "start_date", "label": "开始", "color": "#1b5e20"},
    {"key": "followup", "field": "start_date", "label": "跟进", "color": "#1565c0"},
    {"key": "close", "field": "start_date", "label": "关闭", "color": "#c62828"},
    {"key": "append", "label": "追加", "color": "#6a1b9a"}
  ]
}
"""


def _line_of(text, needle, nth=1):
    seen = 0
    for i, ln in enumerate(text.splitlines(), 1):
        if needle in ln:
            seen += 1
            if seen == nth:
                return i
    raise AssertionError(f"测试文本里找不到 {needle!r}")


def _issue(result, keyword):
    return [i for i in result["issues"] if keyword in i["message"]][0]


def test_valid_config_passes():
    result = lint_core.check_text(VALID)
    assert result["ok"], result["issues"]
    assert lint_core.render_report(result) == "配置校验通过：fields.json 无错误"


def test_duplicate_field_points_at_the_second_name():
    text = VALID.replace('"name": "start_date"', '"name": "customer"', 1)
    result = lint_core.check_text(text)
    assert not result["ok"]
    issue = _issue(result, "字段名重复")
    assert issue["line"] == _line_of(text, '"name": "customer"', nth=2)
    assert '"name": "customer"' in text.splitlines()[issue["line"] - 1]


def test_bad_type_points_at_type_line():
    text = VALID.replace('"type": "text"', '"type": "txt"', 1)
    result = lint_core.check_text(text)
    issue = _issue(result, "type 无效")
    assert issue["line"] == _line_of(text, '"type": "txt"')
    assert "txt" in issue["message"]


def test_calendar_binding_points_at_field_line():
    """日期类别绑到非 date 字段：行号要指向 calendar_dates 里那一行 field。"""
    text = VALID.replace('{"key": "start", "field": "start_date"',
                         '{"key": "start", "field": "customer"', 1)
    result = lint_core.check_text(text)
    issue = _issue(result, "绑定的字段必须是 date 类型")
    assert issue["line"] == _line_of(text, '"key": "start"')
    assert "customer" in issue["message"]


def test_missing_section_has_no_line_but_still_reported():
    data = json.loads(VALID)
    del data["status_closed"]
    text = json.dumps(data, ensure_ascii=False, indent=2)
    result = lint_core.check_text(text)
    issue = _issue(result, "status_closed")
    assert issue["line"] is None
    rendered = lint_core.format_issue(issue, text.splitlines())
    assert rendered.startswith("（整个文件层面）：")
    assert "段必须在" in rendered


def test_syntax_error_is_reported_with_line():
    text = VALID.replace('"product_name": "测试",', '"product_name": "测试",,', 1)
    result = lint_core.check_text(text)
    assert not result["ok"]
    assert result["issues"][0]["line"] == _line_of(text, '"product_name"')
    assert "第 " in result["issues"][0]["message"]


def test_hint_and_snippet_are_rendered():
    text = VALID.replace('"type": "text"', '"type": "txt"', 1)
    result = lint_core.check_text(text)
    out = lint_core.render_report(result, text)
    assert "type 只能是" in out                 # 建议
    assert '"type": "txt"' in out               # 出错那一行的原文


def test_messages_match_startup_path():
    """同一份规则：lint 的 message 与 validate_config_data 的文本逐字一致。"""
    text = VALID.replace('"type": "text"', '"type": "txt"', 1)
    data = json.loads(text)
    assert [i["message"] for i in lint_core.check_text(text)["issues"]] == \
        _config.validate_config_data(data)


def test_real_fields_json_passes():
    """仓库里的 fields.json 必须一条问题都没有（它是我们自己的基线）。

    走 PROJECT_ROOT 拼绝对路径：以前写相对路径 "fields.json"，只有从仓库根
    跑 pytest 时才成立，换个 cwd 就红（v6.26.0 修）。
    """
    from conftest import PROJECT_ROOT
    result = lint_core.check_file(str(PROJECT_ROOT / "fields.json"))
    assert result["ok"], [i["message"] for i in result["issues"]]


def test_single_loader_used_everywhere(tmp_path):
    """v6.18.2：读配置只有一个入口——语法错与规则错都是同一套 issue。"""
    from pm_workbench.tools.quick_config import lint_core, upgrade_core

    bad = tmp_path / "bad.json"
    bad.write_text("{bad json", encoding="utf-8")
    data, result = lint_core.load(str(bad))
    assert data is None and not result["ok"]
    assert "列" in result["issues"][0]["message"] or "行" in result["issues"][0]["message"]

    # upgrade 读坏文件时，给的是同一套人话，而不是 traceback
    _, lines = upgrade_core.upgrade_file(str(bad), dry_run=True)
    assert any("配置读不了" in x for x in lines)
    assert any("行" in x for x in lines)
