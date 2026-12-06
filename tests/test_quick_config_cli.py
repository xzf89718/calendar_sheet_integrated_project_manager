# -*- coding: utf-8 -*-
"""quick_config CLI（v5.16.0）：check（含库列预检）与 explain。

用 `main(argv)` 直接调，不起子进程——这两个命令都是纯读，没有副作用。
"""
import json
import pathlib

import pytest

import pm_workbench.core.db as db_mod
from conftest import minimal_config_data
from pm_workbench.tools.quick_config import __main__ as cli

ROOT = pathlib.Path(__file__).resolve().parent.parent
GOOD = (ROOT / "fields.json").read_text(encoding="utf-8")


def _write(tmp_path, text, name="cfg.json"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def _data():
    return json.loads(GOOD)


# 库是用 conftest 的最小配置建的（SNAPSHOT_FIELDS 被 patch 过），所以预检也要
# 拿同一份配置去比，否则字段名天然对不上
def _minimal_text(**over):
    return json.dumps(minimal_config_data(**over), ensure_ascii=False, indent=1)


def test_check_good_config_exits_zero(tmp_path, capsys):
    path = _write(tmp_path, GOOD)
    assert cli.main(["check", "--path", path]) == 0
    assert "配置校验通过" in capsys.readouterr().out


def test_check_bad_config_exits_one_and_points_at_line(tmp_path, capsys):
    bad = GOOD.replace('"name": "customer"', '"name": "start_date"', 1)
    path = _write(tmp_path, bad)
    assert cli.main(["check", "--path", path]) == 1
    out = capsys.readouterr().out
    assert "配置校验未通过" in out
    assert "第 " in out and "字段名重复" in out


def test_check_missing_file(tmp_path, capsys):
    assert cli.main(["check", "--path", str(tmp_path / "没有.json")]) == 1
    assert "读不到文件" in capsys.readouterr().err


def test_check_with_db_reports_missing_and_extra_columns(cfg, tmp_path, capsys):
    """库列预检：新增字段会提示"首次启动自动补列"，删掉的字段提示列还在。"""
    db_path = str(tmp_path / "t.db")
    database = db_mod.Database(db_path)
    database.create_project(customer="甲")
    database.close()

    data = json.loads(_minimal_text())
    data["fields"].append({"name": "budget", "label": "预算", "type": "float"})
    data["fields"] = [f for f in data["fields"] if f.get("name") != "qty"]
    path = _write(tmp_path, json.dumps(data, ensure_ascii=False, indent=1))
    assert cli.main(["check", "--path", path, "--db", db_path]) == 0
    out = capsys.readouterr().out
    assert "缺 1 个字段对应的列：budget" in out
    assert "自动补上" in out
    assert "已不存在：qty" in out


def test_check_with_db_all_match(cfg, tmp_path, capsys):
    db_path = str(tmp_path / "t.db")
    db_mod.Database(db_path).close()
    path = _write(tmp_path, _minimal_text())
    assert cli.main(["check", "--path", path, "--db", db_path]) == 0
    assert "库结构与 fields.json 一致" in capsys.readouterr().out


def test_check_reports_fts_column_mismatch(cfg, tmp_path, capsys):
    """改 search.fts_fields 不会自动重建索引：check --db 要指出来（v6.19.0）。"""
    db_path = str(tmp_path / "fts.db")
    db_mod.Database(db_path).close()      # 按 cfg 建库：索引覆盖全部 text 字段
    data = minimal_config_data()
    data["search"] = {"fts": True, "fts_fields": ["customer"]}
    path = _write(tmp_path, json.dumps(data, ensure_ascii=False))
    assert cli.main(["check", "--path", path, "--db", db_path]) == 0
    out = capsys.readouterr().out
    assert "全文索引列与配置不一致" in out
    assert "db_migrate reindex" in out


def test_check_with_missing_db_file(tmp_path, capsys):
    path = _write(tmp_path, GOOD)
    assert cli.main(["check", "--path", path, "--db",
                     str(tmp_path / "没有.db")]) == 1
    assert "库预检失败" in capsys.readouterr().err


def test_check_does_not_touch_the_db(cfg, tmp_path):
    """预检是只读的：库文件的 mtime 与内容都不该变。"""
    db_path = pathlib.Path(tmp_path / "t.db")
    database = db_mod.Database(str(db_path))
    database.create_project(customer="甲")
    database.close()
    before = db_path.stat().st_mtime_ns
    path = _write(tmp_path, _minimal_text())
    cli.main(["check", "--path", path, "--db", str(db_path)])
    assert db_path.stat().st_mtime_ns == before


def test_explain_field(tmp_path, capsys):
    path = _write(tmp_path, GOOD)
    assert cli.main(["explain", "city", "--path", path]) == 0
    out = capsys.readouterr().out
    assert "字段 city（城市）" in out and "type：text" in out


def test_explain_top_level_key_with_note(tmp_path, capsys):
    data = _data()
    data["_recycle_bin说明"] = "回收站开关"
    path = _write(tmp_path, json.dumps(data, ensure_ascii=False, indent=1))
    assert cli.main(["explain", "recycle_bin", "--path", path]) == 0
    out = capsys.readouterr().out
    assert "顶层键 recycle_bin" in out and "回收站开关" in out


def test_explain_dotted_path(tmp_path, capsys):
    path = _write(tmp_path, GOOD)
    assert cli.main(["explain", "ui.io", "--path", path]) == 0
    assert "import_format" in capsys.readouterr().out


def test_explain_unknown_key_lists_candidates(tmp_path, capsys):
    path = _write(tmp_path, GOOD)
    assert cli.main(["explain", "不存在的键", "--path", path]) == 1
    err = capsys.readouterr().err
    assert "找不到" in err and "字段名：" in err


def test_explain_refuses_broken_config(tmp_path, capsys):
    path = _write(tmp_path, '{\n  "a": 1,\n}\n')
    assert cli.main(["explain", "a", "--path", path]) == 1
    assert "先跑 check 修好" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["check", "--no-such-flag"],
                                  ["explain"]])
def test_bad_arguments_exit_two(argv):
    with pytest.raises(SystemExit) as ei:
        cli.main(argv)
    assert ei.value.code == 2


# ---------- init 与 gui（v5.19.0 起；v5.21.0 把 edit 改名 gui） ----------

def test_init_writes_valid_template(tmp_path, capsys):
    out = tmp_path / "template_fields.json"
    assert cli.main(["init", "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "已生成配置模板" in capsys.readouterr().out
    assert "product_name" in text and "_fields说明" in text
    assert cli.main(["check", "--path", str(out)]) == 0


def test_init_refuses_overwrite_without_force(tmp_path, capsys):
    out = tmp_path / "t.json"
    assert cli.main(["init", "--out", str(out)]) == 0
    assert cli.main(["init", "--out", str(out)]) == 1
    assert "已存在" in capsys.readouterr().err
    assert cli.main(["init", "--out", str(out), "--force"]) == 0


def test_gui_requires_existing_file(tmp_path, capsys):
    assert cli.main(["gui", "--path", str(tmp_path / "没有.json")]) == 1
    assert "读不到配置文件" in capsys.readouterr().err


def test_gui_delegates_to_editor(tmp_path, monkeypatch):
    """gui 只负责"找文件 + 交给界面"，界面本身由 test_quick_config_gui 覆盖。"""
    path = tmp_path / "fields.json"
    path.write_text(GOOD, encoding="utf-8")
    from pm_workbench.tools.quick_config import edit_gui
    called = {}

    def fake_run(p):
        called["path"] = p
        return 0

    monkeypatch.setattr(edit_gui, "run_editor", fake_run)
    assert cli.main(["gui", "--path", str(path)]) == 0
    assert called["path"] == str(path)


# ---------- 不带子命令：打印用法，不许悄悄开图形界面 ----------
def test_no_subcommand_prints_usage_and_never_opens_gui(monkeypatch, capsys):
    from pm_workbench.tools.quick_config import edit_gui

    def boom(path):
        raise AssertionError("没写子命令不该开图形界面")

    monkeypatch.setattr(edit_gui, "run_editor", boom)
    assert cli.main([]) == 2
    out = capsys.readouterr().out
    assert "usage: quick_config" in out
    assert "quick_config gui" in out
