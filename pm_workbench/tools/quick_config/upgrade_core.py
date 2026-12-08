# -*- coding: utf-8 -*-
# 职责：给"只有表格名/字段名"的旧配置补全其余段落——display_mainsheet、calendar_dates、
#   search、templates、status、default_sort、backup、ui、favorites/recycle_bin/analysis。
#   只加缺的，不动已有的；已有值一律原样保留（search 段里只补 fts_search 这个纯开关）。
# 对外入口：plan()（返回新配置 + 改动清单）、upgrade_file()（备份 → 校验 → 落盘）。
# 依赖：quick_config.lint_core（落盘前校验）、标准库 json。
# 约束：**补全不是改写**——已存在的键一个都不覆盖；产出必须过 lint 才写盘。
import json
import os

from pm_workbench.tools.quick_config import lint_core

DATE_TYPES = ("date",)
TEXT_TYPES = ("text", "longtext")
STATUS_TYPES = ("status",)


def _display(data: dict) -> dict:
    if "display_mainsheet" in data:
        return data
    items = [{"name": "id", "alias": "", "on": True}]
    for f in data.get("fields", []):
        col = {"name": f["name"], "alias": f.get("label") or "", "on": True}
        if f.get("type") == "date":
            col["filter"] = "range"
        items.append(col)
    data["display_mainsheet"] = items
    return data


def _calendar(data: dict) -> dict:
    if "calendar_dates" in data:
        return data
    # 与仓库自带配置同构：日期字段 -> start/followup/close，再补一个"追加"虚拟项
    colors = ["#2e7d32", "#1565c0", "#c62828"]
    keys = ["start", "followup", "close"]
    labels = ["开始", "跟进", "关闭"]
    items = []
    for i, f in enumerate(f for f in data.get("fields", [])
                          if f.get("type") in DATE_TYPES):
        if i >= 3:
            break
        items.append({"key": keys[i], "field": f["name"],
                      "label": f.get("label") or labels[i],
                      "color": colors[i], "show_calendar": True})
    if items:
        items.append({"key": "append", "label": "追加",
                      "color": "#6a1b9a", "show_calendar": True})
        data["calendar_dates"] = items
    return data


def _search(data: dict) -> dict:
    if "search" in data:
        return data                  # 已有段的内容一个字都不动
    data["search"] = {"fields": [f["name"] for f in data.get("fields", [])
                                 if f.get("type") in TEXT_TYPES]}
    return data


def _misc(data: dict, note: "str | None" = None) -> dict:
    first_date = next((f["name"] for f in data.get("fields", [])
                       if f.get("type") in DATE_TYPES), None)
    data.setdefault("product_name", "日历表格聚合项目跟进工作台")
    data.setdefault("db_name", "sales_pm.db")
    data.setdefault("name_fields", [f["name"] for f in data.get("fields", [])
                                   if f.get("type") in TEXT_TYPES][:3])
    data.setdefault("calendar_mode", "all")
    data.setdefault("default_sort", {"column": first_date or "id",
                                     "desc": True})
    data.setdefault("backup", {"path": "backups", "identifier": "备份"})
    data.setdefault("favorites", {"enabled": True})
    data.setdefault("recycle_bin", {"enabled": True})
    if "templates" not in data:
        cols: list = [{"date": "snapshot_at", "label": "日期"},
                      {"name": True, "label": "项目"}]
        for f in data.get("fields", [])[:3]:
            cols.append({"field": f["name"],
                         "label": f.get("label") or f["name"]})
        note = note_field(data)          # 认不出就不填——猜错比不填更糟
        if note:
            cols.append({"field": note, "label": "跟进记录"})
        cols.append({"field": "change_summary", "label": "改动说明"})
        data["templates"] = [
            {"name": "全选", "columns": "all"},
            {"name": "周报", "kind": "weekly", "columns": cols}]
    return data


# ---- 两类内容，处理方式完全不同（v6.17.0 用户口径）----
# ① 案例/用户特定：字段名、哪些字段进搜索、日历映射、模板列……
#    有前后继承关系，**绝不凭空造**；只在整段缺失时按现有字段推导，
#    且已有就一个字不改（理由：造出来的多半驴唇不对马嘴）。
DERIVED = {
    "display_mainsheet": None,
    "calendar_dates": None,
    "search": None,
    "templates": None,
    "default_sort": None,
    "name_fields": None,
    "status_closed": None,
}

# ② 默认值分两类（v6.18.1：真实配置实测，一律覆盖会毁掉用户内容）
#   纯布尔开关 → 覆盖成最新默认值
TOGGLE_DEFAULTS = {
    "favorites": {"enabled": True},
    "recycle_bin": {"enabled": True},
}

#   带用户内容的段 → **只补缺的键，已有一律不覆盖**
#   （备份路径、导入默认状态、日历模式、date_check 的字段清单、ui 的窗口与字体）
FILL_ONLY = {
    "calendar_mode": "all",
    "backup": {"path": "backups", "identifier": "备份"},
    "import_default_status": "",
    "date_check": True,
    "ui": {"default_view": "aggregate", "show_icon": False},
    "analysis": {"health": {"stale_days": 30, "top": 10}},
    # v6.25.0：搜索段里唯一一个"纯开关"。search.fields 是案例特定的（哪些列参与
    # 搜索），一个字不能动；这里只补“搜索框默认勾不勾全文索引”这一项，且不覆盖
    # 用户已经设过的值。
    "search": {"fts_search": False},
}

FEATURE_DEFAULTS = {**FILL_ONLY, **TOGGLE_DEFAULTS}

# 统一的键顺序（格式化时照这个排；不认识的键原样追加在后面）
KEY_ORDER = [
    "product_name", "db_name", "name_fields", "fields", "status",
    "status_closed", "calendar_mode", "calendar_dates", "display_mainsheet",
    "default_sort", "search", "templates", "weekly_sheet", "timeline",
    "split", "backup", "import_default_status", "date_check", "ui",
    "favorites", "recycle_bin", "analysis",
]


# "有没有新功能的配置没加"——只报缺的段名，不改数据
# 缺了哪些"开关类"段；案例特定段不在这里报——那不是缺陷
def missing_features(data: dict) -> list:
    return [k for k in FEATURE_DEFAULTS if k not in data]


# 统一格式化：键按 KEY_ORDER 排（其余保持原序追加），缩进两格、行尾 LF。
# **说明键（`_xxx说明`）跟着它原来所在的那个段走**——以前一律甩到文件末尾，
# 跑一次 upgrade 就把"这段是什么意思"和它解释的段拆散了（v6.25.0 修）。
def format_data(data: dict) -> dict:
    notes_after: dict = {}          # 前一个键 -> 紧跟它的说明键
    body: list = []
    prev = None
    for key, value in data.items():
        if isinstance(key, str) and key.startswith("_"):
            notes_after.setdefault(prev, []).append((key, value))
            continue
        body.append((key, value))
        prev = key
    rank = {k: i for i, k in enumerate(KEY_ORDER)}
    body.sort(key=lambda kv: rank.get(kv[0], len(rank)))   # 稳定：同档保持原序
    out: dict = {}
    for key, value in notes_after.get(None, []):   # 文件开头的说明，留在开头
        out[key] = value
    for key, value in body:
        out[key] = value
        for nk, nv in notes_after.get(key, []):
            out[nk] = nv
    return out


# 开关类：**直接覆盖成最新默认值**（用户口径：这些覆盖不会有问题）。
# 默认表里没有的键（用户自己加的）原样保留，不删。
def _features(data: dict) -> dict:
    # 开关类覆盖、其余只补缺（见 TOGGLE_DEFAULTS / FILL_ONLY 的注释）
    for key, default in FILL_ONLY.items():
        if key not in data:
            data[key] = json.loads(json.dumps(default))
            continue
        if isinstance(data[key], dict) and isinstance(default, dict):
            for k2, v2 in default.items():
                if k2 not in data[key]:
                    data[key][k2] = json.loads(json.dumps(v2))
    for key, default in TOGGLE_DEFAULTS.items():
        cur = data.get(key)
        if not isinstance(cur, dict):
            data[key] = json.loads(json.dumps(default))
            continue
        for k2, v2 in default.items():
            cur[k2] = v2
    return data


# ② 的审计：哪些开关项不是最新默认值（configcheck 用；只报告，不改）
def audit(data: dict) -> list:
    out = []
    for key, default in FEATURE_DEFAULTS.items():
        cur = data.get(key)
        if cur is None:
            out.append(f"{key}：未配置（最新默认 "
                       f"{json.dumps(default, ensure_ascii=False)[:60]}）")
            continue
        if not isinstance(default, dict):
            if cur != default:
                out.append(f"{key}：现在是 {cur!r}，最新默认 {default!r}")
            continue
        if not isinstance(cur, dict):
            out.append(f"{key}：类型不对（应为对象）")
            continue
        for k2, v2 in default.items():
            if k2 not in cur:
                out.append(f"{key}.{k2}：未配置，最新默认 "
                           f"{json.dumps(v2, ensure_ascii=False)[:40]}")
            elif isinstance(v2, dict):
                continue                    # 嵌套字典交给人看，别刷屏
            elif cur[k2] != v2:
                out.append(f"{key}.{k2}：现在是 {cur[k2]!r}，最新默认 {v2!r}")
    return out


# 跟进正文列：优先看调用方给的 --note-field，其次用 Config 的三层判定
def note_field(data: dict, override: "str | None" = None) -> str:
    if override:
        return override
    try:
        from pm_workbench.core.config import CFG
        return getattr(CFG, "note_field", "") or ""
    except Exception:
        return ""


STEPS = (_display, _calendar, _search, _misc, _features)


def plan(data: dict, note: "str | None" = None) -> tuple:
    orig = data
    before = set(data)
    out = json.loads(json.dumps(data))       # 深拷贝，不改调用方
    missing = missing_features(out)
    for step in STEPS:
        out = step(out, note) if step is _misc else step(out)
    out = format_data(out)
    added = sorted(set(out) - before)
    changes = []
    for k in added:
        if k in FEATURE_DEFAULTS:
            changes.append(f"补开关默认值：{k}")
        else:
            changes.append(f"按现有字段推导补全：{k}（只补缺的整段）")
    # 段本来就有的情况（例如 search）：里面缺的开关键也要报出来，
    # 否则"升级了但清单上没写"会让人以为没动过
    nested = []
    for key, default in FILL_ONLY.items():
        if not isinstance(default, dict):
            continue
        was, now = orig.get(key), out.get(key)
        if isinstance(was, dict) and isinstance(now, dict):
            nested += [f"{key}.{k2}" for k2 in default
                       if k2 not in was and k2 in now]
    if nested:
        changes.append("补开关默认值：" + "、".join(sorted(nested)))
    if missing:
        changes.append("缺的开关段：" + "、".join(sorted(missing)))
    if "templates" in added and not note_field(out, note):
        changes.append('templates：认不出「跟进记录」是哪一列，周报模板先留空'
                       '（用 --note-field <字段名> 指定）')
    return out, changes


def upgrade_file(path: "str | None" = None,
                 dry_run: bool = False, note: "str | None" = None) -> tuple:
    from pm_workbench.core.config import BASE_DIR
    target = path or os.path.join(BASE_DIR, "fields.json")
    with open(target, encoding="utf-8") as f:
        original = f.read()
    data, loaded = lint_core.load(target)      # 统一读取入口（同一套报错）
    if data is None:
        lines = [lint_core.format_issue(i) for i in loaded["issues"]]
        return target, ["配置读不了，先修好它："] + lines
    new, changes = plan(data, note)
    if not changes:
        return target, ["配置已经完整，没有需要补的段落"]
    text = json.dumps(format_data(new), ensure_ascii=False, indent=2)
    result = lint_core.check_text(text, target)
    if result.get("errors"):
        lines = [lint_core.format_issue(i) for i in result["errors"]]
        return target, ["补全后的配置没通过校验，未写盘："] + lines
    if dry_run:
        return target, changes + ["（--dry-run：没有写盘）"]
    backup = target + ".bak_" + __import__("time").strftime("%Y%m%d_%H%M%S")
    with open(backup, "w", encoding="utf-8", newline="\n") as f:
        f.write(original)
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write(text + "\n")
    return target, changes + [f"已写入 {target}（备份 {os.path.basename(backup)}）"]


# 逐键对比（v6.18.1）：给升级前后一个"报告"，而不是让用户自己 diff 两个大 JSON。
# 返回 [(路径, 动作, 旧值, 新值)]，动作为 added / removed / changed。
def diff(before: dict, after: dict, _path: str = "") -> list:
    out = []
    for key in sorted(set(before) | set(after)):
        path = f"{_path}.{key}" if _path else str(key)
        if key not in before:
            out.append((path, "added", None, after[key]))
        elif key not in after:
            out.append((path, "removed", before[key], None))
        else:
            old, new = before[key], after[key]
            if isinstance(old, dict) and isinstance(new, dict):
                out.extend(diff(old, new, path))
            elif old != new:
                out.append((path, "changed", old, new))
    return out


# 报告的人话渲染（只列差异；空列表表示"一字未动"）
def render_diff(items: list) -> str:
    if not items:
        return "升级前后没有差异（配置已是最新）"
    marks = {"added": "+", "removed": "-", "changed": "~"}
    lines = [f"共 {len(items)} 处差异："]
    for path, kind, old, new in items:
        if kind == "added":
            lines.append(f"  + {path} = {json.dumps(new, ensure_ascii=False)[:100]}")
        elif kind == "removed":
            lines.append(f"  - {path}（原来是 {json.dumps(old, ensure_ascii=False)[:60]}）")
        else:
            lines.append(f"  ~ {path}: {json.dumps(old, ensure_ascii=False)[:50]} → "
                         f"{json.dumps(new, ensure_ascii=False)[:50]}")
    return chr(10).join(lines)
