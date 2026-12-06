# -*- coding: utf-8 -*-
# 职责：配置编辑器（方案 B 安全子集）的纯逻辑——把 fields.json 解成可编辑的
#   "值清单"，收集改动后生成新文本，校验通过才落盘（先备份），失败不动原文件。
# 对外入口：EDITABLE_FIELDS、build_model()、apply_changes()、render_text()、
#   backup_file()、save()、readonly_reason()。
# 依赖：core.parse_core（读文本）、quick_config.lint_core（落盘前校验）。
# 约束：**只改值，不改结构**。字段的 name / type、status 字段、删除字段、
#   calendar_dates 的 key/field、templates、display_mainsheet 顺序一律只读——
#   这些动了要么伤历史数据、要么破坏归档联动。新增字段是唯一放行的结构改动
#   （它是纯增量：首次启动自动 ALTER TABLE 补列，旧数据原样保留）。

import json
import os
import time

from pm_workbench.tools.quick_config import lint_core
from pm_workbench.core import parse_core

# 允许编辑的顶层标量
EDITABLE_FIELDS = ("product_name", "db_name")

# 允许编辑的开关（元组路径 -> 控件类型）
EDITABLE_SWITCHES = (
    ("ui.show_icon", "bool"),
    ("ui.default_view", "choice:aggregate,calendar,table"),
    ("ui.io.import_format", "choice:excel,csv"),
    ("ui.io.export_format", "choice:excel,csv"),
    ("ui.io.weekly_format", "choice:excel,csv"),
    ("ui.calendar.max_per_day", "int15"),
    ("ui.calendar.max_per_day_view", "int15"),
    ("favorites.enabled", "bool"),
    ("favorites.label", "text"),
    ("recycle_bin.enabled", "bool"),
    ("search.fts", "bool"),
)

# 配置里**没写**时程序实际用的默认值：界面上按这个显示，避免下拉/输入框空白
SWITCH_DEFAULTS = {
    "ui.show_icon": False,
    "ui.default_view": "aggregate",
    "ui.io.import_format": "excel",
    "ui.io.export_format": "excel",
    "ui.io.weekly_format": "excel",
    "ui.calendar.max_per_day": 1,
    "ui.calendar.max_per_day_view": 3,
    "favorites.enabled": False,
    "favorites.label": "收藏夹",
    "recycle_bin.enabled": False,
    "search.fts": True,
}

# 字段里允许改的键（label 之类）；增字段时只允许新建这些
FIELD_EDITABLE = ("label", "choices", "max_lines")
# 新增字段可选的 type（status 不开放：归档联动依赖它，全库只能有一个）
NEW_FIELD_TYPES = ("text", "int", "float", "date", "choice")

# 备份保留份数
KEEP_BACKUPS = 10


def _get(data: dict, path: str) -> object:
    node = data
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _set(data: dict, path: str, value: object) -> None:
    parts = path.split(".")
    node = data
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[parts[-1]] = value


# 为什么这一项不能改（GUI 上灰掉时给用户看的一句话）
def readonly_reason(key: str) -> str:
    if key in ("name", "type"):
        return ("改它等于变成另一列：历史数据还留在旧列里，界面上看不到。"
                "确实要改，先把数据导出来、手工改配置后重新导入。")
    if key == "status":
        return "status 字段是「显示已关闭」归档联动的依据，全库只能有一个，不提供修改。"
    return "这一项属于结构配置，请在文本编辑器里改。"


# 把配置解成 GUI 需要的模型：可编辑的标量/开关 + 字段清单 + 日历类别
def build_model(text: str, path: str = "fields.json") -> dict:
    data, pos = parse_core.load_text(text, path)
    tops = []
    for key in EDITABLE_FIELDS:
        if key in data:
            tops.append({"path": key, "label": key,
                         "value": str(data[key]),
                         "line": parse_core.line_of(pos, key)})
    switches = []
    for path_key, kind in EDITABLE_SWITCHES:
        raw_val = _get(data, path_key)
        unset = raw_val is None
        switches.append({
            "path": path_key, "kind": kind,
            "value": SWITCH_DEFAULTS.get(path_key) if unset else raw_val,
            "unset": unset,
            "line": parse_core.line_of(pos, path_key),
        })
    fields = []
    for i, f in enumerate(data.get("fields", [])):
        if not isinstance(f, dict):
            continue
        fields.append({
            "index": i,
            "name": f.get("name", ""),
            "type": f.get("type", ""),
            "label": f.get("label", ""),
            "choices": ",".join(f.get("choices", []) or []),
            "max_lines": f.get("max_lines") or 0,
            "editable": f.get("type") != "status",
            "line": parse_core.line_of(pos, f"fields[{i}].name"),
        })
    cal = []
    for i, e in enumerate(data.get("calendar_dates", []) or []):
        if not isinstance(e, dict):
            continue
        cal.append({
            "index": i,
            "key": e.get("key", ""),
            "field": e.get("field"),
            "label": e.get("label", ""),
            "color": e.get("color", ""),
            "show_calendar": e.get("show_calendar", True),
            "line": parse_core.line_of(pos, f"calendar_dates[{i}].key"),
        })
    return {"data": data, "positions": pos, "top": tops,
            "switches": switches, "fields": fields, "calendar": cal}


def _coerce(kind: str, value: object) -> object:
    if kind == "bool":
        return bool(value)
    if kind == "int15":
        n = int(str(value))
        if not 1 <= n <= 5:
            raise ValueError("只能是 1~5 的整数")
        return n
    if kind.startswith("choice:"):
        options = kind.split(":", 1)[1].split(",")
        if value not in options:
            raise ValueError(f"只能是 {'/'.join(options)} 之一")
        return value
    return "" if value is None else str(value)


# 把改动应用到 data（就地改，调用方拿返回的 data 继续用）。
# changes 形如：
#   {"top": {"product_name": "x"},
#    "switch": {"ui.show_icon": True},
#    "field": {3: {"label": "城市"}},
#    "calendar": {0: {"label": "开始", "color": "#2e7d32",
#                     "show_calendar": True}},
#    "new_fields": [{"name": "budget", "label": "预算", "type": "float"}]}
def apply_changes(data: dict, changes: dict) -> dict:
    for key, value in (changes.get("top") or {}).items():
        if key not in EDITABLE_FIELDS:
            raise ValueError(f"顶层键 {key} 不提供编辑")
        data[key] = str(value)

    kinds = dict(EDITABLE_SWITCHES)
    for key, value in (changes.get("switch") or {}).items():
        if key not in kinds:
            raise ValueError(f"开关 {key} 不提供编辑")
        _set(data, key, _coerce(kinds[key], value))

    for idx, patch in (changes.get("field") or {}).items():
        idx = int(idx)
        fields = data.get("fields") or []
        if not 0 <= idx < len(fields):
            raise ValueError(f"字段序号越界：{idx}")
        f = fields[idx]
        if f.get("type") == "status":
            raise ValueError("status 字段不提供编辑（归档联动依赖它）")
        for k, v in patch.items():
            if k not in FIELD_EDITABLE:
                raise ValueError(f"字段键 {k} 不提供编辑")
            if k == "choices":
                items = [x.strip() for x in str(v).split(",") if x.strip()]
                if items:
                    f["choices"] = items
                else:
                    f.pop("choices", None)
            elif k == "max_lines":
                # 0 / 空 = 单行（把键删掉）；>0 = 详情页限高这么多行
                n = int(str(v)) if str(v) not in ("", "None") else 0
                if n > 0:
                    f["max_lines"] = n
                else:
                    f.pop("max_lines", None)
            else:
                f[k] = str(v)

    for idx, patch in (changes.get("calendar") or {}).items():
        idx = int(idx)
        cd = data.get("calendar_dates") or []
        if not 0 <= idx < len(cd):
            raise ValueError(f"日历类别序号越界：{idx}")
        for k, v in patch.items():
            if k not in ("label", "color", "show_calendar"):
                raise ValueError(f"日历类别键 {k} 不提供编辑")
            cd[idx][k] = bool(v) if k == "show_calendar" else str(v)

    for item in changes.get("new_fields") or []:
        name = str(item.get("name", "")).strip()
        if not name:
            raise ValueError("新增字段必须有 name")
        if any(f.get("name") == name for f in data.get("fields") or []):
            raise ValueError(f"字段名重复：{name}")
        ftype = item.get("type")
        if ftype not in NEW_FIELD_TYPES:
            raise ValueError(f"新增字段的 type 只能是 {'/'.join(NEW_FIELD_TYPES)}")
        entry = {"name": name, "label": str(item.get("label") or name),
                 "type": ftype}
        choices = [x.strip() for x in str(item.get("choices", "")).split(",")
                   if x.strip()]
        if ftype == "choice":
            if not choices:
                raise ValueError("choice 类型必须给出可选值")
            entry["choices"] = choices
        data.setdefault("fields", []).append(entry)
    return data


# 写回：保持 1 空格缩进与原有键顺序，`_` 开头的注释键原样保留（它们在 data 里）
def render_text(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


# 把当前文件复制成 <path>.bak_时间戳（同一秒多次备份自动加序号），
# 并只保留最近 KEEP_BACKUPS 份——改坏了随时能翻回去
def backup_file(path: str) -> str:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    target = f"{path}.bak_{stamp}"
    seq = 2
    while os.path.exists(target):      # 同一秒内多次备份：加序号，别互相覆盖
        target = f"{path}.bak_{stamp}_{seq}"
        seq += 1
    with open(path, "rb") as src, open(target, "wb") as dst:
        dst.write(src.read())
    folder = os.path.dirname(os.path.abspath(path)) or "."
    base = os.path.basename(path) + ".bak_"
    olds = sorted(f for f in os.listdir(folder) if f.startswith(base))
    for name in olds[:-KEEP_BACKUPS] if len(olds) > KEEP_BACKUPS else []:
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass
    return target


# 落盘：先渲染 + 校验，通过才写（写前备份）。返回 (json 路径, 备份路径)
def save(path: str, data: dict) -> tuple:
    text = render_text(data)
    result = lint_core.check_text(text, path)
    if not result["ok"]:
        first = result["issues"][0]
        raise ValueError("改完之后配置不合法，已放弃保存：\n"
                         + lint_core.format_issue(first, text.splitlines()))
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    backup = backup_file(path)
    os.replace(tmp, path)
    return path, backup
