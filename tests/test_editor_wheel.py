# -*- coding: utf-8 -*-
"""v3.11.0 编辑器滚轮行为防回归：

1. 多行文本框上滚轮只滚框内，外层表单画布不跟着滚；
2. Combobox 滚轮不改条目（本体 + 弹出下拉都绑 break）。

历史背景：editor.py 曾用 canvas.bind_all("<MouseWheel>") 把滚轮
全局绑给外层画布，导致框内滚动时整个表单乱跑；Windows 下滚轮
划过下拉/下拉展开时滚轮会改条目。
"""
import os

import pytest

tk = pytest.importorskip("tkinter",
                         reason="tkinter 不可用，跳过 GUI 用例")
from tkinter import ttk

pytestmark = pytest.mark.skipif(
    not os.environ.get("DISPLAY") and os.name != "nt",
    reason="无 DISPLAY（用 xvfb-run 运行）")

import conftest


@pytest.fixture()
def cfg_multi(tmp_path, monkeypatch):
    """带一个多行文本字段（followup_note）的最小配置。"""
    import pm_workbench.core.config as config
    data = conftest.minimal_config_data()
    for f in data["fields"]:
        if f["name"] == "followup_note":
            f["multiline"] = True
            f["height"] = 5
    p = tmp_path / "fields.json"
    p.write_text(__import__("json").dumps(data, ensure_ascii=False),
                 encoding="utf-8")
    c = config.Config(path=str(p))
    conftest._patch_cfg(monkeypatch, c)
    return c


@pytest.fixture()
def editor(cfg_multi, tmp_path):
    import pm_workbench.ui.editor as editor_mod
    from pm_workbench.core.db import Database
    database = Database(str(tmp_path / "e.db"))
    root = tk.Tk()
    root.withdraw()
    ed = editor_mod.SnapshotEditor(root, database)
    ed.update()
    ed.update_idletasks()
    yield ed
    ed.destroy()
    root.destroy()
    database.close()


def _find_comboboxes(w):
    out = []
    for c in w.winfo_children():
        if isinstance(c, ttk.Combobox):
            out.append(c)
        out.extend(_find_comboboxes(c))
    return out


def test_text_wheel_scrolls_inside_not_canvas(editor):
    txt = editor.texts["followup_note"]
    txt.insert("1.0", "\n".join(f"line{i}" for i in range(60)))
    editor.update()
    canvas = editor.frm.master            # create_window 后 frm 的 master
    before_txt = txt.yview()
    before_canvas = canvas.yview()
    txt.event_generate("<MouseWheel>", delta=-120)
    editor.update()
    assert txt.yview() != before_txt, "框内应滚动"
    assert canvas.yview() == before_canvas, "外层画布不应滚动"


def test_text_wheel_over_own_scrollbar_also_inner(editor):
    txt = editor.texts["followup_note"]
    txt.insert("1.0", "\n".join(f"line{i}" for i in range(60)))
    editor.update()
    canvas = editor.frm.master
    sb = txt.master.winfo_children()[1]   # Frame(Text, Scrollbar) 的第二个
    before_canvas = canvas.yview()
    sb.event_generate("<MouseWheel>", delta=-120)
    editor.update()
    assert canvas.yview() == before_canvas, "滚专属滚动条也不应滚外层"


def test_combobox_wheel_does_not_change_value(editor):
    cbs = _find_comboboxes(editor.frm)
    assert cbs, "编辑器里应有下拉框"
    for cb in cbs:
        var = cb.cget("textvariable")
        val = editor.tk.globalgetvar(var)
        cb.event_generate("<MouseWheel>", delta=-120)
        cb.event_generate("<MouseWheel>", delta=120)
        editor.update()
        assert editor.tk.globalgetvar(var) == val, \
            "滚轮划过下拉不得改条目"


def test_combobox_popdown_guarded(editor):
    cb = _find_comboboxes(editor.frm)[0]
    # 模拟点按触发 post，idle 后弹出窗列表应已绑 break
    cb.event_generate("<ButtonPress-1>")
    editor.update()
    editor.update()
    pop = editor.tk.call("ttk::combobox::PopdownWindow", cb)
    assert editor.tk.call("bind", pop + ".f.l",
                          "<MouseWheel>") == "break", \
        "弹出下拉的滚轮应被吞掉"


# ---------- v6.18.4：滚轮绑定不许挂在全局（all）上 ----------
def test_wheel_bound_to_editor_not_globally(editor):
    """滚轮只绑在编辑器这个 Toplevel 上；用 bind_all 会留全身后遗症。"""
    assert editor.bind("<MouseWheel>") != "", "滚轮应绑在编辑器的 Toplevel 上"
    assert editor.tk.call("bind", "all", "<MouseWheel>") == "", \
        "不许用 bind_all：窗口关了全局绑定还指着已销毁的 canvas"


def test_closing_editor_leaves_no_stale_wheel_binding(cfg_multi, tmp_path):
    """关掉编辑器后，主窗口滚轮不能再报 invalid command name。

    历史 BUG（v6.18.3 实测）：editor 用 canvas.bind_all 绑滚轮，窗口销毁后
    绑定留在解释器里，主界面每滚一下对着死 canvas 回调一次 TclError。
    """
    import pm_workbench.ui.editor as editor_mod
    from pm_workbench.core.db import Database

    database = Database(str(tmp_path / "stale.db"))
    root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda exc, val, tb: errors.append(val)
    ed = editor_mod.SnapshotEditor(root, database)
    ed.update()
    ed.destroy()
    root.update()
    assert root.tk.call("bind", "all", "<MouseWheel>") == "", \
        "编辑器销毁后 all 上不该还剩滚轮绑定"
    root.event_generate("<MouseWheel>", delta=-120)
    root.update()
    assert not errors, f"关窗后滚轮仍触发回调错误：{errors}"
    root.destroy()
    database.close()


def test_editor_buttons_fixed_outside_scroll(editor):
    """v6.33.3：保存/取消固定在窗口底部，不随表单滚动，小窗口也看得见。"""
    def walk(w):
        for c in w.winfo_children():
            yield c
            yield from walk(c)

    def ancestors(w):
        out = []
        while w is not None:
            out.append(w)
            w = getattr(w, "master", None)
        return out

    btns = {str(w.cget("text")): w for w in walk(editor)
            if isinstance(w, tk.Button)}
    save, cancel = btns["保存"], btns["取消"]
    assert editor.frm not in ancestors(save)
    assert editor.frm not in ancestors(cancel)
    editor.geometry("420x260")
    editor.update()
    editor.update_idletasks()
    for b in (save, cancel):
        assert b.winfo_ismapped()
        assert (b.winfo_rooty() + b.winfo_height()
                <= editor.winfo_rooty() + editor.winfo_height() + 2)


def test_editor_default_window_fits_screen(editor):
    """v6.33.4：默认高度受屏幕限制（否则底部固定按钮被推到屏幕外）。"""
    editor.update()
    editor.update_idletasks()
    assert editor.winfo_height() <= editor.winfo_screenheight() - 100
    assert editor.winfo_rooty() + editor.winfo_height() <=         editor.winfo_screenheight()

    def find(w, text):
        for c in w.winfo_children():
            if isinstance(c, tk.Button) and str(c.cget("text")) == text:
                return c
            hit = find(c, text)
            if hit is not None:
                return hit
        return None

    save = find(editor, "保存")
    assert save is not None and save.winfo_ismapped()
    assert save.winfo_rooty() + save.winfo_height() <=         editor.winfo_screenheight()
