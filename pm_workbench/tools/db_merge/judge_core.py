# -*- coding: utf-8 -*-
# 职责：三方合并的判定内核——给定两个库里同一个项目，算出共同祖先、判定两边关系、
#   逐字段做三方比较。全是纯函数：只读传进来的 Database，不写库、不碰 GUI/CLI。
# 对外入口：effective_values、ancestors、common_ancestor、classify、three_way、
#   judge_project。
# 依赖：db（Database / SNAPSHOT_FIELDS / _cmp_value）。
# 约束：判定只信快照与父指针，**不认时间戳**——"谁更晚"不等于"谁更新过"，
#   时间只用来提示；比较字段一律走 db._cmp_value（空串与 NULL 同义，0 是合法值）。

import pm_workbench.core.db as _db
# 判定结果（classify 的返回值）
SAME = "same"                    # 两边 HEAD 是同一条快照
FF_TO_SOURCE = "ff_to_source"    # target 领先，source 可以快进
FF_TO_TARGET = "ff_to_target"    # source 领先，target 可以快进
DIVERGED = "diverged"            # 都前进过，有共同祖先 -> 三方合并
UNRELATED = "unrelated"          # 同 id 但链不相交
SOURCE_ABSENT = "source_absent"  # source 里没有这个项目
TARGET_ABSENT = "target_absent"  # target 里没有这个项目

# 字段级裁决（three_way 的 decision）
FIELD_SAME = "same"              # 两边都是同一个值（与 base 无关）
TAKE_TARGET = "take_target"      # 只有 target 改过
TAKE_SOURCE = "take_source"      # 只有 source 改过
CONFLICT = "conflict"            # 两边都改过且改得不一样 -> 人工裁决


# 一条快照的全部父指针（按 seq；根为空列表）。
def _parents(db: "_db.Database", snapshot_id: str) -> list:
    return db.parents_of(snapshot_id)


# 从这条快照出发能走到的所有快照（**含自己**），近的先出现（BFS）。
# 单父链就是一个由近到远的列表；合并快照有两个父时，两条线都会被走到。
def ancestors(db: "_db.Database", snapshot_id: str) -> list:
    order, seen, queue = [], set(), [snapshot_id]
    while queue:
        sid = queue.pop(0)
        if sid in seen:
            continue
        if db.get_snapshot(sid) is None:     # 指空的父（坏数据）直接跳过
            continue
        seen.add(sid)
        order.append(sid)
        queue.extend(_parents(db, sid))
    return order


# 两条链上最近的共同快照；没有（不相交）返回 None。
# 用 BFS 顺序（近 -> 远）取第一个命中，等价于单父链上的"分叉点"。
def common_ancestor(db_t: "_db.Database", head_t: str,
                    db_s: "_db.Database", head_s: str) -> "str | None":
    theirs = set(ancestors(db_s, head_s))
    for sid in ancestors(db_t, head_t):
        if sid in theirs:
            return sid
    return None


# 这条快照的"有效值"：每个字段沿父链向上找最近一次的非 NULL。
#
# 为什么必须这样：历史快照允许部分字段为 NULL（未传列落 NULL），直接拿 NULL 当值
# 会把"这条没碰这个字段"误判成"改成了空"。求完有效值再比，才不会被 NULL 骗。
def effective_values(db: "_db.Database", snapshot_id: str,
                     fields: list) -> dict:
    got = {}
    for sid in ancestors(db, snapshot_id):
        row = db.get_snapshot(sid)
        if row is None:                  # ancestors() 已过滤，这里只为类型收窄
            continue
        for f in fields:
            if f not in got:
                v = _db._cmp_value(row[f] if f in row.keys() else None)
                if v is not None:
                    got[f] = v
    return {f: got.get(f) for f in fields}


# 两边 HEAD 的关系。三个参数是同一个项目 id 在两个库里的样子。
def classify(db_t: "_db.Database", db_s: "_db.Database", pid: str) -> str:
    cur_t = db_t.get_current(pid)
    cur_s = db_s.get_current(pid)
    if cur_t is None and cur_s is None:
        return SAME                      # 两边都没有当前快照：没什么可合的
    if cur_t is None:
        return TARGET_ABSENT
    if cur_s is None:
        return SOURCE_ABSENT
    head_t, head_s = cur_t["id"], cur_s["id"]
    if head_t == head_s:
        return SAME
    anc_s = set(ancestors(db_s, head_s))
    anc_t = set(ancestors(db_t, head_t))
    if head_t in anc_s:                  # target 的 HEAD 在 source 的历史里
        return FF_TO_TARGET              # -> source 领先，target 快进
    if head_s in anc_t:                  # source 的 HEAD 在 target 的历史里
        return FF_TO_SOURCE              # -> target 领先，source 快进
    if common_ancestor(db_t, head_t, db_s, head_s) is not None:
        return DIVERGED
    return UNRELATED


# 逐字段三方比较。base/target/source 都是"有效值"字典。
# 返回 [{"field", "base", "target", "source", "decision"}]，顺序同 fields。
def three_way(base: dict, target: dict, source: dict,
              fields: list) -> list:
    out = []
    for f in fields:
        b = _db._cmp_value(base.get(f))
        t = _db._cmp_value(target.get(f))
        s = _db._cmp_value(source.get(f))
        if t == s:
            decision = FIELD_SAME
        elif t == b:
            decision = TAKE_SOURCE
        elif s == b:
            decision = TAKE_TARGET
        else:
            decision = CONFLICT
        out.append({"field": f, "base": b, "target": t, "source": s,
                    "decision": decision})
    return out


# 一个项目的完整判定：关系 + （分叉时）三方比较。
def judge_project(db_t: "_db.Database", db_s: "_db.Database", pid: str,
                  fields: list | None = None) -> dict:
    names = list(fields or _db.SNAPSHOT_FIELDS)
    kind = classify(db_t, db_s, pid)
    out: dict = {"project_id": pid, "kind": kind,
                 "target_head": None, "source_head": None,
                 "base": None, "fields": []}
    cur_t = db_t.get_current(pid)
    cur_s = db_s.get_current(pid)
    out["target_head"] = cur_t["id"] if cur_t else None
    out["source_head"] = cur_s["id"] if cur_s else None
    if kind != DIVERGED or cur_t is None or cur_s is None:
        return out
    base_id = common_ancestor(db_t, cur_t["id"], db_s, cur_s["id"])
    if base_id is None:                  # 理论上 DIVERGED 必有共同祖先
        return out
    out["base"] = base_id
    out["fields"] = three_way(
        effective_values(db_t, base_id, names),
        effective_values(db_t, cur_t["id"], names),
        effective_values(db_s, cur_s["id"], names),
        names)
    return out
