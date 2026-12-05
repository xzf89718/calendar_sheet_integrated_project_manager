# db_merge —— 跨库合并（三方合并：快进 / 合并快照 / 回写同步）

<img src="../../../figure/gui/db_merge.png" alt="db_merge 图形界面：选 target/source，生成可逐条裁决的合并计划">

> **合并规则（务必先读）**
>
> 1. 先按快照的父子关系判断：一边落后就**快进**，不产生合并快照；
> 2. 两边都改过（分叉）就生成**合并快照**，它有两个父：
>    第一父 = `target` 原 HEAD，第二父 = `source` 原 HEAD；
> 3. 随后两个库**同步成一致**（`target` 的历史回写进 `source`）；
> 4. **历史不会丢**：`source` 独有的进展作为合并快照的第二父保留下来；
> 5. **删除一律算冲突**，必须逐条裁决（数据安全第一）；
> 6. 字段冲突**逐字段**裁决：取 target / 取 source / 手工填第三值；
> 7. 执行前自动备份两个库：`<库>.backup_YYYYMMDD_HHMMSS.db`。

## 能不能合：先对列

合并在**开库之前**先校对两件事：每个库文件的 `snapshots` 表里有没有
`fields.json` 要求的列（名字 + 类型）。

```bash
# 只看能不能合，不生成计划（退出码 0=能合 / 1=对不上）
python -m pm_workbench.tools.db_merge check --target A.db --source B.db
# 两台机器各自带一份 fields.json：给两次，依次对应 target、source
python -m pm_workbench.tools.db_merge check --target A.db --source B.db \
       --fields A_fields.json --fields B_fields.json
```

- 校对用 `mode=ro` 只读打开库文件——`Database` 开库会按配置补列，用写模式打开
  的话"缺列"这个事实会被自己抹掉，校对必然通过
- 库比 json **多**列不算问题（历史残留字段），合并只按 json 取列
- 给两份 json 时，顺带核对这两份自己的字段定义（生效列的名字与类型必须一致，
  这是工作流的约定，仍然查一遍）
- `plan` / GUI 的"生成合并计划"都会先跑这一步，对不上直接拒绝，不产出计划

## 三个阶段

```
① plan    只读：比对两个库 -> 生成 <target>.merge_plan_<时间>.json + 同名 .md
② review  人看 .md / 终端；人或机器写裁决（approve / --take-* / --set）
③ apply   校验状态指纹与动作指纹 -> 备份两边 -> 快进/合并/同步 -> 写 .result.json
```

**plan 绝不写库**——你只有看过计划才可能 apply。

## 命令行

```bash
# ① 生成计划（只读；同时产出 .md 供人阅读）
python -m pm_workbench.tools.db_merge plan --target A.db --source B.db
#    -> A.db.merge_plan_20261203_173000.json / .md

# ② 看与裁决（可组合使用）
python -m pm_workbench.tools.db_merge review A.db.merge_plan_20261203_173000.json
python -m pm_workbench.tools.db_merge approve A.db.merge_plan_...json --all              # 同意所有删除冲突
python -m pm_workbench.tools.db_merge approve A.db.merge_plan_...json --skip DEL-01,DEL-02      # 跳过
python -m pm_workbench.tools.db_merge approve A.db.merge_plan_...json --only DEL-01,DEL-02      # 同意
python -m pm_workbench.tools.db_merge approve A.db.merge_plan_...json --take-target FLD-01      # 取 target
python -m pm_workbench.tools.db_merge approve A.db.merge_plan_...json --take-source FLD-02      # 取 source
python -m pm_workbench.tools.db_merge approve A.db.merge_plan_...json --set FLD-03=135          # 手填第三值

# ③ 执行
python -m pm_workbench.tools.db_merge apply A.db.merge_plan_20261203_173000.json
#    -> A.db.backup_*.db、B.db.backup_*.db、A.db.merge_plan_*.result.json

# 图形界面
python -m pm_workbench.tools.db_merge gui [--target A.db]
```

`--all` **只同意删除/不相干这类冲突，不替人决定字段值**——字段冲突必须逐条
`--take-*` 或 `--set`。`--set` 的值按字段类型转换（`135` 落到 float 字段就是
`135.0`），不合法当场报错。

退出码：`0` 成功 / `1` 业务错误（原因进 stderr）/ `2` 参数错误。

## 计划文件

JSON 给机器，同名 `.md` 给人。要点：

| 字段 | 作用 |
|---|---|
| `summary` | 大白话摘要（丢弃多少条、多少条删除冲突），先看这个 |
| `preconditions` | 两个库的状态指纹；apply 前重算，不一致就拒绝（防止按过期计划动手） |
| `actions` | 动作清单；`auto` 为真的直接执行，其余靠 `approve`（`null`/`true`/`false`）或字段冲突的 `resolution` 裁决 |
| `actions_fp` | 动作内容指纹（不含审批状态，所以审批不会让它失效） |

三种裁决方式等价（都写同一份 JSON）：改字段、`approve` 命令、GUI 勾选和下拉。

## 动作编号怎么读

动作 id = **类型前缀 + 该类型内的两位序号**，所以光看 id 就知道它是什么：

| 前缀 | 动作 | 中文名 |
|---|---|---|
| `IMP` | `import_project` | 并入新项目 |
| `SRC` | `import_to_source` | 补进 source |
| `FFS` | `fast_forward_source` | source 快进 |
| `FFT` | `fast_forward_target` | target 快进 |
| `MRG` | `merge_project` | 生成合并快照 |
| `DEL` | `deletion_conflict` | 删除冲突 |
| `FLD` | `field_conflict` | 字段冲突 |
| `UNR` | `unrelated_project` | 两边历史不相干 |

> 旧计划文件里的 `A01`、`A02` 照样能用（裁决只按 id 字符串匹配），不必重新生成。
> 但 **`format=1` 的老计划（v5.11.0 之前生成的覆盖式计划）会被直接拒绝**：
> 那套语义会丢 source 历史，v5.23.0 已连实现一起删掉，请用 `plan` 重新生成。

## 动作类型

| 类型 | 含义 | 默认 |
|---|---|---|
| `import_project` | source 独有的项目并入 target（整段历史） | 自动 |
| `import_to_source` | target 独有的项目补进 source | 自动 |
| `fast_forward_source` | target 领先，source 快进（不产生合并快照） | 自动 |
| `fast_forward_target` | source 领先，target 快进 | 自动 |
| `merge_project` | 两边都改过：生成两个父的合并快照，再回写同步 source | 自动（字段冲突另算） |
| `field_conflict` | 某个字段两边改得不一样，逐字段裁决 | **必须裁决** |
| `deletion_conflict` | 一侧删除、另一侧存活。`target_deleted` = 同意则删掉 source 那份；`source_deleted` = 同意则用 target 历史复活（清墓碑 + 清回收站副本） | **必须裁决** |
| `unrelated_project` | 同一个项目 id 却是两棵不相干的树（理论上不该出现）；同意则字段以 target 为准，source 历史留作第二父 | **必须裁决** |

> `field_conflict` 带 `base` / `target` / `source` 三列值与 `resolution`：
> `null` 未裁决 / `"target"` / `"source"` / 手填字面值；`of` 指向它所属的
> `merge_project`。裁决结果**不参与动作指纹**——裁决不让计划失效，改内容才该。

## 安全设计

- `plan` 只读，不改任何库；
- `apply` 前校验：动作指纹没被改、两个库状态没变、没有未审动作；
- 执行前 **强制备份** target 与 source（备份失败即中止）；
- **自动动作不需要裁决**：快进、干净三方合并、并入独有项目直接执行；
- **冲突必须逐条裁决**：删除一律算冲突（数据安全第一），字段冲突逐字段取值；
  还有未裁决的动作时 `apply` 直接拒绝；
- 两边 `fields.json` 的**数据定义段**（`fields` 的 name + type 集合）必须一致，否则直接拒绝；
  `ui` / `io` / `templates` / `split` 等使用相关段不一致不影响合并。

## 与其它模块的关系

- 主键 UUID 与快照内容寻址（v5.2.0）是合并的地基：同一条跟进跨库是同一个 ID；
- 快照父指针（v5.7.0 的 `parent_id` + v5.8.0 的 `snapshot_parents`）让"共同祖先"
  可算：这就是"快进 vs 分叉"判定与合并快照两个父的地基；
- 删除墓碑（v5.4.0 的 `deletions` 表）让"删了"能和"没有"区分开；
- 本模块只读写库文件和计划文件，不联网。
