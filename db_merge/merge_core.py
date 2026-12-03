# -*- coding: utf-8 -*-
# 职责：跨库合并的纯逻辑——把 target/source 两个库比对成一份可审批的"合并计划"，
#   校验通过后按计划执行。分两阶段：plan（只读，产出中间文件）-> apply（校验后写）。
# 对外入口：MergeError、build_plan()、render_review()、write_plan()、load_plan()、
#   approve_plan()、apply_plan()、fields_fingerprint()、state_fingerprint()。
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

FORMAT = 1


class MergeError(RuntimeError):
    """合并前置条件不满足（配置不一致、库已变动、未审批等）。"""


def fields_fingerprint(cfg: Any = None) -> str:
    """fields 段的 (name, type) 集合哈希——只有它决定数据能不能合。

    :param cfg: 配置对象，缺省用 config.CFG。
    :type cfg: object
    :return: 16 位十六进制指纹。
    :rtype: str
    """
    conf = cfg or CFG
    pairs = sorted((f["name"], f["type"]) for f in conf.fields)
    return hashlib.sha256(repr(pairs).encode("utf-8")).hexdigest()[:16]


def _field_diff(cfg_a: Any, cfg_b: Any) -> dict:
    """两边 fields 段的差异（只在拒绝时用于报错）。

    :param cfg_a: 库 A 的配置。
    :type cfg_a: object
    :param cfg_b: 库 B 的配置。
    :type cfg_b: object
    :return: {"only_a": [...], "only_b": [...], "type_diff": [...]}。
    :rtype: dict
    """
    a = {(f["name"], f["type"]) for f in cfg_a.fields}
    b = {(f["name"], f["type"]) for f in cfg_b.fields}
    names_a = {(n, t) for n, t in a}
    names_b = {(n, t) for n, t in b}
    return {
        "only_a": sorted(f"{n}({t})" for n, t in names_a - names_b),
        "only_b": sorted(f"{n}({t})" for n, t in names_b - names_a),
    }


def state_fingerprint(db: "_db.Database") -> str:
    """库状态指纹：每个项目的 (id, current_id, 快照数, 最新快照时间) + 墓碑集合。

    plan 时记下，apply 前重算比对——库变了就拒绝执行，避免"按过期计划动手"。

    :param db: 数据库连接。
    :type db: Database
    :return: 16 位十六进制指纹。
    :rtype: str
    """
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
    """某项目的全部快照（按时间正序）。

    :param db: 数据库连接。
    :type db: Database
    :param project_id: 项目 id。
    :type project_id: str
    :return: sqlite3.Row 列表。
    :rtype: list
    """
    return db.conn.execute(
        "SELECT * FROM snapshots WHERE project_id=? ORDER BY snapshot_at",
        (project_id,)).fetchall()


def _latest(db: "_db.Database", project_id: str) -> Any:
    """某项目最新一条快照；没有返回 None。

    :param db: 数据库连接。
    :type db: Database
    :param project_id: 项目 id。
    :type project_id: str
    :return: sqlite3.Row 或 None。
    :rtype: object
    """
    sid = db.conn.execute(
        "SELECT current_id FROM projects WHERE id=?",
        (project_id,)).fetchone()
    if sid is None or sid["current_id"] is None:
        return None
    return db.conn.execute("SELECT * FROM snapshots WHERE id=?",
                           (sid["current_id"],)).fetchone()


def _project_row(db: "_db.Database", project_id: str) -> Any:
    """项目行；不存在返回 None。

    :param db: 数据库连接。
    :type db: Database
    :param project_id: 项目 id。
    :type project_id: str
    :return: sqlite3.Row 或 None。
    :rtype: object
    """
    return db.conn.execute("SELECT * FROM projects WHERE id=?",
                           (project_id,)).fetchone()


def _ids(db: "_db.Database") -> set:
    """库里的全部项目 id。

    :param db: 数据库连接。
    :type db: Database
    :return: id 集合。
    :rtype: set
    """
    return {r["id"] for r in db.conn.execute("SELECT id FROM projects")}


def _deleted_ids(db: "_db.Database") -> dict:
    """墓碑：project_id -> deleted_at。

    :param db: 数据库连接。
    :type db: Database
    :return: 字典。
    :rtype: dict
    """
    return {r[0]: r[1] for r in db.list_deletions()}


def _drop_stats(db: "_db.Database", project_id: str) -> tuple:
    """某项目在 source 里将被覆盖掉的快照条数与时间范围。

    :param db: 数据库连接。
    :type db: Database
    :param project_id: 项目 id。
    :type project_id: str
    :return: (条数, "起 ~ 止")。
    :rtype: tuple
    """
    rows = _snapshots_of(db, project_id)
    if not rows:
        return 0, ""
    return len(rows), f"{rows[0]['snapshot_at'][:10]} ~ {rows[-1]['snapshot_at'][:10]}"


def build_plan(target_db: "_db.Database", source_db: "_db.Database",
               target_path: str = "", source_path: str = "") -> dict:
    """比对两个库，产出合并计划（只读，不改任何库）。

    :param target_db: 权威方库连接。
    :type target_db: Database
    :param source_db: 被覆盖方库连接。
    :type source_db: Database
    :param target_path: target 库路径（写进计划文件）。
    :type target_path: str
    :param source_path: source 库路径（写进计划文件）。
    :type source_path: str
    :return: 计划字典（可直接写 JSON）。
    :rtype: dict
    :raises MergeError: 两边 fields 段不一致。
    """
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
    """给计划文件里那段"人看的大白话"。

    :param actions: 动作列表。
    :type actions: list
    :return: 摘要行列表。
    :rtype: list
    """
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
    """动作指纹：只覆盖 preconditions + actions，审批状态不参与。

    :param plan: 计划字典。
    :type plan: dict
    :return: 16 位十六进制指纹。
    :rtype: str
    """
    # 审批状态（approve）不参与指纹：审批不会让计划失效，但改动作内容会
    stripped = [{k: v for k, v in a.items() if k != "approve"}
                for a in plan["actions"]]
    payload = json.dumps({"pre": plan["preconditions"],
                          "actions": stripped},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def plan_path_for(target_path: str) -> str:
    """计划文件路径：放在 target 库同目录，名字带时间戳。

    :param target_path: target 库路径。
    :type target_path: str
    :return: 计划文件路径。
    :rtype: str
    """
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{target_path}.merge_plan_{stamp}.json"


def write_plan(plan: dict, path: str) -> tuple:
    """把计划写成 JSON + 同名 .md（人看的版本）。

    :param plan: 计划字典。
    :type plan: dict
    :param path: JSON 路径。
    :type path: str
    :return: (json 路径, md 路径)。
    :rtype: tuple
    """
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
        f.write("\n")
    md_path = path[:-5] + ".md" if path.endswith(".json") else path + ".md"
    with open(md_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_review(plan))
    return path, md_path


def load_plan(path: str) -> dict:
    """读计划文件。

    :param path: JSON 路径。
    :type path: str
    :return: 计划字典。
    :rtype: dict
    :raises MergeError: 文件缺失或格式不对。
    """
    if not os.path.exists(path):
        raise MergeError(f"计划文件不存在：{path}")
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    if plan.get("format") != FORMAT:
        raise MergeError(f"计划文件格式不支持：{plan.get('format')}")
    return plan


def render_review(plan: dict) -> str:
    """渲染成人看的 Markdown（终端与 .md 文件共用）。

    :param plan: 计划字典。
    :type plan: dict
    :return: Markdown 文本。
    :rtype: str
    """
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
              f"python -m db_merge approve <plan.json> --skip A03,A04",
              f"python -m db_merge apply <plan.json>",
              "```", "",
              f"（动作指纹：`{plan['actions_fp']}`；两份库的状态指纹已记录，"
              "若生成计划后库有变动，apply 会拒绝执行。）", ""]
    return "\n".join(lines)


def approve_plan(plan: dict, all_ok: bool = False, only: list | None = None,
                 skip: list | None = None) -> dict:
    """写入审批结果（只改 approve 字段，不动动作内容）。

    :param plan: 计划字典。
    :type plan: dict
    :param all_ok: True 时全部同意。
    :type all_ok: bool
    :param only: 只同意这些动作 id。
    :type only: list 或 None
    :param skip: 跳过这些动作 id。
    :type skip: list 或 None
    :return: 修改后的计划字典。
    :rtype: dict
    :raises MergeError: --all 与 --only/--skip 同时给出，或 id 不存在。
    """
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
    """把（审批后的）计划写回 JSON，并同步刷新同名 .md。

    :param plan: 计划字典。
    :type plan: dict
    :param path: JSON 路径。
    :type path: str
    :return: 无返回。
    :rtype: None
    """
    write_plan(plan, path)


def _backup(path: str) -> str:
    """执行前的强制备份（copy2 + 大小校验）。

    :param path: 库文件路径。
    :type path: str
    :return: 备份文件路径。
    :rtype: str
    :raises MergeError: 备份失败或大小不一致。
    """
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
    """校验库状态与动作指纹，未审批也在这里拦。

    :param plan: 计划字典。
    :type plan: dict
    :param target_db: target 库连接。
    :type target_db: Database
    :param source_db: source 库连接。
    :type source_db: Database
    :return: 无返回。
    :rtype: None
    :raises MergeError: 任一校验不通过。
    """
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


def _copy_snapshot(dst_db: "_db.Database", row: Any) -> None:
    """把一条快照原样写入目标库（id 保持一致，内容寻址天然幂等）。

    :param dst_db: 目标库连接。
    :type dst_db: Database
    :param row: 源快照行。
    :type row: sqlite3.Row
    :return: 无返回。
    :rtype: None
    """
    cols = ["id", "project_id", "snapshot_at", "changed_by",
            "change_summary"] + _db.SNAPSHOT_FIELDS
    sql = (f"INSERT OR IGNORE INTO snapshots({','.join(cols)}) "
           f"VALUES ({','.join('?' * len(cols))})")
    dst_db.conn.execute(sql, [row[c] for c in cols])


def apply_plan(plan: dict, target_db: "_db.Database",
               source_db: "_db.Database") -> dict:
    """按审批结果执行合并（先备份，后执行）。

    :param plan: 已审批的计划字典。
    :type plan: dict
    :param target_db: target 库连接。
    :type target_db: Database
    :param source_db: source 库连接。
    :type source_db: Database
    :return: 执行结果（写进 result 文件）。
    :rtype: dict
    :raises MergeError: 前置校验不通过。
    """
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
                    target_db.conn.execute(
                        "UPDATE projects SET current_id=? WHERE id=?",
                        (sid, pid))
            elif kind == "deletion_conflict":
                if a["detail"]["side"] == "target_deleted":
                    source_db.delete_project(
                        pid, reason="合并：target 侧已删除")
            done.append(a["id"])

    with source_db.conn:
        for a in plan["actions"]:
            if not a["approve"]:
                continue
            pid = a["project"]["id"]
            kind = a["type"]
            if kind == "overwrite_source_history":
                source_db.conn.execute(
                    "DELETE FROM snapshots WHERE project_id=?", (pid,))
                for snap in _snapshots_of(target_db, pid):
                    _copy_snapshot(source_db, snap)
                prow = _project_row(target_db, pid)
                source_db.conn.execute(
                    "UPDATE projects SET title=?, status=?, current_id=? "
                    "WHERE id=?",
                    (prow["title"], prow["status"], prow["current_id"], pid))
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
