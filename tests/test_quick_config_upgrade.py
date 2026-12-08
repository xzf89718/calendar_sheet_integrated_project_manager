# -*- coding: utf-8 -*-
"""quick_config upgrade 的实测：拿几种真实形态的 fields.json 跑补全与格式化。

覆盖三种典型存量配置：
  ① 只有 fields（最早的手写形态）
  ② 有 fields + display_mainsheet，缺 date 段与新功能段
  ③ 当前完整配置（应当"不用补"，且格式化后仍稳定）
"""
import json

import pytest

from pm_workbench.tools.quick_config import upgrade_core as up

MINIMAL = {"fields": [
    {"name": "start_date", "label": "开始日期", "type": "date"},
    {"name": "customer", "label": "客户", "type": "text"},
    {"name": "stage", "label": "阶段", "type": "status",
     "choices": ["跟进中", "成单"]}]}

PARTIAL = {
    "product_name": "我的跟进表",
    "db_name": "mine.db",
    "fields": MINIMAL["fields"],
    "display_mainsheet": [{"name": "customer", "alias": "客户名", "on": True}],
    "search": {"fields": ["customer"]},
}


@pytest.mark.parametrize("case", ["minimal", "partial"])
def test_upgrade_completes_and_formats(case, tmp_path):
    data = {"minimal": MINIMAL, "partial": PARTIAL}[case]
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    _, lines = up.upgrade_file(str(p))
    out = json.loads(p.read_text(encoding="utf-8"))

    # 新功能段都补上了
    assert up.missing_features(out) == []
    assert out["search"]["fields"]                  # 只给字段，不硬塞 fts
    assert out["analysis"]["health"]["stale_days"] == 30
    assert out["calendar_dates"][0]["field"] == "start_date"

    # 键顺序统一（product_name / db_name 在最前，analysis 在最后）
    keys = list(out)
    assert keys.index("product_name") < keys.index("fields")
    assert keys.index("analysis") == len(keys) - 1

    # 只加不改
    if case == "partial":
        assert out["product_name"] == "我的跟进表"
        assert out["db_name"] == "mine.db"
        assert out["display_mainsheet"][0]["alias"] == "客户名"
    # 两类补全的文案要分开：开关段 vs 按字段推导
    assert any("补开关默认值" in x for x in lines)
    assert any("按现有字段推导补全" in x for x in lines)


def test_upgrade_is_idempotent_and_formats_cleanly(tmp_path):
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(MINIMAL, ensure_ascii=False), encoding="utf-8")
    up.upgrade_file(str(p))
    first = p.read_text(encoding="utf-8")
    _, lines = up.upgrade_file(str(p))
    assert p.read_text(encoding="utf-8") == first          # 一字不变
    assert lines == ["配置已经完整，没有需要补的段落"]
    assert "  " in first and first.endswith("\n")          # 两格缩进 + 行尾换行


def test_dry_run_reports_without_writing(tmp_path):
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(MINIMAL, ensure_ascii=False), encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    _, lines = up.upgrade_file(str(p), dry_run=True)
    assert p.read_text(encoding="utf-8") == before
    assert not list(tmp_path.glob("fields.json.bak_*"))
    assert any("dry-run" in x for x in lines)


def test_upgrade_on_real_configs_adds_only_what_is_used():
    """真实配置实测：只补应用真的会读的段，绝不凭空造 status 之类。"""
    import json
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent
    # 三份真实配置都已补全（v6.17.0 起），再跑 upgrade 应当什么都不加
    cases = {
        "fields.json": [],
        "example/qiuzhi_fields.json": [],
        "example/shiyan_fields.json": [],
    }
    for rel, expect in cases.items():
        data = json.loads((root / rel).read_text(encoding="utf-8"))
        new, changes = up.plan(data)
        added = [k for k in new if k not in data]
        assert added == expect, f"{rel}: 预期补 {expect}，实际补 {added}"
        assert "status" not in new            # 应用不读 status 段，别再往里塞
        # 已有段必须原样：calendar_dates / display_mainsheet / templates
        for key in ("calendar_dates", "display_mainsheet", "templates"):
            if key in data:
                assert new[key] == data[key], f"{rel}: {key} 被改动了"
        # search 段例外：只允许补 fts_search（v6.25.0 的纯开关），其余键一字不改
        for k2, v2 in (data.get("search") or {}).items():
            assert new["search"][k2] == v2, f"{rel}: search.{k2} 被改动了"
        assert new["search"].get("fts_search") is not None


def test_feature_sections_toggle_overwrite_fill_only_keeps():
    """v6.18.1：纯开关覆盖成最新默认；带用户内容的段只补缺、不覆盖。"""
    data = {"fields": [{"name": "a", "label": "A", "type": "text"}],
            "ui": {"default_view": "calendar", "my_own_key": 1},
            "analysis": {"health": {"stale_days": 5, "top": 3}},
            "favorites": {"enabled": False}}
    new, changes = up.plan(data)
    assert new["ui"]["default_view"] == "calendar"       # 用户偏好：保留
    assert new["ui"]["my_own_key"] == 1                  # 自加的键：保留
    assert new["analysis"]["health"]["stale_days"] == 5  # 用户调过的参数：保留
    assert new["favorites"]["enabled"] is True           # 纯开关：覆盖
    assert changes


def test_audit_lists_outdated_feature_keys():
    """configcheck：只报告开关项偏离默认值，不改数据。"""
    data = {"fields": [{"name": "a", "label": "A", "type": "text"}],
            "ui": {"default_view": "calendar"},
            "favorites": {"enabled": False}}
    lines = up.audit(data)
    assert any("ui.default_view" in x for x in lines)
    assert any("favorites.enabled" in x for x in lines)
    assert data["ui"]["default_view"] == "calendar"      # 审计不改数据


def test_upgrade_never_clobbers_user_values():
    """v6.18.1：路径/导入默认状态/日历模式/date_check/ui 窗口这些用户内容不许被覆盖。"""
    data = {
        "fields": [{"name": "a", "label": "A", "type": "text"},
                   {"name": "d", "label": "D", "type": "date"}],
        "import_default_status": "跟进中",
        "calendar_mode": "filtered",
        "backup": {"path": "D:/bak", "identifier": "我的备份"},
        "date_check": {"enabled": True, "fields": ["d"]},
        "ui": {"default_view": "calendar", "window": {"width": 900}},
        "favorites": {"enabled": False},          # 纯开关：可以被覆盖
    }
    new, _ = up.plan(data)
    assert new["import_default_status"] == "跟进中"
    assert new["calendar_mode"] == "filtered"
    assert new["backup"] == {"path": "D:/bak", "identifier": "我的备份"}
    assert new["date_check"] == {"enabled": True, "fields": ["d"]}
    assert new["ui"]["default_view"] == "calendar"
    assert new["ui"]["window"] == {"width": 900}
    assert new["favorites"]["enabled"] is True          # 开关按最新默认


def test_diff_report_lists_only_real_changes():
    """v6.18.1：升级前后逐键对比报告——只列真正变的键。"""
    before = {"product_name": "x", "fields": [{"name": "a"}],
              "calendar_mode": "filtered",
              "ui": {"default_view": "calendar", "window": {"width": 900}}}
    after = {"product_name": "x", "fields": [{"name": "a"}, {"name": "b"}],
             "calendar_mode": "filtered",
             "ui": {"default_view": "calendar", "window": {"width": 900}},
             "analysis": {"health": {"stale_days": 30}}}
    items = up.diff(before, after)
    paths = [(p, k) for p, k, _o, _n in items]
    assert ("analysis", "added") in paths
    assert ("fields", "changed") in paths
    assert not any(p.startswith("ui") for p, _k in paths)   # 没变的不列
    text = up.render_diff(items)
    assert "+ analysis" in text and "~ fields" in text
    assert up.render_diff([]) == "升级前后没有差异（配置已是最新）"


# ---------- v6.25.0：search.fts_search 也要跟着升级走 ----------

def test_upgrade_adds_fts_search_without_touching_search_fields():
    data = {"fields": [{"name": "a", "label": "A", "type": "text"}],
            "search": {"fields": ["a"], "fts": True}}
    new, changes = up.plan(data)
    assert new["search"]["fields"] == ["a"]
    assert new["search"]["fts"] is True
    assert new["search"]["fts_search"] is False      # 只补缺，默认不变行为
    assert any("fts_search" in x or "search" in x for x in changes)


def test_upgrade_never_overwrites_fts_search_true():
    """用户特意开的开关，升级不许关掉。"""
    data = {"fields": [{"name": "a", "label": "A", "type": "text"}],
            "search": {"fields": ["a"], "fts_search": True}}
    new, _ = up.plan(data)
    assert new["search"]["fts_search"] is True


def test_audit_reports_missing_fts_search():
    data = {"fields": [{"name": "a", "label": "A", "type": "text"}],
            "search": {"fields": ["a"]}}
    assert any("search.fts_search" in x for x in up.audit(data))


def test_format_keeps_note_keys_next_to_their_section():
    """说明键跟着它原来所在的段走，不许被统一格式化甩到文件末尾。"""
    data = {
        "_开头说明": "文件开头的话",
        "fields": [{"name": "a", "label": "A", "type": "text"}],
        "_fields说明": "字段怎么写",
        "ui": {"default_view": "calendar"},
        "_ui说明": "界面怎么调",
        "backup": {"path": "b"},
    }
    out = up.format_data(data)
    keys = list(out)
    assert keys == ["_开头说明", "fields", "_fields说明", "backup",
                    "ui", "_ui说明"], keys
