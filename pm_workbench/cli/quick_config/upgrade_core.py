# -*- coding: utf-8 -*-
# 职责：给"只有表格名/字段名"的旧配置补全其余段落——display_mainsheet、calendar_dates、
#   search、templates、status、default_sort、backup、ui、favorites/recycle_bin/analysis。
#   只加缺的，不动已有的；已有值一律原样保留。
# 对外入口：plan()（返回新配置 + 改动清单）、upgrade_file()（备份 → 校验 → 落盘）。
# 依赖：quick_config.lint_core（落盘前校验）、标准库 json。
# 约束：**补全不是改写**——已存在的键一个都不覆盖；产出必须过 lint 才写盘。
import json
import os

from pm_workbench.cli.quick_config import lint_core

DATE_TYPES = ("date",)
TEXT_TYPES = ("text", "longtext")
STATUS_TYPES = ("status",)


def _display(data: dict) -> dict:
    if "display_mainsheet" in data:
        return data
    data["display_mainsheet"] = [
        {"name": f["name"], "alias": f.get("label") or f["name"], "on": True}
        for f in data.get("fields", [])]
    return data


def _calendar(data: dict) -> dict:
    if "calendar_dates" in data:
        return data
    items = []
    for f in data.get("fields", []):
        if f.get("type") in DATE_TYPES:
            items.append({"key": f["name"], "field": f["name"],
                          "label": f.get("label") or f["name"]})
    if items:
        data["calendar_dates"] = items
    return data


def _search(data: dict) -> dict:
    sec = data.setdefault("search", {})
    if "fields" not in sec:
        sec["fields"] = [f["name"] for f in data.get("fields", [])
                         if f.get("type") in TEXT_TYPES]
    sec.setdefault("fts", True)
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
        data["templates"] = [{
            "name": "全量", "kind": "normal", "columns": "all"}]
    return data


STEPS = (_display, _calendar, _search, _status, _misc)


def plan(data: dict) -> tuple:
    before = set(data)
    out = json.loads(json.dumps(data))       # 深拷贝，不改调用方
    for step in STEPS:
        out = step(out)
    added = sorted(set(out) - before)
    return out, [f"补全：{k}" for k in added]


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
    text = json.dumps(new, ensure_ascii=False, indent=2)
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
