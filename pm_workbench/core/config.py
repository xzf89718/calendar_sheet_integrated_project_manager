# -*- coding: utf-8 -*-
# 职责：加载并校验根目录 fields.json，import 时实例化全局 CFG；字段、列、
#   状态、日历类别、界面尺寸全由它驱动，"改配置不改代码"。
# 对外入口：CFG（names / labels / display_cols / date_fields / field_defaults /
#   choice_fields / status_options 等派生视图）、Config、BASE_DIR、
#   resolve_base_dir（锚定规则，可单测）、validate_config_data /
#   validate_config_issues（带键路径，供行号定位）。
# 依赖：仅标准库 + BASE_DIR 下的 fields.json；不 import tkinter。
# 约束：运行期只读一次，改配置必须重启；配置损坏时 import 抛 ValueError，
#   由 pm_workbench.entry 捕获后打印清单退出（不建库、不弹窗、无 traceback）。

import json
import os
import sys

from pm_workbench.core.config_rules import (CORE_APPEND_KEY, CORE_CALENDAR_KEYS, CORE_DATE_KEYS,
                          KNOWN_TYPES, validate_config_data,
                          validate_config_issues)

from pm_workbench.core import parse_core as _parse_core

# 基础目录（fields.json / 数据库 / backups / exports / logs 都锚到它）：
#   ① 环境变量 PW_HOME 指到哪就用哪（明确指定，优先级最高）
#   ② **当前目录里如果有 fields.json**，就用当前目录——`setup` 造出来的单字命令
#      可以在任何"数据目录"里直接跑（绿色包语义：JSON 和 .db 在旁边）
#   ③ 冻结（PyInstaller）：exe 所在目录；源码：包往上三级 = 仓库根
# 为什么要有 ②：v6.3.1 之前命令一律锚仓库根，于是 `db_copy` 在数据目录里跑却读了
# 仓库那份 fields.json 与 sales_pm.db（v6.3.0 之前还会因此静默改库，见 NeedSetup）。
def resolve_base_dir(cwd: "str | None" = None,
                     frozen: "bool | None" = None,
                     exe: "str | None" = None,
                     pkg_file: "str | None" = None) -> str:
    env = os.environ.get("PW_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    here = os.path.abspath(cwd or os.getcwd())
    if os.path.exists(os.path.join(here, "fields.json")):
        return here
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        return os.path.dirname(os.path.abspath(exe or sys.executable))
    # 源码运行：本文件在 <根>/pm_workbench/core/config.py，往上三级是"根"
    src = pkg_file or __file__
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(src))))


BASE_DIR = resolve_base_dir()

# 唯一的配置文件：基础目录的 fields.json
# 主程序与 db_copy / db_append 等子模块共用这一份。
# 冻结模式下若 exe 在子目录（如 dist/db_copy/），向上找一级共享根目录的配置。
_CFG_PATH = os.path.join(BASE_DIR, "fields.json")
if getattr(sys, "frozen", False) and not os.path.exists(_CFG_PATH):
    _up = os.path.join(os.path.dirname(BASE_DIR), "fields.json")
    if os.path.exists(_up):
        _CFG_PATH = _up


# 字段类型与日历法定类别、校验规则都在 config_rules 里（纯函数、无副作用），
# 这里只做转发，保证 `config.validate_config_data` 等老引用继续可用。
# fields.json 的内存视图：解析 JSON、剔除 `_` 开头的注释键、派生程序要用的
# 只读集合（names / labels / display_cols / date_fields / field_defaults /
# choice_fields / status_options / cal_labels / ui 段等）。
# 构造：Config(path=None)，默认读 BASE_DIR/fields.json；解析或校验失败直接抛
# ValueError（由入口打印清单退出，不建库、不弹窗）。
# 用法：模块级只实例化一次（config.CFG），其余模块 import 时取用；运行期不变。
class Config:
    # 见 self.note_field：三层退让，认不出就返回空串（调用方自己决定留空还是提示）
    def _resolve_note_field(self, data: dict) -> str:
        names = [f["name"] for f in self.fields]
        types = {f["name"]: f.get("type") for f in self.fields}
        if "followup_note" in names:          # 约定名最可靠
            return "followup_note"
        for t in data.get("templates", []):    # 其次：weekly 模板里的长文本列
            if t.get("kind") != "weekly":
                continue
            for c in t.get("columns") or []:
                f = c.get("field") if isinstance(c, dict) else None
                if f in names and types.get(f) in ("text", "longtext"):
                    return str(f)
        for want in ("longtext", "text"):      # 最后按类型退让
            for f in self.fields:
                if f.get("type") == want:
                    return str(f["name"])
        return ""

    def __init__(self, path: str | None = None) -> None:
        # v5.18.0：读配置走 quick_config.parse_core——先用 json.loads 解（语法错
        # 翻成中文 + 行号 + 片段），再顺手扫出每个键的行号，校验报错就能指到行。
        # 它只依赖 json、不 import 本模块，所以不存在循环依赖。
        text = open(path or _CFG_PATH, encoding="utf-8").read()
        try:
            data, positions = _parse_core.load_text(text, path or _CFG_PATH)
        except _parse_core.ConfigSyntaxError as err:
            raise ValueError(f"fields.json 配置错误：\n- {err}") from None
        # 配置校验器（v2.6.0）：启动即全量核对 fields.json，错误逐条列出；
        # v5.18.0 起每条后面补"（第 N 行）"，与 `python -m pm_workbench.tools.quick_config check`
        # 看到的完全一致
        issues = validate_config_issues(data)
        if issues:
            lines = []
            for item in issues:
                line = (_parse_core.line_of(positions, item["path"])
                        if item["path"] else None)
                lines.append(item["message"]
                             + (f"（第 {line} 行）" if line else ""))
            raise ValueError("fields.json 配置错误：\n- "
                             + "\n- ".join(lines))
        # 加载即剔除所有 "_" 开头的键（JSON 里的注释约定），保证它们
        # 只存在于文件里，程序内任何路径都接触不到
        self.fields = [{k: v for k, v in f.items() if not k.startswith("_")}
                       for f in data["fields"]]
        self.status_closed = data["status_closed"]
        # 产品名与数据库文件名（换产品只改 JSON）
        self.product_name = data.get("product_name", "销售项目跟进")
        self.db_name = data.get("db_name", "sales_pm.db")
        # 导入时状态为空的默认赋值（None = 不兜底，保持空）
        self.import_default_status = data.get("import_default_status")
        self.ui = data.get("ui", {})
        self.window = self.ui.get("window", {})
        self.font = self.ui.get("font", {})
        self.col_ui = self.ui.get("columns", {})
        self.cal_ui = self.ui.get("calendar", {})
        # 视图模式缺省（v3.2.0）：启动视图 = 命令行 --view > 这里 >
        # 内置 aggregate。校验器已拦截非法值，这里兜底防手滑
        dv = self.ui.get("default_view", "aggregate")
        self.default_view = dv if dv in ("aggregate", "calendar", "table") \
            else "aggregate"
        # 品牌闪屏开关（v3.7.1）：缺省 false；--show-icon / --no-show-icon
        # 命令行可覆盖
        self.show_icon = bool(self.ui.get("show_icon", False))
        # 日历类别显示名，键 = 字段上的 "calendar" 标记值
        self.cal_labels = self.ui.get(
            "calendar_labels",
            {"start": "开始", "followup": "跟进", "close": "关闭"})
        self.editor_ui = self.ui.get("editor", {})
        # 导入导出格式（v3.9.0）：ui.io 段，缺省 excel；GUI 下拉默认值
        # 与回写目标；CLI 不走这里（CLI 用 --csv 开关）
        self.io_ui = self.ui.get("io", {})
        # 字段级列宽提示（px）， fit_columns 会以此为基准再按内容伸缩
        self.field_width = {f["name"]: f.get("width")
                            for f in self.fields if f.get("width")}
        # 字段级默认值：编辑器新建预填、导入补空、导出补空，三处共用
        self.field_defaults = {f["name"]: f["default"]
                               for f in self.fields
                               if f.get("default") not in (None, "")}
        # 详情页限高行数：配置了 max_lines 的文本字段在详情页以
        # 固定行数 + 滚动条显示，不再无限撑高
        self.max_lines = {f["name"]: int(f["max_lines"])
                          for f in self.fields if f.get("max_lines")}
        # 常用派生视图
        self.names = [f["name"] for f in self.fields]
        self.labels = {f["name"]: f["label"] for f in self.fields}
        # 主界面显示配置：独立的 display_mainsheet 段，每项 {name原名,
        # alias别名, on开关}，数组顺序即列顺序；alias 空 = 用字段默认显示名。
        # 未配置 = ID 打头 + 全部字段按序全开。
        # 数据层永远全量——这里只管"看什么、叫什么、什么顺序"。
        disp = data.get("display_mainsheet")
        if disp is None:
            entries = [{"name": "id", "alias": "ID", "on": True}]
            entries += [{"name": f["name"], "alias": "", "on": True}
                        for f in self.fields]
        else:
            entries = [dict(e) for e in disp]
            listed = {e["name"] for e in entries}
            for f in self.fields:    # display 里没写的新字段自动补尾
                if f["name"] not in listed:
                    entries.append({"name": f["name"], "alias": "",
                                    "on": True})
        self.display = []            # [(name, 表头名, 是否显示)]
        for e in entries:
            name = e["name"]
            if name != "id" and name not in self.labels:
                raise ValueError(
                    f"display_mainsheet 段里有不存在的字段名：{name}"
                    f"（fields.json 的 fields 里没有这个名字）")
            default_head = "ID" if name == "id" else self.labels[name]
            on = bool(e.get("on", True))
            self.display.append((name, e.get("alias") or default_head, on))
        # 主界面列（含开关过滤）：[(name, 表头)]
        self.display_cols = [(n, h) for n, h, on in self.display if on]
        # 每列筛选类型："range"(区间)/"list"(勾选清单，默认)
        self.col_filter_type = {e["name"]: e.get("filter", "list")
                                for e in (data.get("display_mainsheet") or [])
                                if e.get("filter")}
        # 日历渲染模式："all"(当月全部，默认) / "filtered"(跟随表格筛选)
        self.calendar_mode = data.get("calendar_mode", "all")
        # 日历日期类别（v2.5.0 全配置化，本软件特色：一个项目多个日期）：
        # 法定四个：start/followup/close（各绑定一个日期字段）+ append
        # （追加记录，无字段，用快照时间）；此后可继续加任意日期字段。
        # 每项：key=类别标识，field=日期字段名（append 不写），
        #      label=显示名，color=#RRGGBB。
        cd = data.get("calendar_dates")
        if cd is None:
            # 旧式配置自动转换：fields 的 calendar 标记 + calendar_labels
            labels = self.ui.get("calendar_labels", {})
            base = {"start": "#2e7d32", "followup": "#1565c0",
                    "close": "#c62828", "append": "#6a1b9a"}
            cd = [{"key": f["calendar"], "field": f["name"],
                   "label": labels.get(f["calendar"], f["calendar"]),
                   "color": base[f["calendar"]]}
                  for f in self.fields
                  if f.get("calendar") in ("start", "followup", "close")]
            cd.append({"key": "append",
                       "label": labels.get("append", "追加"),
                       "color": base["append"]})
        keys = [e.get("key") for e in cd]
        for req in ("start", "followup", "close"):
            if req not in keys:
                raise ValueError(
                    f"calendar_dates 缺少法定类别：{req}"
                    f"（start/followup/close/append 必须有）")
        for e in cd:
            if e["key"] == "append":
                continue
            f = e.get("field")
            fd = next((x for x in self.fields if x["name"] == f), None)
            if fd is None or fd["type"] != "date":
                raise ValueError(
                    f"calendar_dates 的 {e['key']} 指向无效日期字段：{f}")
        # [(key, field 或 None, label, color)]
        self.calendar_dates = [
            (e["key"], e.get("field"), e.get("label", e["key"]),
             e.get("color", "#333333")) for e in cd]
        # 必填字段（v6.23.3，全配置化）：字段项里写 required=true 的即为必填；
        # 一个都没写时回落到 calendar_dates 里 start 类别绑定的日期字段。
        # 远程新建（mail NEW）靠它拒掉缺关键信息的邮件，本地 GUI 不管。
        self.required_fields = [f["name"] for f in self.fields
                                if f.get("required") is True]
        if not self.required_fields:
            _start = next((f for k, f, _l, _c in self.calendar_dates
                           if k == "start"), None)
            if _start:
                self.required_fields = [_start]
        # 每个类别"在日历里显示与否"的开关（v2.6.0）：
        # show_calendar=false 则该日期不上日历；表格显隐与列顺序由
        # display_mainsheet 段负责，这里不重复管。缺省显示。
        self.calendar_show = {e["key"]: bool(e.get("show_calendar", True))
                              for e in cd}
        # 保存跟进时的日期范围检查器（v2.6.0，date_check 段，可缺省）：
        # 被检日期必须落在 [开始日期, 关闭日期] 内；边界字段取自
        # calendar_dates 的 start/close 绑定，某侧为空则该侧不检。
        dc = data.get("date_check") or {}
        self.date_check_enabled = bool(dc.get("enabled", False))
        self.date_check_fields = [f for f in dc.get("fields", [])
                                  if f in self.labels]

        # 收藏夹功能开关（v2.7.0，favorites 段，可缺省 = 关闭）。
        # 只控制 GUI 是否出现收藏夹按钮与是否建表；数据仍是 db 里的
        # 纯索引（collections/collection_items）。
        fav = data.get("favorites") or {}
        self.favorites_enabled = bool(fav.get("enabled", False))
        self.favorites_label = str(fav.get("label") or "收藏夹")
        # 回收站开关（v3.1.0）：默认关闭 = 删除仍是物理删除
        rb = data.get("recycle_bin") or {}
        self.recycle_bin_enabled = bool(rb.get("enabled", False))
        bound = {k: f for k, f, _l, _c in self.calendar_dates}
        self.date_check_bounds = (bound.get("start"), bound.get("close"))
        # 表格渲染上限（v2.0 懒渲染）：筛选+排序全量进行，仅显示前 N 条，
        # 数据层（导出/日历/周报/备份/写入）不受影响
        self.render_limit = int(self.ui.get("render_limit", 300))
        # 默认排序（跟进表模式）：JSON 配置；读取不到或列名有误时
        # 退路 = 按 id 倒序（最新的在最上面），保证不报错
        ds = data.get("default_sort")
        col, desc = "id", True
        if isinstance(ds, dict):
            c = str(ds.get("column", "")).strip()
            if c == "id" or c in self.labels:
                col, desc = c, bool(ds.get("desc", True))
        self.default_sort = {"column": col, "desc": desc}
        # db_split 输出文件名配方：组成部分及顺序可配 + 自定义前缀
        sp = data.get("split", {})
        self.split_components = sp.get(
            "components", ["field", "key", "time"])
        self.split_prefix = str(sp.get("prefix", ""))
        # 项目名组合字段：按此顺序用各字段值拼接（空值跳过），JSON 可配。
        # v6.17.0：缺省不再写死业务字段名，取前三个 text 字段。
        _default_names = [f["name"] for f in self.fields
                          if f.get("type") == "text"][:3]
        self.name_fields = [n for n in data.get(
            "name_fields", _default_names) if n in self.names]
        # 搜索框匹配的字段范围（默认全字段）
        # 全文索引开关（v6.14.0）：search.fts，缺省开；关掉就不建索引、搜索走 LIKE
        self.fts_enabled = bool(data.get("search", {}).get("fts", True))
        # 全文索引索引哪些列（v6.17.0）：默认所有长文本字段；要定制就写
        # search.fts_fields。**不再写死 followup_note/brief** —— 这是个可变框架，
        # 字段名由 fields.json 决定。
        _long = [f["name"] for f in self.fields
                 if f.get("type") in ("text", "longtext")]
        self.fts_fields = [str(x) for x in
                           (data.get("search", {}).get("fts_fields") or _long)]
        self.search_fields = data.get("search", {}).get(
            "fields", self.names)
        # 搜索框默认勾不勾「索引搜正文」（v6.25.0）：search.fts_search，缺省关。
        # 以前每次启动都是关的，想用就得手点一下；写进配置就不用反复点。
        self.fts_search_default = bool(
            data.get("search", {}).get("fts_search", False))
        # timeline 分析模块配置（v3.8.4）：基准日期列 + 派生「最近跟进」
        # 列名 + 基准绘图模式（line=两日期连线 / spot=单日期画点）+
        # 基准四行配色。缺省从 calendar_dates 法定三类推导日期列。
        tl = data.get("timeline") or {}
        _bound = {k: f for k, f, _l, _c in self.calendar_dates}
        self.timeline = {
            "start": tl.get("start") or _bound.get("start"),
            "next": tl.get("next") or _bound.get("followup"),
            "close": tl.get("close") or _bound.get("close"),
            "last": tl.get("last", "last_snapshot"),
            "plot": tl.get("plot", "line"),
            "colors": list(tl.get("colors") or
                           ["#2e7d32", "#1565c0", "#e65100", "#7b1fa2"]),
        }
        # 周报模式下方表格的列（内置列 + 字段名）
        self.weekly_cols = data.get("weekly_sheet", {}).get(
            "columns", ["snapshot_at", "project", "change_summary"])
        # 备份配置：目录 + 文件名识别符
        self.backup = data.get("backup", {})
        # 分析参数（v6.11.0）：analysis.<算法> 段，缺省用代码里的默认值
        self.analysis = data.get("analysis", {})
        self.date_fields = [f["name"] for f in self.fields
                            if f["type"] == "date"]
        self.int_fields = [f["name"] for f in self.fields
                           if f["type"] == "int"]
        self.float_fields = [f["name"] for f in self.fields
                             if f["type"] == "float"]
        self.choice_fields = {f["name"]: f.get("choices", [])
                              for f in self.fields if f["type"] == "choice"}
        self.status_field = next(f["name"] for f in self.fields
                                 if f["type"] == "status")
        self.status_options = next(f["choices"] for f in self.fields
                                   if f["type"] == "status")
        self.multiline = {f["name"]: f.get("height", 5)
                          for f in self.fields if f.get("multiline")}
        # chi2 列联表允许字段：JSON 的 chi2.fields 可配；缺省 = 全部
        # choice/status 类型字段。date、数值型（int/float）与 multiline
        # （跟进简介类长文本）永不纳入（v3.17.0 用户定 date/multiline；
        # v3.17.1 补数值型——连续数值做卡方无意义）
        _ftypes = {f["name"]: f["type"] for f in self.fields}
        _sec = data.get("chi2", {})
        if isinstance(_sec, dict) and _sec.get("fields"):
            _cand = [n for n in _sec["fields"] if n in _ftypes]
        else:
            _cand = [n for n, t in _ftypes.items()
                     if t in ("choice", "status")]
        self.chi2_fields = sorted(
            n for n in _cand
            if _ftypes[n] not in ("date", "int", "float")
            and n not in self.multiline)
        # 日历用的时间节点字段：{"start": "start_date", "followup": ..., ...}
        self.calendar = {f["calendar"]: f["name"] for f in self.fields
                         if f.get("calendar")}
        # 导入表头匹配：显示名 或 字段名 -> 字段名（精确匹配，不做模糊别名）
        self.header_map = {}
        for f in self.fields:
            self.header_map[f["label"]] = f["name"]
            self.header_map[f["name"]] = f["name"]
        # 导入/导出模板：columns 展开成 [(表头, 字段名或None, 固定值或None)]
        # kind="weekly" 为周报模板：列为 date/name/field 三种特殊键
        # 跟进正文列（v6.17.1，唯一实现）：weekly 模板映射 -> 约定名
        # followup_note -> 第一个 longtext -> 第一个 text -> 空（认不出就不猜）
        self.note_field = self._resolve_note_field(data)
        self.templates = []
        for t in data.get("templates", []):
            cols: list[tuple[str, str | None, object]]
            if t.get("kind") == "weekly":
                cols = []
                for c in t["columns"]:
                    if "date" in c:                 # 追加时间列
                        cols.append((c.get("label", "日期"), "__date__", None))
                    elif c.get("name"):             # 项目名列（name_fields 组合）
                        cols.append((c.get("label", "项目"), "__name__", None))
                    elif "field" in c:
                        cols.append((c.get("label", c["field"]),
                                     c["field"], None))
                self.templates.append({
                    "name": t["name"], "kind": "weekly", "columns": cols,
                })
                continue
            cols = []
            if t["columns"] == "all":
                cols = [(f["label"], f["name"], None) for f in self.fields]
            else:
                for c in t["columns"]:
                    if "field" in c:
                        name = c["field"]
                        # 模板可自定义表头名（如"成功概率"），不写用字段默认名
                        label = c.get("label", self.labels.get(name, name))
                        cols.append((label, name, None))
                    else:      # 不在库里的列：导出填 const，导入忽略
                        cols.append((c["label"], None, c.get("const", "")))
            self.templates.append({
                "name": t["name"],
                "columns": cols,
                # 导入时的固定赋值：{"字段名": "值"}，模板里没有这些列
                "defaults": t.get("defaults", {}),
            })


    def io_format(self, key: str) -> str:
        return "csv" if self.io_ui.get(key) == "csv" else "excel"


CFG = Config()
