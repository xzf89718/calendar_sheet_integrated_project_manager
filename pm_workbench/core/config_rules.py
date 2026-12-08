# -*- coding: utf-8 -*-
# 职责：fields.json 的校验规则（纯函数，无副作用）——返回带键路径的问题清单，
#   供启动路径与 quick_config 共用同一份口径。
# 对外入口：KNOWN_TYPES、CORE_DATE_KEYS、CORE_APPEND_KEY、CORE_CALENDAR_KEYS、
#   RESERVED_FIELD_NAMES、FIELD_NAME_RE、validate_config_issues、
#   validate_config_data。
# 依赖：仅标准库（re 用于字段名形状校验）。
# 约束：**不要 import config**——config 在 import 时就实例化 CFG，配置文件坏了会
#   直接抛 ValueError，而"配置坏了"恰恰是本模块要诊断的场景。

import re

# 字段类型全集（fields.json 的 type 只允许这些）
KNOWN_TYPES = ("date", "int", "float", "text", "choice", "status")

# 日历法定四类：start/followup/close 绑定日期字段，append 是周报模式的
# 追加记录（无字段）。这四个不可增删、key 不可改，只能配置 label、
# color 与 show_calendar/show_table 显示开关；自定义日期类别往后追加。
CORE_DATE_KEYS = ("start", "followup", "close")
CORE_APPEND_KEY = "append"
CORE_CALENDAR_KEYS = CORE_DATE_KEYS + (CORE_APPEND_KEY,)

# 程序自己用的**保留列名**：字段写成这些名字，建表/补列时会撞上数据库自己的列
# （`id` 之类的甚至会让 CREATE TABLE 直接报 duplicate column）。名单来自
# snapshots / recycled_snapshots 两张表的固定列，改那边要同步改这里
# （tests/test_config.py 有对账：db.BASE_SNAPSHOT_COLUMNS 必须都在名单里）。
RESERVED_FIELD_NAMES = frozenset({
    "id", "project_id", "snapshot_at", "parent_id", "changed_by",
    "change_summary",          # snapshots 的固定列
    "recycled_at",             # recycled_snapshots 的固定列
    "rowid",                   # SQLite 自带隐式列
})

# 字段名必须是"安全标识符"：字母/下划线开头，只含字母数字下划线。
# 建表语句是直接拼列名的（不做引号转义），所以空格、连字符、点、中文都会炸。
FIELD_NAME_RE = r"^[A-Za-z_][A-Za-z0-9_]*$"

# SQLite 关键字：当列名会让 ALTER TABLE / CREATE TABLE 语法错。
# 只列"真会报错"的那批（SQLite 允许部分关键字当列名，但拼串不加引号时不稳）。
SQL_KEYWORDS = frozenset("""
abort action add after all alter analyze and as asc attach autoincrement
before begin between by cascade case cast check collate column commit
conflict constraint create cross current_date current_time current_timestamp
database default deferrable deferred delete desc detach distinct drop each
else end escape except exclusive exists explain fail filter first following
for foreign from full generated glob group groups having if ignore immediate
in index indexed initially inner insert instead intersect into is isnull join
key last left like limit match natural no not nothing notnull null of offset
on or order others outer over partition plan pragma preceding primary query
raise range recursive references regexp reindex release rename replace
restrict right rollback row rows savepoint select set table temp temporary
then ties to transaction trigger unbounded union unique update using vacuum
values view virtual when where window with without
""".split())


# 校验一条配置：返回结构化的问题清单（键路径 + 消息 + 修复建议）。
#
# 键路径用于"错在第几行"——quick_config.lint_core 拿它去 parse_core 的位置表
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
    names: set = set()
    names_lower: set = set()
    ftypes: dict = {}
    for i, f in enumerate(fields):
        if not isinstance(f, dict) or not f.get("name"):
            add(f"fields[{i}].name", f"fields 第 {i + 1} 项缺少 name",
                "每个字段都要有 name（英文标识，程序内部用它）")
            continue
        n = f["name"]
        if not isinstance(n, str):
            add(f"fields[{i}].name", f"fields 第 {i + 1} 项的 name 必须是字符串",
                'name 写成 "customer" 这样的字符串，不要写数字')
            continue
        bad_shape = not re.match(FIELD_NAME_RE, n)
        if bad_shape:
            add(f"fields[{i}].name",
                f"字段名 {n!r} 不能用作列名：只允许字母/数字/下划线，"
                f"且不能以数字开头",
                '改成 "customer" / "accept_date" 这种英文标识符')
        elif n.lower() in RESERVED_FIELD_NAMES:
            add(f"fields[{i}].name",
                f"字段名 {n!r} 是程序保留的列名，不能用作业务字段",
                f"保留名：{'、'.join(sorted(RESERVED_FIELD_NAMES))}；换个名字")
        elif n.lower() in SQL_KEYWORDS:
            add(f"fields[{i}].name",
                f"字段名 {n!r} 是 SQL 关键字，建表时会语法错",
                '换个名字（例如 order → order_no）')
        # 重名按大小写不敏感比：SQLite 的列名本身不分大小写，
        # Name 与 name 会撞成同一列
        dup = [other for other in names_lower if other == n.lower()]
        if dup:
            add(f"fields[{i}].name", f"fields 里字段名重复：{n}",
                "字段名必须唯一（不分大小写）；改名，或删掉多余的那一项")
        names.add(n)
        names_lower.add(n.lower())
        ftypes[n] = f.get("type")
        if f.get("type") not in KNOWN_TYPES:
            add(f"fields[{i}].type",
                f"字段 {n} 的 type 无效：{f.get('type')!r}"
                f"（可选：{'/'.join(KNOWN_TYPES)}）",
                f"type 只能是 {'/'.join(KNOWN_TYPES)} 之一")
        # required（v6.23.3，可缺省）：只认布尔值，远程新建据此拦缺字段的邮件
        if "required" in f and not isinstance(f["required"], bool):
            add(f"fields[{i}].required",
                f"字段 {n} 的 required 必须是 true/false："
                f"{f['required']!r}",
                '写成 "required": true，或整行删掉')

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
    # ---- v6.17.0：新增/可配的分析与搜索段，也在这里审一遍 ----
    # 客户自己改 fields.json，错了要能一眼看出哪儿错了（不靠代码兜底猜）
    names = {f["name"] for f in fields if isinstance(f, dict) and f.get("name")}
    types = {f["name"]: f.get("type") for f in fields
             if isinstance(f, dict) and f.get("name")}

    sec = data.get("search")
    if isinstance(sec, dict):
        fts = sec.get("fts")
        if fts is not None and not isinstance(fts, bool):
            add("search.fts", "search.fts 只能是 true / false",
                "关掉就不建全文索引，搜索走逐行 LIKE")
        # v6.25.0：搜索框默认状态。索引没建时勾了也没用，所以先看 fts
        fts_search = sec.get("fts_search")
        if fts_search is not None and not isinstance(fts_search, bool):
            add("search.fts_search", "search.fts_search 只能是 true / false",
                "true = 搜索框默认勾上「索引搜正文」")
        elif fts_search and fts is False:
            add("search.fts_search", "search.fts=false 时 fts_search 没有意义",
                "索引都没建，勾了也只会走 LIKE；把其中一项改掉")
        list_fields = sec.get("fts_fields")
        if list_fields is not None:
            if not isinstance(list_fields, list) or not list_fields:
                add("search.fts_fields", "search.fts_fields 要写字段名数组",
                    '例如 ["字段一", "字段二"]（填 fields 里的 name）；'
                    '不写=所有 text/longtext 字段。改完要跑 '
                    'db_migrate reindex 才生效')
            else:
                for f in list_fields:
                    if f not in names:
                        add(f"search.fts_fields.{f}", f"没有这个字段：{f}",
                            "改成 fields 里已有的 name")
                    elif types.get(f) not in ("text", "longtext"):
                        add(f"search.fts_fields.{f}",
                            f"{f} 是 {types.get(f)} 类型，不是长文本",
                            "只有 text / longtext 字段适合进全文索引")

    ana = data.get("analysis")
    if isinstance(ana, dict):
        health = ana.get("health")
        if isinstance(health, dict):
            for key in ("stale_days", "top"):
                v = health.get(key)
                if v is not None and (not isinstance(v, int) or v <= 0):
                    add(f"analysis.health.{key}", f"{key} 要写正整数",
                        "例如 stale_days: 30 / top: 10")
            buckets = health.get("buckets")
            if buckets is not None:
                if not isinstance(buckets, list) or not buckets:
                    add("analysis.health.buckets",
                        "buckets 要是 [下限, 上限, 显示名] 的数组",
                        '例如 [[0, 7, "0-7 天"], [8, null, "8 天以上"]]')
                else:
                    prev = None
                    for i, item in enumerate(buckets):
                        where = f"analysis.health.buckets[{i}]"
                        if not isinstance(item, list) or len(item) != 3:
                            add(where, "每一项要写成 [下限, 上限, 显示名]")
                            continue
                        low, high, label = item
                        if not isinstance(low, int) or                                 not (high is None or isinstance(high, int)):
                            add(where, "下限/上限要写整数，上限可以写 null（不封顶）")
                            continue
                        if prev is not None and low <= prev:
                            add(where, "分档要按从小到大排，且不能重叠",
                                f"上一档的下限是 {prev}，这一档写的是 {low}")
                        prev = low
                        if not isinstance(label, str) or not label.strip():
                            add(where, "显示名不能为空")

    return issues


# 启动路径用的老接口：只取消息文本，顺序与内容与 v5.14.0 之前一致
def validate_config_data(data: object) -> list[str]:
    return [i["message"] for i in validate_config_issues(data)]


