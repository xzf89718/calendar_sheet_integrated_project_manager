# -*- coding: utf-8 -*-
"""fields.json 配置校验器回归：validate_config_data 的错误逐条语义。

每个用例 = 一类坏配置 -> 期望的错误消息。校验器是纯函数，
不读文件不抛异常，这里直接喂 dict。
"""
import json

import pytest

from pm_workbench.core.config import validate_config_data
from conftest import minimal_config_data


def _base():
    return minimal_config_data()


def test_valid_minimal_passes():
    assert validate_config_data(_base()) == []


def test_root_not_dict():
    assert validate_config_data([1, 2]) != []


def test_fields_missing():
    d = _base()
    del d["fields"]
    errs = validate_config_data(d)
    assert any("fields" in e for e in errs)


def test_fields_empty():
    d = _base()
    d["fields"] = []
    assert any("fields" in e for e in validate_config_data(d))


def test_field_missing_name():
    d = _base()
    d["fields"][0] = {"label": "无名", "type": "text"}
    assert any("缺少 name" in e for e in validate_config_data(d))


def test_field_duplicate_name():
    d = _base()
    d["fields"][1] = dict(d["fields"][0])
    assert any("重复" in e for e in validate_config_data(d))


def test_field_name_case_insensitive_duplicate():
    """SQLite 列名不分大小写：Name 与 name 会撞成同一列，必须拦。"""
    d = _base()
    d["fields"].append({"name": "CUSTOMER", "label": "客户2", "type": "text"})
    errs = validate_config_data(d)
    assert any("重复" in e for e in errs)


def test_field_required_must_be_bool():
    """v6.23.3：required 只认布尔——写字符串会被当成"不是必填"，静默失效。"""
    d = _base()
    d["fields"][0]["required"] = "yes"
    assert any("required" in e for e in validate_config_data(d))


def test_field_required_bool_passes():
    d = _base()
    d["fields"][0]["required"] = True
    assert validate_config_data(d) == []


def test_field_name_reserved():
    """保留列名（程序自己用的 snapshots 固定列）不能当业务字段。"""
    for reserved in ("id", "project_id", "snapshot_at", "parent_id",
                     "changed_by", "change_summary", "recycled_at", "rowid"):
        d = _base()
        d["fields"].append({"name": reserved, "label": "X", "type": "text"})
        errs = validate_config_data(d)
        assert any("保留" in e and reserved in e for e in errs), reserved
    # 大小写变体同样拦
    d = _base()
    d["fields"].append({"name": "Project_ID", "label": "X", "type": "text"})
    assert any("保留" in e for e in validate_config_data(d))


def test_reserved_names_cover_db_base_columns():
    """保留名单必须覆盖 db 层真正用到的那批固定列（对账，防两边漂移）。"""
    from pm_workbench.core import db as db_mod
    from pm_workbench.core.config_rules import RESERVED_FIELD_NAMES
    missing = [c for c in db_mod.BASE_SNAPSHOT_COLUMNS
               if c not in RESERVED_FIELD_NAMES]
    assert missing == [], "保留名清单漏了 db 的固定列：" + "、".join(missing)
    assert "recycled_at" in RESERVED_FIELD_NAMES


def test_field_name_must_be_identifier():
    """建表语句直接拼列名：中文、空格、连字符、数字开头都会炸，必须拦在配置层。"""
    for bad in ("客户名", "accept date", "accept-date", "2col", "a.b", ""):
        d = _base()
        d["fields"].append({"name": bad, "label": "X", "type": "text"})
        errs = validate_config_data(d)
        assert errs, bad
        assert any("列名" in e or "缺少 name" in e for e in errs), (bad, errs)


def test_field_name_sql_keyword_is_rejected():
    d = _base()
    d["fields"].append({"name": "order", "label": "顺序", "type": "text"})
    assert any("SQL 关键字" in e for e in validate_config_data(d))


def test_field_name_normal_new_field_still_passes():
    """别把口子收过头：正常的英文新字段必须还能加。"""
    d = _base()
    d["fields"].append({"name": "accept_date", "label": "验收日期",
                        "type": "date"})
    assert validate_config_data(d) == []


def test_field_bad_type():
    d = _base()
    d["fields"][0]["type"] = "richtext"
    assert any("type 无效" in e for e in validate_config_data(d))


def test_status_required():
    d = _base()
    d["fields"] = [f for f in d["fields"] if f["name"] != "status"]
    assert any("type=status" in e for e in validate_config_data(d))


def test_status_unique():
    d = _base()
    d["fields"].append({"name": "status2", "label": "状态2",
                        "type": "status", "choices": ["a"]})
    assert any("只能有一个" in e for e in validate_config_data(d))


def test_status_closed_section_required():
    d = _base()
    del d["status_closed"]
    assert any("status_closed" in e for e in validate_config_data(d))


def test_status_closed_must_be_list():
    d = _base()
    d["status_closed"] = "赢单"
    assert any("status_closed" in e for e in validate_config_data(d))


def test_status_closed_empty_list_ok():
    d = _base()
    d["status_closed"] = []
    assert validate_config_data(d) == []


def test_calendar_dates_missing():
    d = _base()
    del d["calendar_dates"]
    assert any("calendar_dates" in e for e in validate_config_data(d))


def test_calendar_dates_empty():
    d = _base()
    d["calendar_dates"] = []
    assert any("calendar_dates" in e for e in validate_config_data(d))


def test_calendar_core_key_required():
    d = _base()
    d["calendar_dates"] = [e for e in d["calendar_dates"]
                           if e["key"] != "followup"]
    assert any("followup" in e for e in validate_config_data(d))


def test_calendar_key_duplicate():
    d = _base()
    d["calendar_dates"].append(dict(d["calendar_dates"][0]))
    assert any("key 重复" in e for e in validate_config_data(d))


def test_calendar_core_missing_field():
    d = _base()
    d["calendar_dates"][0].pop("field")
    assert any("必须绑定日期字段" in e for e in validate_config_data(d))


def test_calendar_core_unknown_field():
    d = _base()
    d["calendar_dates"][0]["field"] = "ghost"
    assert any("不存在的字段" in e for e in validate_config_data(d))


def test_calendar_core_non_date_field():
    d = _base()
    d["calendar_dates"][0]["field"] = "note"       # text 类型
    assert any("必须是 date 类型" in e
               for e in validate_config_data(d))


def test_calendar_append_must_not_bind_field():
    d = _base()
    d["calendar_dates"][3]["field"] = "note"
    assert any("append" in e for e in validate_config_data(d))


def test_calendar_custom_without_field():
    d = _base()
    d["calendar_dates"].append({"key": "ship", "label": "发货"})
    assert any("必须绑定日期字段" in e for e in validate_config_data(d))


def test_calendar_custom_occupied_field():
    d = _base()
    d["calendar_dates"].append({"key": "ship", "label": "发货",
                                "field": "start_date"})
    assert any("已被法定类别占用" in e for e in validate_config_data(d))


def test_date_check_unknown_field():
    d = _base()
    d["date_check"] = {"enabled": True, "fields": ["ghost"]}
    assert any("不存在的字段" in e for e in validate_config_data(d))


def test_date_check_non_date_field():
    d = _base()
    d["date_check"] = {"enabled": True, "fields": ["note"]}
    assert any("必须是 date 类型" in e for e in validate_config_data(d))


def test_date_check_not_object():
    d = _base()
    d["date_check"] = ["start_date"]
    assert any("date_check 必须是对象" in e for e in validate_config_data(d))


def test_favorites_enabled_not_bool():
    d = _base()
    d["favorites"] = {"enabled": "yes", "label": "收藏夹"}
    assert any("true/false" in e for e in validate_config_data(d))


def test_favorites_label_empty():
    d = _base()
    d["favorites"] = {"enabled": True, "label": "  "}
    assert any("label" in e for e in validate_config_data(d))


def test_favorites_not_object():
    d = _base()
    d["favorites"] = ["enabled"]
    assert any("favorites 必须是对象" in e for e in validate_config_data(d))


def test_weekly_template_columns_nonempty():
    d = _base()
    d["templates"] = [{"name": "周报", "kind": "weekly", "columns": []}]
    assert any("columns 不能为空" in e for e in validate_config_data(d))


def test_legacy_calendar_marker_passes():
    # 旧式配置（fields 里标 calendar 标记、无 calendar_dates 段）不拦
    d = _base()
    del d["calendar_dates"]
    for f in d["fields"]:
        f.pop("calendar", None)
    d["fields"][5]["calendar"] = "start"           # start_date
    assert validate_config_data(d) == []


# ---------- Config 类装载行为 ----------

def test_config_display_unknown_field_raises(tmp_path):
    d = _base()
    d["display_mainsheet"] = [{"name": "ghost", "on": True}]
    p = tmp_path / "fields.json"
    import json
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    from pm_workbench.core.config import Config
    with pytest.raises(ValueError, match="不存在的字段名"):
        Config(path=str(p))


def test_config_defaults_and_derived(cfg):
    assert cfg.field_defaults["start_date"] == "2026-01-01"
    assert cfg.name_fields == ["manufacturer", "customer", "product"]
    assert cfg.status_field == "status"
    assert cfg.calendar_mode == "all"
    assert cfg.render_limit == 300      # v6.6.0：默认 600 -> 300
    assert cfg.default_sort == {"column": "id", "desc": True}


# ---- v3.4.2：ui.calendar 每日条数上限（分视图）----

def test_calendar_limits_valid():
    d = _base()
    d.setdefault("ui", {})["calendar"] = {"max_per_day": 1,
                                          "max_per_day_view": 5}
    assert validate_config_data(d) == []


def test_calendar_limit_view_default_five_when_absent():
    """旧 fields.json 缺 max_per_day_view 键：校验放行（运行期按 5 处理）。"""
    d = _base()
    d.setdefault("ui", {})["calendar"] = {"max_per_day": 1}
    assert validate_config_data(d) == []


@pytest.mark.parametrize("bad", [0, 6, -1, "abc", True, 3.5])
def test_calendar_limit_out_of_range_or_bad_type(bad):
    d = _base()
    d.setdefault("ui", {})["calendar"] = {"max_per_day": 1,
                                          "max_per_day_view": bad}
    assert any("max_per_day_view" in e for e in validate_config_data(d))
    d2 = _base()
    d2.setdefault("ui", {})["calendar"] = {"max_per_day": bad,
                                           "max_per_day_view": 5}
    assert any("max_per_day" in e for e in validate_config_data(d2))


# ---- v3.9.0：ui.io 导入导出格式配置 ----

def test_ui_io_valid_values():
    d = _base()
    d.setdefault("ui", {})["io"] = {"import_format": "csv",
                                    "export_format": "excel",
                                    "weekly_format": "csv"}
    assert validate_config_data(d) == []


@pytest.mark.parametrize("bad", ["xlsx", "CSV", "", True, 1])
def test_ui_io_invalid_value_rejected(bad):
    d = _base()
    d.setdefault("ui", {})["io"] = {"export_format": bad}
    assert any("ui.io.export_format" in e for e in validate_config_data(d))


def test_io_format_default_excel(cfg):
    assert cfg.io_format("export_format") == "excel"
    assert cfg.io_format("weekly_format") == "excel"
    assert cfg.io_format("import_format") == "excel"

# ---------- v6.3.1：基础目录锚定（命令在哪个目录跑就用哪个目录的配置） ----------

def test_resolve_base_dir_prefers_env(tmp_path, monkeypatch):
    from pm_workbench.core.config import resolve_base_dir
    monkeypatch.setenv("PW_HOME", str(tmp_path))
    assert resolve_base_dir(cwd=str(tmp_path / "x")) == str(tmp_path)


def test_resolve_base_dir_uses_cwd_with_fields_json(tmp_path, monkeypatch):
    """当前目录里有 fields.json —— 单字命令在"数据目录"里跑就该用这一份。"""
    from pm_workbench.core.config import resolve_base_dir
    monkeypatch.delenv("PW_HOME", raising=False)
    (tmp_path / "fields.json").write_text("{}", encoding="utf-8")
    assert resolve_base_dir(cwd=str(tmp_path)) == str(tmp_path)


def test_resolve_base_dir_falls_back_to_package_root(tmp_path, monkeypatch):
    """当前目录没有 fields.json：源码运行回退到"包往上三级"（仓库根）。"""
    from pm_workbench.core import config
    monkeypatch.delenv("PW_HOME", raising=False)
    empty = tmp_path / "empty"
    empty.mkdir()
    got = config.resolve_base_dir(cwd=str(empty), frozen=False,
                                  pkg_file=str(tmp_path / "r" / "pm_workbench"
                                                / "core" / "config.py"))
    assert got == str(tmp_path / "r")


def test_resolve_base_dir_frozen_uses_exe_dir(tmp_path, monkeypatch):
    from pm_workbench.core.config import resolve_base_dir
    monkeypatch.delenv("PW_HOME", raising=False)
    exe = tmp_path / "dist" / "sales_pm.exe"
    assert resolve_base_dir(cwd=str(tmp_path), frozen=True,
                           exe=str(exe)) == str(tmp_path / "dist")


def test_cli_in_data_dir_uses_that_dir(tmp_path):
    """端到端：在只有 fields.json 的目录里跑 CLI，库要长在这个目录里。"""
    import subprocess
    import sys

    from conftest import mod_path, sub_env

    data = minimal_config_data(db_name="anchor.db")
    (tmp_path / "fields.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", mod_path("workbench_ui"), "list"],
                       cwd=str(tmp_path), capture_output=True, encoding="utf-8",
                       errors="replace", env=sub_env(), timeout=120)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "anchor.db").exists(), "库没长在当前目录里"



def test_issues_cover_search_and_analysis_sections():
    """v6.17.0：客户自己改 search/analysis 段，错了要指到键上。"""
    import json

    from pm_workbench.core import config_rules

    base = {"fields": [{"name": "note", "label": "正文", "type": "text"},
                       {"name": "when", "label": "日期", "type": "date"}],
            "search": {"fts": "yes", "fts_fields": ["nope", "when"]},
            "analysis": {"health": {"stale_days": 0, "top": "x",
                                    "buckets": [[8, None, "b"],
                                                [0, 7, ""]]}}}
    issues = config_rules.validate_config_issues(base)
    paths = {i["path"] for i in issues}
    assert "search.fts" in paths
    assert "search.fts_fields.nope" in paths
    assert "search.fts_fields.when" in paths          # date 不是长文本
    assert "analysis.health.stale_days" in paths
    assert "analysis.health.top" in paths
    assert any("buckets[" in p for p in paths)

    # 正确的配置一条都不报
    ok = {"fields": base["fields"],
          "search": {"fts": True, "fts_fields": ["note"]},
          "analysis": {"health": {"stale_days": 30, "top": 10,
                                  "buckets": [[0, 7, "近"], [8, None, "远"]]}}}
    assert [i for i in config_rules.validate_config_issues(ok)
            if i["path"].startswith(("search", "analysis"))] == []
