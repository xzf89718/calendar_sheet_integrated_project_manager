# db_merge —— 跨库合并（target 权威，source 被覆盖）

> **合并规则（务必先读）**
>
> 1. `target` 是权威方：`source` 的最新快照若更新，会先写入 `target` 一条；
> 2. 随后 `target` 的**整段历史覆盖** `source` —— source 独有的历史会被丢弃；
> 3. `source` 里的删除会被**撤销**（target 还存活的项目会复活）；
> 4. 删除相关动作一律列为**冲突**，必须逐条审批；
> 5. 执行前自动备份两边：`<库>.backup_YYYYMMDD_HHMMSS.db`。
>
> **forking 可以合并，但会丢失历史，谨慎使用。**

## 三个阶段

```
① plan    只读：比对两个库 -> 生成 <target>.merge_plan_<时间>.json + 同名 .md
② review  人看 .md / 终端；人或机器改 approve 字段（或 approve 命令）
③ apply   校验状态指纹与动作指纹 -> 备份两边 -> 按审批执行 -> 写 .result.json
```

**plan 绝不写库**——你只有看过计划才可能 apply。

## 命令行

```bash
# ① 生成计划（只读；同时产出 .md 供人阅读）
python -m db_merge plan --target A.db --source B.db
#    -> A.db.merge_plan_20261203_173000.json / .md

# ② 看与批
python -m db_merge review A.db.merge_plan_20261203_173000.json
python -m db_merge approve A.db.merge_plan_...json --all
python -m db_merge approve A.db.merge_plan_...json --skip A03,A05
python -m db_merge approve A.db.merge_plan_...json --only A01,A02

# ③ 执行
python -m db_merge apply A.db.merge_plan_20261203_173000.json
#    -> A.db.backup_*.db、B.db.backup_*.db、A.db.merge_plan_*.result.json

# 图形界面
python -m db_merge gui [--target A.db]
```

退出码：`0` 成功 / `1` 业务错误（原因进 stderr）/ `2` 参数错误。

## 计划文件

JSON 给机器，同名 `.md` 给人。要点：

| 字段 | 作用 |
|---|---|
| `summary` | 大白话摘要（丢弃多少条、多少条删除冲突），先看这个 |
| `preconditions` | 两个库的状态指纹；apply 前重算，不一致就拒绝（防止按过期计划动手） |
| `actions` | 动作清单；每条的 `approve` 就是审批位：`null` 未审 / `true` 同意 / `false` 跳过 |
| `actions_fp` | 动作内容指纹（不含审批状态，所以审批不会让它失效） |

三种审批方式等价（都写同一份 JSON）：改字段、`approve` 命令、GUI 勾选。

## 动作类型

| 类型 | 含义 | 默认 |
|---|---|---|
| `import_project` | source 独有的项目并入 target（整段历史） | 需审批 |
| `append_latest_snapshot` | source 有更新的快照 → 先追加到 target 一条 | 需审批 |
| `overwrite_source_history` | 用 target 的历史覆盖 source（会丢弃 source 独有的中间快照） | 需审批 |
| `import_to_source` | target 独有的项目补进 source | 需审批 |
| `deletion_conflict` | 一侧删除、另一侧存活。`target_deleted` = 批准则删掉 source 里该项目；`source_deleted` = 批准则覆盖（撤销删除，连回收站里的副本一起清掉），不批准则跳过 | **必须人工裁决** |

> `source_deleted` 批准的语义是"复活"：清墓碑 → 清回收站里的副本（开着回收站时
> 删除是"搬进回收站"，不清会同时活在主表与回收站）→ 用 target 的历史重写该项目。
> v5.5.0 这里只有说明没有实现，批准是空操作，v5.7.0 补上并加了回归测试。

## 安全设计

- `plan` 只读，不改任何库；
- `apply` 前校验：动作指纹没被改、两个库状态没变、没有未审动作；
- 执行前 **强制备份** target 与 source（备份失败即中止）；
- 所有动作默认 `approve: null`，必须逐条或 `--all` 明确批准；
- 两边 `fields.json` 的**数据定义段**（`fields` 的 name + type 集合）必须一致，否则直接拒绝；
  `ui` / `io` / `templates` / `split` 等使用相关段不一致不影响合并。

## 与其它模块的关系

- 主键 UUID 与快照内容寻址（v5.2.0）是合并的地基：同一条跟进跨库是同一个 ID；
- 删除墓碑（v5.4.0 的 `deletions` 表）让"删了"能和"没有"区分开；
- 本模块只读写库文件和计划文件，不联网。
