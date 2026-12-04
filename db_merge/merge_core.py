# -*- coding: utf-8 -*-
# 职责：跨库合并的纯逻辑——把 target/source 两个库比对成一份可审批的"合并计划"，
#   校验通过后按计划执行。分两阶段：plan（只读，产出中间文件）-> apply（校验后写）。
# 对外入口：MergeError、build_plan()（旧，FORMAT=1 覆盖式）、
#   build_plan_3way()（三方合并，FORMAT_V2）、render_review()、write_plan()、
#   apply_plan_3way()、load_plan()、approve_plan()、apply_plan()、
#   fields_fingerprint()、state_fingerprint()。
# 依赖：db（Database / SNAPSHOT_FIELDS）、config.CFG。
# 约束：plan 阶段绝不写库；apply 前必须校验两个库的状态指纹与动作指纹，
#   并且所有动作都要人工审批（approve 字段非 null）才执行。

import hashlib
import json
import os
import shutil
from datetime import datetime
from typing import Any

import db as _db
from config import CFG
from db_merge import judge_core as judge

FORMAT = 1              # 旧：target 权威 + 整段覆盖（v5.4.0）
FORMAT_V2 = 2           # 三方合并（v5.10.0）：快进 / 合并快照 / 回写同步


class MergeError(RuntimeError):
    """合并前置条件不满足（配置不一致、库已变动、未审批等）。"""


def fields_fingerprint(cfg: Any = None) -> str:
    conf = cfg or CFG
    pairs = sorted((f["name"], f["type"]) for f in conf.fields)
    return hashlib.sha256(repr(pairs).encode("utf-8")).hexdigest()[:16]


def _field_diff(cfg_a: Any, cfg_b: Any) -> dict:
    a = {(f["name"], f["type"]) for f in cfg_a.fields}
    b = {(f["name"], f["type"]) for f in cfg_b.fields}
    names_a = {(n, t) for n, t in a}
    names_b = {(n, t) for n, t in b}
    return {
        "only_a": sorted(f"{n}({t})" for n, t in names_a - names_b),
        "only_b": sorted(f"{n}({t})" for n, t in names_b - names_a),
    }


def state_fingerprint(db: "_db.Database") -> str:
    items = []
    for row in db.conn.execute(
            "SELECT id, current_id FROM projects ORDER BY id"):
        cnt, mx = db.conn.execute(
            "SELECT COUNT(*), MAX(snapshot_at) FROM snapshots "
            "WHERE project_id=?", (row["id"],)).fetchone()
        items.append(f"{row['id']}|{row['current_id']}|{cnt}|{mx}")
    for d in db.list_deletions():
        items.append(f"D|{d[0]}|{d[1]}")
    return hashlib.sha256("\n".join(items).encode("utf-8")).hexdigest()[:16]


def _snapshots_of(db: "_db.Database", project_id: str) -> list:
    return db.conn.execute(
        "SELECT * FROM snapshots WHERE project_id=? ORDER BY snapshot_at",
        (project_id,)).fetchall()


def _latest(db: "_db.Database", project_id: str) -> Any:
    sid = db.conn.execute(
        "SELECT current_id FROM projects WHERE id=?",
        (project_id,)).fetchone()
    if sid is None or sid["current_id"] is None:
        return None
    return db.conn.execute("SELECT * FROM snapshots WHERE id=?",
                           (sid["current_id"],)).fetchone()


def _project_row(db: "_db.Database", project_id: str) -> Any:
    return db.conn.execute("SELECT * FROM projects WHERE id=?",
                           (project_id,)).fetchone()


def _ids(db: "_db.Database") -> set:
    return {r["id"] for r in db.conn.execute("SELECT id FROM projects")}


def _deleted_ids(db: "_db.Database") -> dict:
    return {r[0]: r[1] for r in db.list_deletions()}


def _drop_stats(db: "_db.Database", project_id: str) -> tuple:
    rows = _snapshots_of(db, project_id)
    if not rows:
        return 0, ""
    return len(rows), f"{rows[0]['snapshot_at'][:10]} ~ {rows[-1]['snapshot_at'][:10]}"


def build_plan(target_db: "_db.Database", source_db: "_db.Database",
               target_path: str = "", source_path: str = "") -> dict:
    fp_t, fp_s = fields_fingerprint(CFG), fields_fingerprint(CFG)
    if fp_t != fp_s:
        raise MergeError("两个库的 fields.json 数据定义段不一致，拒绝合并")

    t_ids, s_ids = _ids(target_db), _ids(source_db)
    t_del, s_del = _deleted_ids(target_db), _deleted_ids(source_db)
    actions = []
    seq = 0

    def add(kind: str, pid: str, detail: dict,
            auto: bool = False, title: str = "") -> None:
        nonlocal seq
        seq += 1
        actions.append({
            "id": f"A{seq:02d}",
            "type": kind,
            "project": {"id": pid, "title": title},
            "detail": detail,
            "auto": auto,
            "approve": None,
        })

    for pid in sorted(s_ids - t_ids):
        if pid in s_del:
            continue                      # source 已删除、target 从来没有：无需处理
        rows = _snapshots_of(source_db, pid)
        add("import_project", pid,
            {"snapshots": len(rows),
             "range": (f"{rows[0]['snapshot_at'][:10]} ~ "
                       f"{rows[-1]['snapshot_at'][:10]}") if rows else ""},
            auto=True, title=_project_row(source_db, pid)["title"])

    for pid in sorted(t_ids & s_ids):
        title = _project_row(target_db, pid)["title"]
        if pid in t_del:
            # target 删过、source 还活：覆盖会让 source 也删掉，属删除冲突
            add("deletion_conflict", pid,
                {"side": "target_deleted",
                 "detail": f"target 于 {t_del[pid]} 删除，source 仍存活；"
                           f"批准 = 一并删除 source 里的该项目"},
                title=title)
            continue
        if pid in s_del:
            add("deletion_conflict", pid,
                {"side": "source_deleted",
                 "detail": f"source 于 {s_del[pid]} 删除，target 仍存活；"
                           f"批准 = 覆盖（撤销 source 的删除）；"
                           f"不批准 = 跳过该项目"},
                title=title)
            continue
        t_latest = _latest(target_db, pid)
        s_latest = _latest(source_db, pid)
        if s_latest is not None and (
                t_latest is None or
                s_latest["snapshot_at"] > t_latest["snapshot_at"]):
            add("append_latest_snapshot", pid,
                {"snapshot_id": s_latest["id"],
                 "snapshot_at": s_latest["snapshot_at"]},
                auto=True, title=title)
        will_drop, drop_range = _drop_stats(source_db, pid)
        add("overwrite_source_history", pid,
            {"will_drop": will_drop, "drop_range": drop_range},
            auto=True, title=title)

    for pid in sorted(t_ids - s_ids):
        if pid in t_del:
            continue                      # target 删过、source 从来没有：无需处理
        if pid in s_del:
            # source 删过、target 还存活：覆盖会让它复活，属删除冲突
            add("deletion_conflict", pid,
                {"side": "source_deleted",
                 "detail": f"source 于 {s_del[pid]} 删除，target 仍存活；"
                           f"批准 = 覆盖（撤销 source 的删除）；"
                           f"不批准 = 跳过该项目"},
                title=_project_row(target_db, pid)["title"])
            continue
        add("import_to_source", pid,
            {"snapshots": len(_snapshots_of(target_db, pid))},
            auto=True, title=_project_row(target_db, pid)["title"])

    plan = {
        "format": FORMAT,
        "tool_version": getattr(CFG, "version", "") or "5.4.0",
        "created_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
        "target": {"path": target_path, "fields_fp": fp_t},
        "source": {"path": source_path, "fields_fp": fp_s},
        "summary": _summarize(actions),
        "preconditions": {
            "target_state_fp": state_fingerprint(target_db),
            "source_state_fp": state_fingerprint(source_db),
        },
        "actions": actions,
        "actions_fp": "",
    }
    plan["actions_fp"] = actions_fingerprint(plan)
    return plan


def _summarize(actions: list) -> list:
    n_import = sum(1 for a in actions if a["type"] == "import_project")
    n_snap = sum(1 for a in actions if a["type"] == "append_latest_snapshot")
    n_to_src = sum(1 for a in actions if a["type"] == "import_to_source")
    n_conf = sum(1 for a in actions if a["type"] == "deletion_conflict")
    drop = sum(a["detail"].get("will_drop", 0) for a in actions
               if a["type"] == "overwrite_source_history")
    out = [
        f"向 target 追加 {n_import} 个项目、{n_snap} 条最新快照",
        f"向 source 补入 target 独有的 {n_to_src} 个项目",
        f"覆盖 source 的历史：将丢弃 {drop} 条快照（此前的中间进展会消失）",
    ]
    if n_conf:
        out.append(f"删除冲突 {n_conf} 条，必须逐条审批（批准/跳过）")
    out.append("所有动作都要人工审批；执行前会自动备份 source")
    return out


def actions_fingerprint(plan: dict) -> str:
    # 审批状态（approve）不参与指纹：审批不会让计划失效，但改动作内容会
    stripped = [{k: v for k, v in a.items()
                 if k not in ("approve", "resolution")}
                for a in plan["actions"]]
    payload = json.dumps({"pre": plan["preconditions"],
                          "actions": stripped},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def plan_path_for(target_path: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{target_path}.merge_plan_{stamp}.json"


def write_plan(plan: dict, path: str) -> tuple:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
        f.write("\n")
    md_path = path[:-5] + ".md" if path.endswith(".json") else path + ".md"
    with open(md_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_review(plan))
    return path, md_path


def load_plan(path: str) -> dict:
    if not os.path.exists(path):
        raise MergeError(f"计划文件不存在：{path}")
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    if plan.get("format") not in (FORMAT, FORMAT_V2):
        raise MergeError(f"计划文件格式不支持：{plan.get('format')}")
    return plan


def render_review(plan: dict) -> str:
    if plan.get("format") == FORMAT_V2:
        return _render_review_v2(plan)
    lines = [
        "# 合并计划（请审批后执行）",
        "",
        f"- 生成时间：{plan['created_at']}",
        f"- target（权威）：`{plan['target']['path']}`",
        f"- source（将被覆盖）：`{plan['source']['path']}`",
        "",
        "> **合并规则**：target 的最新快照若更新，会先写入 target 一条；"
        "随后 target 的整段历史覆盖 source。",
        "> **source 独有的历史会被丢弃，source 里的删除也会被撤销**——"
        "forking 可以合并，但会丢失历史，谨慎使用。",
        "> 执行前会自动备份 source。",
        "",
        "## 摘要",
        "",
    ]
    lines += [f"- {s}" for s in plan["summary"]]
    lines += ["", "## 动作清单", "",
              "| 动作 | 类型 | 项目 | 说明 | 审批 |",
              "|---|---|---|---|---|"]
    for a in plan["actions"]:
        d = a["detail"]
        if a["type"] == "import_project":
            desc = f"并入 {d['snapshots']} 条快照（{d['range']}）"
        elif a["type"] == "append_latest_snapshot":
            desc = f"追加 source 的最新快照（{d['snapshot_at']}）"
        elif a["type"] == "overwrite_source_history":
            desc = f"覆盖 source：丢弃 {d['will_drop']} 条（{d['drop_range']}）"
        elif a["type"] == "import_to_source":
            desc = f"补入 source：{d['snapshots']} 条快照"
        elif a["type"] == "deletion_conflict":
            desc = d["detail"]
        else:
            desc = json.dumps(d, ensure_ascii=False)
        mark = ("未审" if a["approve"] is None
                else ("同意" if a["approve"] else "跳过"))
        lines.append(f"| {a['id']} | {a['type']} | {a['project']['title']} "
                     f"| {desc} | {mark} |")
    lines += ["", "## 怎么审批", "",
              "```bash",
              f"python -m db_merge approve {plan['target']['path']}.merge_plan_*.json --all",
              f"python -m db_merge approve <plan.json> --skip DEL-01,DEL-02",
              f"python -m db_merge apply <plan.json>",
              "```", "",
              f"（动作指纹：`{plan['actions_fp']}`；两份库的状态指纹已记录，"
              "若生成计划后库有变动，apply 会拒绝执行。）", ""]
    return "\n".join(lines)


def approve_plan(plan: dict, all_ok: bool = False, only: list | None = None,
                 skip: list | None = None) -> dict:
    only_ids: set = set(only or [])
    skip_ids: set = set(skip or [])
    if all_ok and (only_ids or skip_ids):
        raise MergeError("--all 不能与 --only/--skip 同时使用")
    ids = {a["id"] for a in plan["actions"]}
    unknown = (only_ids | skip_ids) - ids
    if unknown:
        raise MergeError(f"动作 id 不存在：{'、'.join(sorted(unknown))}")
    for a in plan["actions"]:
        if all_ok:
            a["approve"] = True
        elif only_ids:
            a["approve"] = a["id"] in only_ids
        else:
            a["approve"] = False if a["id"] in skip_ids else a["approve"]
    return plan


def save_plan(plan: dict, path: str) -> None:
    write_plan(plan, path)


def _backup(path: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = f"{path}.backup_{stamp}.db"
    try:
        shutil.copy2(path, target)
    except OSError as e:
        raise MergeError(f"备份失败，已中止合并：{e}") from e
    if os.path.getsize(target) != os.path.getsize(path):
        raise MergeError(f"备份大小不一致，已中止合并：{target}")
    return target


def _check_preconditions(plan: dict, target_db: "_db.Database",
                         source_db: "_db.Database") -> None:
    if actions_fingerprint(plan) != plan["actions_fp"]:
        raise MergeError("计划文件的动作内容被改动过（指纹不符），请重新生成计划")
    if state_fingerprint(target_db) != plan["preconditions"]["target_state_fp"]:
        raise MergeError("生成计划后 target 库已变动，请重新生成计划")
    if state_fingerprint(source_db) != plan["preconditions"]["source_state_fp"]:
        raise MergeError("生成计划后 source 库已变动，请重新生成计划")
    pending = [a["id"] for a in plan["actions"] if a["approve"] is None]
    if pending:
        raise MergeError(f"还有动作未审批：{'、'.join(pending)}"
                         f"（用 approve 命令审批后再执行）")


def _copy_snapshot(dst_db: "_db.Database", row: Any,
                   src_db: "_db.Database | None" = None) -> None:
    cols = ["id", "project_id", "snapshot_at", "parent_id", "changed_by",
            "change_summary"] + _db.SNAPSHOT_FIELDS
    sql = (f"INSERT OR IGNORE INTO snapshots({','.join(cols)}) "
           f"VALUES ({','.join('?' * len(cols))})")
    dst_db.conn.execute(sql, [row[c] for c in cols])
    # 合并快照有两个父，父指针表要照抄；单父时就是 [parent_id]
    parents = src_db.parents_of(row["id"]) if src_db is not None \
        else [row["parent_id"]]
    _db.record_parents(dst_db.conn, row["id"], parents)


# 只把某个项目的快照搬过去（不动项目行、不动 current），返回搬了几条
def _copy_snapshots_only(dst_db: "_db.Database", src_db: "_db.Database",
                         pid: str) -> int:
    rows = _snapshots_of(src_db, pid)
    for row in rows:
        _copy_snapshot(dst_db, row, src_db)
    return len(rows)


# 让 dst 里该项目的"快照集合 + 项目行"与 src 完全一致（多了补、少了不动）。
# 合并/快进/并入之后都调它，这样两边任何读路径下表现一致。
def _align_project(dst_db: "_db.Database", src_db: "_db.Database",
                   pid: str) -> None:
    prow = _project_row(src_db, pid)
    if prow is None:
        return
    cur = dst_db.conn.execute("SELECT 1 FROM projects WHERE id=?",
                              (pid,)).fetchone()
    if cur is None:
        dst_db.conn.execute(
            "INSERT INTO projects(id, title, status, current_id, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (pid, prow["title"], prow["status"], prow["current_id"],
             prow["created_at"]))
    else:
        dst_db.conn.execute(
            "UPDATE projects SET title=?, status=?, current_id=? WHERE id=?",
            (prow["title"], prow["status"], prow["current_id"], pid))
    _copy_snapshots_only(dst_db, src_db, pid)


def _clear_tombstone(db: "_db.Database", pid: str) -> None:
    if db._table_exists("deletions"):
        db.conn.execute("DELETE FROM deletions WHERE project_id=?", (pid,))


# 该项目在本库收藏夹里的位置（(collection_id, position) 列表）。
# 收藏夹是"这台机器上标了重点"的本地状态，**不跨库搬**；但库内的项目行被
# 删了重建时必须保住——否则合并一次就把用户标的重点清空了。
def _fav_items(db: "_db.Database", pid: str) -> list:
    if not db._table_exists("collection_items"):
        return []
    return [tuple(r) for r in db.conn.execute(
        "SELECT collection_id, position FROM collection_items "
        "WHERE project_id=?", (pid,))]


def _restore_fav_items(db: "_db.Database", pid: str, items: list) -> None:
    if not items or not db._table_exists("collection_items"):
        return
    for cid, pos in items:
        db.conn.execute(
            "INSERT OR IGNORE INTO collection_items(collection_id, project_id,"
            " position) VALUES (?, ?, ?)", (cid, pid, pos))


# 用 src 的整段历史覆盖 dst 里该项目，连项目行一起重写。
#
# 会重写项目行是因为 dst 里可能已经"没有"这个项目了（删除 + 回收站关时行被
# 物理删掉），只 UPDATE 的话一行都改不到。快照按 src 的父链原样复制，id 与
# parent_id 都不变（同一个项目 id，同一条链）。
def _overwrite_history(dst_db: "_db.Database", src_db: "_db.Database",
                       pid: str) -> None:
    prow = _project_row(src_db, pid)
    kept = _fav_items(dst_db, pid)      # collection_items 有 ON DELETE CASCADE
    _db.forget_parents(dst_db.conn, pid)
    dst_db.conn.execute("DELETE FROM snapshots WHERE project_id=?", (pid,))
    dst_db.conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    dst_db.conn.execute(
        "INSERT INTO projects(id, title, status, current_id, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (pid, prow["title"], prow["status"], prow["current_id"],
         prow["created_at"]))
    for snap in _snapshots_of(src_db, pid):
        _copy_snapshot(dst_db, snap)
    _restore_fav_items(dst_db, pid, kept)


# 复活 source 里被删掉的项目：清回收站副本 + 用 target 历史覆盖 + 清墓碑。
#
# 回收站里的副本必须先清掉——删除在开回收站时是"搬进回收站"，不清的话同一个
# 项目会同时活在主表与回收站里，回收站界面会看到重复，恢复时还会打架。
def _revive_from_target(source_db: "_db.Database",
                        target_db: "_db.Database", pid: str) -> None:
    with source_db.conn:             # 调用方可能处在 target 的事务里，这里自己提交
        kept = []
        if source_db._table_exists("recycled_collection_items"):
            kept = [tuple(r) for r in source_db.conn.execute(
                "SELECT collection_id, position FROM "
                "recycled_collection_items WHERE project_id=?", (pid,))]
        if source_db._table_exists("recycled_projects"):
            source_db.conn.execute(
                "DELETE FROM recycled_snapshots WHERE project_id=?", (pid,))
            source_db.conn.execute(
                "DELETE FROM recycled_collection_items WHERE project_id=?",
                (pid,))
            source_db.conn.execute(
                "DELETE FROM recycled_projects WHERE id=?", (pid,))
        _overwrite_history(source_db, target_db, pid)
        # 复活 = 撤销删除，回收站里那份收藏夹索引要搬回主表（同库，collection id 有效）
        _restore_fav_items(source_db, pid, kept)
        if source_db._table_exists("deletions"):
            source_db.conn.execute("DELETE FROM deletions WHERE project_id=?",
                                   (pid,))


# 把两边回收站里该项目副本"并成一份"：谁有谁没有的快照都补上。
#
# 场景：A 删了这个项目、B 后来还记了两条跟进。批准删除后两边都删了它，
# 但 A 的回收站只有删除时刻那几条、B 的有更新的一条——若不合并，用户在哪台
# 机器上清空回收站，另一台独有的那几条就永久没了。收藏夹索引**不并**：
# collection id 是每台机器自己的，跨库搬过去会对不上。
def _sync_recycled_snapshots(db1: "_db.Database", db2: "_db.Database",
                             pid: str) -> None:
    cols = ["id", "project_id", "snapshot_at", "parent_id", "changed_by",
            "change_summary", "recycled_at"] + _db.SNAPSHOT_FIELDS
    sql = (f"INSERT OR IGNORE INTO recycled_snapshots({','.join(cols)}) "
           f"VALUES ({','.join('?' * len(cols))})")
    for src, dst in ((db1, db2), (db2, db1)):
        if not src._table_exists("recycled_projects") \
                or not dst._table_exists("recycled_projects"):
            continue                      # 有一侧没开回收站：那份已物理删除
        prow = src.conn.execute(
            "SELECT * FROM recycled_projects WHERE id=?", (pid,)).fetchone()
        if prow is None:
            continue
        dst.conn.execute(
            "INSERT OR IGNORE INTO recycled_projects(id, title, status, "
            "current_id, created_at, recycled_at) VALUES (?, ?, ?, ?, ?, ?)",
            (prow["id"], prow["title"], prow["status"], prow["current_id"],
             prow["created_at"], prow["recycled_at"]))
        for row in src.conn.execute(
                "SELECT * FROM recycled_snapshots WHERE project_id=?", (pid,)):
            dst.conn.execute(sql, [row[c] for c in cols])


# ==================== 三方合并（FORMAT_V2，v5.10.0） ====================
#
# 计划里只有两类动作：
#   自动  —— 快进、干净三方合并、并入独有项目；apply 直接执行，不需要 approve
#   冲突  —— 删除冲突、字段冲突、无共同祖先；必须逐条裁决
# 人审的落点是"md 过一遍 + 一次全局确认 + 冲突逐条"，不是每条都点。

# 动作类型 → 给用户看的中文名（GUI/终端都用它，别让人读 fast_forward_source）
ACTION_LABELS = {
    "import_project": "并入新项目",
    "import_to_source": "补进 source",
    "fast_forward_source": "source 快进",
    "fast_forward_target": "target 快进",
    "merge_project": "生成合并快照",
    "unrelated_project": "两边历史不相干",
    "deletion_conflict": "删除冲突",
    "field_conflict": "字段冲突",
}

# 动作 id 的前缀：一眼看出是哪类动作，后面跟两位序号。
# 老计划文件里的 A01 照样能用（裁决只按 id 字符串匹配），不需要迁移。
ACTION_PREFIX = {
    "import_project": "IMP",
    "import_to_source": "SRC",
    "fast_forward_source": "FFS",
    "fast_forward_target": "FFT",
    "merge_project": "MRG",
    "unrelated_project": "UNR",
    "deletion_conflict": "DEL",
    "field_conflict": "FLD",
}

# 需要人裁决的动作类型
CONFLICT_TYPES = ("deletion_conflict", "field_conflict", "unrelated_project")


def _head(db: "_db.Database", pid: str) -> "str | None":
    row = db.get_current(pid)
    return row["id"] if row else None


# a 比 b 多出来的快照条数（两边同源时 = 一方领先的步数）
def _count_ahead(db_a: "_db.Database", db_b: "_db.Database", pid: str) -> int:
    head_a, head_b = _head(db_a, pid), _head(db_b, pid)
    if not head_a:
        return 0
    n_a = len(judge.ancestors(db_a, head_a))
    n_b = len(judge.ancestors(db_b, head_b)) if head_b else 0
    return max(0, n_a - n_b)


def build_plan_3way(target_db: "_db.Database", source_db: "_db.Database",
                    target_path: str = "", source_path: str = "") -> dict:
    fp_t, fp_s = fields_fingerprint(CFG), fields_fingerprint(CFG)
    if fp_t != fp_s:
        raise MergeError("两个库的 fields.json 数据定义段不一致，拒绝合并")

    t_ids, s_ids = _ids(target_db), _ids(source_db)
    t_del, s_del = _deleted_ids(target_db), _deleted_ids(source_db)
    names = list(_db.SNAPSHOT_FIELDS)
    actions: list = []
    seq = 0

    counts: dict = {}

    def add(kind: str, pid: str, detail: dict, title: str,
            auto: bool, **extra: object) -> str:
        nonlocal seq
        seq += 1
        counts[kind] = counts.get(kind, 0) + 1
        aid = f"{ACTION_PREFIX.get(kind, 'ACT')}-{counts[kind]:02d}"
        item: dict = {"id": aid, "type": kind,
                      "project": {"id": pid, "title": title},
                      "detail": detail, "auto": auto}
        item.update(extra)
        actions.append(item)
        return aid

    def title_of(db: "_db.Database", pid: str) -> str:
        row = _project_row(db, pid)
        return row["title"] if row else "(已删除)"

    for pid in sorted(t_ids | s_ids):
        in_t, in_s = pid in t_ids, pid in s_ids
        title = title_of(target_db, pid) if in_t else title_of(source_db, pid)

        # ---- 删除优先：删除一律算冲突，两个方向都要人点头 ----
        # 注意：墓碑在、项目行就不在了，所以判据只看墓碑 + 另一侧是否还有
        if pid in t_del:
            if in_s:                     # target 删了、source 还活着
                add("deletion_conflict", pid,
                    {"side": "target_deleted", "deleted_at": t_del[pid],
                     "detail": f"target 于 {t_del[pid]} 删除了这个项目；"
                               f"批准 = 一并删掉 source 里的它"},
                    title, auto=False, approve=None)
            continue                     # 两边都没了：无事可做
        if pid in s_del:
            if in_t:                     # source 删了、target 还活着
                add("deletion_conflict", pid,
                    {"side": "source_deleted", "deleted_at": s_del[pid],
                     "detail": f"source 于 {s_del[pid]} 删除了这个项目；"
                               f"批准 = 用 target 的历史把它复活"},
                    title, auto=False, approve=None)
            continue

        # ---- 只有一边有：并入另一方 ----
        if in_s and not in_t:
            rows = _snapshots_of(source_db, pid)
            add("import_project", pid,
                {"snapshots": len(rows),
                 "range": _date_range(rows)},
                title, auto=True)
            continue
        if in_t and not in_s:
            rows = _snapshots_of(target_db, pid)
            add("import_to_source", pid,
                {"snapshots": len(rows),
                 "range": _date_range(rows)},
                title, auto=True)
            continue

        # ---- 两边都有：先判关系 ----
        kind = judge.classify(target_db, source_db, pid)
        if kind == judge.SAME:
            continue
        if kind == judge.FF_TO_SOURCE:
            add("fast_forward_source", pid,
                {"added": _count_ahead(target_db, source_db, pid)},
                title, auto=True)
            continue
        if kind == judge.FF_TO_TARGET:
            add("fast_forward_target", pid,
                {"added": _count_ahead(source_db, target_db, pid)},
                title, auto=True)
            continue
        if kind == judge.UNRELATED:
            add("unrelated_project", pid,
                {"detail": "两边的快照链没有共同祖先（同一个项目 id 却是两棵"
                           "不同的树）；批准 = 把 source 的历史并进 target"
                           "（可能出现重复的跟进）"},
                title, auto=False, approve=None)
            continue

        # ---- 分叉：三方合并 + 逐字段冲突 ----
        head_t, head_s = _head(target_db, pid), _head(source_db, pid)
        if head_t is None or head_s is None:      # classify 已排除，这里收窄类型
            continue
        base = judge.common_ancestor(target_db, head_t, source_db, head_s)
        if base is None:
            continue
        fields = judge.three_way(
            judge.effective_values(target_db, base, names),
            judge.effective_values(target_db, head_t, names),
            judge.effective_values(source_db, head_s, names), names)
        n_from_source = len(judge.ancestors(source_db, head_s)) \
            - len(judge.ancestors(source_db, base))
        mid = add("merge_project", pid,
                  {"base": base, "target_head": head_t,
                   "source_head": head_s,
                   "new_from_source": n_from_source,
                   "fields": fields},
                  title, auto=True)
        for f in fields:
            if f["decision"] == judge.CONFLICT:
                add("field_conflict", pid, dict(f), title,
                    auto=False, resolution=None, of=mid)

    plan = {
        "format": FORMAT_V2,
        "tool_version": getattr(CFG, "version", "") or "5.10.0",
        "created_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
        "target": {"path": target_path, "fields_fp": fp_t},
        "source": {"path": source_path, "fields_fp": fp_s},
        "summary": _summarize_v2(actions),
        "preconditions": {
            "target_state_fp": state_fingerprint(target_db),
            "source_state_fp": state_fingerprint(source_db),
        },
        "actions": actions,
        "actions_fp": "",
    }
    plan["actions_fp"] = actions_fingerprint(plan)
    return plan


def _date_range(rows: list) -> str:
    if not rows:
        return ""
    return f"{rows[0]['snapshot_at'][:10]} ~ {rows[-1]['snapshot_at'][:10]}"


def _summarize_v2(actions: list) -> list:
    kinds = [a["type"] for a in actions]
    out = []
    if kinds.count("import_project"):
        out.append(f"向 target 并入 {kinds.count('import_project')} 个 source "
                   f"独有的项目")
    if kinds.count("import_to_source"):
        out.append(f"向 source 补入 {kinds.count('import_to_source')} 个 target "
                   f"独有的项目")
    if kinds.count("fast_forward_source"):
        out.append(f"{kinds.count('fast_forward_source')} 个项目 source 落后，"
                   f"直接快进（不产生合并快照）")
    if kinds.count("fast_forward_target"):
        out.append(f"{kinds.count('fast_forward_target')} 个项目 target 落后，"
                   f"直接快进")
    if kinds.count("merge_project"):
        out.append(f"{kinds.count('merge_project')} 个项目两边都改过，将生成"
                   f"合并快照（各带两个父）")
    if kinds.count("field_conflict"):
        out.append(f"其中 {kinds.count('field_conflict')} 个字段两边改得不一样，"
                   f"需要逐字段裁决")
    if kinds.count("deletion_conflict"):
        out.append(f"{kinds.count('deletion_conflict')} 个删除动作需要裁决"
                   f"（删除一律算冲突）")
    if kinds.count("unrelated_project"):
        out.append(f"{kinds.count('unrelated_project')} 个项目两边历史不相干，"
                   f"需要裁决")
    out.append(f"合计 {len(actions)} 个动作；执行前自动备份两个库")
    return out


def _describe_v2(a: dict) -> str:
    d = a["detail"]
    k = a["type"]
    if k == "import_project":
        return f"并入 {d['snapshots']} 条快照（{d['range']}）"
    if k == "import_to_source":
        return f"补入 source：{d['snapshots']} 条快照（{d['range']}）"
    if k == "fast_forward_source":
        return f"source 快进 {d['added']} 条到 target 当前位置"
    if k == "fast_forward_target":
        return f"target 快进 {d['added']} 条到 source 当前位置"
    if k == "merge_project":
        return (f"生成合并快照：base {d['base'][:8]}，"
                f"从 source 带入 {d['new_from_source']} 条历史")
    if k == "field_conflict":
        return (f"{d['field']}：base={d['base']} / "
                f"target={d['target']} / source={d['source']}")
    return str(d.get("detail", d))


def _render_review_v2(plan: dict) -> str:
    auto = [a for a in plan["actions"] if a["auto"]]
    need = [a for a in plan["actions"] if not a["auto"]]
    lines = [
        "# 合并计划（三方合并，请审阅）",
        "",
        f"- 生成时间：{plan['created_at']}",
        f"- target（主库）：`{plan['target']['path']}`",
        f"- source（被合并进来）：`{plan['source']['path']}`",
        "",
        "> **合并规则**：先按快照的父子关系判断——一边落后就快进；两边都改过就"
        "生成**合并快照**（两个父：target 原 HEAD + source 原 HEAD），随后两个库"
        "同步成一致。",
        "> **历史不会丢**：source 独有的进展作为合并快照的第二父保留下来。",
        "> **删除一律算冲突**，必须逐条裁决；执行前自动备份两个库。",
        "> 动作编号 = 类型前缀 + 序号：`DEL` 删除冲突、`FLD` 字段冲突、"
        "`MRG` 生成合并快照、`FFS`/`FFT` 快进、`IMP`/`SRC` 并入、"
        "`UNR` 历史不相干。",
        "",
        "## 摘要",
        "",
    ]
    lines += [f"- {s}" for s in plan["summary"]]

    lines += ["", "## 自动执行（不需要裁决）", ""]
    if auto:
        lines += ["| 动作 | 类型 | 项目 | 说明 |", "|---|---|---|---|"]
        for a in auto:
            label = ACTION_LABELS.get(a["type"], a["type"])
            lines.append(f"| {a['id']} | {label} | "
                         f"{a['project']['title']} | {_describe_v2(a)} |")
    else:
        lines.append("（无）")

    lines += ["", "## 需要你裁决", ""]
    if not need:
        lines.append("（无冲突，确认后即可执行）")
    else:
        other = [a for a in need if a["type"] != "field_conflict"]
        field_conf = [a for a in need if a["type"] == "field_conflict"]
        if other:
            lines += ["| 动作 | 类型 | 项目 | 说明 | 裁决 |",
                      "|---|---|---|---|---|"]
            for a in other:
                mark = ("未裁决" if a.get("approve") is None
                        else ("同意" if a["approve"] else "跳过"))
                label = ACTION_LABELS.get(a["type"], a["type"])
                lines.append(f"| {a['id']} | {label} | "
                             f"{a['project']['title']} | {_describe_v2(a)} "
                             f"| {mark} |")
            lines.append("")
        if field_conf:
            lines += ["### 字段冲突（逐字段裁决）", "",
                      "| 动作 | 项目 | 字段 | base | target | source | 裁决 |",
                      "|---|---|---|---|---|---|---|"]
            for a in field_conf:
                d = a["detail"]
                res = a.get("resolution")
                mark = "未裁决" if res is None else str(res)
                lines.append(
                    f"| {a['id']} | {a['project']['title']} | {d['field']} "
                    f"| {d['base']} | {d['target']} | {d['source']} | {mark} |")

    lines += ["", "## 怎么裁决", "",
              "```bash",
              "# 删除 / 不相干项目：同意或跳过",
              "python -m db_merge approve <plan.json> --only DEL-01",
              "python -m db_merge approve <plan.json> --skip DEL-02",
              "",
              "# 字段冲突：取 target / 取 source / 手工填第三值",
              "python -m db_merge approve <plan.json> --take-target FLD-01",
              "python -m db_merge approve <plan.json> --take-source FLD-02",
              "python -m db_merge approve <plan.json> --set FLD-03=135",
              "```", "",
              f"（动作指纹：`{plan['actions_fp']}`；两个库的状态指纹已记录，"
              "生成计划后库有变动，apply 会拒绝执行。）", ""]
    return "\n".join(lines)


# ---------------- FORMAT_V2 的执行层（v5.11.0） ----------------

# 一条冲突是否已裁决：字段冲突看 resolution，其余看 approve
def _decided(action: dict) -> bool:
    if action["type"] == "field_conflict":
        return action.get("resolution") is not None
    return action.get("approve") is not None


# 把裁决值按字段类型转成真正入库的值（"135" -> 135.0 之类），不合法就报错。
# 手填的值走的是与录入完全相同的校验器，口径不会漂。
def _coerce(field: str, raw: object) -> object:
    value, err = _db.validate_field_input(field, str(raw))
    if err:
        raise MergeError(f"字段 {field} 的裁决值不合法：{err}")
    return value


def _check_plan_3way(plan: dict, target_db: "_db.Database",
                     source_db: "_db.Database") -> None:
    if plan.get("format") != FORMAT_V2:
        raise MergeError(f"计划文件不是三方合并格式：{plan.get('format')}")
    if actions_fingerprint(plan) != plan["actions_fp"]:
        raise MergeError("计划文件的动作内容被改动过（指纹不符），请重新生成计划")
    if state_fingerprint(target_db) != plan["preconditions"]["target_state_fp"]:
        raise MergeError("生成计划后 target 库已变动，请重新生成计划")
    if state_fingerprint(source_db) != plan["preconditions"]["source_state_fp"]:
        raise MergeError("生成计划后 source 库已变动，请重新生成计划")
    pending = [a["id"] for a in plan["actions"]
               if not a["auto"] and not _decided(a)]
    if pending:
        raise MergeError(f"还有冲突未裁决：{'、'.join(pending)}"
                         f"（用 --only/--skip/--take-target/--take-source/"
                         f"--set 裁决后再执行）")
    for a in plan["actions"]:
        if a["type"] != "field_conflict":
            continue
        res = a["resolution"]
        if res in ("target", "source"):
            continue
        _coerce(a["detail"]["field"], res)      # 只校验，真正取值在 _merge_values


# 按 base/target/source 三方结果 + 人工裁决，算出合并快照的字段值
def _merged_values(plan: dict, action: dict) -> dict:
    pid_res = {a["detail"]["field"]: a["resolution"]
               for a in plan["actions"]
               if a["type"] == "field_conflict" and a.get("of") == action["id"]}
    values: dict = {}
    for f in action["detail"]["fields"]:
        name, decision = f["field"], f["decision"]
        if decision == judge.TAKE_TARGET or decision == judge.FIELD_SAME:
            values[name] = f["target"]
        elif decision == judge.TAKE_SOURCE:
            values[name] = f["source"]
        else:                            # 冲突：只能来自人工裁决
            res = pid_res.get(name)
            if res == "target":
                values[name] = f["target"]
            elif res == "source":
                values[name] = f["source"]
            else:
                values[name] = _coerce(name, res)
    return values


# 分叉项目：把 source 的新历史搬进 target -> 写合并快照（两个父）-> 回写同步 source
def _do_merge(plan: dict, action: dict, target_db: "_db.Database",
              source_db: "_db.Database") -> str:
    pid = action["project"]["id"]
    detail = action["detail"]
    _copy_snapshots_only(target_db, source_db, pid)   # 第二父要在 target 里查得到
    values = _merged_values(plan, action)
    n_target = sum(1 for f in detail["fields"]
                   if f["decision"] in (judge.TAKE_TARGET, judge.FIELD_SAME))
    n_source = sum(1 for f in detail["fields"]
                   if f["decision"] == judge.TAKE_SOURCE)
    n_human = sum(1 for f in detail["fields"]
                  if f["decision"] == judge.CONFLICT)
    summary = (f"合并：base {detail['base'][:8]}；"
               f"取 target {n_target} 个字段、取 source {n_source} 个字段、"
               f"人工裁决 {n_human} 个字段")
    sid = target_db.add_snapshot(pid, changed_by="合并",
                                 change_summary=summary, **values)
    with target_db.conn:            # add_snapshot 自己提交过，这里再补第二父
        _db.record_parents(target_db.conn, sid,
                           [detail["target_head"], detail["source_head"]])
    _align_project(source_db, target_db, pid)     # 回写：source 对齐 target
    _clear_tombstone(source_db, pid)
    return sid


def apply_plan_3way(plan: dict, target_db: "_db.Database",
                    source_db: "_db.Database") -> dict:
    _check_plan_3way(plan, target_db, source_db)
    t_path = plan["target"]["path"]
    s_path = plan["source"]["path"]
    backup_t = _backup(t_path)
    backup_s = _backup(s_path)

    done, skipped = [], []
    with target_db.conn:
        for a in plan["actions"]:
            pid = a["project"]["id"]
            kind = a["type"]
            if not a["auto"]:
                if not _decided(a):
                    skipped.append(a["id"])      # 还没裁决
                    continue
                if kind != "field_conflict" and not a.get("approve"):
                    skipped.append(a["id"])      # 明确不同意
                    continue
            if kind == "field_conflict":
                done.append(a["id"])             # 由所属的 merge_project 落值
                continue
            if kind == "import_project":
                _align_project(target_db, source_db, pid)
                _clear_tombstone(target_db, pid)
            elif kind == "fast_forward_target":
                _align_project(target_db, source_db, pid)
                _clear_tombstone(target_db, pid)
            elif kind == "merge_project":
                _do_merge(plan, a, target_db, source_db)
            elif kind == "deletion_conflict":
                if a["detail"]["side"] == "target_deleted":
                    source_db.delete_project(
                        pid, reason="合并：target 侧已删除")
                    _sync_recycled_snapshots(target_db, source_db, pid)
                    _sync_recycled_snapshots(target_db, source_db, pid)
                else:
                    _revive_from_target(source_db, target_db, pid)
            elif kind == "unrelated_project":
                # 没有共同祖先：字段以 target 为准，source 的历史留作第二父
                _copy_snapshots_only(target_db, source_db, pid)
                head_t = _project_row(target_db, pid)["current_id"]
                head_s = _project_row(source_db, pid)["current_id"]
                names = list(_db.SNAPSHOT_FIELDS)
                values = judge.effective_values(target_db, head_t, names)
                sid = target_db.add_snapshot(
                    pid, changed_by="合并",
                    change_summary="合并：两边历史不相干，字段以 target 为准",
                    **values)
                with target_db.conn:
                    _db.record_parents(target_db.conn, sid, [head_t, head_s])
                _align_project(source_db, target_db, pid)
            done.append(a["id"])

    with source_db.conn:
        for a in plan["actions"]:
            if not a["auto"] and not a.get("approve"):
                continue
            pid = a["project"]["id"]
            if a["type"] == "import_to_source":
                _align_project(source_db, target_db, pid)
                _clear_tombstone(source_db, pid)
            elif a["type"] == "fast_forward_source":
                _align_project(source_db, target_db, pid)
                _clear_tombstone(source_db, pid)

    # 最后把 source 侧的事务提交掉（上面 with 块已提交，这里只兜底）
    source_db.conn.commit()
    return {
        "applied_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
        "done": done,
        "skipped": skipped,
        "backup_target": backup_t,
        "backup_source": backup_s,
    }


# ---------------- FORMAT_V2 的裁决层（v5.12.0） ----------------

# 合并快照里的字段取值三种合法形态："target" / "source" / 字面值
RESOLUTIONS = ("target", "source")


def _split(ids: "list | None") -> list:
    out: list = []
    for item in ids or []:
        out.extend(x for x in str(item).split(",") if x)
    return out


# 把 ids 里不属于该类型的动作挑出来报错，其余原样返回
def _touch(plan: dict, ids: list, tag: str) -> list:
    by_id = {a["id"]: a for a in plan["actions"]}
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        raise MergeError(f"动作 id 不存在：{'、'.join(sorted(unknown))}")
    wrong = [i for i in ids
             if by_id[i]["auto"] or by_id[i]["type"] != tag]
    if wrong:
        raise MergeError(f"这些动作不能用该参数处理：{'、'.join(wrong)}"
                         f"（{tag} 只对应 {tag} 类型的动作）")
    return ids


# 写裁决结果：自动动作不接受裁决；字段冲突只能取 target / 取 source / 手填
def approve_plan_3way(plan: dict, all_ok: bool = False,
                      only: "list | None" = None,
                      skip: "list | None" = None,
                      take_target: "list | None" = None,
                      take_source: "list | None" = None,
                      sets: "list | None" = None) -> dict:
    if plan.get("format") != FORMAT_V2:
        raise MergeError(f"计划文件不是三方合并格式：{plan.get('format')}")
    only_l, skip_l = _split(only), _split(skip)
    tt_l, ts_l = _split(take_target), _split(take_source)
    set_l = list(sets or [])
    others = only_l + skip_l + tt_l + ts_l + set_l
    if all_ok and others:
        raise MergeError("--all 不能与其它裁决参数同时使用")

    by_id = {a["id"]: a for a in plan["actions"]}
    for aid in only_l + skip_l:
        act = by_id.get(aid)
        if act is None:
            raise MergeError(f"动作 id 不存在：{aid}")
        if act["auto"]:
            raise MergeError(f"{aid} 是自动动作，不需要裁决")
        if act["type"] == "field_conflict":
            raise MergeError(f"{aid} 是字段冲突，请用 --take-target / "
                             f"--take-source / --set 裁决")

    _touch(plan, tt_l, "field_conflict")
    _touch(plan, ts_l, "field_conflict")
    parsed_sets = []
    for item in set_l:
        if "=" not in str(item):
            raise MergeError(f"--set 的写法是 <动作id>=<值>：{item}")
        aid, _, raw = str(item).partition("=")
        parsed_sets.append((aid, raw))
    _touch(plan, [a for a, _v in parsed_sets], "field_conflict")

    for act in plan["actions"]:
        if act["auto"]:
            continue
        if all_ok:
            if act["type"] != "field_conflict":
                act["approve"] = True
            continue
        if act["id"] in only_l:
            act["approve"] = True
        elif act["id"] in skip_l:
            act["approve"] = False

    for aid in tt_l:
        by_id[aid]["resolution"] = "target"
    for aid in ts_l:
        by_id[aid]["resolution"] = "source"
    for aid, raw in parsed_sets:
        field = by_id[aid]["detail"]["field"]
        value, err = _db.validate_field_input(field, raw)
        if err:
            raise MergeError(f"字段 {field} 的取值不合法：{err}")
        by_id[aid]["resolution"] = value
    return plan


# 还没裁决的动作（字段冲突看 resolution，其余看 approve）
def unresolved_actions(plan: dict) -> list:
    return [a["id"] for a in plan["actions"]
            if not a["auto"] and not _decided(a)]


def apply_plan(plan: dict, target_db: "_db.Database",
               source_db: "_db.Database") -> dict:
    _check_preconditions(plan, target_db, source_db)
    t_path = plan["target"]["path"]
    s_path = plan["source"]["path"]
    backup_t = _backup(t_path)
    backup_s = _backup(s_path)

    done, skipped = [], []
    with target_db.conn:
        for a in plan["actions"]:
            if not a["approve"]:
                skipped.append(a["id"])
                continue
            pid = a["project"]["id"]
            kind = a["type"]
            if kind == "import_project":
                trow = target_db.conn.execute(
                    "SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone()
                if trow is None:
                    prow = _project_row(source_db, pid)
                    target_db.conn.execute(
                        "INSERT INTO projects(id, title, status, current_id, "
                        "created_at) VALUES (?, ?, ?, NULL, ?)",
                        (pid, prow["title"], prow["status"],
                         prow["created_at"]))
                    for snap in _snapshots_of(source_db, pid):
                        _copy_snapshot(target_db, snap)
                    target_db.conn.execute(
                        "UPDATE projects SET current_id=? WHERE id=?",
                        (prow["current_id"], pid))
            elif kind == "append_latest_snapshot":
                sid = a["detail"]["snapshot_id"]
                row = source_db.conn.execute(
                    "SELECT * FROM snapshots WHERE id=?", (sid,)).fetchone()
                if row is not None:
                    _copy_snapshot(target_db, row)
                    # 父快照可能只在 source 里（fork 出来的那条），原样复制会
                    # 在 target 里指空。这种情况下挂到 target 当前状态上——
                    # 语义也成立：这条就是接在 target 现有历史后面的。
                    # target 里该项目还没有任何快照时 cur 为 None，落 NULL（= 根）
                    if row["parent_id"] and \
                            target_db.get_snapshot(row["parent_id"]) is None:
                        cur = target_db.get_current(pid)
                        target_db.conn.execute(
                            "UPDATE snapshots SET parent_id=? WHERE id=?",
                            (cur["id"] if cur else None, sid))
                        _db.record_parents(target_db.conn, sid,
                                           [cur["id"] if cur else None])
                    target_db.conn.execute(
                        "UPDATE projects SET current_id=? WHERE id=?",
                        (sid, pid))
            elif kind == "deletion_conflict":
                if a["detail"]["side"] == "target_deleted":
                    source_db.delete_project(
                        pid, reason="合并：target 侧已删除")
                else:
                    # 批准 = 撤销 source 的删除：清墓碑 + 清回收站副本，
                    # 再用 target 的历史把项目复活（动作说明里承诺的就是这个）
                    _revive_from_target(source_db, target_db, pid)
            done.append(a["id"])

    with source_db.conn:
        for a in plan["actions"]:
            if not a["approve"]:
                continue
            pid = a["project"]["id"]
            kind = a["type"]
            if kind == "overwrite_source_history":
                _overwrite_history(source_db, target_db, pid)
            elif kind == "import_to_source":
                trow = source_db.conn.execute(
                    "SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone()
                if trow is None:
                    prow = _project_row(target_db, pid)
                    source_db.conn.execute(
                        "INSERT INTO projects(id, title, status, current_id, "
                        "created_at) VALUES (?, ?, ?, NULL, ?)",
                        (pid, prow["title"], prow["status"],
                         prow["created_at"]))
                    for snap in _snapshots_of(target_db, pid):
                        _copy_snapshot(source_db, snap)
                    source_db.conn.execute(
                        "UPDATE projects SET current_id=? WHERE id=?",
                        (prow["current_id"], pid))

    return {
        "applied_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
        "done": done,
        "skipped": skipped,
        "backup_target": backup_t,
        "backup_source": backup_s,
    }
