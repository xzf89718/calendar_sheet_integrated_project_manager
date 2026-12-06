# -*- coding: utf-8 -*-
"""core.parse_core（v5.14.0，原 quick_config.parse_core）：位置扫描 + 语法错中文翻译。

两条主线：
1. **位置要准**：`pos["ui.io.import_format"]` 必须真的指向那个键所在的行。
   断言方式很硬——拿行号去原文取那一行，看它是否包含这个键。
2. **语法错要说人话**：客户最常踩的六类（尾逗号、缺逗号、少冒号、字符串没闭合、
   多一个 JSON、中文标点）都要翻译成"第几行 + 怎么改"。
"""
import json
import pathlib

import pytest

from pm_workbench.core import parse_core as pc

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIGS = [ROOT / "fields.json"] + sorted((ROOT / "example").glob("*.json"))


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_positions_point_at_the_real_key(path):
    """每个记下来的键路径，行号上的那一行必须真的包含这个键。"""
    lines = _lines(path)
    data, pos = pc.load_file(str(path))
    assert pos, "应该扫出键位置"
    for key_path, lineno in pos.items():
        key = key_path.split(".")[-1].split("[")[0]
        assert 1 <= lineno <= len(lines)
        assert f'"{key}"' in lines[lineno - 1], \
            f"{path.name} {key_path} -> 第 {lineno} 行不是它：{lines[lineno - 1]!r}"
    assert isinstance(data, dict)


def test_nested_paths(tmp_path):
    text = json.dumps({
        "fields": [{"name": "a"}, {"name": "b"}],
        "ui": {"io": {"import_format": "excel"}},
        "calendar_dates": [{"field": "x"}],
    }, ensure_ascii=False, indent=2)
    pos = pc.scan_positions(text)
    lines = text.splitlines()
    for key_path in ("fields[0].name", "fields[1].name",
                     "ui.io.import_format", "calendar_dates[0].field"):
        lineno = pc.line_of(pos, key_path)
        assert lineno, f"没记到 {key_path}"
        key = key_path.split(".")[-1].split("[")[0]
        assert f'"{key}"' in lines[lineno - 1]


def test_escaped_and_unicode_keys():
    text = '{\n  "a\\"b": 1,\n  "中文键": {"内层": 2}\n}\n'
    pos = pc.scan_positions(text)
    assert pc.line_of(pos, 'a"b') == 2
    assert pc.line_of(pos, "中文键.内层") == 3


def test_missing_key_returns_none():
    pos = pc.scan_positions('{"a": 1}')
    assert pc.line_of(pos, "不存在的键") is None


@pytest.mark.parametrize("text,expect", [
    ('{\n  "a": 1,\n}\n', "逗号"),                 # 对象尾逗号
    ('{\n  "a": [1,]\n}\n', "逗号"),                # 数组尾逗号
    ('{\n  "a": 1\n  "b": 2\n}\n', "少了逗号"),      # 缺逗号
    ('{\n  "a" 1\n}\n', "少了冒号"),                # 少冒号
    ('{\n  "a": "未闭合\n}\n', "换行"),             # 字符串跨行
    ('{"a": 1}{"b": 2}', "后面还有内容"),            # 多一个 JSON
])
def test_syntax_errors_are_translated(text, expect):
    with pytest.raises(pc.ConfigSyntaxError) as ei:
        pc.load_text(text, "bad.json")
    msg = str(ei.value)
    assert msg.startswith("配置第 "), msg
    assert expect in msg, msg


def test_chinese_punctuation_is_called_out():
    """中文冒号：json 的报错看不懂，但真因就是它——要单独提示。"""
    with pytest.raises(pc.ConfigSyntaxError) as ei:
        pc.load_text('{\n  "a"：1\n}\n', "bad.json")
    assert "中文标点" in str(ei.value)


def test_snippet_shows_neighbour_lines():
    with pytest.raises(pc.ConfigSyntaxError) as ei:
        pc.load_text('{\n  "a": 1,\n}\n', "bad.json")
    text = str(ei.value)
    assert ">>" in text and "1 | {" in text and "3 | }" in text


def test_error_keeps_line_and_col_attributes():
    with pytest.raises(pc.ConfigSyntaxError) as ei:
        pc.load_text('{\n  "a": 1,\n}\n', "bad.json")
    assert ei.value.line == 2
    assert ei.value.col > 0
    assert ei.value.path == "bad.json"


def test_unknown_message_still_starts_in_chinese():
    """没收录的 json 措辞也必须中文打头，英文原文只在括号里。"""
    err = json.JSONDecodeError("Something brand new", '{"a": 1}', 1)
    out = pc.describe_error(err, '{"a": 1}', "x.json")
    assert str(out).startswith("配置第 1 行")
    assert "这一处的 JSON 写法不对" in str(out)


def test_valid_file_roundtrip_matches_json_loads():
    """解析结果必须与 json.loads 完全一致——扫描器不碰取值语义。"""
    for path in CONFIGS:
        text = path.read_text(encoding="utf-8")
        data, _pos = pc.load_text(text, path.name)
        assert data == json.loads(text)


def test_upgrade_fills_missing_sections(tmp_path):
    """upgrade：只补缺的段落，已有值一个都不改。"""
    import json

    from pm_workbench.tools.quick_config import upgrade_core

    minimal = {"fields": [
        {"name": "start_date", "label": "开始日期", "type": "date"},
        {"name": "customer", "label": "客户", "type": "text"},
        {"name": "stage", "label": "阶段", "type": "status",
         "choices": ["跟进中", "成单"]}],
        "db_name": "mine.db"}
    new, changes = upgrade_core.plan(minimal)
    assert any("display_mainsheet" in c for c in changes)
    assert new["db_name"] == "mine.db"                     # 已有值不改
    assert [d["name"] for d in new["display_mainsheet"]] == \
        ["id", "start_date", "customer", "stage"]
    assert new["calendar_dates"][0]["field"] == "start_date"
    assert new["search"]["fields"] == ["customer"]
    assert new["status"]["field"] == "stage"
    assert new["status"]["options"] == ["跟进中", "成单"]
    assert new["status"]["closed"] == ["成单"]                     # 无 status_closed 时取末项
    assert new["calendar_dates"][-1]["key"] == "append"            # 追加虚拟项
    assert new["default_sort"]["column"] == "start_date"

    # 再跑一次：已经没有可补的
    again, changes2 = upgrade_core.plan(new)
    assert changes2 == []


def test_upgrade_file_dry_run_and_backup(tmp_path):
    import json

    from pm_workbench.tools.quick_config import upgrade_core

    p = tmp_path / "fields.json"
    p.write_text(json.dumps({"fields": [
        {"name": "customer", "label": "客户", "type": "text"}]},
        ensure_ascii=False), encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    _, lines = upgrade_core.upgrade_file(str(p), dry_run=True)
    assert any("补全" in x for x in lines)
    assert p.read_text(encoding="utf-8") == before          # dry-run 不写盘

    _, lines = upgrade_core.upgrade_file(str(p))
    assert any("已写入" in x for x in lines)
    assert json.loads(p.read_text(encoding="utf-8"))["db_name"]
    backups = list(tmp_path.glob("fields.json.bak_*"))
    assert len(backups) == 1
