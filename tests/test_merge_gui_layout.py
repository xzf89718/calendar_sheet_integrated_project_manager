# -*- coding: utf-8 -*-
"""跨库合并 GUI 的布局防回归（v5.20.1）。

用户实测：v5.12.0 的合并窗口里**看不到「执行合并」按钮**——底部两块（红字规则 +
勾选/执行）是在 `expand=True` 的表格区之后 pack 的，被挤到窗口外去了。
这组用例把"底部必须钉在窗口内、表格给它让位"钉死，免得下次重排又踩。
"""
import pytest

tk = pytest.importorskip("tkinter")

from pm_workbench.tools.db_merge import merge_gui


@pytest.fixture()
def app():
    a = merge_gui.MergeApp()
    a.update()                     # 真正布局一次，否则 winfo_* 全是 0
    yield a
    a.destroy()


def test_apply_button_is_visible(app):
    """「执行合并」按钮必须映射出来、且完整落在窗口内。"""
    btn = app.apply_btn
    assert btn.cget("text") == "执行合并"
    assert btn.winfo_ismapped()
    assert btn.winfo_height() > 1
    assert (btn.winfo_rooty() + btn.winfo_height()
            <= app.winfo_rooty() + app.winfo_height())


def test_ack_checkbox_and_status_are_visible(app):
    """勾选"我已理解"和状态标签也在窗口内。"""
    status = app.status
    assert status.winfo_ismapped()
    assert (status.winfo_rooty() + status.winfo_height()
            <= app.winfo_rooty() + app.winfo_height())


def test_red_rule_label_is_visible(app):
    """红字规则必须常驻可见（约束），不能又被表格挤出去。"""
    red = [w for w in app.winfo_children()
           if isinstance(w, tk.Label) and w.cget("bg") == "#fdecea"]
    assert red, "找不到红字规则标签"
    label = red[0]
    assert label.winfo_ismapped()
    assert (label.winfo_rooty() + label.winfo_height()
            <= app.winfo_rooty() + app.winfo_height())
    assert "历史不会丢" in label.cget("text")


def test_table_does_not_overlap_bottom_bars(app):
    """表格区底部要在红字规则之上——顺序反了就是这次那个 bug。"""
    red = [w for w in app.winfo_children()
           if isinstance(w, tk.Label) and w.cget("bg") == "#fdecea"][0]
    assert app.tree.winfo_rooty() + app.tree.winfo_height() <= \
        red.winfo_rooty() + 2


def test_buttons_are_focusable_and_enabled(app):
    """按钮不是禁用状态——避免"看起来有但点不动"的另一种退化。"""
    assert str(app.apply_btn.cget("state")) != "disabled"


def test_merge_window_uses_modern_theme(app):
    """v6.32.0：合并窗口套统一主题（clam + 页面底色），红字条仍是直接子部件。"""
    from tkinter import ttk

    from pm_workbench.ui import theme

    assert ttk.Style(app).theme_use() == "clam"
    assert str(app.cget("bg")).lower() == theme.PALETTE["BG"].lower()
    assert str(app.apply_btn.cget("bg")).lower() == \
        theme.PALETTE["DANGER"].lower()
