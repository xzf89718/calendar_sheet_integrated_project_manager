# -*- coding: utf-8 -*-
# 职责：给"只有表格名/字段名"的旧配置补全其余段落——display_mainsheet、calendar_dates、
#   search、templates、status、default_sort、backup、ui、favorites/recycle_bin/analysis。
#   只加缺的，不动已有的；已有值一律原样保留。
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
        return data                  # 已有段一个字都不动
    data["search"] = {"fields": [f["name"] for f in data.get("fields", [])
                                 if f.get("type") in TEXT_TYPES]}
    return data


def _status(data: dict) -> dict:
    sec = data.setdefault("status", {})
    if "field" in sec:
        return data
    for f in data.get("fields", []):
        if f.get("type") in STATUS_TYPES:
            sec["field"] = f["name"]
            if f.get("choices"):
                sec.setdefault("options", list(f["choices"]))
            closed = data.get("status_closed")     # 旧版顶层键优先，别瞎猜末项
            if isinstance(closed, list) and closed:
                sec.setdefault("closed", [str(x) for x in closed])
            elif f.get("choices"):
                sec.setdefault("closed", [str(f["choices"][-1])])
            break
    return data


def _misc(data: dict) -> dict:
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
        note = next((f["name"] for f in data.get("fields", [])
                     if f.get("type") in TEXT_TYPES), None)
        if note:
            cols.append({"field": note, "label": "跟进记录"})
        cols.append({"field": "change_summary", "label": "改动说明"})
        data["templates"] = [
            {"name": "全选", "columns": "all"},
            {"name": "周报", "kind": "weekly", "columns": cols}]
    return data


# 版本演进中新增过配置的"功能段"：缺了就意味着少了某个新功能（v6.16.0）。
# 键 -> 默认值；值为 None 表示"由字段推导"（交给上面的 STEP 处理）。
KNOWN_FEATURES = {
    "display_mainsheet": None,
    "calendar_dates": None,
    "search": None,
    "status": None,
    "templates": None,
    "default_sort": None,
    "backup": {"path": "backups", "identifier": "备份"},
    "favorites": {"enabled": True},
    "recycle_bin": {"enabled": True},
    "analysis": {"health": {"stale_days": 30, "top": 10}},
    "ui": {"default_view": "aggregate", "show_icon": False},
    "calendar_mode": "all",
    "import_default_status": "",
    "date_check": True,
}

# 统一的键顺序（格式化时照这个排；不认识的键原样追加在后面）
KEY_ORDER = [
    "product_name", "db_name", "name_fields", "fields", "status",
    "status_closed", "calendar_mode", "calendar_dates", "display_mainsheet",
    "default_sort", "search", "templates", "weekly_sheet", "timeline",
    "split", "backup", "import_default_status", "date_check", "ui",
    "favorites", "recycle_bin", "analysis",
]


# "有没有新功能的配置没加"——只报缺的段名，不改数据
def missing_features(data: dict) -> list:
    return [k for k in KNOWN_FEATURES if k not in data]


# 统一格式化：键按 KEY_ORDER 排（其余保持原序追加），缩进两格、行尾 LF
def format_data(data: dict) -> dict:
    out: dict = {}
    for key in KEY_ORDER:
        if key in data:
            out[key] = data[key]
    for key, value in data.items():
        if key not in out:
            out[key] = value
    return out


# 把"功能段"里由默认值兜底的补上（None 的交给 STEP 推导）
def _features(data: dict) -> dict:
    for key, default in KNOWN_FEATURES.items():
        if key in data:
            continue
        if default is None:
            continue                 # 由 STEPS 里的推导函数负责
        data[key] = json.loads(json.dumps(default))
    return data


STEPS = (_display, _calendar, _search, _status, _misc, _features)


def plan(data: dict) -> tuple:
    before = set(data)
    out = json.loads(json.dumps(data))       # 深拷贝，不改调用方
    missing = missing_features(out)
    for step in STEPS:
        out = step(out)
    out = format_data(out)
    added = sorted(set(out) - before)
    changes = [f"补全：{k}" for k in added]
    if missing:
        changes.append("这些新功能段原来没配，已补默认值："
                       + "、".join(sorted(missing)))
    return out, changes


def upgrade_file(path: "str | None" = None,
                 dry_run: bool = False) -> tuple:
    from pm_workbench.core.config import BASE_DIR
    target = path or os.path.join(BASE_DIR, "fields.json")
    with open(target, encoding="utf-8") as f:
        original = f.read()
    data = json.loads(original)
    new, changes = plan(data)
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
