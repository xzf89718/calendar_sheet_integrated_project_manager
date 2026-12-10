# -*- coding: utf-8 -*-
# split_by_key 核心：把源库按某列的取值拆成多个库文件。
#
# 规则（设计定稿）：
# - 全量分拆：进行中与已归档全部分走（归档项目只留源库会丢在退休基线）
# - 键值为空 -> "未分配.db"
# - 目标文件已存在 -> 报错拒绝（防手滑覆盖）
# - 复制语义与 db_append 完全一致（复用其 copy_projects：只新增、
# 历史全带、ID 重编），纯函数设计。

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pm_workbench.core.db import Database
from pm_workbench.tools.db_append.append_core import copy_projects


def list_keys(db: Database, key_field: str) -> list:
    rows = db.conn.execute(
        f"""SELECT DISTINCT cur.{key_field} FROM projects p
            JOIN snapshots cur ON cur.id = p.current_id
            ORDER BY cur.{key_field} IS NOT NULL, cur.{key_field}"""
    ).fetchall()
    return [r[0] for r in rows]


def preview(db: Database, key_field: str) -> dict:
    rows = db.conn.execute(
        f"""SELECT cur.{key_field}, COUNT(*) FROM projects p
            JOIN snapshots cur ON cur.id = p.current_id
            GROUP BY cur.{key_field}
            ORDER BY cur.{key_field} IS NOT NULL, cur.{key_field}"""
    ).fetchall()
    return {("" if k is None else str(k)): n for k, n in rows}


def build_filename(key: str, field_label: str, when: object = None,
                   cfg: object = None) -> str:
    from datetime import datetime
    from pm_workbench.core.config import CFG
    cfg = cfg or CFG
    parts = []
    for comp in getattr(cfg, "split_components", ["field", "key", "time"]):
        if comp == "prefix":
            v = str(getattr(cfg, "split_prefix", "") or "").strip()
        elif comp == "field":
            v = str(field_label or "")
        elif comp == "key":
            v = str(key if key else "未分配")
        elif comp == "time":
            stamp = when if hasattr(when, "strftime") else datetime.now()
            v = stamp.strftime("%Y%m%d-%H%M%S")
        else:
            v = ""
        if v:
            parts.append(v)
    name = "_".join(parts) or "split"
    for ch in '<>:"/\\|?*':
        name = name.replace(ch, "_")
    return name + ".db"


def split_by_key(db_src: Database, dest_dir: str, key_field: str,
                 safe: bool = True) -> dict[str, tuple[int, int]]:
    from pm_workbench.core.config import CFG
    os.makedirs(dest_dir, exist_ok=True)
    field_label = CFG.labels.get(key_field, key_field)
    groups: dict[str, list[str]] = {}
    for pid, key in db_src.conn.execute(
            f"""SELECT p.id, cur.{key_field} FROM projects p
                JOIN snapshots cur ON cur.id = p.current_id"""):
        groups.setdefault("" if key is None else str(key), []).append(pid)
    result = {}
    for key, pids in groups.items():
        fname = build_filename(key, field_label)
        fpath = os.path.join(dest_dir, fname)
        if safe and os.path.exists(fpath):
            raise FileExistsError(f"目标已存在，拒绝覆盖：{fpath}")
        # 先写到 .part，成功后原子改名（v6.29.0）：中途失败不会留下一个
        # 看着像成品、其实只装了一半的库
        part = fpath + ".part"
        if safe and os.path.exists(part):
            os.remove(part)
        target = Database(part)
        try:
            n_p, n_s = copy_projects(db_src, target, pids)
        except BaseException:
            target.close()
            try:
                os.remove(part)
            except OSError:          # 半成品清不掉就留着，别掩盖原始异常
                pass
            raise
        target.close()
        os.replace(part, fpath)
        result[fname] = (n_p, n_s)
    return result
