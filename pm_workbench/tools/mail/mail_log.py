# -*- coding: utf-8 -*-
# 职责：mail 模块的流水账（`logs/mail-YYYYMMDD.log`）——一行一条，纯文本，
#   grep 直接看。格式与 core/runlog 一致：
#       时间 级别 事件 key=value key=value ...
#   记清"什么时间、哪个动作、结果如何、多少条、耗时多少、哪个进程"。
#   只追加不覆盖：按天分文件，写不上就跳过，永远不回头改旧行。
#   隐私红线：**绝不落邮件内容**。正文、主题、字段值、附件名、口令一律不写；
#   邮箱地址只留首字母 + 域名（`a***@example.com`）；Message-ID 只存哈希。
# 对外入口：record()、read()、stats()、path_for()、prune()、mask_address()、
#   hash_id()。
# 依赖：core.diag（日志目录）、标准库 os/re/hashlib。
# 约束：写盘失败一律静默（日志坏了不能连累发信）；单值截断到 MAX_VALUE_CHARS；
#   值含空格/等号时用双引号包起来；只保留最近 KEEP_DAYS 天。
import hashlib
import os
import re
from datetime import date, datetime, timedelta
from typing import Any

import pm_workbench.core.diag as diag

KEEP_DAYS = 30
MAX_VALUE_CHARS = 120
_PREFIX = "mail-"
_SUFFIX = ".log"

# 这些键就算调用方传了也不写（防止手滑把正文灌进日志）
DENY_KEYS = frozenset({
    "body", "content", "text", "subject", "fields", "field_values",
    "password", "token", "authorization", "attachment", "attachments",
    "snippet", "preview", "html", "raw",
})

_EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+)")
_LINE_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+(\w+)\s+(\S+)\s*(.*)$")
_FIELD_RE = re.compile(r'(\w+)=("([^"]*)"|\S+)')


# 邮箱地址打码：只留首字符与域名，够辨认"哪台机器"，不足以还原地址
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


# 值清洗：打码 + 去换行 + 截断；布尔/整数原样
def _clean(value: Any) -> Any:
    if isinstance(value, bool) or isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value, 3)
    text = mask_address(str(value)).replace("\r", " ").replace("\n", " ")
    text = " ".join(text.split())
    if len(text) > MAX_VALUE_CHARS:
        text = text[:MAX_VALUE_CHARS] + "…"
    return text


# 一行渲染：值里有空格或等号就加引号，保证 grep 与肉眼都不歧义
def _render_value(value: Any) -> str:
    text = str(value)
    if text == "" or any(ch in text for ch in ' "='):
        return '"' + text.replace('"', "'") + '"'
    return text


# 写一行；返回是否真的写进去了（失败静默，不抛）
def record(event: str, level: str = "INFO", **fields: Any) -> bool:
    path = path_for()
    if path is None:
        return False
    parts = [datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             str(level or "INFO").upper(),
             str(event).replace(" ", "_")]
    for key, value in fields.items():
        if key in DENY_KEYS or value is None or value == "":
            continue
        parts.append(f"{key}={_render_value(_clean(value))}")
    parts.append(f"pid={os.getpid()}")
    try:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(" ".join(parts) + "\n")
        if os.name != "nt":                # L4：日志只给本人读
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    except OSError:
        return False
    return True


# 解析一行：时间 / 级别 / 事件 + 若干 key=value；认不出就返回 None
def _parse_line(line: str) -> "dict | None":
    m = _LINE_RE.match(line.strip())
    if not m:
        return None
    item: dict = {"ts": m.group(1), "level": m.group(2), "event": m.group(3)}
    for key, raw, quoted in _FIELD_RE.findall(m.group(4)):
        item[key] = quoted if raw.startswith('"') else raw
    return item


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
                    item = _parse_line(line)
                    if item is None:
                        continue
                    if want_event and item["event"] != want_event:
                        continue
                    if want_level and item["level"] != want_level:
                        continue
                    out.append(item)
        except OSError:
            continue
    out.reverse()                       # 文件是追加顺序，读出来按时间倒序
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
        rows = _rows_of(day)
        d_total = len(rows)
        d_fail = sum(1 for r in rows if r["level"] in ("ERROR", "WARN"))
        d_events: dict = {}
        for row in rows:
            ev = row["event"]
            d_events[ev] = d_events.get(ev, 0) + 1
            by_event[ev] = by_event.get(ev, 0) + 1
        by_day.append({"date": day.isoformat(), "total": d_total,
                       "ok": d_total - d_fail, "fail": d_fail,
                       "by_event": d_events})
        total += d_total
        fail += d_fail
        ok += d_total - d_fail
    return {"days": days, "total": total, "ok": ok, "fail": fail,
            "by_event": by_event, "by_day": by_day}


# 某一天的全部事件（按文件顺序，即发生顺序）
def _rows_of(day: date) -> list:
    path = path_for(day)
    if not path or not os.path.exists(path):
        return []
    rows: list = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                item = _parse_line(line)
                if item is not None:
                    rows.append(item)
    except OSError:
        return []
    return rows


# 删掉超过 keep_days 的 mail-*.log，返回删了几个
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
