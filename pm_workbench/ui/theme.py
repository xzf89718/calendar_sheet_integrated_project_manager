# -*- coding: utf-8 -*-
# 职责：GUI 统一主题层——两套色板（主程序旧版灰+黑字 / 工具包旧蓝灰）、字体/字号、DPI 缩放、ttk 样式与 tk 默认选项。
# 对外入口：bootstrap()、apply()、apply_window()、px()、dpi_factor()、font_spec()、PALETTE。
# 依赖：仅标准库（tkinter / ttk / ctypes / sys）与 config.CFG 的 ui 段。
# 约束：不 import 业务模块；测试进程不调用 bootstrap()——高 DPI 机器上提前声明
#   感知会让固定几何的布局用例漂移。配色是皮肤，不是配置项：不往 fields.json
#   加新键；既有 ui.* 字号/行高/窗口配置继续生效。

import ctypes
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any

# 旧版 Tk 蓝灰主题（工具包/邮件包暂用；后续按包逐个迁到 GRAY_PALETTE）
LEGACY_PALETTE: dict[str, str] = {
    "BG": "#f4f6fa",
    "SURFACE": "#ffffff",
    "SURFACE_ALT": "#f8fafc",
    "FIELD_BG": "#ffffff",
    "BORDER": "#d9dee8",
    "BORDER_STRONG": "#c3ccda",
    "TEXT": "#1f2937",
    "MUTED": "#6b7280",
    "FAINT": "#9aa4b2",
    "ACCENT": "#2563eb",
    "ACCENT_HOVER": "#1d4ed8",
    "ACCENT_FG": "#ffffff",
    "ACCENT_TEXT": "#1d4ed8",
    "ACCENT_SOFT": "#e8f0fe",
    "ACCENT_SOFT_FG": "#1d4ed8",
    "DANGER": "#dc2626",
    "DANGER_HOVER": "#b91c1c",
    "DANGER_TEXT": "#dc2626",
    "DANGER_SOFT": "#fdecea",
    "WARN_BG": "#fff7e6",
    "WARN_FG": "#8a5a00",
    "SUCCESS": "#15803d",
    "SELECTION": "#dbeafe",
    "SELECTION_FG": "#0b2a5b",
    "HEADER_BG": "#eef2f7",
    "STRIPE": "#f5f8fc",
    "HOVER": "#eef4ff",
    "BUTTON_BG": "#eef1f6",
    "BUTTON_HOVER": "#e2e8f2",
    "DISABLED_FG": "#9ca3af",
}

# 旧版 Tkinter 灰 + 黑字（v6.34.0 用户定：主程序 GUI 用这套；眼睛更舒服）
GRAY_PALETTE: dict[str, str] = {
    "BG": "#d9d9d9",
    "SURFACE": "#e6e6e6",
    "SURFACE_ALT": "#efefef",
    "FIELD_BG": "#ffffff",
    "BORDER": "#b6b6b6",
    "BORDER_STRONG": "#8e8e8e",
    "TEXT": "#000000",
    "MUTED": "#444444",
    "FAINT": "#888888",
    "ACCENT": "#c9c9c9",
    "ACCENT_HOVER": "#bcbcbc",
    "ACCENT_FG": "#000000",
    "ACCENT_TEXT": "#222222",
    "ACCENT_SOFT": "#e0e0e0",
    "ACCENT_SOFT_FG": "#000000",
    "DANGER": "#e0b4b4",
    "DANGER_HOVER": "#d3a3a3",
    "DANGER_TEXT": "#8b2f2f",
    "DANGER_SOFT": "#fdecea",
    "WARN_BG": "#fff8e1",
    "WARN_FG": "#8d6e00",
    "SUCCESS": "#2e7d32",
    "SELECTION": "#bfbfbf",
    "SELECTION_FG": "#000000",
    "HEADER_BG": "#d2d2d2",
    "STRIPE": "#f4f4f4",
    "HOVER": "#d0d0d0",
    "BUTTON_BG": "#d9d9d9",
    "BUTTON_HOVER": "#c9c9c9",
    "DISABLED_FG": "#8f8f8f",
}

PALETTE: dict[str, str] = GRAY_PALETTE

_NAMED_FONTS = ("TkDefaultFont", "TkTextFont", "TkHeadingFont",
                "TkMenuFont", "TkFixedFont")
_BOOTSTRAPPED = False


def _pos_int(v: int | str | None, fallback: int) -> int:
    try:
        n = int(v)  # type: ignore[arg-type]
        return n if n > 0 else fallback
    except (TypeError, ValueError):
        return fallback


def _font_family() -> str:
    # 中文字形在 Windows 上比 Tk 默认的 Segoe UI 好看且不糊；其他平台保持系统默认
    return "Microsoft YaHei UI" if sys.platform == "win32" else ""


def bootstrap() -> bool:
    global _BOOTSTRAPPED
    if _BOOTSTRAPPED:
        return True
    _BOOTSTRAPPED = True
    if sys.platform != "win32":
        return False
    # 必须在第一个 Tk 窗口创建之前声明；失败不致命（退回系统位图缩放）
    try:
        fn = ctypes.windll.user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = ctypes.c_int
        fn(ctypes.c_void_p(-4))          # PER_MONITOR_AWARE_V2
        return True
    except Exception:               # 旧系统没有这个 API：退下一档
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return True
    except Exception:               # shcore 不可用（老 Windows）：再退一档
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return True
    except Exception:               # 三档都失败：退回系统位图缩放，不致命
        return False


def dpi_factor(root: Any) -> float:
    try:
        dpi = float(root.winfo_fpixels("1i"))
    except Exception:
        return 1.0
    if dpi <= 0:
        return 1.0
    factor = dpi / 96.0
    if factor < 0.75:
        return 0.75
    if factor > 4.0:
        return 4.0
    return factor


def px(root: Any, n: int | float) -> int:
    return int(round(float(n) * dpi_factor(root)))


def _font_conf(section: str | None) -> dict:
    from pm_workbench.core.config import CFG
    if section is None:
        f = getattr(CFG, "font", {})
        return f if isinstance(f, dict) else {}
    ui = getattr(CFG, "ui", {})
    sec = ui.get(section, {}) if isinstance(ui, dict) else {}
    f = sec.get("font", {}) if isinstance(sec, dict) else {}
    return f if isinstance(f, dict) else {}


def font_spec(widget: Any, size: int | None = None, bold: bool = False,
              section: str | None = None) -> tuple[str, int, str]:
    f = _font_conf(section)
    base = _pos_int(f.get("default"), 12) if size is None else size
    weight = "bold" if bold else str(f.get("weight") or "normal")
    if weight not in ("normal", "bold"):
        weight = "normal"
    return (_font_family(), base, weight)


def _apply_fonts(font: dict, skin: bool) -> None:
    size = _pos_int(font.get("default"), 12)
    weight = font.get("weight", "normal")
    if weight not in ("normal", "bold"):
        weight = "normal"
    family = _font_family() if skin else ""
    for fname in _NAMED_FONTS:
        try:
            named = tkfont.nametofont(fname)
            opts: dict[str, Any] = {"size": size, "weight": weight}
            if family:
                opts["family"] = family
            named.configure(**opts)
        except (KeyError, RuntimeError):
            pass                          # 字体未实例化：跳过


def apply(root: tk.Misc, section: str | None = None,
          skin: bool = True, palette: str | None = None) -> None:
    global PALETTE
    if skin:
        # None = 主程序（灰+黑字）；工具包目前保持旧蓝灰，按包迁移时显式传 "gray"
        kind = palette if palette is not None else ("gray" if section is None
                                                     else "legacy")
        PALETTE = GRAY_PALETTE if kind == "gray" else LEGACY_PALETTE
    font = _font_conf(section)
    _apply_fonts(font, skin)
    style = ttk.Style(root)
    rowheight = _pos_int(font.get("tree_rowheight"), 38)
    if skin:
        rowheight = px(root, rowheight)
    heading_size = _pos_int(font.get("heading_size"), 13)
    heading_font = ((_font_family(), heading_size, "bold") if skin
                    else ("", heading_size, "bold"))
    style.configure("Treeview", rowheight=rowheight)
    style.configure("Treeview.Heading", font=heading_font)
    if not skin:
        return
    _apply_skin(root, style, font, heading_font)


def _apply_skin(root: Any, style: ttk.Style, font: dict,
                heading_font: tuple[str, int, str]) -> None:
    P = PALETTE
    if "clam" in style.theme_names():
        style.theme_use("clam")
    try:
        root.configure(bg=P["BG"])
    except Exception:               # 非标准根部件不支持 background：忽略
        pass
    style.configure(".", background=P["BG"], foreground=P["TEXT"],
                    font="TkDefaultFont")
    style.configure("TFrame", background=P["BG"])
    style.configure("Card.TFrame", background=P["SURFACE"])
    style.configure("TLabel", background=P["BG"], foreground=P["TEXT"])
    style.configure("Muted.TLabel", background=P["BG"], foreground=P["MUTED"])
    style.configure("Heading.TLabel", background=P["BG"],
                    foreground=P["TEXT"], font=heading_font)

    pad = (px(root, 12), px(root, 6))
    style.configure("TButton", background=P["BUTTON_BG"],
                    foreground=P["TEXT"], bordercolor=P["BORDER"],
                    lightcolor=P["BUTTON_BG"], darkcolor=P["BUTTON_BG"],
                    relief="flat", padding=pad, font="TkDefaultFont")
    style.map("TButton",
              background=[("disabled", P["BUTTON_BG"]),
                          ("pressed", P["BUTTON_HOVER"]),
                          ("active", P["BUTTON_HOVER"])],
              foreground=[("disabled", P["DISABLED_FG"])])
    for name, bg, hover in (
            ("Primary.TButton", P["ACCENT"], P["ACCENT_HOVER"]),
            ("Danger.TButton", P["DANGER"], P["DANGER_HOVER"])):
        style.configure(name, background=bg, foreground=P["ACCENT_FG"],
                        bordercolor=bg, lightcolor=bg, darkcolor=bg,
                        relief="flat", padding=pad, font="TkDefaultFont")
        style.map(name,
                  background=[("disabled", P["BORDER_STRONG"]),
                              ("pressed", hover), ("active", hover)],
                  foreground=[("disabled", P["SURFACE"])])

    rowheight = px(root, _pos_int(font.get("tree_rowheight"), 38))
    style.configure("Treeview", background=P["FIELD_BG"],
                    fieldbackground=P["FIELD_BG"], foreground=P["TEXT"],
                    borderwidth=0, relief="flat", rowheight=rowheight,
                    font="TkDefaultFont")
    style.map("Treeview",
              background=[("selected", P["SELECTION"])],
              foreground=[("selected", P["SELECTION_FG"])])
    style.configure("Treeview.Heading", background=P["HEADER_BG"],
                    foreground=P["MUTED"], relief="flat", borderwidth=0,
                    padding=(px(root, 10), px(root, 8)),
                    font=heading_font)
    style.map("Treeview.Heading",
              background=[("active", P["BUTTON_HOVER"])],
              foreground=[("active", P["TEXT"])])

    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar",
                        background=P["BORDER_STRONG"], troughcolor=P["BG"],
                        bordercolor=P["BG"], lightcolor=P["BORDER_STRONG"],
                        darkcolor=P["BORDER_STRONG"], arrowcolor=P["MUTED"],
                        gripcount=0, relief="flat", width=px(root, 12),
                        arrowsize=px(root, 12))
        style.map(f"{orient}.TScrollbar",
                  background=[("active", P["MUTED"])])

    style.configure("TCombobox", fieldbackground=P["FIELD_BG"],
                    background=P["FIELD_BG"], foreground=P["TEXT"],
                    arrowcolor=P["MUTED"], bordercolor=P["BORDER"],
                    lightcolor=P["FIELD_BG"], darkcolor=P["FIELD_BG"],
                    padding=(px(root, 6), px(root, 4)))
    style.map("TCombobox",
              fieldbackground=[("readonly", P["FIELD_BG"])],
              foreground=[("readonly", P["TEXT"])],
              selectbackground=[("readonly", P["FIELD_BG"])],
              selectforeground=[("readonly", P["TEXT"])])
    style.configure("TNotebook", background=P["BG"], borderwidth=0,
                    tabmargins=(px(root, 4), px(root, 4), 0, 0))
    style.configure("TNotebook.Tab", background=P["SURFACE_ALT"],
                    foreground=P["MUTED"], borderwidth=0,
                    padding=(px(root, 16), px(root, 8)),
                    font="TkDefaultFont")
    style.map("TNotebook.Tab",
              background=[("selected", P["SURFACE"])],
              foreground=[("selected", P["TEXT"])])
    style.configure("TCheckbutton", background=P["BG"],
                    foreground=P["TEXT"], focuscolor=P["BG"])
    style.map("TCheckbutton", background=[("active", P["BG"])])
    style.configure("TRadiobutton", background=P["BG"],
                    foreground=P["TEXT"], focuscolor=P["BG"])

    _apply_option_db(root)


def _apply_option_db(root: tk.Misc) -> None:
    P = PALETTE
    pad_x = px(root, 10)
    pad_y = px(root, 5)
    opts: dict[str, str] = {
        "*Background": P["BG"],
        "*Foreground": P["TEXT"],
        "*Toplevel.background": P["BG"],
        "*Frame.background": P["BG"],
        "*Label.background": P["BG"],
        "*Label.foreground": P["TEXT"],
        "*Button.background": P["BUTTON_BG"],
        "*Button.foreground": P["TEXT"],
        "*Button.activebackground": P["BUTTON_HOVER"],
        "*Button.activeforeground": P["TEXT"],
        "*Button.disabledforeground": P["DISABLED_FG"],
        "*Button.relief": "flat",
        "*Button.borderwidth": "0",
        "*Button.highlightthickness": "0",
        "*Button.cursor": "hand2",
        "*Button.padx": str(pad_x),
        "*Button.pady": str(pad_y),
        "*Entry.background": P["FIELD_BG"],
        "*Entry.foreground": P["TEXT"],
        "*Entry.insertbackground": P["TEXT"],
        "*Entry.relief": "flat",
        "*Entry.highlightthickness": "1",
        "*Entry.highlightbackground": P["BORDER"],
        "*Entry.highlightcolor": P["ACCENT"],
        "*Text.background": P["FIELD_BG"],
        "*Text.foreground": P["TEXT"],
        "*Text.insertbackground": P["TEXT"],
        "*Text.relief": "flat",
        "*Text.highlightthickness": "1",
        "*Text.highlightbackground": P["BORDER"],
        "*Text.highlightcolor": P["ACCENT"],
        "*Listbox.background": P["FIELD_BG"],
        "*Listbox.foreground": P["TEXT"],
        "*Listbox.relief": "flat",
        "*Listbox.highlightthickness": "1",
        "*Listbox.highlightbackground": P["BORDER"],
        "*Listbox.selectbackground": P["SELECTION"],
        "*Listbox.selectforeground": P["SELECTION_FG"],
        "*Canvas.background": P["FIELD_BG"],
        "*Canvas.highlightthickness": "0",
        "*Checkbutton.background": P["BG"],
        "*Checkbutton.foreground": P["TEXT"],
        "*Checkbutton.activebackground": P["BG"],
        "*Checkbutton.activeforeground": P["TEXT"],
        "*Checkbutton.selectcolor": P["FIELD_BG"],
        "*Checkbutton.highlightthickness": "0",
        "*Scrollbar.background": P["SURFACE_ALT"],
        "*Scrollbar.troughcolor": P["BG"],
        "*Scrollbar.activebackground": P["BORDER_STRONG"],
        "*Scrollbar.highlightthickness": "0",
        "*Scrollbar.borderwidth": "0",
        "*LabelFrame.background": P["SURFACE"],
        "*LabelFrame.foreground": P["TEXT"],
        "*Menu.background": P["SURFACE"],
        "*Menu.foreground": P["TEXT"],
        "*Menu.activebackground": P["SELECTION"],
        "*Menu.activeforeground": P["SELECTION_FG"],
    }
    for pattern, value in opts.items():
        try:
            root.option_add(pattern, value)
        except tk.TclError:         # 该模式在当前 Tk 版本不存在：跳过
            pass


def clamp_size(root: Any, width: int, height: int,
               margin_x: int = 40, margin_y: int = 100) -> tuple[int, int]:
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    w = min(width, max(320, sw - px(root, margin_x)))
    h = min(height, max(240, sh - px(root, margin_y)))
    return w, h


def apply_window(root: Any, name: str,
                 default_w: int, default_h: int,
                 default_min_w: int | None = None,
                 default_min_h: int | None = None) -> None:
    from pm_workbench.core.config import CFG
    ui = getattr(CFG, "ui", {})
    sec = ui.get(name, {}) if isinstance(ui, dict) else {}
    w = sec.get("window", {}) if isinstance(sec, dict) else {}
    width = px(root, _pos_int(w.get("width"), default_w))
    height = px(root, _pos_int(w.get("height"), default_h))
    # 高 DPI 下逻辑屏幕变小：窗口初始尺寸不许超出屏幕，免得按钮被推到屏幕外
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    width = min(width, max(320, sw - px(root, 40)))
    height = min(height, max(240, sh - px(root, 80)))
    root.geometry(f"{width}x{height}")
    min_w = w.get("min_width", default_min_w)
    min_h = w.get("min_height", default_min_h)
    if min_w is not None and min_h is not None:
        root.minsize(px(root, _pos_int(min_w, 1)),
                     px(root, _pos_int(min_h, 1)))
