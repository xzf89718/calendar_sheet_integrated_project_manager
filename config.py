# -*- coding: utf-8 -*-
# 职责：加载并校验根目录 fields.json，import 时实例化全局 CFG；字段、列、
#   状态、日历类别、界面尺寸全由它驱动，"改配置不改代码"。
# 对外入口：CFG（names / labels / display_cols / date_fields / field_defaults /
#   choice_fields / status_options 等派生视图）、Config、validate_config_data。
# 依赖：仅标准库 + BASE_DIR 下的 fields.json；不 import tkinter。
# 约束：运行期只读一次，改配置必须重启；配置损坏时 import 抛 ValueError，
#   由 main.py / workbench_ui 捕获后打印清单退出（不建库、不弹窗、无 traceback）。

import json
import os
import sys

# 基础目录：开发时 = 代码所在目录；PyInstaller 打包后 = exe 所在目录。
# fields.json / 数据库 / 备份等一切数据文件都锚到这里，
# 保证"exe 旁边放 JSON、旁边长数据库"的目标形态在两种模式下一致。
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 唯一的配置文件：基础目录的 fields.json
# 主程序与 db_copy / db_append 等子模块共用这一份。
# 冻结模式下若 exe 在子目录（如 dist/db_copy/），向上找一级共享根目录的配置。
_CFG_PATH = os.path.join(BASE_DIR, "fields.json")
if getattr(sys, "frozen", False) and not os.path.exists(_CFG_PATH):
    _up = os.path.join(os.path.dirname(BASE_DIR), "fields.json")
    if os.path.exists(_up):
        _CFG_PATH = _up


# 字段类型全集（fields.json 的 type 只允许这些）
KNOWN_TYPES = ("date", "int", "float", "text", "choice", "status")

# 日历法定四类：start/followup/close 绑定日期字段，append 是周报模式的
# 追加记录（无字段）。这四个不可增删、key 不可改，只能配置 label、
# color 与 show_calendar/show_table 显示开关；自定义日期类别往后追加。
CORE_DATE_KEYS = ("start", "followup", "close")
CORE_APPEND_KEY = "append"
CORE_CALENDAR_KEYS = CORE_DATE_KEYS + (CORE_APPEND_KEY,)


# 校验一条配置：返回结构化的问题清单（键路径 + 消息 + 修复建议）。
#
# 键路径用于"错在第几行"——config_human.lint_core 拿它去 parse_core 的位置表
# 里查行号；命令行/启动路径只用 message，行为与 v5.14.0 之前完全一致。
def validate_config_issues(data: object) -> list[dict]:
    issues: list[dict] = []

    def add(path: str, message: str, hint: str = "") -> None:
        issues.append({"path": path, "message": message, "hint": hint})

    if not isinstance(data, dict):
        add("", "fields.json 的根节点必须是 JSON 对象",
            "整个文件最外层要用 { } 包起来")
        return issues

    fields = data.get("fields")
    if not isinstance(fields, list) or not fields:
        add("fields", "fields 段缺失或为空（至少需要一个字段）",
            "fields 是一个数组，里面每个对象描述一个字段")
        fields = []
    names, ftypes = set(), {}
    for i, f in enumerate(fields):
        if not isinstance(f, dict) or not f.get("name"):
            add(f"fields[{i}].name", f"fields 第 {i + 1} 项缺少 name",
                "每个字段都要有 name（英文标识，程序内部用它）")
            continue
        n = f["name"]
        if n in names:
            add(f"fields[{i}].name", f"fields 里字段名重复：{n}",
                "字段名必须唯一；改名，或删掉多余的那一项")
        names.add(n)
        ftypes[n] = f.get("type")
        if f.get("type") not in KNOWN_TYPES:
            add(f"fields[{i}].type",
                f"字段 {n} 的 type 无效：{f.get('type')!r}"
                f"（可选：{'/'.join(KNOWN_TYPES)}）",
                f"type 只能是 {'/'.join(KNOWN_TYPES)} 之一")

    # status：必须有（归档联动依赖它），且全程序只能有一个
    st = [f["name"] for f in fields
          if isinstance(f, dict) and f.get("type") == "status"]
    if not st:
        add("fields", "fields 里必须有一个 type=status 的字段"
                      "（「显示已关闭」归档联动依赖它）",
            "把状态字段那一项的 type 写成 status")
    elif len(st) > 1:
        add("fields", f"type=status 的字段只能有一个，现在有 {len(st)} 个：{st}",
            "只保留一个 type=status 的字段")

    # status_closed：段必须在，允许为空数组
    if "status_closed" not in data:
        add("status_closed", "缺少 status_closed 段"
                             "（允许空数组 []，但段必须在）",
            '加上 "status_closed": []，把算作已关闭的状态值填进去')
    elif not isinstance(data["status_closed"], list):
        add("status_closed", "status_closed 必须是数组",
            '写成 ["赢单", "输单"] 这样的数组')

    # calendar_dates：新格式严格校验；旧格式（fields 的 calendar 标记）
    # 由 Config 自动转换，这里不拦
    cd = data.get("calendar_dates")
    legacy = cd is None and any(
        isinstance(f, dict) and f.get("calendar")
        for f in fields)
    if cd is None:
        if not legacy:
            add("calendar_dates", "calendar_dates 段缺失（法定四类 "
                                  "start/followup/close/append 必须配置）",
                "照 example/ 里的写法配上四个法定类别")
    else:
        if not isinstance(cd, list) or not cd:
            add("calendar_dates", "calendar_dates 段为空",
                "至少要有 start/followup/close/append 四项")
            cd = []
        keys = []
        for i, e in enumerate(cd):
            if not isinstance(e, dict) or not e.get("key"):
                add(f"calendar_dates[{i}].key",
                    "calendar_dates 里每项都必须有 key",
                    "key 是类别标识：start/followup/close/append 或自定义")
                continue
            keys.append(e["key"])
        for k in sorted({k for k in keys if keys.count(k) > 1}):
            idx = keys.index(k)
            add(f"calendar_dates[{idx}].key",
                f"calendar_dates 的 key 重复：{k}",
                "每个类别的 key 必须唯一")
        for req in CORE_CALENDAR_KEYS:
            if req not in keys:
                add("calendar_dates",
                    f"calendar_dates 缺少法定类别：{req}"
                    f"（start/followup/close/append 四类必须有，不可增删）",
                    "补上缺的那一项")
        core_fields = {e.get("field")
                       for e in cd
                       if isinstance(e, dict)
                       and e.get("key") in CORE_DATE_KEYS}
        for i, e in enumerate(cd):
            if not isinstance(e, dict):
                continue
            k, fld = e.get("key"), e.get("field")
            if k in CORE_DATE_KEYS:
                # 法定三类：必须绑定 date 字段（绑定本身属于结构，模板已给定）
                if not fld:
                    add(f"calendar_dates[{i}].field",
                        f"calendar_dates 的 {k} 必须绑定日期字段",
                        "填一个 type=date 的字段名")
                elif fld not in ftypes:
                    add(f"calendar_dates[{i}].field",
                        f"calendar_dates 的 {k} 指向不存在的字段：{fld}",
                        "改成 fields 里真实存在的字段名")
                elif ftypes[fld] != "date":
                    add(f"calendar_dates[{i}].field",
                        f"calendar_dates 的 {k} 绑定的字段必须是 date 类型：{fld}",
                        "日期类别只能绑定 type=date 的字段")
            elif k == CORE_APPEND_KEY:
                if fld:
                    add(f"calendar_dates[{i}].field",
                        "calendar_dates 的 append 是周报追加记录"
                        "（无字段），不应写 field",
                        "删掉这一项的 field")
            else:  # 自定义日期类别
                if not fld:
                    add(f"calendar_dates[{i}].field",
                        f"自定义日历类别 {k} 必须绑定日期字段（field）",
                        "填一个 type=date 的字段名")
                elif fld not in ftypes or ftypes[fld] != "date":
                    add(f"calendar_dates[{i}].field",
                        f"自定义日历类别 {k} 必须绑定 date 类型字段：{fld}",
                        "日期类别只能绑定 type=date 的字段")
                elif fld in core_fields:
                    add(f"calendar_dates[{i}].field",
                        f"自定义日历类别 {k} 绑定的字段已被法定类别占用：{fld}",
                        "换一个日期字段，或删掉这个自定义类别")

    # date_check：保存跟进时的日期范围检查器（可缺省）
    dc = data.get("date_check")
    if dc is not None:
        if not isinstance(dc, dict):
            add("date_check", "date_check 必须是对象（{enabled, fields}）",
                '写成 {"enabled": true, "fields": [...]}')
        else:
            for i, fn in enumerate(dc.get("fields", [])):
                if fn not in ftypes:
                    add(f"date_check.fields[{i}]",
                        f"date_check.fields 里有不存在的字段：{fn}",
                        "改成 fields 里真实存在的字段名")
                elif ftypes[fn] != "date":
                    add(f"date_check.fields[{i}]",
                        f"date_check.fields 里必须是 date 类型：{fn}",
                        "这里只能列 type=date 的字段")

    # ui.calendar 每日条数上限（v3.4.2 起分视图；两键均可缺省，
    # 范围 1~5：聚合格子行高有限，纯日历 5 条时格高已接近紧凑极限）
    ui = data.get("ui")
    if isinstance(ui, dict) and isinstance(ui.get("calendar"), dict):
        for key in ("max_per_day", "max_per_day_view"):
            if key in ui["calendar"]:
                v = ui["calendar"][key]
                if not isinstance(v, int) or isinstance(v, bool)                         or not 1 <= v <= 5:
                    add(f"ui.calendar.{key}",
                        f"ui.calendar.{key} 必须是 1~5 的整数：{v!r}",
                        "格子里最多显示几条，1~5 之间")

    # favorites：收藏夹功能开关（可缺省，缺省 = 关闭）
    fav = data.get("favorites")
    if fav is not None:
        if not isinstance(fav, dict):
            add("favorites", "favorites 必须是对象（{enabled, label}）",
                '写成 {"enabled": true, "label": "收藏夹"}')
        else:
            if not isinstance(fav.get("enabled"), bool):
                add("favorites.enabled", "favorites.enabled 必须是 true/false",
                    "写 true 或 false")
            if not isinstance(fav.get("label"), str)                     or not fav.get("label", "").strip():
                add("favorites.label", "favorites.label 必须是非空字符串"
                                       "（按钮/面板显示名）",
                    '例如 "收藏夹"')

    # 周报模板：columns 不能为空（周报模式只读，列集合即模板本体）
    for i, t in enumerate(data.get("templates", []) or []):
        if isinstance(t, dict) and t.get("kind") == "weekly":
            if not t.get("columns"):
                add(f"templates[{i}].columns",
                    f"周报模板「{t.get('name', '?')}」的 columns 不能为空"
                    f"（周报模式：列的 label 可改，列不可增删）",
                    "把周报要显示的列填进 columns")
    # recycle_bin：回收站开关（v3.1.0，可缺省 = 关闭）。
    # 关闭时删除为物理删除（与 v2.7.3 等价）；开启后删除 = 整行搬进
    # 独立回收表（主程序所有查询天然不命中），恢复/彻底删除由
    # db_recycled/（命令行 + GUI）负责。
    rb = data.get("recycle_bin")
    if rb is not None:
        if not isinstance(rb, dict):
            add("recycle_bin", "recycle_bin 必须是对象（{enabled}）",
                '写成 {"enabled": true}')
        elif not isinstance(rb.get("enabled"), bool):
            add("recycle_bin.enabled",
                "recycle_bin.enabled 必须是 true/false",
                "写 true 或 false")
    # ui.default_view：启动视图缺省（v3.2.0，可缺省 = aggregate）。
    # 命令行 --view > 这里 > 内置 aggregate；视图在启动时定，运行中
    # 不切换、不回写配置
    if isinstance(ui, dict) and "default_view" in ui:
        if ui["default_view"] not in ("aggregate", "calendar", "table"):
            add("ui.default_view",
                "ui.default_view 必须是 aggregate/calendar/table 之一："
                f"{ui['default_view']!r}",
                "三选一")
    # ui.show_icon：品牌闪屏开关（v3.7.1，可缺省 = false）。
    # 命令行 --show-icon / --no-show-icon 覆盖此值
    if isinstance(ui, dict) and "show_icon" in ui:
        if not isinstance(ui["show_icon"], bool):
            add("ui.show_icon", "ui.show_icon 必须是 true/false",
                "写 true 或 false")
    # ui.io：导入导出格式配置（v3.9.0，可缺省 = 全部 excel）。
    # 三键 import_format / export_format / weekly_format，GUI 下拉
    # 默认值取自这里，选择后回写；CLI 不受此配置影响（CLI 用 --csv）
    if isinstance(ui, dict) and isinstance(ui.get("io"), dict):
        for key in ("import_format", "export_format", "weekly_format"):
            if key in ui["io"]                     and ui["io"][key] not in ("excel", "csv"):
                add(f"ui.io.{key}",
                    f"ui.io.{key} 必须是 excel/csv 之一："
                    f"{ui['io'][key]!r}",
                    "二选一")
    return issues


# 启动路径用的老接口：只取消息文本，顺序与内容与 v5.14.0 之前一致
def validate_config_data(data: object) -> list[str]:
    return [i["message"] for i in validate_config_issues(data)]


# fields.json 的内存视图：解析 JSON、剔除 `_` 开头的注释键、派生程序要用的
# 只读集合（names / labels / display_cols / date_fields / field_defaults /
# choice_fields / status_options / cal_labels / ui 段等）。
# 构造：Config(path=None)，默认读 BASE_DIR/fields.json；解析或校验失败直接抛
# ValueError（由入口打印清单退出，不建库、不弹窗）。
# 用法：模块级只实例化一次（config.CFG），其余模块 import 时取用；运行期不变。
class Config:
    def __init__(self, path: str | None = None) -> None:
        with open(path or _CFG_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        # 配置校验器（v2.6.0）：启动即全量核对 fields.json，错误逐条列出
        errors = validate_config_data(data)
        if errors:
            raise ValueError("fields.json 配置错误：\n- "
                             + "\n- ".join(errors))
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
        self.render_limit = int(self.ui.get("render_limit", 600))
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
        # 项目名组合字段：按此顺序用各字段值拼接（空值跳过），JSON 可配
        self.name_fields = [n for n in data.get(
            "name_fields", ["manufacturer", "customer", "product"])
            if n in self.names]
        # 搜索框匹配的字段范围（默认全字段）
        self.search_fields = data.get("search", {}).get(
            "fields", self.names)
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
