# -*- coding: utf-8 -*-
# 职责：mail 模块的结构化流水账（`logs/mail-YYYYMMDD.jsonl`）——一条一个事件，
#   记清"什么时间、哪个动作、结果如何、影响多少条、耗时多少"，供 `mail log`
#   查询与监控。
#   隐私红线：**绝不落邮件内容**。正文、主题、字段值、附件名、口令一律不写；
#   邮箱地址只留首字母 + 域名（`a***@example.com`）；Message-ID 只存哈希。
# 对外入口：record()、read()、stats()、path_for()、prune()、mask_address()、
#   hash_id()。
# 依赖：core.diag（日志目录）、标准库 json/re/hashlib。
# 约束：写盘失败一律静默（日志坏了不能连累发信）；单条字段值截断到
#   MAX_VALUE_CHARS；只保留最近 KEEP_DAYS 天。
import hashlib
import json
import os
import re
from datetime import date, datetime, timedelta
from typing import Any

import pm_workbench.core.diag as diag

KEEP_DAYS = 30
MAX_VALUE_CHARS = 120
_PREFIX = "mail-"
_SUFFIX = ".jsonl"

# 这些键就算调用方传了也不写（防止手滑把正文灌进日志）
DENY_KEYS = frozenset({
    "body", "content", "text", "subject", "fields", "field_values",
    "password", "token", "authorization", "attachment", "attachments",
    "snippet", "preview", "html", "raw",
})

_EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+)")


# 邮箱地址打码：只留首字符与域名，够辨认"是谁那台机器"，不足以还原地址
def mask_address(value: str) -> str:
    return _EMAIL_RE.sub(r"\1***\2", str(value))


# 稳定短哈希：Message-ID / 项目 id 这类标识用它落盘，避免把原值写进日志
def hash_id(value: "str | None", length: int = 12) -> str:
    if not value:
        return ""
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:length]


# 当天（或指定日期）的日志路径；日志目录不可写时返回 None
def path_for(day: "date | None" = None) -> "str | None":
    folder = diag.log_dir()
    if folder is None:
        return None
    d = day or date.today()
    return os.path.join(folder, f"{_PREFIX}{d.strftime('%Y%m%d')}{_SUFFIX}")


# 值清洗：打码 + 截断；布尔/整数原样；其它一律转字符串
def _safe_value(value: Any) -> Any:
    if isinstance(value, bool) or isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value, 3)
    text = mask_address(str(value)).replace("\n", " ").replace("\r", " ")
    text = text.strip()
    if len(text) > MAX_VALUE_CHARS:
        text = text[:MAX_VALUE_CHARS] + "…"
    return text


# 写一条事件；返回是否真的写进去了（失败静默，不抛）
def record(event: str, level: str = "INFO", **fields: Any) -> bool:
    path = path_for()
    if path is None:
        return False
    item: dict = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "level": str(level or "INFO").upper(),
        "event": str(event),
    }
    for key, value in fields.items():
        if key in DENY_KEYS or value is None or value == "":
            continue
        item[key] = _safe_value(value)
    try:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except OSError:
        return False
    return True


# 读最近 days 天的事件（新的在前）；坏行直接跳过
def read(days: int = 1, event: "str | None" = None,
         level: "str | None" = None, limit: "int | None" = None) -> list:
    out: list = []
    want_event = str(event) if event else None
    want_level = str(level).upper() if level else None
    for offset in range(max(1, int(days))):
        path = path_for(date.today() - timedelta(days=offset))
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(item, dict):
                        continue
                    if want_event and item.get("event") != want_event:
                        continue
                    if want_level and item.get("level") != want_level:
                        continue
                    out.append(item)
        except OSError:
            continue
    out.reverse()                       # 文件里是追加顺序，读出来按时间倒序
    if limit:
        return out[:int(limit)]
    return out


# 按天汇总，给 `mail log --stats` 与排障用
def stats(days: int = 7) -> dict:
    days = max(1, int(days))
    by_event: dict = {}
    by_day: list = []
    total = ok = fail = 0
    for offset in range(days):
        day = date.today() - timedelta(days=offset)
        path = path_for(day)
        d_total = d_ok = d_fail = 0
        d_events: dict = {}
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            item = json.loads(line)
                        except ValueError:
                            continue
                        if not isinstance(item, dict):
                            continue
                        d_total += 1
                        total += 1
                        ev = str(item.get("event") or "?")
                        d_events[ev] = d_events.get(ev, 0) + 1
                        by_event[ev] = by_event.get(ev, 0) + 1
                        if str(item.get("level") or "INFO").upper() in ("ERROR", "WARN"):
                            d_fail += 1
                            fail += 1
                        else:
                            d_ok += 1
                            ok += 1
            except OSError:
                pass
        by_day.append({"date": day.isoformat(), "total": d_total, "ok": d_ok,
                       "fail": d_fail, "by_event": d_events})
    return {"days": days, "total": total, "ok": ok, "fail": fail,
            "by_event": by_event, "by_day": by_day}


# 删掉超过 keep_days 的 mail-*.jsonl，返回删了几个
def prune(keep_days: int = KEEP_DAYS) -> int:
    folder = diag.log_dir()
    if folder is None:
        return 0
    cutoff = date.today() - timedelta(days=keep_days)
    removed = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for name in names:
        if not (name.startswith(_PREFIX) and name.endswith(_SUFFIX)):
            continue
        stamp = name[len(_PREFIX):-len(_SUFFIX)]
        try:
            day = datetime.strptime(stamp, "%Y%m%d").date()
        except ValueError:
            continue
        if day < cutoff:
            try:
                os.remove(os.path.join(folder, name))
                removed += 1
            except OSError:
                continue
    return removed
