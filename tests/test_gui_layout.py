# -*- coding: utf-8 -*-
"""L2 GUI 布局防回归：把两次历史 pack 顺序 BUG 变成永久测试。

运行前提：需要 DISPLAY（xvfb-run）；断言一律用 winfo/pack 几何，
不做像素对比。历史 BUG 备忘：
  v2.7.2  收藏夹横幅必须钉在分页行"共 N 条"左边（before= 钉位）
  v2.7.3  分页行 lrow 必须第一个 pack + side="bottom"，否则小窗口被吞
  v2.7.3  reader 历史横幅是 root 直接子部件，before=left_wrap 钉顶
"""
import os

import pytest

tk = pytest.importorskip("tkinter",
                         reason="tkinter 不可用，跳过 GUI 用例")

pytestmark = pytest.mark.skipif(
    not os.environ.get("DISPLAY") and os.name != "nt",
    reason="无 DISPLAY（用 xvfb-run 运行）")


@pytest.fixture()
def app(seeded, tmp_path):
    from pm_workbench.ui import app as _gui
    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "test.db"))
    a.geometry("1100x640")            # 交接文档实测尺寸，900x520 布局退化
    # update() 才处理窗口映射（Windows 必需；X11 自动 map 的隐式
    # 依赖曾导致 L2 在 Windows 上报"底部分页行不可见"）
    a.update()
    a.update_idletasks()
    yield a
    a.destroy()


@pytest.fixture()
def app_fav(cfg_fav, tmp_path):
    """收藏夹开启的主窗口 + 两个项目。"""
    from pm_workbench.ui import app as _gui
    from pm_workbench.core.db import Database
    db = Database(str(tmp_path / "fav.db"))
    db.create_project(manufacturer="甲", status="进行中")
    db.create_project(manufacturer="乙", status="进行中")
    db.close()
    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "fav.db"))
    a.geometry("1100x640")
    a.update()
    a.update_idletasks()
    yield a
    a.destroy()


# ---------- v2.7.3：底部分页行（lrow）第一个 pack + side=bottom ----------

def test_lrow_packed_first_and_bottom(app):
    lrow = app.limit_lbl.master
    assert lrow.pack_info()["side"] == "bottom"
    # pack_slaves() 顺序 = 打包顺序：lrow 必须排第一（先于 area/tree），
    # 否则 expand 的表格会把它挤没 —— v2.7.3 修复的回归锁
    assert lrow.master.pack_slaves()[0] is lrow


def test_bottom_row_visible_at_1100x640(app):
    # 非最大化、交接文档实测尺寸下，"共 N 条"必须真实可见
    assert app.limit_lbl.winfo_ismapped()
    assert app.limit_lbl.winfo_height() > 0


# ---------- v2.7.2：收藏夹横幅钉在"共 N 条"左边 ----------

def test_fav_mode_banner_pinned(app_fav):
    a = app_fav
    cid = a.db.create_collection("重点")
    ids = a.db.query_project_ids()
    # 先查项目 id 再加进夹（顺序反了会加空集，空夹会弹 messagebox 阻塞）
    a.db.collection_add(cid, ids)
    assert a.db.collection_projects(cid) == ids
    a._enter_favorites(cid, "重点")
    a.update()                           # pack + 映射都刷新后再断言
    a.update_idletasks()
    try:
        assert a.fav_ids == set(ids)
        assert a.fav_coll == (cid, "重点")
        assert a.fav_banner.winfo_manager() == "pack"
        # 钉位：横幅排在 limit_lbl 之前（before=limit_lbl 的回归锁）
        order = a.fav_banner.master.pack_slaves()
        assert order.index(a.fav_banner) < order.index(a.limit_lbl)
        # 模式横幅随分页行可见（v2.7.3 小窗口不被吞的组合验证）
        assert a.fav_banner.winfo_ismapped()
        assert a.fav_remove_btn.cget("state") == "normal"
    finally:
        a._exit_favorites()
    assert a.fav_banner.winfo_manager() == ""
    assert a.fav_ids is None


def test_fav_empty_collection_does_not_enter(app_fav, monkeypatch):
    a = app_fav
    calls = []
    # 无 WM 环境下 messagebox 会永久阻塞，必须打桩（只记录不弹窗）
    monkeypatch.setattr(
        __import__("pm_workbench.ui.app", fromlist=["app"]).messagebox,
        "showinfo", lambda *ar, **kw: calls.append(ar))
    cid = a.db.create_collection("空夹")
    a._enter_favorites(cid, "空夹")
    assert a.fav_ids is None and len(calls) == 1


# ---------- v3.3.3：收藏夹面板"打开"按钮（无障碍，照顾无法双击的用户） ----------

def test_fav_dialog_has_open_button(app_fav):
    """打开按钮 = 双击夹名的等价路径：存在、可点、回调进入筛选。"""
    from pm_workbench.ui.app import FavoritesDialog
    a = app_fav
    entered = []
    dlg = FavoritesDialog(a, a.db,
                          on_enter=lambda cid, name: entered.append((cid, name)),
                          on_changed=lambda: None)
    try:
        a.update()
        # 按钮嵌在 btns Frame 里，递归收集全部后代 Button
        stack, btns = list(dlg.winfo_children()), []
        while stack:
            w = stack.pop()
            stack.extend(w.winfo_children())
            if w.winfo_class() == "Button":
                btns.append(w)
        texts = [str(b.cget("text")) for b in btns]
        assert "打开" in texts
        cid = a.db.create_collection("重点")
        a.db.collection_add(cid, a.db.query_project_ids())
        dlg._reload(keep_cid=cid)
        dlg._enter()          # 与"打开"按钮 command 同一入口
        assert entered == [(cid, "重点")]
    finally:
        dlg._on_close()


# ---------- v3.3.5：收藏夹模式下 导入/导出 置灰（纯索引视图语义） ----------

def test_fav_mode_greys_import_export(app_fav):
    a = app_fav
    cid = a.db.create_collection("重点")
    a.db.collection_add(cid, a.db.query_project_ids())
    a._enter_favorites(cid, "重点")
    a.update()
    try:
        assert a.import_btn.cget("state") == "disabled"
        assert a.export_btn.cget("state") == "disabled"
    finally:
        a._exit_favorites()
    a.update()
    assert a.import_btn.cget("state") == "normal"
    assert a.export_btn.cget("state") == "normal"


def test_fav_exit_keeps_weekly_grey(app_fav):
    """周报+收藏夹叠加：退出收藏夹后仍在周报模式，导入导出保持置灰。"""
    a = app_fav
    a._toggle_mode()                       # 进入周报模式
    cid = a.db.create_collection("重点")
    a.db.collection_add(cid, a.db.query_project_ids())
    a._enter_favorites(cid, "重点")
    a._exit_favorites()
    a.update()
    assert a.import_btn.cget("state") == "disabled"
    assert a.export_btn.cget("state") == "disabled"


# ---------- reader：历史横幅钉在内容区最上方 ----------

def test_reader_banner_pinned_to_top(app):
    from pm_workbench.ui.reader import ProjectReader
    pid = app.db.create_project(manufacturer="甲", status="进行中")
    app.db.add_snapshot(pid, manufacturer="甲", status="进行中",
                        note="第二次")
    r = ProjectReader(app, app.db, pid)
    try:
        assert r.banner.winfo_manager() == ""     # 初始隐藏
        r.listbox.selection_set(0)                # 选最早一条历史
        r._view_selected()
        assert r.viewing_hist is True
        assert r.banner.winfo_manager() == "pack"
        # 横幅是 root 的直接子部件，且钉在 left_wrap 之前（v2.7.3）
        assert r.banner.master is r.left_wrap.master
        order = r.banner.master.pack_slaves()
        assert order.index(r.banner) < order.index(r.left_wrap)
        r._show_latest()
        assert r.banner.winfo_manager() == ""
    finally:
        r.grab_release()
        r.destroy()


def test_reader_buttons_pinned_outside_scroll(app):
    """v6.33.3：详情窗「编辑/添加跟进」「删除项目」固定在面板底部，随内容滚动的是字段。"""
    from pm_workbench.ui.reader import ProjectReader

    pid = app.db.create_project(manufacturer="甲", status="进行中")
    r = ProjectReader(app, app.db, pid)
    try:
        edit = _find_button(r, "编辑/添加跟进")
        delete = _find_button(r, "删除项目")
        assert edit is not None and delete is not None

        def ancestors(w):
            out = []
            while w is not None:
                out.append(w)
                w = getattr(w, "master", None)
            return out

        for b in (edit, delete):
            assert not any(isinstance(w, tk.Canvas) for w in ancestors(b))
            assert b.master.master is r.left_wrap
        r.geometry("820x300")
        r.update()
        r.update_idletasks()
        for b in (edit, delete):
            assert b.winfo_ismapped()
            assert (b.winfo_rooty() + b.winfo_height()
                    <= r.winfo_rooty() + r.winfo_height() + 2)
    finally:
        r.grab_release()
        r.destroy()


def _export_with_dir(app, monkeypatch, tmp_path):
    """v3.9.1：GUI 导出 = 选输出文件夹（askdirectory），格式只按
    ui.io.export_format 配置来，不回写。"""
    from pm_workbench.ui import app as _gui
    monkeypatch.setattr(_gui.filedialog, "askdirectory",
                        lambda **kw: str(tmp_path))
    monkeypatch.setattr(_gui.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(_gui.messagebox, "showerror", lambda *a, **k: None)
    monkeypatch.setattr(app, "_pick_template",
                        lambda *_a, **_k: {"name": "全选", "columns": [
                            ("客户", "customer", None)]})
    app._export()


def test_gui_export_csv_per_config(app, tmp_path, monkeypatch):
    """ui.io.export_format=csv → GUI 导出 csv（utf-8-sig），自动命名。"""
    from pm_workbench.ui import app as _gui
    _gui.CFG.io_ui["export_format"] = "csv"
    try:
        _export_with_dir(app, monkeypatch, tmp_path)
    finally:
        _gui.CFG.io_ui.pop("export_format", None)
    outs = list(tmp_path.glob("*.csv"))
    assert len(outs) == 1
    assert outs[0].name.startswith("export_全选_")   # 自动命名含模板名
    data = outs[0].read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    assert "客户X".encode("utf-8") in data   # seeded 项目1 的客户


def test_gui_export_default_excel(app, tmp_path, monkeypatch):
    """ui.io 缺省 → GUI 导出 xlsx。"""
    _export_with_dir(app, monkeypatch, tmp_path)
    outs = list(tmp_path.glob("*.xlsx"))
    assert len(outs) == 1


def test_gui_export_no_writeback(app, tmp_path, monkeypatch):
    """v3.9.1（用户定）：GUI 导出不回写 fields.json——配置内存态不变，
    且 config 模块里不存在 save_ui_io（回写机制已整体移除）。"""
    import pm_workbench.core.config as config
    from pm_workbench.ui import app as _gui
    before = _gui.CFG.io_ui.copy()
    _export_with_dir(app, monkeypatch, tmp_path)
    assert _gui.CFG.io_ui == before
    assert not hasattr(config, "save_ui_io")


def test_gui_export_rejects_file_path(app, tmp_path, monkeypatch):
    """GUI 导出目录传带扩展名的路径 → 拒绝并弹错误框。"""
    from pm_workbench.ui import app as _gui
    bad = str(tmp_path / "out.xlsx")
    monkeypatch.setattr(_gui.filedialog, "askdirectory",
                        lambda **kw: bad)
    errors = []
    monkeypatch.setattr(_gui.messagebox, "showerror",
                        lambda *a, **k: errors.append(a))
    monkeypatch.setattr(_gui.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(app, "_pick_template",
                        lambda *_a, **_k: {"name": "全选", "columns": [
                            ("客户", "customer", None)]})
    app._export()
    assert errors, "应弹导出失败错误框"
    assert "只支持目录" in errors[0][1]


def test_import_export_button_labels(app):
    """v3.4.0：按钮文案「导入 / 导出」——csv 落地后不再带 Excel 后缀。"""
    assert app.import_btn.cget("text") == "导入"
    assert app.export_btn.cget("text") == "导出"


# ---- v3.4.2：日历每日条数分视图（max_per_day 接通渲染）----

def _cell_for(app, day):
    """日历组件里渲染了 day 号的格子（首个匹配）。"""
    for cell in app.cal._cells:
        for w in cell.winfo_children():
            if w.winfo_class() == "Label" and w.cget("text") == str(day):
                return cell
    raise AssertionError(f"no calendar cell for day {day}")


def _cell_buttons(cell):
    return [w for w in cell.winfo_children() if w.winfo_class() == "Button"]


def _seed_same_day(db, n, day="2026-06-15"):
    """n 个项目同一天开始，造同日多条目。"""
    for i in range(n):
        pid = db.create_project(manufacturer=f"厂{i}", status="进行中",
                                _strict=False)
        db.add_snapshot(pid, start_date=day, _strict=False)


def test_calendar_more_link_visible_when_cell_short(app):
    """v6.33.2：仅日历视图格子高度不够时，「还有N条」钉在格底也必须完整可见。"""
    _seed_same_day(app.db, 7)
    app.switch_view("calendar")
    app.geometry("1060x660")
    app.update()
    app.cal.year, app.cal.month = 2026, 6
    app.cal.refresh()
    app.update()
    app.update_idletasks()
    cell = _cell_for(app, 15)
    more = [b for b in _cell_buttons(cell) if "还有" in str(b.cget("text"))]
    assert more, "应有「还有N条」按钮"
    btn = more[0]
    assert btn.winfo_ismapped()
    assert btn.winfo_height() >= btn.winfo_reqheight() - 1
    assert btn.winfo_y() + btn.winfo_height() <= cell.winfo_height() + 1


def test_calendar_view_startup_loads_data(tmp_path):
    """v6.33.2：直接以仅日历模式启动时，日历必须立刻有数据（不能白屏等刷新）。"""
    from datetime import date
    from pm_workbench.core.db import Database
    from pm_workbench.ui import app as _gui

    db = Database(str(tmp_path / "calstart.db"))
    pid = db.create_project(manufacturer="甲", status="进行中", _strict=False)
    db.add_snapshot(pid, start_date=date.today().isoformat(), _strict=False)
    db.close()
    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "calstart.db"),
                             view="calendar")
    try:
        a.update()
        a.update_idletasks()
        day = str(date.today().day)
        found = False
        for cell in a.cal._cells:
            kids = cell.winfo_children()
            if any(k.winfo_class() == "Label" and str(k.cget("text")) == day
                   for k in kids) and any(
                       k.winfo_class() == "Button" for k in kids):
                found = True
        assert found, "仅日历视图启动应立刻显示数据"
    finally:
        a.destroy()


def test_calendar_limit_aggregate_stays_one(app):
    """聚合视图回归：每日仍只渲染 1 条 + 还有N条链接（v3.4.2 行为不变）。"""
    _seed_same_day(app.db, 3)
    app.cal.year, app.cal.month = 2026, 6
    app.cal.refresh()
    btns = _cell_buttons(_cell_for(app, 15))
    assert len(btns) == 2                 # 1 条目 + 1 "还有2条"
    assert any("还有2条" in b.cget("text") for b in btns)


def test_calendar_view_shows_all_five(tmp_path):
    """纯日历视图：每日最多渲染 5 条（max_per_day_view 缺省 = 5）。"""
    from pm_workbench.ui import app as _gui
    from pm_workbench.core.db import Database
    db = Database(str(tmp_path / "cal5.db"))
    _seed_same_day(db, 5)
    db.close()
    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "cal5.db"), view="calendar")
    try:
        a.update()
        a.cal.year, a.cal.month = 2026, 6
        a.cal.refresh()
        btns = _cell_buttons(_cell_for(a, 15))
        assert len(btns) == 5               # 5 条全渲染，无"还有N条"
        assert not any("还有" in b.cget("text") for b in btns)
    finally:
        a.destroy()


def test_calendar_view_caps_at_five(tmp_path):
    """纯日历视图：同日 7 条只渲染 5 条 + 还有2条（封顶生效）。"""
    from pm_workbench.ui import app as _gui
    from pm_workbench.core.db import Database
    db = Database(str(tmp_path / "cap.db"))
    _seed_same_day(db, 7)
    db.close()
    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "cap.db"), view="calendar")
    try:
        a.update()
        a.cal.year, a.cal.month = 2026, 6
        a.cal.refresh()
        btns = _cell_buttons(_cell_for(a, 15))
        assert len(btns) == 6               # 5 条目 + 1 "还有2条"
        assert any("还有2条" in b.cget("text") for b in btns)
    finally:
        a.destroy()


def test_calendar_view_limit_configurable(tmp_path, monkeypatch):
    """fields.json 配 max_per_day_view=3：纯日历只渲染 3 条（可配置验证）。"""
    import json
    import pm_workbench.core.config as config_mod
    from pm_workbench.ui import app as _gui
    from conftest import minimal_config_data, _patch_cfg
    p = tmp_path / "fields.json"
    data = minimal_config_data()
    data.setdefault("ui", {})["calendar"] = {"max_per_day": 1,
                                             "max_per_day_view": 3}
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    _patch_cfg(monkeypatch, config_mod.Config(path=str(p)))
    from pm_workbench.core.db import Database
    db = Database(str(tmp_path / "cfg.db"))
    _seed_same_day(db, 5)
    db.close()
    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "cfg.db"), view="calendar")
    try:
        a.update()
        a.cal.year, a.cal.month = 2026, 6
        a.cal.refresh()
        btns = _cell_buttons(_cell_for(a, 15))
        assert len(btns) == 4               # 3 条目 + 1 "还有2条"
        assert any("还有2条" in b.cget("text") for b in btns)
    finally:
        a.destroy()


# ---------- v6.5.2：主窗口快捷键 ----------

def test_main_hotkeys_are_bound(app):
    """常规动作都有键，且不与收藏夹的 Ctrl+数字 / Ctrl+Alt+数字 冲突。"""
    import tkinter as tk

    def bound(seq):
        # Tk 的 bind 返回脚本；空串 = 没绑
        return bool(app.bind(seq))

    for seq in ("<Control-n>", "<Control-f>", "<Control-l>", "<Control-b>",
                "<Control-i>", "<Control-s>", "<Control-t>", "<F5>",
                "<F1>", "<Escape>"):
        assert bound(seq), f"没绑：{seq}"
    # 收藏夹数字键是另一套（Ctrl+数字由 _fav_hotkey 统一处理），
    # 这里确保我们没有把 Ctrl+1 之类单独绑死成别的动作
    assert not bound("<Control-Key-1>")
    assert isinstance(app, tk.Tk)


def test_hotkey_help_lists_shortcuts(app):
    """F1 速查窗：列出全部快捷键，Esc 关闭。"""
    from pm_workbench.ui.app import ShortcutHelp, SHORTCUTS

    dlg = ShortcutHelp(app)
    try:
        app.update()
        assert dlg.winfo_exists()
        texts = [w.cget("text") for w in dlg.winfo_children()
                 if w.winfo_class() == "Label"]
        for key, _what in SHORTCUTS:
            assert key in texts, f"速查窗缺：{key}"
    finally:
        dlg.destroy()


def test_escape_exits_favorites_mode(app_fav):
    """Esc = 退出收藏夹模式（与 Ctrl+0 并存）。"""
    a = app_fav
    cid = a.db.create_collection("回归夹")
    a.db.collection_add(cid, [r["id"] for r in a.db.list_projects()][:1])
    a._enter_favorites(cid, "回归夹")
    assert a.fav_ids is not None
    a._hot_escape()
    assert a.fav_ids is None


def test_calendar_widget_has_no_sql_or_business_logic():
    """v6.6.0：日历组件只画界面——不许出现 SQL 或直接摸库。"""
    import pathlib
    src = pathlib.Path(__file__).resolve().parent.parent / \
        "pm_workbench" / "ui" / "calendar_gui.py"
    text = src.read_text(encoding="utf-8")
    for bad in ("sqlite3", "SELECT ", "conn.execute", "from pm_workbench.core.db"):
        assert bad not in text, f"calendar_gui.py 不该出现 {bad!r}"


def test_alt_digit_binds_dynamic_collections(app):
    """动态规则夹 = Alt+数字（v6.6.0，不再是 Ctrl+Alt+数字）。"""
    assert app.bind("<Alt-KeyPress>")
    assert not app.bind("<Control-Alt-KeyPress>")


def test_render_limit_defaults_to_300(cfg):
    """首屏每页默认 300 行（v6.6.0 从 600 降下来，启动更快）。"""
    assert cfg.render_limit == 300


def _menu_labels(menu):
    out = []
    end = menu.index("end")
    if end is None:
        return out
    for i in range(end + 1):
        try:
            out.append(str(menu.entrycget(i, "label")))
        except tk.TclError:
            out.append("---")
    return out


def test_menubar_carries_low_freq_actions(app):
    """v6.33.0：低频动作收进顶部菜单栏（文件/视图/工具/帮助），状态随模式联动。"""
    assert app.cget("menu")
    top = _menu_labels(app.menubar)
    assert top == ["文件", "视图", "工具", "帮助"]
    assert {"新建项目", "导入…", "导出…", "导出周报…"} <= set(
        _menu_labels(app._menu_file))
    assert {"刷新", "周报模式"} <= set(_menu_labels(app._menu_view))
    assert {"今日推送", "备份"} <= set(_menu_labels(app._menu_tool))
    assert "快捷键" in _menu_labels(app._menu_help)
    assert app.menu_mode.entrycget(app._mi_mode, "label") == "周报模式"
    assert str(app.menu_wk_export.entrycget(
        app._mi_wk_export, "state")) == "disabled"
    app._toggle_mode()
    app.update_idletasks()
    assert app.mode == "weekly"
    assert app.menu_mode.entrycget(app._mi_mode, "label") == "跟进表模式"
    assert str(app.menu_wk_export.entrycget(
        app._mi_wk_export, "state")) == "normal"
    app.switch_view("calendar")
    app.update_idletasks()
    assert str(app.menu_mode.entrycget(app._mi_mode, "state")) == "disabled"
    assert str(app.menu_wk_export.entrycget(
        app._mi_wk_export, "state")) == "disabled"


def test_help_about_shows_author_icon_and_version(app):
    """v6.33.0：帮助菜单有「关于本软件」——图标、项目名、版本、联系方式、捐赠说明。"""
    from pm_workbench.core import diag

    from pm_workbench.ui import app as _gui

    assert "关于本软件…" in _menu_labels(app._menu_help)
    app._open_about()
    app.update()
    app.update_idletasks()
    dlg = app._about_win
    assert dlg is not None and dlg.winfo_exists()
    labels = _labels(dlg)
    text = "\n".join(str(w.cget("text")) for w in labels)
    assert _gui.CFG.product_name in text
    assert "版本" in text and (diag.app_version() or "未知") in text
    entries = []

    def _walk(w):
        for c in w.winfo_children():
            if c.winfo_class() == "Entry":
                entries.append(c)
            _walk(c)

    _walk(dlg)
    assert any(str(e.get()) == _gui.ABOUT_EMAIL for e in entries)
    assert "BUG" in text and "捐赠" in text
    assert any(str(w.cget("image")) for w in labels), "应显示项目图标"
    copy_btn = _find_button(dlg, "复制邮箱")
    assert copy_btn is not None
    copy_btn.invoke()
    app.update()
    assert app.clipboard_get() == _gui.ABOUT_EMAIL
    close_btn = _find_button(dlg, "关闭")
    assert close_btn is not None
    close_btn.invoke()
    app.update_idletasks()
    assert app._about_win is None


def test_toolbar_controls_visible_at_900(app):
    """v6.33.0：固定分组 + 右组先打包——900 逻辑像素下也无按钮被挤掉/裁字。"""
    assert app.fts_var is not None
    for geo in ("1100x640", "900x640"):
        app.geometry(geo)
        app.update()
        app.update_idletasks()
        for name in ("new_btn", "import_btn", "export_btn", "closed_btn",
                     "search_btn", "fts_chk"):
            w = getattr(app, name)
            assert w.winfo_ismapped(), f"{geo} {name} 不可见"
            assert w.winfo_width() >= w.winfo_reqwidth() - 1, \
                f"{geo} {name} 被压窄（{w.winfo_width()} < {w.winfo_reqwidth()}）"
            assert w.winfo_rootx() + w.winfo_width() <= \
                app.winfo_rootx() + app.winfo_width() + 1, \
                f"{geo} {name} 超出窗口右边界"


def test_calendar_fonts_bold_and_soft_bg(app):
    """v6.33.6：日历日期数字加粗、格子底色比纯白柔和（减轻刺眼/视觉疲劳）。"""
    from tkinter import font as _tkfont

    from pm_workbench.ui import theme

    app.cal.year, app.cal.month = 2026, 6
    app.cal.refresh()
    app.update()
    cell = _cell_for(app, 15)
    labels = [w for w in cell.winfo_children()
              if w.winfo_class() == "Label" and str(w.cget("text")) == "15"]
    assert labels
    weight = _tkfont.Font(font=labels[0].cget("font")).actual("weight")
    assert weight == "bold"
    assert str(cell.cget("bg")).lower() ==         theme.PALETTE["SURFACE_ALT"].lower()


def test_calendar_day_and_cell_clicks_pass_event_without_error():
    """v6.33.5：点日期数字 / 点格子空白处，绑定回调不能因为多传 event 参数报错。"""
    import tkinter as tk

    from pm_workbench.ui.calendar_gui import CalendarWidget

    root = tk.Tk()
    root.geometry("640x480")
    clicked = []
    errors = []
    root.report_callback_exception = lambda exc, val, tb: errors.append(val)
    cal = CalendarWidget(root, get_entries=lambda y, m: [],
                         on_day_click=clicked.append, colors={},
                         max_per_day=1)
    cal.pack(fill="both", expand=True)
    cal.year, cal.month = 2026, 6
    cal.refresh()
    root.update()
    root.update_idletasks()
    cell = num = None
    for c in cal._cells:
        for w in c.winfo_children():
            if w.winfo_class() == "Label" and str(w.cget("text")) == "15":
                cell, num = c, w
                break
        if cell is not None:
            break
    assert cell is not None and num is not None
    num.event_generate("<Button-1>")
    root.update()
    assert not errors, errors
    assert clicked == ["2026-06-15"]
    cell.event_generate("<Button-1>", x=5, y=cell.winfo_height() - 5)
    root.update()
    assert not errors, errors
    assert clicked == ["2026-06-15", "2026-06-15"]
    root.destroy()


def test_calendar_hidden_week_row_takes_no_space(app):
    """v6.33.1：5 周月份不保留隐藏的第 6 行高度（否则工具栏上方出现整行空白）。"""
    import calendar as _calendar

    cal = app.cal
    cal.year, cal.month = 2026, 12            # 2026-12 共 5 周
    cal.refresh()
    app.update()
    app.update_idletasks()
    grid = cal._grid
    assert len(_calendar.Calendar(firstweekday=0)
               .monthdatescalendar(2026, 12)) == 5
    assert int(grid.grid_rowconfigure(6)["weight"] or 0) == 0
    visible = [w for w in grid.winfo_children()
               if w.winfo_manager() == "grid"]
    bottom = max(w.winfo_y() + w.winfo_height() for w in visible)
    assert grid.winfo_reqheight() - bottom <= 8, \
        "隐藏的第 6 行仍占高度（日历底部多出空白）"

    cal.year, cal.month = 2026, 11            # 6 周月份：6 行都要参与布局
    cal.refresh()
    app.update()
    app.update_idletasks()
    assert int(grid.grid_rowconfigure(6)["weight"]) == 1
    visible = [w for w in grid.winfo_children()
               if w.winfo_manager() == "grid"]
    assert len(visible) >= 42


def test_main_window_uses_modern_theme(app):
    """v6.30.0：主窗口套统一主题（clam + 斑马纹标签），不再是裸 Tk 外观。"""
    from tkinter import ttk
    from pm_workbench.ui import theme

    assert ttk.Style(app).theme_use() == "clam"
    stripe = app.tree.tag_configure("stripe")
    assert str(stripe["background"]).lower() == \
        theme.PALETTE["STRIPE"].lower()
    assert str(app.cget("bg")).lower() == theme.PALETTE["BG"].lower()


def test_timers_cancelled_on_destroy(seeded, tmp_path):
    """v6.6.1：窗口销毁要 cancel 全部 after，否则 Tk 报
    "invalid command name ..._notify_today" 这类噪声。"""
    from pm_workbench.ui import app as _gui

    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "timer.db"))
    a.update()
    keys = set(a._after_ids)
    assert {"date_watch", "notify_once", "notify_loop"} <= keys, keys
    a.destroy()
    assert a._after_ids == {}


def test_after_drop_is_idempotent(seeded, tmp_path):
    """同一个 key 反复 drop / 不存在时 drop 都不能抛。"""
    from pm_workbench.ui import app as _gui

    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "drop.db"))
    try:
        a._after_drop("search")
        a._after_keep("probe", 5000, lambda: None)
        a._after_drop("probe")
        a._after_drop("probe")
        assert "probe" not in a._after_ids
    finally:
        a.destroy()


def test_error_dialog_offers_copy(seeded, tmp_path):
    """统一错误弹窗：有「问题/怎么办」，点「复制详情」能把全文拷走。"""
    from pm_workbench.ui import app as _gui
    from pm_workbench.ui import dialogs

    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "dlg.db"))
    a.update()
    try:
        dialogs.error(a, "出错了", "打不开库", hint="换个目录试试",
                      detail="Traceback...")
        a.update()
        wins = [w for w in a.winfo_children()
                if w.winfo_class() == "Toplevel"]
        assert len(wins) == 1
        win = wins[0]
        assert win.title() == "出错了"
        text = "".join(w.cget("text") for w in _labels(win))
        assert "打不开库" in text and "换个目录试试" in text
        btn = _find_button(win, "复制详情")
        assert btn is not None
        btn.invoke()
        a.update()
        copied = a.clipboard_get()
        assert "打不开库" in copied and "Traceback..." in copied
        win.destroy()
    finally:
        a.destroy()


def _labels(widget):
    out = []
    for child in widget.winfo_children():
        if child.winfo_class() == "Label":
            out.append(child)
        out.extend(_labels(child))
    return out


def _find_button(widget, text):
    for child in widget.winfo_children():
        if child.winfo_class() == "Button" and child.cget("text") == text:
            return child
        hit = _find_button(child, text)
        if hit is not None:
            return hit
    return None


def test_empty_state_says_what_to_do(seeded, tmp_path):
    """0 条时不能只写"共 0 条"：要告诉用户为什么空、下一步做什么。"""
    from pm_workbench.ui import app as _gui

    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "empty.db"))
    a.update()
    try:
        assert "还没有项目" in a.limit_lbl.cget("text")
        a.search_var.set("根本搜不到的词")
        a._do_search()          # 搜索是 300ms 防抖，这里直接触发重绘
        a.update()
        assert "没有匹配的项目" in a.limit_lbl.cget("text")
    finally:
        a.destroy()


def test_clean_exit_marker_written(seeded, tmp_path, monkeypatch):
    """关窗口要盖"干净退出"戳，下次启动才分得清是不是崩着退的。"""
    from pm_workbench.core import diag

    monkeypatch.setattr(diag, "log_dir", lambda: str(tmp_path))
    from pm_workbench.ui import app as _gui

    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "mark.db"))
    a.update()
    a.destroy()
    assert (tmp_path / diag._CLEAN_MARK).exists()


# ---------- v6.18.4：reader 的滚轮也不许挂全局 ----------

def test_reader_wheel_binding_is_not_global(app):
    """reader 关掉后主窗口滚轮不能报 invalid command name（同 editor 的坑）。"""
    from pm_workbench.ui.reader import ProjectReader
    pid = app.db.create_project(manufacturer="甲", status="进行中")
    r = ProjectReader(app, app.db, pid)
    try:
        app.update()
        assert r.bind("<MouseWheel>") != "", "滚轮应绑在 reader 的 Toplevel 上"
        assert app.tk.call("bind", "all", "<MouseWheel>") == "", \
            "不许用 bind_all：窗口关了全局绑定还指着已销毁的 canvas"
    finally:
        r.grab_release()
        r.destroy()
    assert app.tk.call("bind", "all", "<MouseWheel>") == ""


# ---------- v6.19.1：F1 速查窗是开关键 ----------

def test_f1_toggles_help_window(app):
    """按一下开、再按一下关；关掉后引用要清掉（不然再按会碰已销毁的窗）。"""
    app._hot_help()
    first = app._help_win
    assert first is not None, "F1 应该打开速查窗"
    app._hot_help()
    assert app._help_win is None, "第二次 F1 应该关掉速查窗"
    app._hot_help()
    assert app._help_win is not None, "第三次 F1 应该重新打开"
    app._hot_help()
    assert app._help_win is None


def test_help_window_close_button_clears_reference(app):
    """用窗口自己的关闭按钮/回调关掉，也要解掉主窗口引用。"""
    from pm_workbench.ui.app import ShortcutHelp
    win = ShortcutHelp(app)
    assert app._help_win is win
    win.close()
    assert app._help_win is None
    app._hot_help()                    # 还能再开
    assert app._help_win is not None
    app._help_win.close()


# ---------- v6.25.0：视图切换（F2/F3/F4）与搜索默认走 FTS ----------

def test_switch_view_table_then_calendar_then_back(app):
    """切视图 = 拆部件重建：日历在/不在、树在/不在都要跟着换，且不报错。"""
    assert app.view == "aggregate"
    app.switch_view("table")
    app.update_idletasks()
    assert app.view == "table"
    assert app.cal is None, "仅表格视图不该建日历"
    assert app.tree.winfo_exists()
    assert "仅表格" in app.title()

    app.switch_view("calendar")
    app.update_idletasks()
    assert app.view == "calendar"
    assert app.cal is not None and app.cal.winfo_exists()
    assert "仅日历" in app.title()
    # 仅日历视图：顶层子部件 = 菜单栏 + 底部按钮行 + 日历
    body = [w for w in app.winfo_children() if not isinstance(w, tk.Menu)]
    assert len(body) == 2

    app.switch_view("aggregate")
    app.update_idletasks()
    assert app.view == "aggregate"
    assert app.cal is not None and app.tree.winfo_exists()
    assert "仅" not in app.title()
    app.switch_view("bogus")            # 不认识的视图名：什么都不做
    assert app.view == "aggregate"


def test_switch_view_drops_help_window_reference(app):
    """弹窗是根窗口子部件，重建时被销毁——引用必须跟着清空。"""
    app._hot_help()
    assert app._help_win is not None
    app.switch_view("table")
    app.update_idletasks()
    assert app._help_win is None
    app._hot_help()                     # 还能再开（不会去碰已销毁的窗）
    assert app._help_win is not None
    app._help_win.close()


def test_fts_checkbox_follows_config(tmp_path, monkeypatch):
    """search.fts_search=true 时启动就勾上，不用每次手点。"""
    import json

    import conftest
    from pm_workbench.core import config as _config
    data = conftest.minimal_config_data(
        search={"fts": True, "fts_search": True})
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    conftest._patch_cfg(monkeypatch, _config.Config(path=str(p)))
    from pm_workbench.ui import app as _gui
    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "fts.db"))
    try:
        a.update_idletasks()
        assert a.fts_var.get() is True
    finally:
        a.destroy()


def test_fts_checkbox_defaults_off(app):
    assert app.fts_var.get() is False


def test_search_hotkey_is_inert_in_calendar_view(app):
    """仅日历视图没有搜索框：Ctrl+F 不能炸（v6.25.0 修的空引用）。"""
    app.switch_view("calendar")
    app.update_idletasks()
    app._hot_search()                   # 以前这里 AttributeError: search_btn
    app._hot_clear()
    assert app._search_popup is None


def test_view_hotkeys_are_really_bound(app):
    """F2/F3/F4 必须真的绑在窗口上（不只是 handler 能调）。"""
    app.update()
    app.focus_force()
    app.update()
    app.event_generate("<F4>")
    app.update()
    assert app.view == "table"
    app.event_generate("<F3>")
    app.update()
    assert app.view == "calendar"
    app.event_generate("<F2>")
    app.update()
    assert app.view == "aggregate"


# ---------- v6.27.1：切视图不许把搜索/筛选/排序冲掉 ----------
def test_switch_view_keeps_search_filters_and_sort(app):
    app.search_var.set("客户X")
    app.col_filters["customer"] = {"客户X"}
    app._sort("amount")                     # 点一次表头：按金额排
    sort_before = (app.sort_col, app.sort_reverse)
    app.reload()
    app.update_idletasks()

    app.switch_view("table")
    app.update_idletasks()
    assert app.search_var.get() == "客户X"
    assert app.col_filters.get("customer") == {"客户X"}
    assert (app.sort_col, app.sort_reverse) == sort_before

    # 经停"仅日历"（那边没有搜索框/筛选行），切回来还要保住
    app.switch_view("calendar")
    app.update_idletasks()
    app.switch_view("aggregate")
    app.update_idletasks()
    assert app.search_var.get() == "客户X"
    assert app.col_filters.get("customer") == {"客户X"}
    assert (app.sort_col, app.sort_reverse) == sort_before


def test_switch_view_keeps_fts_checkbox(tmp_path, monkeypatch):
    """用户手动勾上「索引搜正文」后切视图，不许被配置默认值重置。"""
    import json

    import conftest
    from pm_workbench.core import config as _config
    data = conftest.minimal_config_data(search={"fts": True})
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    conftest._patch_cfg(monkeypatch, _config.Config(path=str(p)))
    from pm_workbench.ui import app as _gui
    a = _gui.WorkbenchWindow(db_path=str(tmp_path / "fts2.db"))
    try:
        a.update_idletasks()
        assert a.fts_var.get() is False
        a.fts_var.set(True)
        a.switch_view("table")
        a.update_idletasks()
        assert a.fts_var.get() is True
    finally:
        a.destroy()
