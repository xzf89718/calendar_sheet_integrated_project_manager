# -*- coding: utf-8 -*-
# 职责：主窗口 GUI（WorkbenchWindow）与它的全部弹窗——日历 / 按钮行 / 项目列表三块，
#   聚合 / 日历 / 表格三种视图模式，周报模式、收藏夹，以及搜索、筛选、模板、
#   备份、当天明细等弹窗。**只做界面编排与调用**，数据逻辑一律走 db.py。
# 对外入口：WorkbenchWindow（主窗口类）、run()（起窗口 + mainloop）。
# 依赖：config.CFG、db、calendar_gui、editor、reader、importer、exporter、
#   notifier、theme / widgets、show_icon、workbench_ui.bench_core。
# 约束：布局被 test_gui_layout 钉死（分页行先 pack(side="bottom")、横幅用 before=
#   钉位、底部条先 pack 到下方再让表格 expand），动前先看那组测试；本模块只在
#   config 能正常加载时被 import（配置坏了的路径走 main.py 的 --check-config）。

import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from datetime import date
from functools import partial
from typing import Any

import pm_workbench.core.db_migrate as db_migrate
from pm_workbench.core.db import Database, SNAPSHOT_FIELDS, short_id
from pm_workbench.ui.editor import LABELS
from pm_workbench.core.config import BASE_DIR
from pm_workbench.core.config import CFG as _CFG
from pm_workbench.ui.calendar_gui import CalendarWidget
from pm_workbench.ui.editor import SnapshotEditor
from pm_workbench.ui.reader import ProjectReader
from pm_workbench.ui import bench_core as _bc
from pm_workbench.ui import theme, widgets

# CFG 在 GUI 里用得极密（显示列、标签、字段开关全走它），逐处收窄只会
# 制造大量无用分支，这里整体按 Any 用；配置坏了根本进不到本模块。
CFG: Any = _CFG

# 三视图模式（v3.2.0）：启动时选定，运行中不切换
VIEWS = ("aggregate", "calendar", "table")

# 作者联系方式（与 README 保持一致；改这里要同步 README）
ABOUT_EMAIL = "zifeng.xu@foxmail.com"


# 收藏夹快捷键的目标解析（v6.5.1，纯函数便于单测）：
#   Ctrl+N        -> 第 N 个**静态**收藏夹（跳过动态规则夹，保持老手感）
#   Alt+N         -> 第 N 个**动态规则夹**（顺序同收藏夹列表：逾期/今日/本周）
#   Ctrl+0        -> 退出收藏夹模式
# 返回 ("exit" | "rule" | "static" | "none", cid)
def fav_hotkey_target(n: int, alt: bool, rows: list, rules: dict) -> tuple:
    dynamic = [cid for cid, _name, _n in rows if rules.get(cid)]
    static = [cid for cid, _name, _n in rows if not rules.get(cid)]
    if alt:
        if 1 <= n <= len(dynamic):
            return ("rule", dynamic[n - 1])
        return ("none", None)
    if n == 0:
        return ("exit", None)
    if 1 <= n <= len(static):
        return ("static", static[n - 1])
    return ("none", None)


class WorkbenchWindow(tk.Tk):
    def __init__(self, db_path: str | None = None, view: str | None = None)-> None:
        super().__init__()
        if db_path is None:
            # 数据库锚定基础目录（开发=代码目录；打包=exe 目录）
            from pm_workbench.core.config import BASE_DIR
            db_path = os.path.join(BASE_DIR, CFG.db_name)
        self.db_path = db_path
        # 运行日志（v6.9.0）：记启动耗时与关闭时长，只记事实不记业务内容
        import time
        self._t0 = time.perf_counter()
        # 定时器登记表（v6.6.1）：销毁窗口时逐个 cancel，见 destroy()
        self._after_ids: dict[str, str] = {}
        # 已有 db 文件：必须能用，不能用就报错退出
        if os.path.exists(self.db_path):
            try:
                self.db = Database(self.db_path)
                self.db.conn.execute(
                    "SELECT 1 FROM projects LIMIT 1").fetchone()
            except db_migrate.NeedMigration as e:
                # v5.20.0：主程序只提示、不迁移——库文件一个字节都不动
                messagebox.showerror("这个库需要先升级", db_migrate.hint(e))
                self.destroy()
                raise SystemExit(1)
            except Exception as e:
                messagebox.showerror(
                    "数据库错误",
                    f"已有db文件，但无法使用：\n{e}")
                self.destroy()
                raise SystemExit(1)
        else:
            self.db = Database(self.db_path)
        # 视图模式（v3.2.0；v6.25.0 起可按 F2/F3/F4 在运行中切换）。
        # view 已在入口按 命令行 --view > fields.json 缺省 > aggregate
        # 解析过；标题栏加视图标注，避免"界面怎么变了"的困惑
        self.view = view if view in VIEWS else "aggregate"
        # 窗口按屏幕自适应：留边距，保证底部按钮一启动就可见（尺寸可配置）
        win = CFG.window
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        want_w = theme.px(self, win.get("width", 1480))
        want_h = theme.px(self, win.get("height", 860))
        margin_x = theme.px(self, win.get("margin_x", 80))
        margin_y = theme.px(self, win.get("margin_y", 120))
        self.geometry(
            f"{min(want_w, sw - margin_x)}x{min(want_h, sh - margin_y)}")
        self.show_closed = False
        self._setup_fonts()

        self.mode = "followup"        # followup=跟进表(默认) / weekly=周报
        # 收藏夹模式（v2.7.0）：fav_ids=None 未开启；否则为当前收藏夹的
        # 项目 id 集合。纯视图筛选 —— 数据模型不知道它的存在，
        # 只是 _query_kwargs 给现有筛选接口多传一组 id。
        self.fav_ids: set[str] | None = None
        self.fav_coll: tuple | None = None   # (collection_id, name)
        # F1 速查窗（v6.19.1）：留着引用才能"再按一次就关"；None = 没开着
        self._help_win: "ShortcutHelp | None" = None
        # 搜索弹窗 / 收藏夹面板的引用同样留着（视图切换时要清）
        self._search_popup: "SearchPopup | None" = None
        self._fav_dialog: Any = None
        # 视图切换要保住的状态（搜索词 / 列筛选 / 排序 / FTS 勾选），见 _capture_view_state
        self._view_state: dict = {}
        self._build_menubar()
        self._apply_view_title()
        self._build_view_body()

    # 顶部菜单栏：低频动作用菜单承载，工具条只留高频按钮（v6.33.0）
    def _build_menubar(self) -> None:
        P = theme.PALETTE
        mkw: dict[str, Any] = {
            "tearoff": 0, "bg": P["SURFACE"], "fg": P["TEXT"],
            "activebackground": P["SELECTION"],
            "activeforeground": P["SELECTION_FG"],
            "disabledforeground": P["DISABLED_FG"],
            "bd": 0, "relief": "flat", "font": theme.font_spec(self),
        }
        menubar = tk.Menu(self, **mkw)
        self.menubar = menubar

        file_m = tk.Menu(menubar, **mkw)
        file_m.add_command(label="新建项目", accelerator="Ctrl+N",
                           command=self._new_project)
        file_m.add_command(label="导入…", accelerator="Ctrl+I",
                           command=self._import)
        file_m.add_command(label="导出…", accelerator="Ctrl+S",
                           command=self._export)
        file_m.add_separator()
        file_m.add_command(label="导出周报…", command=self._export_weekly,
                           state="disabled")
        self._mi_wk_export = int(file_m.index("end") or 0)
        self.menu_wk_export = file_m
        menubar.add_cascade(label="文件", menu=file_m)
        self._menu_file = file_m

        view_m = tk.Menu(menubar, **mkw)
        view_m.add_command(label="刷新", accelerator="F5",
                           command=self.reload)
        view_m.add_command(label="周报模式", command=self._menu_toggle_mode)
        self._mi_mode = int(view_m.index("end") or 0)
        self.menu_mode = view_m
        menubar.add_cascade(label="视图", menu=view_m)
        self._menu_view = view_m

        tool_m = tk.Menu(menubar, **mkw)
        tool_m.add_command(label="今日推送", command=self._notify_now)
        tool_m.add_command(label="备份", accelerator="Ctrl+B",
                           command=self._backup)
        menubar.add_cascade(label="工具", menu=tool_m)
        self._menu_tool = tool_m

        help_m = tk.Menu(menubar, **mkw)
        help_m.add_command(label="快捷键", accelerator="F1",
                           command=self._hot_help)
        help_m.add_separator()
        help_m.add_command(label="关于本软件…", command=self._open_about)
        menubar.add_cascade(label="帮助", menu=help_m)
        self._menu_help = help_m

        self.configure(menu=menubar)
        self._sync_menu_state()

    def _sync_menu_state(self) -> None:
        if not hasattr(self, "_menu_view"):
            return
        weekly = getattr(self, "mode", "followup") == "weekly"
        cal = getattr(self, "view", "aggregate") == "calendar"
        self._menu_view.entryconfigure(
            self._mi_mode, label="跟进表模式" if weekly else "周报模式",
            state="disabled" if cal else "normal")
        self._menu_file.entryconfigure(
            self._mi_wk_export,
            state="normal" if (weekly and not cal) else "disabled")

    def _menu_toggle_mode(self) -> None:
        if self.view == "calendar" or not hasattr(self, "tree"):
            return
        self._toggle_mode()

    def _open_about(self) -> None:
        dlg = getattr(self, "_about_win", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.lift()
            return
        self._about_win = AboutDialog(self)

    # 标题栏带视图标注：切换视图时重算，避免"界面怎么变了"的困惑
    def _apply_view_title(self) -> None:
        _mark = {"calendar": "仅日历", "table": "仅表格"}.get(self.view)
        self._base_title = CFG.product_name + (
            f" \u2014\u2014 [{_mark}]" if _mark else "")
        self.title(self._base_title)   # 收藏夹模式时标题栏再追加夹名
        self._sync_menu_state()

    # 按 self.view 建"视图相关"的全部部件。视图切换（v6.25.0）靠拆了重建，
    # 所以这里只放"随视图变化"的部分：数据库连接、字体、收藏夹状态都不动。
    def _build_view_body(self) -> None:
        # ---- 上半：通用日历（v3.2.0 仅表格模式不创建） ----
        self.cal: CalendarWidget | None = None
        if self.view != "table":
            self.cal = CalendarWidget(
                self,
                get_entries=self._cal_entries,
                on_entry_click=self._open_project,   # 点条目 -> 看项目
                on_day_click=self._open_day,     # 点日期/还有N条 -> 当天明细
                # v3.4.2 分视图：纯日历吃满窗口、可放开条数；聚合/周报
                # 格子行高有限，保持紧凑。
                max_per_day=(CFG.cal_ui.get("max_per_day_view", 5)
                             if self.view == "calendar"
                             else CFG.cal_ui.get("max_per_day", 1)),
                colors=_kind_colors(),           # 类别颜色：calendar_dates 配置
                # v6.6.0：构造期不自动刷新——紧接着 _build_list 的 reload
                # 会刷一次；两次全表扫描是 30k 项目启动慢的主因之一
                autorefresh=False,
            )
        if self.view == "calendar":
            # 仅日历模式（v3.2.0）：表格 + 按钮行整体移除，日历吃满窗口；
            # 最底保留一行，至少"新建项目"（复用 _new_project 原链路）。
            # pack 钉位坑：按钮行第一个 pack 且 side="bottom" 锚定，
            # 日历 fill=both 吃掉剩余空间，按钮行永不被挤没
            cal_bar = tk.Frame(self, bg=theme.PALETTE["BG"])
            cal_bar.pack(side="bottom", fill="x",
                         padx=theme.px(self, 12), pady=theme.px(self, 10))
            widgets.button(cal_bar, "新建项目", self._new_project,
                           kind="primary").pack(side="left",
                                                padx=theme.px(self, 4))
            assert self.cal is not None
            self.cal.pack(fill="both", expand=True,
                          padx=theme.px(self, 12), pady=theme.px(self, 8))
        elif self.cal is not None:
            self.cal.pack(fill="x", padx=theme.px(self, 12),
                          pady=(theme.px(self, 8), theme.px(self, 4)))

        if self.view != "calendar":
            self._build_buttons()   # 按钮行+提示行（v3.2.0 仅日历模式整体不创建）
            self._build_list()      # 列表区（cols/tree/滚动条/启动加载/通知）
        else:
            # 仅日历模式：无表格无按钮行，只需日期哨兵（日历开着过夜自动翻新）
            self._last_seen_date: "date | None" = None
            self._after_keep("date_watch", 60 * 1000, self._date_watch_loop)
            # 启动即刷一次：自动 refresh=False，这里不刷的话直接以 --view calendar
            # 启动会白屏（只有切换视图路径才调 reload）
            self.reload()

    # 切换视图（v6.25.0，F2/F3/F4）：视图决定"建哪些部件"，所以做法是
    # 拆掉根窗口的全部子部件、按新视图重建。
    # v6.27.1：**搜索词 / 列筛选 / 排序 / FTS 勾选要跨重建保留**——以前拆完重建
    # 就全回到默认，用户刚筛好的东西一按 F4 就白筛了。状态先存到 self._view_state，
    # 目标视图没有这些控件（仅日历）就先冻着，切回来再恢复。
    def _capture_view_state(self) -> None:
        st: dict = getattr(self, "_view_state", None) or {}
        if hasattr(self, "search_var"):
            st["search"] = self.search_var.get()
        if hasattr(self, "col_filters"):
            st["filters"] = dict(self.col_filters)
        if hasattr(self, "sort_col"):
            st["sort"] = (self.sort_col, self.sort_reverse)
            st["mode"] = self.mode
        if hasattr(self, "fts_var"):
            st["fts"] = bool(self.fts_var.get())
        self._view_state = st

    def _restore_view_state(self) -> None:
        st: dict = getattr(self, "_view_state", None) or {}
        if not st or self.view == "calendar":
            # 仅日历视图没有搜索框 / 筛选行 / 表格：此时 self.tree 已经是销毁掉的
            # 旧部件，碰它就 TclError。状态留在 _view_state 里，切回来再恢复。
            return
        if "search" in st and hasattr(self, "search_var"):
            self.search_var.set(st["search"])
        if "filters" in st and hasattr(self, "col_filters"):
            for col, value in (st["filters"] or {}).items():
                if col in self.col_filters:
                    self.col_filters[col] = value
        if "sort" in st and hasattr(self, "sort_col") \
                and st.get("mode") == self.mode:
            self.sort_col, self.sort_reverse = st["sort"]
            self._refresh_headings()
        if "fts" in st and hasattr(self, "fts_var"):
            self.fts_var.set(st["fts"])

    def switch_view(self, view: str) -> None:
        if view not in VIEWS or view == self.view:
            return
        self._capture_view_state()
        # 速查窗 / 搜索框 / 收藏夹面板都是根窗口的子部件，重建时一起没；
        # 先把引用清掉，免得后续代码去碰已经销毁的窗
        for name in ("_search_popup", "_help_win", "_fav_dialog"):
            setattr(self, name, None)
        # 仅日历视图没有按钮行与收藏夹横幅：留在"收藏夹模式"里等于看不见的
        # 筛选条件，切过去就退出
        if view == "calendar":
            self.fav_ids = None
            self.fav_coll = None
        for key in list(getattr(self, "_after_ids", {})):
            self._after_drop(key)
        for w in self.winfo_children():
            if w is getattr(self, "menubar", None):
                continue                  # 菜单栏挂在窗口上，重建视图时不拆
            w.destroy()
        self.cal = None
        self.view = view
        self._apply_view_title()
        self._build_view_body()
        self._restore_view_state()
        if self.fav_coll is not None:
            self._fav_chrome()
        self.update_idletasks()
        self.reload()                 # 恢复状态后按新筛选重查一次

    # ---------- 定时器（v6.6.1） ----------
    # 每分钟/每半小时的 after 原来没人 cancel，窗口销毁后照样触发，Tk 只好
    # 往 stderr 打 "invalid command name ..._notify_today"。统一登记 + 销毁时
    # 撤销，正常退出与反复开关窗口都不再漏。
    def _after_keep(self, key: str, ms: int, fn: Any) -> None:
        self._after_ids[key] = self.after(ms, fn)

    def _after_drop(self, key: str) -> None:
        aid = self._after_ids.pop(key, None)
        if aid is not None:
            try:
                self.after_cancel(aid)
            except tk.TclError:      # 窗口已进销毁流程
                pass

    def destroy(self) -> None:
        for key in list(getattr(self, "_after_ids", {})):
            self._after_drop(key)
        # 正常关闭：盖个时间戳（判断"上次是不是异常退出"）并记一笔运行时长
        from pm_workbench.core import diag, runlog
        try:
            diag.mark_clean_exit()
            import time
            runlog.shutdown(time.perf_counter() - self._t0)
        except Exception:
            pass
        super().destroy()

    # Tk 默认把回调异常打到 stderr——GUI 双击启动时那里没人看得见。
    # 覆盖它：写 logs/error-*.log，再用 dialogs.error 弹"问题 / 怎么办"，
    # 详情可一键复制（客户报障直接粘贴，不用截图）。
    def report_callback_exception(self, exc: Any, val: Any,
                                  tb: Any) -> None:
        from pm_workbench.core import diag, errors
        from pm_workbench.ui import dialogs
        # 可预期（路径写错之类）也进日志，但文件名带 -expected，文案直接给"怎么办"
        known = errors.translate(val)
        kind = "expected" if known is not None else "unexpected"
        path = diag.write_exception_log(
            exc, val, tb,
            context={"数据库": self.db_path,
                     "怎么办": known.hint if known is not None else ""},
            kind=kind)
        if known is not None:
            message, hint = known.message, known.hint
        else:
            message = f"{type(val).__name__}: {val}"
            hint = "数据没有被改动。先重试一次；还不行就把「复制详情」的内容发给作者"
        if path:
            hint += f"（日志：{os.path.relpath(path)}）"
        else:
            hint += "（日志目录写不出去）"
        dialogs.error(self, "出错了", message, hint=hint,
                      detail=f"{exc.__name__}\n{val}\n\n{tb}")

    def _build_buttons(self) -> None:
        # ---- 工具条：先于列表打包，保证任何情况下底部按钮都在 ----
        P = theme.PALETTE
        gap = theme.px(self, 3)
        sep_pad = theme.px(self, 4)
        toolbar = widgets.card(self)
        toolbar.pack(fill="x", padx=theme.px(self, 10),
                     pady=(theme.px(self, 6), theme.px(self, 8)))
        btns = tk.Frame(toolbar, bg=P["SURFACE"])
        btns.pack(fill="x", padx=theme.px(self, 8),
                  pady=theme.px(self, 8))

        def sep() -> None:
            tk.Frame(btns, bg=P["BORDER"], width=1).pack(
                side="left", fill="y", padx=sep_pad, pady=theme.px(self, 2))

        bpad = theme.px(self, 8)
        # 右组先打包（搜索 + 索引搜正文）：固定占位，窗口变窄也永不被挤掉
        self.search_btn = widgets.button(btns, "搜索", self._open_search,
                                         kind="soft", padx=bpad)
        self.search_btn.pack(side="right", padx=gap)
        # 走全文索引搜正文/简述（v6.15.0）。默认关：保持原有"搜当前快照的列"语义。
        self.fts_var = tk.BooleanVar(value=bool(getattr(
            CFG, "fts_search_default", False)))
        self.fts_chk = tk.Checkbutton(
            btns, text="索引搜正文", variable=self.fts_var,
            command=self._on_fts_toggle,
            bg=P["SURFACE"], fg=P["TEXT"], activebackground=P["SURFACE"],
            activeforeground=P["TEXT"], selectcolor=P["SURFACE"],
            highlightthickness=0, bd=0, cursor="hand2",
            state="normal" if getattr(CFG, "fts_enabled", True) else "disabled")
        self.fts_chk.pack(side="right", padx=theme.px(self, 6))

        # 左组：新建 / 导入 / 导出
        self.new_btn = widgets.button(btns, "新建项目", self._new_project,
                                      kind="primary", padx=theme.px(self, 10))
        self.new_btn.pack(side="left", padx=gap)
        self.import_btn = widgets.button(btns, "导入", self._import,
                                         padx=bpad)
        self.import_btn.pack(side="left", padx=gap)
        self.export_btn = widgets.button(btns, "导出", self._export,
                                         padx=bpad)
        self.export_btn.pack(side="left", padx=gap)
        sep()
        # 中组：查看 / 筛选 / 收藏夹
        widgets.button(btns, "查看/跟进", self._open_selected,
                       padx=bpad).pack(side="left", padx=gap)
        self.closed_btn = widgets.button(btns, "显示已关闭",
                                         self._toggle_closed, padx=bpad)
        self.closed_btn.pack(side="left", padx=gap)
        widgets.button(btns, "清除筛选", self._clear_filters,
                       padx=bpad).pack(side="left", padx=gap)
        # 收藏夹（v2.7.0，仅 fields.json 的 favorites.enabled=true 显示）
        if CFG.favorites_enabled:
            self.fav_var = tk.StringVar()
            self.fav_btn = widgets.button(btns, CFG.favorites_label,
                                          self._open_favorites, padx=bpad)
            self.fav_btn.pack(side="left", padx=gap)
            # 模式横幅（状态 + 移出 + 退出）建在分页行里，与
            # "共 N 条"同一行（v2.7.2）：小窗口下不会像独立一行那样
            # 被挤出可视区。默认不打包，进入模式时显示
            self.bind("<Control-KeyPress>", self._fav_hotkey)
        self.bind("<Alt-KeyPress>", self._fav_rule_hotkey)
        self.search_var = tk.StringVar()
        # 防抖：停手 300ms 后才过滤。输入法合成期间界面不动，
        # 避免 Tk+中文IME 的合成串被重绘打断（按"-"吐出旧文字的病根）
        self._search_popup = None
        self.search_var.trace_add("write", self._search_changed)
        # 提示单独一行，放在工具条下方（保留引用：收藏夹横幅要插在
        # 它前面，保证小窗口下横幅不被挤出可视区——v2.7.2 修复）
        self.hint_lbl = widgets.label(
            self, "提示: 左键表头=排序  右键表头=筛选  "
                  "搜索=多关键词空格分隔(AND)", kind="muted", anchor="w")
        self.hint_lbl.pack(fill="x", padx=theme.px(self, 16),
                           pady=(0, theme.px(self, 6)))


    def _search_changed(self, *_a: object)-> None:
        self._after_drop("search")
        self._after_keep("search", 300, self._do_search)

    def _do_search(self)-> None:
        self._after_ids.pop("search", None)
        self.reload()
        self._update_search_btn()

    def _open_search(self)-> None:
        if self._search_popup is not None and \
                self._search_popup.winfo_exists():
            self._search_popup.lift()
            return
        self._search_popup = SearchPopup(self, self.search_btn,
                                         self.search_var)
        self._update_search_btn()

    def _update_search_btn(self)-> None:
        term = self.search_var.get().strip()
        self.search_btn.config(text=f"搜索:{term}" if term else "搜索")

    def _build_list(self) -> None:
        # ---- 下半：项目列表（最后打包，吃掉剩余全部空间） ----
        P = theme.PALETTE
        bottom = tk.Frame(self, bg=P["BG"])
        bottom.pack(fill="both", expand=True, padx=theme.px(self, 12),
                    pady=(0, theme.px(self, 10)))
        # 显示列：由 fields.json 的 display_mainsheet 段决定（原名/别名/
        # 开关/顺序）。底层数据仍是全量字段，导出不受显示配置影响
        self.cols = tuple(n for n, _h in CFG.display_cols)
        self.heads = {n: h for n, h in CFG.display_cols}
        # Excel 式筛选状态：每列一个选中值集合，None = 该列不筛选
        self.col_filters: dict[str, set[str] | None] = {
            c: None for c in self.cols}
        # 表格区：纵横向滚动条，列宽固定不压缩
        area = widgets.card(bottom)
        self.tree = ttk.Treeview(area, columns=self.cols, show="headings",
                                 selectmode="browse", height=6)
        widgets.configure_tree(self.tree)
        # 默认单选；收藏夹面板打开期间临时改为多选（Ctrl/Shift，
        # 批量加入收藏夹用），面板关闭即恢复。单项目操作取第一个
        # 选中项（_selected_id）
        for c in self.cols:
            self.tree.heading(c, text=self.heads[c],
                              command=partial(self._sort, c))
            self.tree.column(c, width=110, minwidth=60, stretch=False)
        ysb = ttk.Scrollbar(area, orient="vertical",
                            command=self.tree.yview)
        xsb = ttk.Scrollbar(bottom, orient="horizontal",
                            command=self.tree.xview)
        self.tree.configure(yscrollcommand=ysb.set,
                            xscrollcommand=xsb.set)
        # 空状态提示：表格中央浮层（place 不影响 pack 顺序）
        self.empty_lbl = widgets.label(area, "", kind="muted",
                                       justify="center", anchor="center")
        # v2.1 翻页式：第 X~Y/共 N 提示 + 上/下一页（恒定每页渲染量）。
        # v2.7.3：翻页行（共N条/上下页/收藏夹横幅）第一个打包且锚定
        # 底部（side="bottom"）——高度先于表格被保证，窗口纵向紧张时
        # 表格少显示几行（可滚动），最底行永不被吞；位置仍在表格下方
        lrow = tk.Frame(bottom, bg=P["BG"])
        lrow.pack(side="bottom", fill="x",
                  pady=(theme.px(self, 6), 0))
        self.limit_lbl = widgets.label(lrow, "", kind="muted", anchor="w")
        self.limit_lbl.pack(side="left", pady=theme.px(self, 4))
        # 收藏夹模式横幅：分页行的子部件，排在"共 N 条"左边
        if CFG.favorites_enabled:
            self.fav_banner = tk.Frame(lrow, bg=P["WARN_BG"],
                                       highlightthickness=1,
                                       highlightbackground=P["WARN_FG"],
                                       bd=0)
            self.fav_state_lbl = tk.Label(
                self.fav_banner, textvariable=self.fav_var,
                bg=P["WARN_BG"], fg=P["WARN_FG"], anchor="w")
            self.fav_state_lbl.pack(side="left", padx=(8, 4),
                                    pady=theme.px(self, 3))
            # 移出：把主表格选中项目从当前夹剔除（只删索引，v2.7.2）；
            # 周报模式下禁用（与面板"加入"一致）
            self.fav_remove_btn = widgets.button(
                self.fav_banner, "移出", self._fav_remove_selected)
            self.fav_remove_btn.pack(side="left", padx=theme.px(self, 3))
            self.fav_exit_btn = widgets.button(
                self.fav_banner, f"退出{CFG.favorites_label}",
                self._exit_favorites)
            self.fav_exit_btn.pack(side="left", padx=theme.px(self, 3))
        # 滚动条先占位，否则被可伸展的表格挤成零宽/零高
        xsb.pack(side="bottom", fill="x")
        area.pack(fill="both", expand=True)
        ysb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self._open_selected())
        # v6.5.2：回车 = 打开详情（键盘走查列表）
        self.tree.bind("<Return>", lambda e: self._open_selected())
        self.tree.bind("<Button-3>", self._header_menu)  # 右键表头=筛选
        self.next_btn = widgets.button(lrow, "下一页 ▼", self._load_more)
        self.next_btn.config(state="disabled")
        self.next_btn.pack(side="right")
        self.prev_btn = widgets.button(lrow, "▲ 上一页", self._load_prev)
        self.prev_btn.config(state="disabled")
        self.prev_btn.pack(side="right", padx=theme.px(self, 4))
        self.sort_col = None
        self.sort_reverse = False
        self.render_offset = 0
        # 默认排序：JSON 的 default_sort（读不到/有误时 config 已兜底为 id 倒序）
        self.sort_col = CFG.default_sort["column"]
        self.sort_reverse = CFG.default_sort["desc"]
        self._refresh_headings()
        self.reload()          # 启动即加载数据

        # Windows 通知：启动后推一次当天事项，之后每 30 分钟检查跨天
        self._last_notify_date: "date | None" = None
        # 日期哨兵（主程序自带，独立于通知）：每分钟检查今天是否变化，
        # 变了就翻新日历——开着过夜也能自动翻到新日期
        self._last_seen_date = None
        self._after_keep("date_watch", 60 * 1000, self._date_watch_loop)
        self._after_keep("notify_once", 1500, self._notify_today)
        self._after_keep("notify_loop", 30 * 60 * 1000, self._notify_loop)
        self._bind_hotkeys()
        self._check_last_crash()
        self._log_startup()

    # 启动那一笔：版本 / 库 / 项目数 / 视图 / 启动耗时（毫秒）
    def _log_startup(self) -> None:
        from pm_workbench.core import diag, runlog
        try:
            n = self.db.conn.execute(
                "SELECT COUNT(*) FROM projects WHERE status='open'"
            ).fetchone()[0]
        except Exception:
            n = None
        import time
        runlog.startup(version=diag.app_version(),
                       db_name=os.path.basename(self.db_path),
                       projects=n, view=self.view,
                       elapsed_ms=int((time.perf_counter() - self._t0) * 1000))

    # 上次是"崩着退"的话，开窗就给一句：日志在哪、发给谁（不弹窗打扰）
    def _check_last_crash(self) -> None:
        from pm_workbench.core import diag
        path = diag.crash_since_last_exit()
        label = getattr(self, "hint_lbl", None)
        if not path or label is None:
            return
        label.config(
            text=f"上次异常退出过，日志：{os.path.relpath(path)}"
                 "（发给作者即可定位）", fg=theme.PALETTE["DANGER"])

    # ---------- 主窗口快捷键（v6.5.2） ----------
    # 设计口径：能用键盘做完"每天的常规动作"，且不和收藏夹的 Ctrl+数字 /
    # Alt+数字 冲突。所有键在输入框里打字时自动让路。
    def _bind_hotkeys(self) -> None:
        binds = [
            ("<Control-n>", lambda e: self._hot_new()),
            ("<Control-f>", lambda e: self._hot_search()),
            ("<Control-l>", lambda e: self._hot_clear()),
            ("<Control-b>", lambda e: self._hot_backup()),
            ("<Control-i>", lambda e: self._hot_import()),
            ("<Control-s>", lambda e: self._hot_export()),
            ("<Control-t>", lambda e: self._hot_today()),
            ("<F5>", lambda e: self._hot_refresh()),
            ("<F1>", lambda e: self._hot_help()),
            ("<F2>", lambda e: self._hot_view("aggregate")),
            ("<F3>", lambda e: self._hot_view("calendar")),
            ("<F4>", lambda e: self._hot_view("table")),
            ("<Escape>", lambda e: self._hot_escape()),
        ]
        for seq, fn in binds:
            self.bind(seq, fn)

    # 正在输入框里打字就不抢键（搜索框 / 编辑器 / 大文本框）
    def _typing(self) -> bool:
        w = self.focus_get()
        return w is not None and w.winfo_class() in (
            "Entry", "TEntry", "Text", "Spinbox", "TSpinbox")

    def _hot_new(self) -> None:
        if not self._typing():
            self._new_project()

    def _hot_search(self) -> None:
        if self._typing() or self.view == "calendar":
            return                      # 仅日历视图没有搜索框（v6.25.0）
        self._open_search()
        # 打开弹窗后把光标放进输入框，直接打字即可
        popup = self._search_popup
        if popup is not None and hasattr(popup, "_entry"):
            popup._entry.focus_set()

    def _hot_clear(self) -> None:
        if self._typing() or self.view == "calendar":
            return                      # 仅日历视图没有筛选行（v6.25.0）
        self.search_var.set("")
        self._clear_filters()
        self._update_search_btn()

    def _hot_backup(self) -> None:
        if not self._typing():
            self._backup()

    def _hot_import(self) -> None:
        if not self._typing():
            self._import()

    def _hot_export(self) -> None:
        if not self._typing():
            self._export()

    # 日历回今天（只读模式下也能用）
    def _hot_today(self) -> None:
        if self._typing() or self.cal is None:
            return
        self.cal._today()

    def _hot_refresh(self) -> None:
        if not self._typing():
            self.reload()

    # 视图切换（v6.25.0）：F2 聚合 / F3 仅日历 / F4 仅表格。
    # 走 switch_view() 拆了重建，与命令行 --view 用的是同一套构建代码。
    def _hot_view(self, view: str) -> None:
        if not self._typing():
            self.switch_view(view)

    def _hot_escape(self) -> None:
        if self._typing():
            return
        if self.fav_ids is not None:
            self._exit_favorites()

    # F1 是开关键：开着就关（焦点还在主窗口上，不拦一下再按会又开一个）
    def _hot_help(self) -> None:
        if self._typing():
            return
        win = self._help_win
        if win is not None:
            try:
                win.close()
            except tk.TclError:      # 已被别处销毁：清掉引用，下次重新开
                self._help_win = None
            return
        ShortcutHelp(self)

    # ---------- 通知 ----------
    # v6.4.0：通知内容从"今天的日历节点"改成"待跟进三档"（逾期/今天/本周），
    # 逾期才是真痛点——原来的文案只会说"今天没有项目时间节点"
    def _push(self)-> Any:
        import pm_workbench.core.notifier as notifier
        title, lines = notifier.build_due_message(self.db.due_projects())
        return notifier.notify(title, lines)

    def _notify_today(self)-> None:
        self._after_ids.pop("notify_once", None)   # 一次性，已触发
        self._push()
        from datetime import date
        self._last_notify_date = date.today()

    def _notify_loop(self)-> None:
        from datetime import date
        if date.today() != self._last_notify_date:
            self._notify_today()
        self._after_keep("notify_loop", 30 * 60 * 1000, self._notify_loop)

    def _date_watch_loop(self)-> None:
        from datetime import date
        today = date.today()
        if today != self._last_seen_date:
            self._last_seen_date = today
            cal = getattr(self, "cal", None)   # 仅表格模式无日历（v3.2.0）
            if cal is not None:
                if (cal.year, cal.month) != (today.year, today.month):
                    cal.year, cal.month = today.year, today.month
                cal.refresh()
        self._after_keep("date_watch", 60 * 1000, self._date_watch_loop)

    def _notify_now(self)-> None:
        if not self._push():
            messagebox.showinfo(
                "通知未送达",
                "推送需要 Windows 通知库，请安装一次：\n\n"
                "    uv sync\n\n"
                "安装后重启软件即可。", parent=self)

    # ---------- 备份 ----------
    @staticmethod
    def _safe_ident(s: Any) -> Any:
        for ch in '<>:"/\\|?*':
            s = s.replace(ch, "_")
        return s.strip(" .") or "备份"

    def _backup(self) -> None:
        # 备份纯逻辑在 workbench_ui.bench_core（v3.3.0，GUI/CLI 共用一份）
        try:
            from pm_workbench.ui.bench_core import backup_database
            target, json_target = backup_database(self.db, self.db_path)
        except Exception as e:
            messagebox.showerror("备份失败", str(e), parent=self)
            return
        msg = f"已备份到：\n{target}"
        if json_target:
            msg += f"\n\nfields.json 已一并备份：\n{json_target}"
        messagebox.showinfo("备份完成", msg, parent=self)

    def _setup_fonts(self)-> None:
        theme.apply(self, None, skin=True)

    # ---------- 动作 ----------
    def _new_project(self)-> None:
        SnapshotEditor(self, self.db, on_saved=lambda pid: self.reload())

    def _pick_template(self, title: Any)-> Any:
        tpls = [t for t in CFG.templates if t.get("kind") != "weekly"]
        if not tpls:
            return None
        picker = TemplatePicker(self, title, tpls)
        return picker.result

    def _import(self)-> None:
        tpl = self._pick_template("选择导入模板")
        if tpl is None:
            return
        fmt = CFG.io_format("import_format")
        fts = [("CSV", "*.csv"), ("Excel", "*.xlsx")] if fmt == "csv" \
            else [("Excel", "*.xlsx"), ("CSV", "*.csv")]
        path = filedialog.askopenfilename(parent=self, filetypes=fts)
        if not path:
            return
        try:
            from pm_workbench.core.importer import import_file
            created, skipped, unmapped, bad_rows = import_file(
                self.db, path, template=tpl, fmt=fmt)
        except Exception as e:
            messagebox.showerror("导入失败", str(e), parent=self)
            return
        msg = f"使用模板「{tpl['name']}」成功导入 {created} 个项目。"
        if skipped:
            msg += (f"\n跳过 {len(skipped)} 行（整行为空/重复表头）："
                    f"{skipped}")
        if unmapped:
            msg += f"\n未识别的列（已忽略）：{', '.join(unmapped)}"
        messagebox.showinfo("导入完成", msg, parent=self)
        self.reload()

    def _export(self)-> None:
        tpl = self._pick_template("选择导出模板")
        if tpl is None:
            return
        directory = filedialog.askdirectory(
            parent=self, initialdir=os.path.join(BASE_DIR, "exports"))
        if not directory:
            return
        self._do_export(tpl, CFG.io_format("export_format"), directory)

    def _io_cond_summary(self)-> Any:
        parts = []
        for c, v in self.col_filters.items():
            if v is None:
                continue
            val = ",".join(sorted(str(x) for x in v)) \
                if isinstance(v, (set, list, tuple)) else str(v)
            parts.append(f"{c}={val}")
        kw = self.search_var.get().strip()
        if kw:
            parts.append(f"搜索={kw}")
        if self.show_closed:
            parts.append("含归档")
        return _bc._safe("_".join(parts)) if parts else "全量"

    def _do_export(self, tpl: dict, fmt: str, directory: str)-> None:
        from pm_workbench.core.exporter import export_csv, export_with_template
        rows = self._all_rows()          # 全量匹配，不受渲染截断影响
        try:
            dest = _bc._resolve_out_dir(directory)
            path = _bc._export_path(dest,
                                    f"export_{_bc._safe(tpl['name'])}",
                                    self._io_cond_summary(),
                                    self.sort_col, self.sort_reverse,
                                    ".csv" if fmt == "csv" else ".xlsx")
            if fmt == "csv":
                n = export_csv(rows, str(path), tpl)
            else:
                n = export_with_template(rows, str(path), tpl)
        except Exception as e:
            messagebox.showerror("导出失败", str(e), parent=self)
            return
        messagebox.showinfo("导出完成",
                            f"已按模板「{tpl['name']}」导出 {n} 行到：\n{path}",
                            parent=self)

    def _selected_id(self)-> Any:
        sel = self.tree.selection()
        if not sel:
            return None
        if self.mode == "weekly":
            return sel[0].split("-")[0]        # iid = "project_id-序号"
        # v5.2.0：列表首列显示的是 id 前 8 位，用 row_ids 取完整值
        idx = self.tree.index(sel[0])
        if 0 <= idx < len(self._row_ids):
            return self._row_ids[idx]
        return self.tree.item(sel[0])["values"][0]

    # ---------- 模式切换（v1.4.0 周报） ----------
    def _toggle_mode(self)-> None:
        self.mode = "weekly" if self.mode == "followup" else "followup"
        self._rebuild_cols()
        self.col_filters = {c: None for c in self.cols}
        self.render_offset = 0
        # 各模式默认排序：跟进表=JSON 的 default_sort；周报=追加时间倒序
        if self.mode == "weekly":
            self.sort_col, self.sort_reverse = "snapshot_at", True
        else:
            self.sort_col = CFG.default_sort["column"]
            self.sort_reverse = CFG.default_sort["desc"]
        self._refresh_headings()
        self._apply_mode()
        self.reload()

    def _rebuild_cols(self)-> None:
        if self.mode == "weekly":
            # 列与顺序由 JSON 的 weekly_sheet.columns 决定
            builtin = {"snapshot_at": "追加时间", "project": "项目",
                       "change_summary": "改动说明"}
            self.cols = tuple(c for c in CFG.weekly_cols)
            self.heads = {c: builtin.get(c, LABELS.get(c, c))
                          for c in self.cols}
            self.widths: dict[str, int] = {}
        else:
            self.cols = tuple(n for n, _h in CFG.display_cols)
            self.heads = {n: h for n, h in CFG.display_cols}
        self.tree.configure(columns=self.cols)
        for c in self.cols:
            self.tree.heading(c, text=self.heads[c],
                              command=partial(self._sort, c))
            self.tree.column(c, width=self.widths.get(c, 140),
                             minwidth=60, stretch=False)

    def _apply_mode(self)-> None:
        weekly = self.mode == "weekly"
        for b in (self.new_btn, self.import_btn, self.export_btn):
            b.config(state="disabled"
                     if (weekly or self.fav_coll is not None)
                     else "normal")
        # 收藏夹在两种模式下都可用（v2.7.0 周报兼容：表格/日历/导出联动）
        # v2.7.2：周报模式下"加入/移出"禁用（批量增删索引属于跟进表
        # 模式操作，周报行是快照视角）
        if CFG.favorites_enabled:
            st: Any = "disabled" if weekly else "normal"
            self.fav_remove_btn.config(state=st)
            dlg = getattr(self, "_fav_dialog", None)
            if dlg is not None and dlg.winfo_exists():
                dlg.add_btn.config(state=st)
        self._sync_menu_state()

    # ---------- 日历供给（按模式分流） ----------
    def _cal_entries(self, year: int, month: int)-> Any:
        if self.view == "calendar":
            # 仅日历模式（v3.2.0）没有表格筛选/搜索/收藏夹：日历恒
            # 显示全部时间节点；filtered 分支会牵扯不存在的筛选状态
            return self.db.calendar_entries(year, month)
        if self.mode == "weekly":
            # v1.5.5 修复：此前窗口锚定"今天"，翻到其他月份会白屏。
            # 日历组件一次只查询当前查看页的年月，窗口检查是恒真的
            # 赘余——直接供给所查月份即可：看 12 月时翻 11/12/1 月，
            # 各自显示当月追加记录（跨年天然正确），无白屏。
            append_label = _kind_labels().get("append", "追加")
            entries = [{"date": e["date"], "kind": "append",
                        "text": f"[{append_label}] " + e["text"],
                        "project_id": e["project_id"]}
                       for e in self.db.calendar_snapshots(year, month)]
            # 收藏夹模式：周报日历同样只看夹内项目
            if self.fav_ids is not None:
                entries = [e for e in entries
                           if e["project_id"] in self.fav_ids]
            return entries
        if CFG.calendar_mode == "filtered" or self.fav_ids is not None:
            # 跟随表格筛选：只渲染当前筛选/搜索后项目的时间节点。
            # 收藏夹模式强制走本分支（无论 calendar_mode 配置），
            # 保证"表格和日历同步只显示收藏夹内容"。
            # 启动初期 cols 尚未建好（日历先于列表创建），此时返回空，
            # 等列表就绪后的首次 reload 会重新填充。
            if not getattr(self, "cols", None):
                return []
            if self.mode == "weekly":
                ids = {r["project_id"] for r in self._filtered_rows()}
                if not ids:
                    return []
                return [e for e in self.db.calendar_snapshots(year, month)
                        if e["project_id"] in ids]
            # v6.6.0：列筛选/搜索/月份条件全在一条 SQL 里（db.calendar_entries_filtered），
            # 不再"先查 id 列表再查日历"——30k 项目时少一次全表扫描
            kw = self._query_kwargs()
            return self.db.calendar_entries_filtered(
                year, month, include_closed=self.show_closed, **kw)
        return self.db.calendar_entries(year, month)

    # ---------- 周报导出 ----------
    def _export_weekly(self)-> None:
        if self.mode != "weekly":
            return
        WeeklyReportDialog(self, on_ok=self._do_export_weekly)

    def _do_export_weekly(self, d1: str, d2: str, p1: str, p2: str)-> None:
        tpl = next((t for t in CFG.templates
                    if t.get("kind") == "weekly"), None)
        if tpl is None:
            # 内置默认周报列：JSON 不配 kind=weekly 也能导出
            tpl = {"kind": "weekly", "columns": [
                ("日期", "__date__", None),
                ("项目", "__name__", None),
                ("跟进记录", "followup_note", None),
                ("改动说明", "change_summary", None)]}
        # v3.9.1：格式只按 ui.io.weekly_format 配置来（不回写）；
        # GUI 只选输出文件夹
        directory = filedialog.askdirectory(
            parent=self, initialdir=os.path.join(BASE_DIR, "exports"))
        if not directory:
            return
        self._do_export_weekly2(tpl, d1, d2, p1, p2,
                                CFG.io_format("weekly_format"), directory)

    def _do_export_weekly2(
            self,
            tpl: dict,
            d1: str,
            d2: str,
            p1: str,
            p2: str,
            fmt: str,
            directory: str
            )-> None:
        try:
            rows_f = self.db.snapshots_between(d1, d2)
            rows_p = self.db.weekly_plan(p1, p2, self.show_closed)
            # 收藏夹模式：周报导出同样只导出夹内项目（与视图联动）
            if self.fav_ids is not None:
                rows_f = [r for r in rows_f
                          if r["project_id"] in self.fav_ids]
                rows_p = [r for r in rows_p if r["id"] in self.fav_ids]
            dest = _bc._resolve_out_dir(directory)
            path = _bc._export_path(dest,
                                    f"weekly_{d1}~{d2}_{p1}~{p2}",
                                    "", None, False,
                                    ".csv" if fmt == "csv" else ".xlsx")
            if fmt == "csv":
                from pm_workbench.core.exporter import export_weekly_csv
                nf, np_ = export_weekly_csv(rows_f, rows_p, tpl, str(path))
            else:
                from pm_workbench.core.exporter import export_weekly
                nf, np_ = export_weekly(rows_f, rows_p, tpl, str(path))
        except Exception as e:
            messagebox.showerror("导出失败", str(e), parent=self)
            return
        messagebox.showinfo(
            "周报已导出",
            f"本周跟进 {nf} 条 / 下周计划 {np_} 条\n\n{path}", parent=self)

    def _open_selected(self)-> None:
        pid = self._selected_id()
        if pid:
            self._open_project({"project_id": pid})

    def _open_project(self, payload: Any)-> Any:
        return ProjectReader(self, self.db, payload["project_id"],
                             on_changed=self.reload)

    def _open_day(self, date_str: str)-> None:
        y, m = int(date_str[:4]), int(date_str[5:7])
        provider = lambda: [e for e in self._cal_entries(y, m)
                            if e["date"] == date_str]
        DayWindow(self, date_str, provider, self._open_project)

    def _toggle_closed(self)-> None:
        self.show_closed = not self.show_closed
        self.closed_btn.config(text="隐藏已关闭" if self.show_closed
                               else "显示已关闭")
        self.reload()

    def _sort(self, col: str)-> None:
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col, self.sort_reverse = col, False
        self._refresh_headings()
        self.reload()

    def _refresh_headings(self)-> None:
        for c in self.cols:
            mark = ""
            if c == self.sort_col:
                mark += " ▼" if self.sort_reverse else " ▲"
            if self.col_filters.get(c) is not None:
                mark += " 🔽"
            self.tree.heading(c, text=self.heads[c] + mark,
                              command=partial(self._sort, c))

    def _filter_type(self, col: Any)-> Any:
        if col in CFG.col_filter_type:
            return CFG.col_filter_type[col]
        if col == "snapshot_at" or col in CFG.date_fields:
            return "range"
        return "list"

    def _header_menu(self, ev: tk.Event)-> None:
        if self.tree.identify_region(ev.x, ev.y) != "heading":
            return
        col_id = self.tree.identify_column(ev.x)      # "#3" 形式
        col = self.cols[int(col_id.lstrip("#")) - 1]
        # 收藏夹模式下给筛选弹窗标题加标注，避免"全局筛选"的错觉
        title = self.heads[col] + ("（收藏夹内）" if self.fav_ids is not None
                                   else "")
        if self._filter_type(col) == "range":
            def apply_range(rng: Any)-> None:
                self.col_filters[col] = rng   # (d1, d2) 或 None
                self._refresh_headings()
                self.reload()
            RangeFilterPopup(self, title,
                             self.col_filters.get(col), apply_range)
            return
        # 取值范围跟随当前视野：收藏夹模式下只列夹内项目的取值，
        # 否则表头筛选项来自全量数据，会造成"筛选和看到的内容对不上"。
        # 只按收藏夹收缩，不叠加其他列筛选（保持"该列全量取值"的原语义）
        if self.fav_ids is not None:
            pool, _ = self.db.query_projects(
                filters={"id": set(self.fav_ids)},
                include_closed=self.show_closed)
        else:
            pool = self.db.list_projects(self.show_closed)
        values = sorted({str(p[col] if p[col] is not None else "")
                         for p in pool})

        def apply(selected: set[str]) -> None:
            # 空集 = 该列全不显示，不能当成"无筛选"
            self.col_filters[col] = selected if selected else set()
            self._refresh_headings()
            self.reload()

        FilterPopup(self, title, values,
                    self.col_filters[col], apply)

    def _clear_filters(self)-> None:
        self.col_filters = {c: None for c in self.cols}
        self._refresh_headings()
        self.reload()

    def _selected_ids(self)-> Any:
        sel = self.tree.selection()
        if not sel:
            return []
        if self.mode == "weekly":
            out = []
            for item in sel:
                try:
                    out.append(int(item.split("-")[0]))
                except (ValueError, IndexError):
                    pass
            return out
        if not getattr(self, "_row_ids", None):
            return []
        out = []
        for item in sel:
            i = self.tree.index(item)
            if 0 <= i < len(self._row_ids):
                out.append(self._row_ids[i])
        return out

    # ---------- 收藏夹模式（v2.7.0） ----------
    def _open_favorites(self)-> None:
        dlg = getattr(self, "_fav_dialog", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.lift()
            return
        self._fav_dialog = FavoritesDialog(
            self, self.db, on_enter=self._enter_favorites,
            on_changed=self._fav_changed)

    def _fav_chrome(self)-> None:
        st: Any = "disabled" if (self.fav_coll is not None
                                or self.mode == "weekly") else "normal"
        self.import_btn.config(state=st)
        self.export_btn.config(state=st)
        if self.fav_coll is None:
            self.fav_var.set("")
            self.title(self._base_title)
            return
        cid, name = self.fav_coll
        n = len(self.fav_ids) if self.fav_ids is not None else 0
        self.fav_var.set(f"★ {CFG.favorites_label}模式：{name}"
                         f"（{n} 个项目）")
        self.title(f"{self._base_title} —— "
                   f"[{CFG.favorites_label}：{name}]")

    def _enter_favorites(self, coll_id: Any, name: Any)-> None:
        # v6.5.0：规则夹（今日/本周/逾期）成员实时算，静态夹读索引
        rule = self.db.collection_rule(coll_id) or ""
        ids = self.db.collection_members(coll_id)
        if not ids:
            hint = ("这个动态收藏夹现在没有匹配的项目"
                    "（按「下一个跟进日期」实时算）。" if rule
                    else f"收藏夹「{name}」是空的。\n请先在弹窗里加入项目。")
            messagebox.showinfo(CFG.favorites_label, hint, parent=self)
            return
        # 进入模式时清掉已有列筛选：旧筛选可能把夹内项目全滤掉，
        # 造成"进了收藏夹却是空表"的困惑（与切换周报模式的行为一致）。
        # 周报/跟进表两种模式都允许进入，模式切换保持可用（联动）。
        self.col_filters = {c: None for c in self.cols}
        self._refresh_headings()
        self.fav_ids = set(ids)
        self.fav_coll = (coll_id, name)
        # 横幅与"共 N 条"同一行：钉在分页行"共 N 条"标签的左边，
        # 任何窗口高度下都随分页行可见（v2.7.2 修复）
        self.fav_banner.pack(side="left", padx=(8, 4),
                             before=self.limit_lbl)
        self._fav_chrome()
        self.reload()

    def _exit_favorites(self)-> None:
        self.fav_ids = None
        self.fav_coll = None
        self.fav_banner.pack_forget()
        self._fav_chrome()
        self.reload()

    def _fav_remove_selected(self)-> None:
        if self.fav_coll is None or self.mode == "weekly":
            return
        ids = self._selected_ids()
        if not ids:
            messagebox.showinfo(
                CFG.favorites_label,
                "先在主表格里选中要移出的项目（Ctrl/Shift 可多选）。",
                parent=self)
            return
        cid, _name = self.fav_coll
        rule = self.db.collection_rule(cid) or ""
        if rule:
            messagebox.showinfo(
                CFG.favorites_label,
                "这是动态收藏夹（按规则实时计算），不能手工移出；\n"
                "改项目的「下一个跟进日期」即可。", parent=self)
            return
        for pid in ids:
            self.db.collection_remove(cid, pid)
        self._fav_changed()

    def _fav_changed(self)-> None:
        if self.fav_coll is None:
            return
        cid, name = self.fav_coll
        cur = self.db.collection_name(cid)
        if cur is None:
            self._exit_favorites()
            return
        ids = self.db.collection_projects(cid)
        if not ids:
            messagebox.showinfo(
                CFG.favorites_label,
                f"收藏夹「{name}」已没有项目，退出收藏夹模式。",
                parent=self)
            self._exit_favorites()
            return
        self.fav_ids = set(ids)
        self.fav_coll = (cid, cur)      # 名字可能被重命名过
        self._fav_chrome()
        self.reload()

    def _fav_hotkey(self, ev: tk.Event, alt: bool = False) -> None:
        keysym = getattr(ev, "keysym", "")
        if not keysym.isdigit() or self.view == "calendar":
            return                      # 仅日历视图没有收藏夹横幅（v6.25.0）
        # 输入框里打字时不抢快捷键（搜索框/编辑器都是 Entry/Text）
        w = self.focus_get()
        if w is not None and w.winfo_class() in (
                "Entry", "TEntry", "Text", "Spinbox", "TSpinbox"):
            return
        # 没显式给 alt 时读事件修饰位（Windows：Mod1 = 0x8）
        if not alt:
            alt = bool(int(getattr(ev, "state", 0)) & 0x0008)
        rows = self.db.list_collections()
        rules = self.db.collection_rules()
        kind, cid = fav_hotkey_target(int(keysym), alt, rows, rules)
        if kind == "exit":
            if self.fav_ids is not None:
                self._exit_favorites()
        elif kind in ("rule", "static") and cid is not None:
            self._enter_favorites(cid, self.db.collection_name(cid))

    # Alt+数字是另一条绑定（v6.6.0 取代 Ctrl+Alt+数字，避开 Ctrl+数字静态夹）
    def _fav_rule_hotkey(self, ev: tk.Event) -> None:
        self._fav_hotkey(ev, alt=True)

    # ---------- 数据 ----------
    def _filtered_rows(self)-> Any:
        if self.mode == "weekly":
            rows = self._weekly_base_rows()
        else:                                  # 兼容兜底，正常不会走到
            rows = self._all_rows()
        # 逐列筛选：勾选清单(list) 或 日期区间(range)
        for c in self.cols:
            sel = self.col_filters.get(c)
            if sel is None:
                continue
            if isinstance(sel, tuple):        # 区间 (d1, d2)，空串=不限
                d1, d2 = sel
                def in_range(r: Any, c: Any = c, d1: Any = d1, d2: Any = d2) -> Any:
                    v = str(r[c])[:10]        # 只比日期部分
                    if not v:
                        return False
                    if d1 and v < d1:
                        return False
                    if d2 and v > d2:
                        return False
                    return True
                rows = [r for r in rows if in_range(r)]
            else:                             # 勾选集合
                rows = [r for r in rows if str(r[c]) in sel]
        # 搜索：每个关键词都必须命中（任一搜索字段包含该词；
        # 周报模式下 search_fields 与列无交集，退化为搜全部显示列）
        keywords = self.search_var.get().split()
        if keywords:
            fields = [f for f in CFG.search_fields if f in self.cols]
            # 项目名列参与搜索：周报视图里项目名是最常被搜的内容，
            # 漏掉它会让"带着搜索词切到周报"看到一张空表，像没切过去
            if "project" in self.cols and "project" not in fields:
                fields.append("project")
            if not fields:
                fields = list(self.cols)
            def hit(r: Any, kw: Any) -> Any:
                return any(kw in str(r[f]).casefold() for f in fields)
            for kw in keywords:
                k = kw.casefold()
                rows = [r for r in rows if hit(r, k)]
        # 排序：数字列按数值，其余按文本
        #（周报模式的行可能没有排序列，如默认的 start_date，此时跳过）
        if self.sort_col and rows and self.sort_col in rows[0]:
            def key(r: Any) -> Any:
                v = r[self.sort_col]
                try:
                    return (0, float(v))
                except (TypeError, ValueError):
                    return (1, str(v).casefold())
            rows.sort(key=key, reverse=self.sort_reverse)
        return rows

    def _weekly_base_rows(self)-> Any:
        assert self.cal is not None
        base = self.cal.year * 12 + (self.cal.month - 1)
        sy, sm0 = divmod(base - 1, 12)        # 窗口起点 = 查看月-1 的1号
        ey, em0 = divmod(base + 2, 12)        # 窗口终点(不含) = 查看月+2 的1号
        start_bound = f"{sy:04d}-{sm0 + 1:02d}-01 00:00:00"
        end_bound = f"{ey:04d}-{em0 + 1:02d}-01 00:00:00"
        rows = []
        for s in self.db.conn.execute(
                """SELECT s.*, p.title AS pt, p.status AS ps, p.id AS pid
                   FROM snapshots s JOIN projects p ON p.id = s.project_id
                   WHERE s.snapshot_at >= ? AND s.snapshot_at < ?
                   ORDER BY s.snapshot_at""",
                (start_bound, end_bound)):
            if not self.show_closed and s["ps"] != "open":
                continue
            r = {"project_id": s["pid"]}
            for c in self.cols:      # 只取配置列需要的数据
                if c == "snapshot_at":
                    r[c] = s["snapshot_at"]
                elif c == "project":
                    r[c] = s["pt"]
                elif c == "change_summary":
                    r[c] = s["change_summary"] or ""
                elif c in s.keys():
                    r[c] = s[c] if s[c] is not None else ""
                else:
                    r[c] = ""
            rows.append(r)
        # 收藏夹模式：周报表格也只显示夹内项目（与跟进表/日历联动）
        if self.fav_ids is not None:
            rows = [r for r in rows if r["project_id"] in self.fav_ids]
        return rows

    def _display(self, r: Any, c: Any)-> Any:
        v = str(r[c])
        if c in ("id", "project_id"):
            # v5.2.0：uuid 在界面上只显示前 8 位（完整值仍在库里与 CLI）
            v = short_id(v)
        kws = [k.casefold() for k in self.search_var.get().split()]
        if kws and c in CFG.search_fields and \
                any(k in v.casefold() for k in kws):
            return "🔴 " + v
        return v

    def reload(self)-> None:
        if self.view != "calendar":       # 仅日历模式无表格（v3.2.0）
            self.render_offset = 0        # 任何数据变化回到第一页
            self._render_rows()
        if self.cal is not None:
            self.cal.refresh()

    # 勾选「索引搜正文」后立刻重查（不用手动点搜索）
    def _on_fts_toggle(self)-> None:
        self.render_offset = 0
        self.reload()

    def _query_kwargs(self, favorites: Any = True)-> Any:
        filters: dict[str, Any] = {c: s for c, s in self.col_filters.items()
                                  if s is not None}
        if favorites and self.fav_ids is not None:
            filters["id"] = {str(x) for x in (self.fav_ids or ())}
        kws = self.search_var.get().split()
        if kws and getattr(self, "fts_var", None) is not None                 and self.fts_var.get():
            # v6.15.0：走 FTS5（正文/简述）+ 其余列 LIKE 的并集，仍只看当前快照
            from pm_workbench.core import search_fts
            hit = set(search_fts.deep_search(self.db, kws)["ids"])
            if filters.get("id") is not None:
                hit &= {str(x) for x in filters["id"]}
            filters["id"] = hit
            kws = []
        sf = []
        if kws:
            sf = [f for f in CFG.search_fields if f in self.cols] \
                or list(self.cols)
        return {"filters": filters, "keywords": kws,
                "search_fields": sf}

    def _page_rows(self)-> Any:
        if self.mode == "weekly":
            rows = self._filtered_rows()          # 周报：原有 SQL 窗口
            total = len(rows)
            rows = rows[self.render_offset: self.render_offset
                        + CFG.render_limit]
            return rows, total
        return self.db.query_projects(
            **self._query_kwargs(),
            sort=self.sort_col, sort_desc=self.sort_reverse,
            include_closed=self.show_closed,
            offset=self.render_offset,      # 翻页式：恒定每页 render_limit 行
            limit=CFG.render_limit)

    def _all_rows(self)-> Any:
        if self.mode == "weekly":
            return self._filtered_rows()
        rows, _ = self.db.query_projects(
            **self._query_kwargs(favorites=False),   # 导出不受收藏夹影响
            sort=self.sort_col, sort_desc=self.sort_reverse,
            include_closed=self.show_closed)
        return rows

    def _render_rows(self)-> None:
        rows, total = self._page_rows()
        self._fit_columns(rows)
        self.tree.delete(*self.tree.get_children())
        # 行号 -> 项目 id 映射（收藏夹"加入选中项目"用；iid 在跟进表
        # 模式下为 None，不能反查 id。跟进表行的键是 id，周报行是
        # project_id）
        self._row_ids = [r["id"] if "id" in r else r["project_id"]
                         for r in rows]
        for idx, r in enumerate(rows):
            if self.mode == "weekly":
                iid = f'{r["project_id"]}-{idx}'   # 一项目多条追加需唯一
            else:
                iid = None
            tags = ("stripe",) if idx % 2 else ()
            self.tree.insert("", "end", iid=iid, tags=tags,
                             values=[self._display(r, c) for c in self.cols])
        self._update_empty_state(bool(rows))
        self._update_limit_bar(len(rows), total)

    def _update_empty_state(self, has_rows: bool) -> None:
        lbl = getattr(self, "empty_lbl", None)
        if lbl is None:
            return
        if has_rows:
            lbl.place_forget()
            return
        if self.fav_ids is not None:
            text = "这个收藏夹还没有项目\n在列表里选中后加入"
        elif self.search_var.get().strip() or any(
                v is not None for v in self.col_filters.values()):
            text = "没有匹配的项目\n清掉筛选与搜索词（Ctrl+L）再试"
        else:
            text = "还没有项目\n点击「新建项目」开始，或从表格导入"
        lbl.configure(text=text)
        lbl.place(relx=0.5, rely=0.45, anchor="center")
        lbl.lift()

    def _update_limit_bar(self, shown: Any, total: Any)-> None:
        start = self.render_offset + (1 if shown else 0)
        end = self.render_offset + shown
        if total > shown or self.render_offset > 0:
            self.limit_lbl.config(
                text=f"第 {start} ~ {end} 条 / 共 {total} 条"
                     f"（筛选和导出仍基于全量）")
        elif total == 0:
            # 空状态说清"为什么空、怎么办"，别只显示"共 0 条"
            if self.fav_ids is not None:
                self.limit_lbl.config(
                    text="这个收藏夹还没有项目：在列表里选中后加入")
            elif self.search_var.get().strip() or any(
                    v is not None for v in self.col_filters.values()):
                self.limit_lbl.config(
                    text="没有匹配的项目：清掉筛选与搜索词（Ctrl+L）再试")
            else:
                self.limit_lbl.config(
                    text="还没有项目：点「新建项目」开始，或从表格导入")
        else:
            self.limit_lbl.config(text=f"共 {total} 条")
        self.prev_btn.config(state="normal" if self.render_offset > 0
                             else "disabled")
        self.next_btn.config(
            state="normal" if end < total else "disabled")

    def _load_more(self)-> None:
        self.render_offset += CFG.render_limit
        self._render_rows()

    def _load_prev(self)-> None:
        self.render_offset = max(0, self.render_offset - CFG.render_limit)
        self._render_rows()

    @staticmethod
    def _est_px(text: Any) -> Any:
        return sum(17 if ord(ch) > 127 else 9 for ch in str(text)) + 24

    def _fit_columns(self, rows: Any)-> None:
        lo = CFG.col_ui.get("min_width", 70)
        hi = CFG.col_ui.get("max_width", 360)
        for c in self.cols:
            if c in CFG.field_width:
                want = CFG.field_width[c]
            else:
                # 表头 + 箭头余量（排序▲+筛选🔽 按三倍预留，实测单倍不够）
                longest = self.heads[c] + " ▲🔽" * 3
                for r in rows:
                    cell = str(self._display(r, c))
                    if len(cell) > len(longest):
                        longest = cell
                want = self._est_px(longest)
            col_cfg: dict = dict(self.tree.column(c) or {})
            cur = col_cfg["width"]
            w = max(cur, lo, min(hi, want))          # 关键：与现宽取 max，只增不减
            self.tree.column(c, width=w, stretch=False)


# 关于窗口：项目图标 / 项目名 / 版本 / 作者联系方式 / BUG 上报与捐赠说明。
class AboutDialog(tk.Toplevel):
    def __init__(self, app: Any) -> None:
        super().__init__(app)
        self.app = app
        self.title("关于本软件")
        self.transient(app)
        self.resizable(False, False)
        self.configure(bg=theme.PALETTE["BG"])
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        P = theme.PALETTE
        pad = theme.px(self, 14)
        card = widgets.card(self)
        card.pack(fill="both", expand=True, padx=pad, pady=pad)
        inner = tk.Frame(card, bg=P["SURFACE"], padx=theme.px(self, 16),
                         pady=theme.px(self, 14))
        inner.pack(fill="both", expand=True)

        head = tk.Frame(inner, bg=P["SURFACE"])
        head.pack(fill="x")
        self._icon: Any = None
        try:
            from pm_workbench.ui.show_icon import icon_path
            path = icon_path()
            if os.path.exists(path):
                img = tk.PhotoImage(file=path)
                factor = max(1, int(round(img.width() / 180)))
                if factor > 1:
                    img = img.subsample(factor, factor)
                self._icon = img
                tk.Label(head, image=img, bd=0, bg=P["SURFACE"]).pack(
                    side="left", padx=(0, theme.px(self, 14)))
        except (tk.TclError, OSError):
            self._icon = None
        info = tk.Frame(head, bg=P["SURFACE"])
        info.pack(side="left", fill="x", expand=True)
        widgets.label(info, CFG.product_name, kind="title").pack(anchor="w")
        from pm_workbench.core import diag
        ver = diag.app_version() or "未知"
        widgets.label(info, f"版本 {ver}", kind="muted").pack(anchor="w",
                                                             pady=(2, 0))
        widgets.label(info, "开源协议：MIT License", kind="muted").pack(
            anchor="w", pady=(2, 0))

        sep = tk.Frame(inner, bg=P["BORDER"], height=1)
        sep.pack(fill="x", pady=theme.px(self, 12))
        widgets.label(inner, "联系作者", kind="subtitle").pack(anchor="w")
        row = tk.Frame(inner, bg=P["SURFACE"])
        row.pack(fill="x", pady=theme.px(self, 6))
        email_var = tk.StringVar(value=ABOUT_EMAIL)
        widgets.entry(row, email_var, width=30, readonly=True).pack(
            side="left")
        self.copied_lbl = widgets.label(row, "", kind="success")
        widgets.button(row, "复制邮箱", self._copy_email,
                       kind="soft").pack(side="left",
                                         padx=theme.px(self, 6))
        self.copied_lbl.pack(side="left", padx=theme.px(self, 4))
        widgets.label(
            inner,
            "欢迎 BUG 上报、功能建议、捐赠与模板定制咨询。\n"
            "业余时间开发，BUG 会尽快修复。",
            kind="muted", justify="left",
            wraplength=theme.px(self, 440)).pack(anchor="w",
                                                 pady=(theme.px(self, 4), 0))
        widgets.button(inner, "关闭", self.close, kind="primary").pack(
            pady=(theme.px(self, 14), 0))
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = app.winfo_rootx() + max(0, (app.winfo_width() - w) // 2)
        y = app.winfo_rooty() + max(0, (app.winfo_height() - h) // 2)
        self.geometry(f"+{x}+{y}")
        self._email = ABOUT_EMAIL
        try:
            self.grab_set()
        except tk.TclError:         # 无窗口管理器时抓不到焦点：不影响显示
            pass
        self.lift()

    def _copy_email(self) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(self._email)
            self.copied_lbl.config(text="已复制")
        except tk.TclError:         # 剪贴板不可用：只影响提示，不影响窗口
            pass

    def close(self) -> None:
        if getattr(self.app, "_about_win", None) is self:
            self.app._about_win = None
        self.destroy()


# 搜索输入弹框：锚定在搜索按钮左侧展开，输入即过滤。
#
# 关掉弹框搜索条件保留（按钮上会显示当前关键词）；
# 点"清空"恢复全部并关闭。
# 快捷键速查（F1）：只读列表，不阻塞主窗口；数据就是下面这张表
SHORTCUTS = (
    ("Ctrl+N", "新建项目"),
    ("Ctrl+E", "编辑 / 添加跟进（在项目详情里）"),
    ("Enter / 双击", "打开选中的项目详情"),
    ("Ctrl+F", "搜索（打开搜索框并聚焦）"),
    ("Ctrl+L", "清除所有列筛选与搜索词"),
    ("Ctrl+B", "备份数据库"),
    ("Ctrl+I", "导入表格"),
    ("Ctrl+S", "导出（格式按 fields.json 配置）"),
    ("Ctrl+T", "日历回到今天"),
    ("F5", "刷新列表"),
    ("F2 / F3 / F4", "切换视图：聚合 / 仅日历 / 仅表格"),
    ("Ctrl+0", "退出收藏夹模式"),
    ("Ctrl+1~9", "进入第 N 个静态收藏夹"),
    ("Alt+1/2/3", "动态收藏夹：逾期 / 今日 / 本周"),
    ("Esc", "退出收藏夹模式"),
    ("F1", "这个窗口（再按一次关掉）"),
)


class ShortcutHelp(tk.Toplevel):
    def __init__(self, app: Any)-> None:
        super().__init__(app)
        self.app = app
        self.title("快捷键")
        self.resizable(False, False)
        self.transient(app)
        P = theme.PALETTE
        self.configure(bg=P["SURFACE"])
        pad = theme.px(self, 12)
        widgets.label(self, "快捷键速查", kind="subtitle").grid(
            row=0, column=0, columnspan=2, padx=pad,
            pady=(theme.px(self, 12), theme.px(self, 6)), sticky="w")
        for i, (key, what) in enumerate(SHORTCUTS, start=1):
            widgets.label(self, key, kind="accent", anchor="w").grid(
                row=i, column=0, padx=(pad, theme.px(self, 18)), sticky="w")
            widgets.label(self, what, anchor="w").grid(
                row=i, column=1, padx=(0, pad), sticky="w")
        widgets.button(self, "关闭", self.close, kind="primary").grid(
            row=len(SHORTCUTS) + 1, column=0, columnspan=2,
            pady=theme.px(self, 10))
        self.bind("<Escape>", lambda e: self.close())
        self.bind("<F1>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.update_idletasks()
        self.geometry(f"+{app.winfo_rootx() + 80}+{app.winfo_rooty() + 80}")
        app._help_win = self

    # 关窗统一走这里：解掉主窗口的引用，否则再按 F1 会去碰已销毁的窗
    def close(self) -> None:
        if getattr(self.app, "_help_win", None) is self:
            self.app._help_win = None
        self.destroy()


class SearchPopup(tk.Toplevel):
    def __init__(self, master: Any, anchor_btn: Any, var: Any)-> None:
        super().__init__(master)
        self.var = var
        self.withdraw()                     # 先定位再显示，避免闪位置
        self.overrideredirect(False)
        self.title("搜索")
        P = theme.PALETTE
        pad = theme.px(self, 12)
        frm = widgets.card(self)
        frm.pack(fill="both", expand=True)
        widgets.label(frm, "关键词（空格分隔=AND）:",
                      kind="muted").pack(anchor="w", padx=pad,
                                         pady=(pad, 0))
        e = tk.Entry(frm, textvariable=var, width=30,
                     font=theme.font_spec(self))
        e.pack(fill="x", padx=pad, pady=theme.px(self, 6))
        e.icursor("end")
        self._entry = e
        btns = tk.Frame(frm, bg=P["SURFACE"])
        btns.pack(fill="x", padx=pad, pady=(theme.px(self, 2),
                                            theme.px(self, 10)))
        widgets.button(btns, "清空", self._clear).pack(
            side="right", padx=theme.px(self, 4))
        widgets.button(btns, "关闭", self.destroy, kind="primary").pack(
            side="right")
        self.transient(master)
        self.update_idletasks()
        # 定位：右边缘对齐搜索按钮左边缘（向左展开），顶部对齐按钮下方
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = anchor_btn.winfo_rootx() - w - 4
        y = anchor_btn.winfo_rooty() + anchor_btn.winfo_height() + 2
        self.geometry(f"+{max(x, 0)}+{y}")
        self.deiconify()
        self.lift()
        e.focus_set()
        self.bind("<Escape>", lambda e_: self.destroy())

    def _clear(self)-> None:
        self.var.set("")
        self.destroy()


# 周报导出弹窗：两行日期区间（本周跟进 / 下周计划）。
#
# 默认：本周 = 本周一~本周日；下周 = 下周一~下周日。
# on_ok(d1, d2, p1, p2) 由调用方执行导出。
class WeeklyReportDialog(tk.Toplevel):
    def __init__(self, master: Any, on_ok: Any)-> None:
        super().__init__(master)
        self.on_ok = on_ok
        self.title("导出周报")
        self.transient(master)
        from datetime import date, timedelta
        today = date.today()
        monday = today - timedelta(days=today.weekday())
        next_monday = monday + timedelta(days=7)
        d = lambda x: x.strftime("%Y-%m-%d")

        P = theme.PALETTE
        frm = tk.Frame(self, padx=theme.px(self, 18),
                       pady=theme.px(self, 16), bg=P["BG"])
        frm.pack(fill="both", expand=True)
        r1 = tk.Frame(frm, bg=P["BG"])
        r1.pack(fill="x", pady=theme.px(self, 4))
        widgets.label(r1, "本周跟进时间：").pack(side="left")
        self.d1 = tk.StringVar(value=d(monday))
        self.d2 = tk.StringVar(value=d(monday + timedelta(days=6)))
        tk.Entry(r1, textvariable=self.d1, width=12).pack(
            side="left", padx=theme.px(self, 4))
        widgets.label(r1, "~", kind="muted").pack(side="left")
        tk.Entry(r1, textvariable=self.d2, width=12).pack(
            side="left", padx=theme.px(self, 4))
        r2 = tk.Frame(frm, bg=P["BG"])
        r2.pack(fill="x", pady=theme.px(self, 4))
        widgets.label(r2, "下周计划时间：").pack(side="left")
        self.p1 = tk.StringVar(value=d(next_monday))
        self.p2 = tk.StringVar(value=d(next_monday + timedelta(days=6)))
        tk.Entry(r2, textvariable=self.p1, width=12).pack(
            side="left", padx=theme.px(self, 4))
        widgets.label(r2, "~", kind="muted").pack(side="left")
        tk.Entry(r2, textvariable=self.p2, width=12).pack(
            side="left", padx=theme.px(self, 4))
        btns = tk.Frame(frm, bg=P["BG"])
        btns.pack(fill="x", pady=(theme.px(self, 14), 0))
        widgets.button(btns, "确定", self._ok, kind="primary").pack(
            side="right", padx=theme.px(self, 4))
        widgets.button(btns, "取消", self.destroy).pack(side="right")
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{(self.winfo_screenwidth() - w) // 2}"
                      f"+{(self.winfo_screenheight() - h) // 2}")
        self.grab_set()
        self.lift()

    def _ok(self)-> None:
        for v in (self.d1, self.d2, self.p1, self.p2):
            s = v.get().strip()
            if len(s) != 10 or s[4] != "-" or s[7] != "-":
                messagebox.showwarning("提示", "日期格式应为 YYYY-MM-DD",
                                       parent=self)
                return
        self.on_ok(self.d1.get().strip(), self.d2.get().strip(),
                   self.p1.get().strip(), self.p2.get().strip())
        self.destroy()


# 模板选择弹窗（导入/导出共用）：大按钮直选，点哪个用哪个。
#
# result 为选中的模板或 None。
class TemplatePicker(tk.Toplevel):
    def __init__(self, master: Any, title: Any, templates: Any)-> None:
        super().__init__(master)
        self.title(title)
        self.result = None
        self.transient(master)
        P = theme.PALETTE
        pad = theme.px(self, 18)
        frm = tk.Frame(self, bg=P["SURFACE"], padx=pad, pady=pad)
        frm.pack(fill="both", expand=True)
        widgets.label(frm, title, kind="title").pack(
            anchor="w", pady=(0, theme.px(self, 12)))
        for t in templates:
            # 大按钮：整行可点，点即选中并继续
            widgets.button(frm, t["name"], partial(self._pick, t),
                           anchor="w", font=theme.font_spec(self, size=14),
                           padx=theme.px(self, 20),
                           pady=theme.px(self, 14)).pack(
                fill="x", pady=theme.px(self, 5))
        widgets.button(frm, "取消", self.destroy).pack(
            pady=(theme.px(self, 12), 0))
        self.grab_set()
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{(self.winfo_screenwidth() - w) // 2}"
                      f"+{(self.winfo_screenheight() - h) // 2}")
        self.lift()
        self.wait_window()

    def _pick(self, template: Any)-> None:
        self.result = template
        self.destroy()


# 日期区间筛选弹窗：从 ~ 到 两个日期框（留空=不限，可只填一端）。
#
# on_apply((d1, d2) 或 None)。d1/d2 为 YYYY-MM-DD；都空 = 清除筛选。
class RangeFilterPopup(tk.Toplevel):
    def __init__(self, master: Any, col_name: Any, current: Any, on_apply: Any)-> None:
        super().__init__(master)
        self.on_apply = on_apply
        self.title(f"筛选 - {col_name}")
        P = theme.PALETTE
        frm = tk.Frame(self, padx=theme.px(self, 16),
                       pady=theme.px(self, 14), bg=P["BG"])
        frm.pack(fill="both", expand=True)
        widgets.label(frm, f"{col_name}：日期区间（留空=不限）",
                      kind="muted").pack(anchor="w")
        row = tk.Frame(frm, bg=P["BG"])
        row.pack(fill="x", pady=theme.px(self, 6))
        cur = current or ("", "")
        self.v1 = tk.StringVar(value=cur[0] or "")
        self.v2 = tk.StringVar(value=cur[1] or "")
        tk.Entry(row, textvariable=self.v1, width=12).pack(
            side="left", padx=theme.px(self, 2))
        widgets.label(row, "~", kind="muted").pack(side="left")
        tk.Entry(row, textvariable=self.v2, width=12).pack(
            side="left", padx=theme.px(self, 2))
        btns = tk.Frame(frm, bg=P["BG"])
        btns.pack(fill="x", pady=(theme.px(self, 8), 0))
        widgets.button(btns, "清除筛选", self._clear, kind="ghost").pack(
            side="left")
        widgets.button(btns, "确定", self._ok, kind="primary").pack(
            side="right", padx=theme.px(self, 4))
        widgets.button(btns, "取消", self.destroy).pack(side="right")
        self.bind("<Return>", lambda e: self._ok())   # 回车=确定
        self.bind("<Escape>", lambda e: self.destroy())
        self.transient(master)
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{(self.winfo_screenwidth() - w) // 2}"
                      f"+{(self.winfo_screenheight() - h) // 2}")
        self.grab_set()
        self.lift()

    def _clear(self)-> None:
        self.on_apply(None)
        self.destroy()

    def _ok(self)-> None:
        from pm_workbench.core.db import normalize_date
        a = self.v1.get().strip()
        b = self.v2.get().strip()
        na = normalize_date(a) if a else ""
        nb = normalize_date(b) if b else ""
        if (a and not na) or (b and not nb):
            # 无效日期：不给任何反馈错觉——弹窗停留 + 红字，不设置筛选
            for w in self.winfo_children():
                if getattr(w, "_err", False):
                    w.destroy()
            err = widgets.label(self, "日期无法识别，应为 YYYY-MM-DD",
                                kind="danger")
            err._err = True   # type: ignore[attr-defined]
            err.pack()
            return
        self.on_apply((na, nb) if (na or nb) else None)
        self.destroy()


# Excel 式筛选弹窗：勾选该列要显示的值。
class FilterPopup(tk.Toplevel):
    def __init__(
            self,
            master: Any,
            col_name: Any,
            values: Any,
            selected: Any,
            on_apply: Any
            )-> None:
        super().__init__(master)
        self.title(f"筛选 - {col_name}")
        self.on_apply = on_apply
        self.vars = {}
        P = theme.PALETTE
        frm = tk.Frame(self, padx=theme.px(self, 14),
                       pady=theme.px(self, 12), bg=P["BG"])
        frm.pack(fill="both", expand=True)
        widgets.label(frm, f"{col_name}：勾选要显示的值",
                      kind="muted").pack(anchor="w")
        box = widgets.card(frm)
        box.pack(fill="both", expand=True, pady=theme.px(self, 4))
        canvas = tk.Canvas(box,
                           width=theme.px(self, 240),
                           height=theme.px(self, min(300, 34 * len(values) + 20)),
                           highlightthickness=0, bg=P["SURFACE"])
        vsb = tk.Scrollbar(box, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=P["SURFACE"])
        canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        for v in values:
            var = tk.BooleanVar(value=(selected is None or v in selected))
            self.vars[v] = var
            tk.Checkbutton(inner, text=v or "(空)", variable=var,
                           anchor="w", bg=P["SURFACE"],
                           activebackground=P["SURFACE"],
                           selectcolor=P["SURFACE"],
                           highlightthickness=0, bd=0).pack(
                fill="x", padx=theme.px(self, 6), pady=1)
        ops = tk.Frame(frm, bg=P["BG"])
        ops.pack(fill="x", pady=theme.px(self, 2))
        widgets.button(ops, "全选",
                       lambda: self._set_all(True), kind="ghost").pack(
            side="left")
        widgets.button(ops, "全不选",
                       lambda: self._set_all(False), kind="ghost").pack(
            side="left", padx=theme.px(self, 4))
        btns = tk.Frame(frm, bg=P["BG"])
        btns.pack(fill="x", pady=(theme.px(self, 6), 0))
        widgets.button(btns, "确定", self._ok, kind="primary").pack(
            side="right", padx=theme.px(self, 4))
        widgets.button(btns, "取消", self.destroy).pack(side="right")
        self.grab_set()

    def _set_all(self, b: Any)-> None:
        for v in self.vars.values():
            v.set(b)

    def _ok(self)-> None:
        checked = {v for v, var in self.vars.items() if var.get()}
        self.on_apply(checked)
        self.destroy()


# 收藏夹面板（v2.7.0）。
#
# 布局：左侧收藏夹列表，中间所选夹内的项目清单（可移除条目），
# 右侧操作按钮。交互约定：
#
# - 从主窗口"收藏夹"按钮下方弹出（不挡日历）；
# - 非模态、不 grab、不设 transient——可最小化，开着不影响
# 主程序任何操作，右上角叉即关闭；点主窗口任意处面板自动
# 抬回主窗口之上（v2.7.2，不会沉到后面）；
# - 双击夹名或点"打开"按钮进入筛选（由主窗口接管模式状态，见
# WorkbenchWindow._enter_favorites；v3.3.3 增加按钮，照顾无法双击的场景）；
# - 无"关闭"按钮；
# - 面板打开期间，主表格临时改为多选（Ctrl/Shift），关闭即
# 恢复单选——多选仅为加入收藏夹服务；
# - 任何增删操作后保持当前夹的选中态。
class FavoritesDialog(tk.Toplevel):
    def __init__(self, app: Any, db: Any, on_enter: Any, on_changed: Any)-> None:
        super().__init__(app)
        self.app = app
        self.db = db
        self.on_enter = on_enter
        self.on_changed = on_changed
        self.title(CFG.favorites_label)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Control-KeyPress>", self._hotkey)
        self.bind("<Alt-KeyPress>", self._rule_hotkey)

        # 定位：收藏夹按钮正下方（挡住表格没关系，表格此刻正是
        # 取数/多选的对象；不挡日历）
        self.update_idletasks()
        bx = app.fav_btn.winfo_rootx()
        by = app.fav_btn.winfo_rooty() + app.fav_btn.winfo_height()
        self.geometry(f"+{bx}+{by}")

        # 打开期间主表格允许多选，关闭时恢复
        self._prev_selectmode = str(app.tree.cget("selectmode"))
        app.tree.configure(selectmode="extended")

        # 点主窗口任意处把面板抬回主窗口之上（v2.7.2）：不设 transient
        # 也能保持"浮在主界面上"的观感，且仍非模态、可最小化
        self._lift_id = app.bind("<Button-1>", self._lift_me, add="+")

        P = theme.PALETTE
        pad = theme.px(self, 8)
        widgets.label(self, "收藏夹", kind="subtitle").grid(
            row=0, column=0, padx=pad, pady=(theme.px(self, 8), 2),
            sticky="w")
        self.listbox = tk.Listbox(self, width=40, height=10,
                                  activestyle="dotbox", exportselection=False)
        self.listbox.grid(row=1, column=0, padx=(pad, theme.px(self, 4)),
                          pady=(0, pad), sticky="nsew")
        self.listbox.bind("<Double-1>", lambda e: self._enter())

        btns = tk.Frame(self, bg=P["BG"])
        btns.grid(row=1, column=2, padx=pad, pady=(0, pad), sticky="ns")
        for text, cmd in [
                ("打开", self._enter),
                ("新建", self._new),
                ("重命名", self._rename),
                ("删除", self._delete)]:
            widgets.button(btns, text, cmd).pack(fill="x",
                                                 pady=theme.px(self, 3))
        # "加入"按钮保留引用：周报模式下由主窗口置灰（v2.7.2）
        self.add_btn = widgets.button(btns, "加入", self._add_selected,
                                      kind="primary")
        self.add_btn.pack(fill="x", pady=theme.px(self, 3))
        # 周报模式下"加入"置灰（与横幅"移出"一致；v2.7.2）
        if app.mode == "weekly":
            self.add_btn.config(state="disabled")
        widgets.label(self,
                      "双击夹名或点「打开」进入筛选；打开本面板时主表格\n"
                      "可多选（Ctrl/Shift），加入只写索引不动项目数据",
                      kind="muted", justify="left").grid(
            row=2, column=0, columnspan=3, padx=pad, pady=(0, pad),
            sticky="w")
        self._reload()

    # ---- 列表维护 ----
    def _reload(self, keep_cid: Any = None)-> None:
        if keep_cid is None:
            sel = self.listbox.curselection()
            if sel:
                keep_cid = self._rows[sel[0]][0]
        self._rows: list = self.db.list_collections()
        self._rules = self.db.collection_rules()      # v6.5.0：动态夹标注
        self.listbox.delete(0, "end")
        static_no = 0
        rule_no = 0
        for cid, name, n in self._rows:
            if self._rules.get(cid):
                rule_no += 1
                hint = (f"Alt+{rule_no}" if rule_no <= 9 else "")
                self.listbox.insert(
                    "end", f"{name}（动态，实时计算）{hint}".rstrip())
            else:
                static_no += 1
                hint = f"Ctrl+{static_no % 10}" if static_no <= 9 else ""
                self.listbox.insert(
                    "end", f"{name}（{n} 个项目）{hint}".rstrip())
        if keep_cid is not None:
            for i, r in enumerate(self._rows):
                if r[0] == keep_cid:
                    self.listbox.selection_set(i)
                    break

    def _pick(self, silent: Any = False)-> Any:
        sel = self.listbox.curselection()
        if not sel:
            if not silent:
                messagebox.showinfo(CFG.favorites_label, "请先选一个收藏夹",
                                    parent=self)
            return None
        return self._rows[sel[0]]

    def _selected_cid(self)-> Any:
        row = self._pick(silent=True)
        return row[0] if row else None

    # ---- 操作 ----
    def _enter(self)-> None:
        row = self._pick()
        if row is None:
            return
        cid, name, _n = row
        # 不关闭本面板：进入后仍可切换/管理收藏夹。
        # 空夹会被弹框拒绝，模式状态不变。
        self.on_enter(cid, name)

    def _new(self)-> None:
        name = simpledialog.askstring(
            CFG.favorites_label, "新收藏夹名称：", parent=self)
        if name and name.strip():
            cid = self.db.create_collection(name.strip())
            self._reload(keep_cid=cid)
            self.on_changed()

    def _rename(self)-> None:
        row = self._pick()
        if row is None:
            return
        cid, name, _n = row
        new = simpledialog.askstring(
            CFG.favorites_label, "新名称：", initialvalue=name,
            parent=self)
        if new and new.strip() and new.strip() != name:
            self.db.collection_rename(cid, new.strip())
            self._reload(keep_cid=cid)
            self.on_changed()      # 若重命名的是当前模式夹，主窗口标题同步

    def _delete(self)-> None:
        row = self._pick()
        if row is None:
            return
        cid, name, _n = row
        if not messagebox.askyesno(
                CFG.favorites_label,
                f"删除收藏夹「{name}」？（只删索引，项目数据不动）",
                parent=self):
            return
        self.db.delete_collection(cid)
        self._reload()
        self.on_changed()      # 删的若是当前模式夹，主窗口会退出模式

    def _add_selected(self)-> None:
        cid = self._selected_cid()
        if cid is None:
            messagebox.showinfo(CFG.favorites_label, "请先选一个收藏夹",
                                parent=self)
            return
        ids = self.app._selected_ids()
        if not ids:
            messagebox.showinfo(
                CFG.favorites_label,
                "先在主表格里选中项目（Ctrl/Shift 可多选）再点这个按钮。",
                parent=self)
            return
        rule = self.db.collection_rule(cid) or ""
        if rule:
            messagebox.showinfo(
                CFG.favorites_label,
                "这是动态收藏夹（按规则实时计算），不能手工加入；\n"
                "改项目的「下一个跟进日期」即可。", parent=self)
            return
        self.db.collection_add(cid, ids)
        self._reload(keep_cid=cid)
        self.on_changed()

    def _lift_me(self, event: tk.Event | None = None)-> None:
        if self.winfo_exists():
            self.lift()

    def _hotkey(self, ev: tk.Event, alt: bool = False) -> None:
        w = self.focus_get()
        if w is not None and w.winfo_class() in (
                "Entry", "TEntry", "Text", "Spinbox", "TSpinbox"):
            return
        self.app._fav_hotkey(ev, alt)

    def _rule_hotkey(self, ev: tk.Event) -> None:
        self._hotkey(ev, alt=True)

    def _on_close(self) -> None:
        # 恢复主表格单选（多选只是本面板打开期间的服务）
        self.app.tree.configure(selectmode=self._prev_selectmode)
        self.app.unbind("<Button-1>", self._lift_id)
        self.destroy()


def _kind_labels() -> Any:
    return {k: l for k, _f, l, _c in CFG.calendar_dates}

def _kind_colors() -> Any:
    return {k: c for k, _f, _l, c in CFG.calendar_dates}


# 某天的所有项目时间节点列表，点击打开项目详情。
#
# items_provider: 无参回调，返回该天条目（跟随当前筛选/模式）。
# 从项目详情返回时重新调用 provider 刷新——刚完成的跟进会把项目
# 移到别的日期，旧列表不能继续显示（v2.1.7 修复）。
class DayWindow(tk.Toplevel):
    def __init__(
            self,
            master: Any,
            date_str: Any,
            items_provider: Any,
            on_open: Any
            )-> None:
        super().__init__(master)
        self.title(f"{date_str} 的时间节点")
        self.transient(master)      # 依附主窗口
        self.on_open = on_open
        self.provider = items_provider
        self.date_str = date_str
        P = theme.PALETTE
        widgets.label(self, date_str, kind="subtitle").pack(
            padx=theme.px(self, 14), pady=(theme.px(self, 12),
                                           theme.px(self, 4)))
        self.items_frame = tk.Frame(self, bg=P["BG"])
        self.items_frame.pack(fill="both", expand=True)
        self._load()
        tk.Label(self, bg=P["BG"]).pack(pady=4)
        self.grab_set()             # 强制前置，点不到别处
        self.lift()

    def _load(self)-> None:
        for w in self.items_frame.winfo_children():
            w.destroy()
        items = self.provider()
        if not items:
            widgets.label(self.items_frame,
                          "（当天没有项目时间节点）", kind="muted").pack(
                padx=theme.px(self, 14), pady=theme.px(self, 10))
            return
        for e in items:
            widgets.button(self.items_frame, e["text"],
                           partial(self._open, e), anchor="w",
                           justify="left").pack(
                fill="x", padx=theme.px(self, 12),
                pady=theme.px(self, 2))

    def _open(self, payload: Any)-> None:
        self.withdraw()
        reader = self.on_open(payload)
        if reader is None:
            self._refresh_back()
            return
        reader.bind("<Destroy>",
                    lambda e: self._refresh_back()
                    if e.widget is reader else None, add="+")

    def _refresh_back(self)-> None:
        self._load()                # 数据可能已变（跟进完成/项目移动）
        self.deiconify()


# ---------- 命令行入口（v3.2.0） ----------

# 起窗口并进主循环：main.py 与 workbench_ui 的 gui 入口都只调它，不再各自实现
def run(view: str = "aggregate", db_path: "str | None" = None) -> None:
    from pm_workbench.core import diag
    theme.bootstrap()                 # 必须在第一个 Tk 窗口之前声明高 DPI 感知
    try:
        app = WorkbenchWindow(db_path=db_path, view=view)
        app.mainloop()
    except SystemExit:
        raise
    except BaseException as err:
        # 启动期就炸（库坏、Tk 起不来）：先写日志，再尽量弹窗告诉人去哪儿找
        path = diag.write_exception_log(
            type(err), err, err.__traceback__,
            context={"数据库": db_path or "", "视图": view})
        try:
            messagebox.showerror(
                "Program startup failed / 程序启动失败",
                "已把详细信息写进日志：" + (path or "（日志目录不可写）")
                + "。把这个文件发给作者即可定位问题。")
        except Exception:
            pass
        raise
