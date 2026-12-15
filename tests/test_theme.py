# -*- coding: utf-8 -*-
"""GUI 主题层（v6.30.0）：DPI 缩放、配色 token、ttk/tk 样式与控件构造器。

L1：纯函数与假 root，不需要窗口。
L2：真实 Tk 根窗口验证 clam 主题、Treeview 样式与 tk 选项库默认值。
"""
import os
import sys

import pytest

from pm_workbench.ui import theme


class _FakeRoot:
    def __init__(self, dpi):
        self.dpi = dpi

    def winfo_fpixels(self, _unit):
        return self.dpi


def test_palette_has_core_tokens():
    for key in ("BG", "SURFACE", "TEXT", "MUTED", "ACCENT",
                "DANGER", "BORDER", "HEADER_BG", "STRIPE"):
        assert key in theme.PALETTE
        assert theme.PALETTE[key].startswith("#")


def test_dpi_factor_scales_from_96():
    assert theme.dpi_factor(_FakeRoot(96)) == 1.0
    assert theme.dpi_factor(_FakeRoot(144)) == 1.5
    assert theme.dpi_factor(_FakeRoot(192)) == 2.0
    assert theme.px(_FakeRoot(144), 10) == 15


def test_dpi_factor_is_clamped_and_safe():
    assert theme.dpi_factor(_FakeRoot(0)) == 1.0
    assert theme.dpi_factor(_FakeRoot(10)) == 0.75
    assert theme.dpi_factor(_FakeRoot(10000)) == 4.0

    class _Broken:
        def winfo_fpixels(self, _unit):
            raise RuntimeError("no display")

    assert theme.dpi_factor(_Broken()) == 1.0


def test_font_spec_uses_config(cfg):
    family, size, weight = theme.font_spec(None, bold=True)
    assert size == cfg.font.get("default", 12)
    assert weight == "bold"
    if sys.platform == "win32":
        assert family == "Microsoft YaHei UI"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows 上不调用 bootstrap：测试进程提前声明 DPI "
                           "会让固定几何的布局断言漂移")
def test_bootstrap_noop_off_windows():
    assert theme.bootstrap() is False


def test_tool_guis_use_theme_and_bootstrap():
    """第三批：全部工具 GUI 都走统一主题，且真实入口在第一个 Tk 前 bootstrap。"""
    import pathlib

    tools = pathlib.Path(__file__).resolve().parent.parent / \
        "pm_workbench" / "tools"
    guis = sorted(tools.rglob("*_gui.py"))
    assert len(guis) >= 9, f"找到的工具 GUI 太少：{guis}"
    for path in guis:
        text = path.read_text(encoding="utf-8")
        assert "gui_fonts" not in text, f"{path} 还在用旧 gui_fonts"
        assert "theme.apply(" in text, f"{path} 没套统一主题"
        assert "theme.bootstrap()" in text, f"{path} 入口没做高 DPI 引导"


tk = pytest.importorskip("tkinter", reason="tkinter 不可用，跳过 GUI 用例")
from tkinter import ttk
_need_display = pytest.mark.skipif(
    not os.environ.get("DISPLAY") and os.name != "nt",
    reason="无 DISPLAY（用 xvfb-run 运行）")


@_need_display
def test_main_uses_gray_palette_tools_keep_legacy(cfg):
    """v6.34.0：主程序用旧版灰+黑字；工具包暂留旧蓝灰，按包逐个迁移。"""
    root = tk.Tk()
    root.withdraw()
    try:
        theme.apply(root, None, skin=True)
        assert theme.PALETTE["BG"] == theme.GRAY_PALETTE["BG"]
        assert theme.PALETTE["TEXT"] == "#000000"
        assert theme.PALETTE["ACCENT_FG"] == "#000000"
        theme.apply(root, "db_split", skin=True)
        assert theme.PALETTE is theme.LEGACY_PALETTE
    finally:
        root.destroy()


@_need_display
def test_apply_installs_clam_and_option_db(cfg):
    root = tk.Tk()
    root.withdraw()
    try:
        theme.apply(root, None, skin=True)
        style = ttk.Style(root)
        assert style.theme_use() == "clam"
        rowheight = int(style.lookup("Treeview", "rowheight"))
        assert rowheight == theme.px(root, cfg.font.get("tree_rowheight", 38))
        plain_btn = tk.Button(root, text="x")
        assert str(plain_btn.cget("bg")).lower() == \
            theme.PALETTE["BUTTON_BG"].lower()
        assert str(plain_btn.cget("relief")) == "flat"
        assert str(root.cget("bg")).lower() == \
            theme.PALETTE["BG"].lower()
    finally:
        root.destroy()


@_need_display
def test_apply_non_skin_keeps_existing_theme(cfg):
    root = tk.Tk()
    root.withdraw()
    try:
        before = ttk.Style(root).theme_use()
        theme.apply(root, "db_split", skin=False)
        assert ttk.Style(root).theme_use() == before
    finally:
        root.destroy()


@_need_display
def test_widgets_build_tk_classes_with_palette(cfg):
    from pm_workbench.ui import widgets

    root = tk.Tk()
    root.withdraw()
    try:
        theme.apply(root, None, skin=True)
        frame = widgets.card(root)
        frame.pack()
        primary = widgets.button(frame, "保存", kind="primary")
        secondary = widgets.button(frame, "取消")
        assert primary.winfo_class() == "Button"
        assert secondary.winfo_class() == "Button"
        assert str(primary.cget("bg")).lower() == \
            theme.PALETTE["ACCENT"].lower()
        assert str(secondary.cget("bg")).lower() == \
            theme.PALETTE["BUTTON_BG"].lower()
        assert primary.bind("<Enter>") != ""

        muted = widgets.label(frame, "说明", kind="muted")
        assert muted.winfo_class() == "Label"
        assert str(muted.cget("fg")).lower() == \
            theme.PALETTE["MUTED"].lower()
        assert str(muted.cget("bg")).lower() == \
            theme.PALETTE["SURFACE"].lower()
        assert str(frame.cget("highlightbackground")).lower() == \
            theme.PALETTE["BORDER"].lower()
    finally:
        root.destroy()


@_need_display
def test_configure_tree_adds_stripe_tag(cfg):
    from tkinter import ttk

    from pm_workbench.ui import widgets

    root = tk.Tk()
    root.withdraw()
    try:
        tree = ttk.Treeview(root, columns=("a",), show="headings")
        widgets.configure_tree(tree)
        assert str(tree.tag_configure("stripe")["background"]).lower() == \
            theme.PALETTE["STRIPE"].lower()
    finally:
        root.destroy()
