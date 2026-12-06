# -*- coding: utf-8 -*-
"""配置编辑器的图形界面（方案 B）：只改值、保存前校验、写前备份。

这些用例真的建 Tk 窗口（不 mainloop），改控件变量后走一遍保存流程——因为
"界面上的值真的进了文件"是唯一值得断言的东西。无显示环境自动跳过。
"""
import json
import os

import pytest

tk = pytest.importorskip("tkinter")

from pm_workbench.tools.quick_config import edit_gui

BASE = {
    "product_name": "旧产品",
    "db_name": "old.db",
    "_product_name说明": "注释要活下来",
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


@pytest.fixture()
def cfg_file(tmp_path):
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(BASE, ensure_ascii=False, indent=1) + "\n",
                 encoding="utf-8")
    return p


@pytest.fixture()
def app(cfg_file, monkeypatch):
    """建窗口；把确认框打成"总是同意"，否则测试会卡在弹窗上。"""
    monkeypatch.setattr(edit_gui.messagebox, "askyesno",
                        lambda *a, **k: True)
    monkeypatch.setattr(edit_gui.messagebox, "showerror",
                        lambda *a, **k: None)
    a = edit_gui.EditorApp(str(cfg_file))
    yield a
    a.destroy()


def _close(app):
    app.update_idletasks()


def test_window_loads_all_sections(app):
    _close(app)
    tabs = [app.nb.tab(i, "text") for i in range(app.nb.index("end"))]
    assert tabs == ["基本信息", "字段", "日历类别", "开关与界面"]
    assert len(app.field_vars) == len(BASE["fields"])
    assert len(app.cal_vars) == len(BASE["calendar_dates"])
    assert len(app.switch_vars) == len(edit_gui.edit_core.EDITABLE_SWITCHES)


def test_status_field_is_readonly_in_ui(app):
    _close(app)
    status_row = [r for r in app.field_vars if r["index"] == 2][0]
    assert status_row["editable"] is False


def test_collect_reports_only_changes(app):
    _close(app)
    assert app._collect()["top"] == {}
    app.top_vars["product_name"].set("新产品")
    changes = app._collect()
    assert changes["top"] == {"product_name": "新产品"}


def test_save_writes_file_and_backs_up(app, cfg_file):
    _close(app)
    app.top_vars["product_name"].set("编辑器改的")
    app.field_vars[0]["label"].set("客户名")
    app.cal_vars[0]["label"].set("立项")
    app.new_fields.append({"name": "budget", "label": "预算",
                           "type": "float"})
    app._save()
    text = cfg_file.read_text(encoding="utf-8")
    assert "编辑器改的" in text
    assert '"客户名"' in text
    assert '"立项"' in text
    assert '"budget"' in text
    assert "_product_name说明" in text          # 注释没被吃掉
    assert [f for f in os.listdir(cfg_file.parent) if ".bak_" in f]


def test_save_rejects_invalid_choice_value(app, cfg_file):
    """下拉框被赋了非法值（模拟异常输入）：保存要拒绝，文件不动。"""
    _close(app)
    before = cfg_file.read_text(encoding="utf-8")
    app.switch_vars["ui.default_view"].set("不存在的视图")
    app._save()
    assert cfg_file.read_text(encoding="utf-8") == before


def test_new_field_duplicate_name_is_reported(app):
    """走界面上的"新增字段"通道时，重名应当被挡住（不写进待新增清单）。"""
    _close(app)
    dlg_result = {"name": "customer", "label": "重复", "type": "text",
                  "choices": ""}

    class _FakeDialog:
        def __init__(self, master):
            self.result = dlg_result

    orig = edit_gui.NewFieldDialog
    edit_gui.NewFieldDialog = _FakeDialog
    try:
        app.wait_window = lambda *a, **k: None
        app._add_field()
    finally:
        edit_gui.NewFieldDialog = orig
    assert app.new_fields == []


def test_switch_tab_shows_default_for_missing_key(app):
    """第四页：配置里没写的项要显示默认值（用户报的"模式空了"）。"""
    _close(app)
    assert app.switch_vars["ui.default_view"].get() == "aggregate"


def test_field_row_has_multiline_control(app):
    _close(app)
    assert all("lines" in row for row in app.field_vars)
    assert app.field_vars[0]["lines"].get() == "0"       # 默认单行


def test_save_multiline_and_missing_switch(app, cfg_file):
    _close(app)
    app.switch_vars["ui.default_view"].set("calendar")
    app.field_vars[0]["lines"].set("8")
    app._save()
    text = cfg_file.read_text(encoding="utf-8")
    assert '"default_view": "calendar"' in text
    assert '"max_lines": 8' in text


def test_run_editor_tells_the_user_it_is_opening(tmp_path, capsys,
                                                 monkeypatch):
    """启动前先打一行提示——否则命令阻塞在 mainloop 里，看起来像卡死。"""
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(BASE, ensure_ascii=False, indent=1) + "\n",
                 encoding="utf-8")

    class _FakeApp:
        failed = False

        def __init__(self, path):
            self.path = path

        def mainloop(self):
            return None

    monkeypatch.setattr(edit_gui, "EditorApp", _FakeApp)
    assert edit_gui.run_editor(str(p)) == 0
    out = capsys.readouterr().out
    assert "正在打开配置编辑器" in out
    assert "窗口关闭后命令才返回" in out


def test_broken_config_prints_instead_of_modal_dialog(tmp_path, capsys):
    """载入失败不能弹模态框（mainloop 之前弹框 = 用户看到"命令卡死"）。"""
    p = tmp_path / "fields.json"
    p.write_text("{ 坏掉", encoding="utf-8")
    app = edit_gui.EditorApp(str(p))
    err = capsys.readouterr().err
    assert "读不了配置" in err
    assert app.failed is True
    app.destroy()


# ---------- 生成模板按钮 ----------

def test_template_button_creates_file_and_can_switch(tmp_path, monkeypatch,
                                                     cfg_file, capsys):
    """点"生成模板…"→ 选路径 → 生成模板；问"要不要打开"时选是 → 界面切过去。"""
    monkeypatch.setattr(edit_gui.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(edit_gui.messagebox, "showerror",
                        lambda *a, **k: None)
    target = tmp_path / "template_fields.json"
    monkeypatch.setattr(edit_gui.filedialog, "asksaveasfilename",
                        lambda **k: str(target))
    app = edit_gui.EditorApp(str(cfg_file))
    try:
        app._make_template()
        assert target.exists()
        assert "product_name" in target.read_text(encoding="utf-8")
        # 切换过去继续编辑：标题与数据都指向模板
        assert app.cfg_path == str(target)
        assert "template_fields.json" in app.title()
        assert [f["name"] for f in app.model["fields"]][:2] == ["customer",
                                                               "product"]
    finally:
        app.destroy()


def test_template_button_respects_cancel(tmp_path, monkeypatch, cfg_file):
    """文件选择框点了取消：不生成、不改路径。"""
    monkeypatch.setattr(edit_gui.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(edit_gui.filedialog, "asksaveasfilename",
                        lambda **k: "")
    app = edit_gui.EditorApp(str(cfg_file))
    try:
        before = app.cfg_path
        app._make_template()
        assert app.cfg_path == before
        assert not (tmp_path / "template_fields.json").exists()
    finally:
        app.destroy()


def test_template_button_asks_before_overwrite(tmp_path, monkeypatch,
                                               cfg_file):
    """目标文件已存在、用户点"不覆盖"：原文件内容不变。"""
    target = tmp_path / "template_fields.json"
    target.write_text("原样保留", encoding="utf-8")
    monkeypatch.setattr(edit_gui.filedialog, "asksaveasfilename",
                        lambda **k: str(target))
    monkeypatch.setattr(edit_gui.messagebox, "askyesno", lambda *a, **k: False)
    app = edit_gui.EditorApp(str(cfg_file))
    try:
        app._make_template()
        assert target.read_text(encoding="utf-8") == "原样保留"
    finally:
        app.destroy()


def test_save_button_is_visible(app):
    """保存按钮必须钉在窗口内（反向 pack 顺序会把它挤出可见区）。"""
    _close(app)
    app.update()
    btn = app.save_btn
    assert btn.cget("text") == "保存"
    assert btn.winfo_ismapped()
    assert (btn.winfo_rooty() + btn.winfo_height()
            <= app.winfo_rooty() + app.winfo_height())
