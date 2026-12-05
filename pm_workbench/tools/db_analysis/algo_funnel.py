# -*- coding: utf-8 -*-
# 阶段漏斗（v6.13.0）：按 fields.json 的 status 顺序统计各阶段项目数、转化率、
# 平均停留天数。只读；阶段序列来自配置，不写死。
# 对外入口：run(db, args)；纯计算 stages()/dwell() 可单测。
from datetime import datetime
from typing import Any


def _cfg_statuses() -> list:
    from pm_workbench.core.config import CFG
    return [str(s) for s in (getattr(CFG, "status_options", None) or [])]


def _parse(text: Any) -> "datetime | None":
    try:
        return datetime.fromisoformat(str(text)[:19])
    except ValueError:
        return None


# 每个项目：按快照时间顺序走一遍 status 变化，记首次进入各阶段的日期
def entry_times(rows: list) -> dict:
    out: dict = {}
    for r in rows:
        r = dict(r) if not isinstance(r, dict) else r
        pid, status, at = r.get("project_id"), r.get("status"), _parse(r.get("snapshot_at"))
        if not pid or not status or at is None:
            continue
        out.setdefault(pid, {})
        out[pid].setdefault(str(status), at)
    return out


def stages(statuses: list, entries: dict, today: "datetime | None" = None,
           include_closed: bool = True) -> list:
    today = today or datetime.now()
    total = len(entries)
    out = []
    for idx, st in enumerate(statuses):
        reached = [e[st] for e in entries.values() if st in e]
        n = len(reached)
        rate = round(100.0 * n / total, 1) if total else 0.0
        dwell = 0.0
        for pid, e in entries.items():
            start = e.get(st)
            if start is None:
                continue
            nxt = None
            for later in statuses[idx + 1:]:
                if later in e and e[later] >= start:
                    nxt = e[later]
                    break
            end = nxt or today
            dwell += max(0.0, (end - start).total_seconds() / 86400)
        out.append({"status": st, "count": n, "rate": rate,
                    "avg_days": round(dwell / n, 1) if n else 0.0})
    return out


def run(db: Any, args: Any) -> int:
    statuses = getattr(args, "statuses", None) or _cfg_statuses()
    if not statuses:
        print("fields.json 里没有 status 类型的可选项，画不出漏斗")
        return 0
    rows = db.conn.execute("""
        SELECT s.project_id, s.status, s.snapshot_at
        FROM snapshots s JOIN projects p ON p.id = s.project_id
        WHERE p.status = 'open'
        ORDER BY s.project_id, s.snapshot_at""").fetchall()
    entries = entry_times(rows)
    if not entries:
        print("还没有可统计的项目")
        return 0
    seen = {st for e in entries.values() for st in e}
    extra = sorted(seen - set(statuses))          # 配置外的历史状态，附在后面
    data = stages(statuses + extra, entries)
    print(f"阶段漏斗（{len(entries)} 个项目，阶段顺序取自 fields.json）")
    for s in data:
        bar = "█" * min(30, s["count"])
        mark = "" if s["status"] in statuses else "（配置外）"
        print(f"  {s['status']:8s} {s['count']:4d}  {s['rate']:5.1f}%  "
              f"平均 {s['avg_days']:5.1f} 天  {bar}{mark}")
    return 0
