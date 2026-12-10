# 任务：数据模型与数据语义

> 最后核对：2026-12-05（v6.3.3）
> 验证方式：`uv run python -m pytest tests/test_db.py -q`（期望末行 `NN passed`）
> 用途：动表结构、快照、回收站、库路径、备份前必读。只管字段配置时去
> [task_fields_config.md](task_fields_config.md)。
> 相关红线：AGENTS.md ①-7（测试不碰真实库）、②-1/2/3（破坏性操作）

## 适用 / 不适用

- 适用：改 `db.py` 的 schema / CRUD / 查询、动 `snapshots` 语义、改回收站、
  改库路径锚定、改备份内核。
- 不适用：只改 `fields.json` 的字段定义（去 task_fields_config）、只改 GUI 布局
  （去 task_testing 看 GUI 规矩）。

## 变量

- 〔字段名〕：`fields.json` 里的英文 `name`，不是中文 label。
- 〔临时库〕：测试里的 `tmp_path` 生成物，**永远不要**用真实 `.db` 试。

## 步骤

1. 先读 `db.py` 顶部的 schema 生成：表由配置推导，
   业务字段平铺在 `snapshots` 里，类型映射见 `db.SQL_TYPES`；固定列清单见 `db.BASE_SNAPSHOT_COLUMNS`（与 `config_rules.RESERVED_FIELD_NAMES` 对账）。
2. 记住三条语义红线（v3.13.0 起）：空字符串、零值、`None`（缺失）
   **三种语义永不相混**；写库统一走 `db._db_value`，比较 / 排序走 `db._cmp_value`。
   禁止用 truthiness 判断"有值"。
3. 快照只增不改：`add_snapshot` / `create_project` 落一条完整快照，
   `projects.current_id` 指向当前版本，改动摘要由 `diff_summary` 生成。
   **v5.7.0 起每条快照带 `parent_id`**（首条为 NULL）：写入时取当时的
   `current_id` 作父，读链用 `db.snapshot_ancestors(sid)` /
   `db.get_snapshot(sid)`。父指针**不进内容哈希**（进了会让所有老 id 全变），
   是结构信息不是内容；跨库复制 / 追加 / 回收站恢复 / 合并都要重挂父指针，
   否则链会指空——`tests/test_snapshot_parent.py` 守这条。
4. **写库前数据层再校验一次**（v6.29.0）：`create_project()` / `add_snapshot()`
   默认 `_strict=True`，内部跑 `validate_snapshot_fields()` + `check_date_bounds()`，
   不合格直接抛 `UserError`、一个字节不写。GUI / CLI / mail 各自的早期提示照旧
   （更具体、更早），数据层这道是防"新调用点忘了校验"。只有内部迁移类调用才用
   `_strict=False`；不要在业务代码里关它。
5. 回收站是三张与主表同构的表；回收后主表查询天然不命中；恢复时原 id
   空闲则原位放回，否则重编 id。
5. 库路径：主程序、`pm_workbench.ui`、`db_analysis` **没有也不接受** `--db`，
   一律走 `config.resolve_base_dir()`：① `PW_HOME` → ② **当前目录有 `fields.json`
   就用当前目录** → ③ 冻结 = exe 目录 / 源码 = 仓库根（v6.3.1）。跨库工具
   （`db_copy` / `db_append` / `db_split` / `db_assign` / `db_recycled`）必须显式给库路径。
6. 备份内核 `backup_database` 在 `pm_workbench/ui/bench_core.py`，GUI 按钮与
   CLI `backup` 共用它（走 SQLite 在线备份接口，同时备份 `fields.json`）。
7. 跑测试：

```bash
uv run python -m pytest tests/test_db.py tests/test_roundtrip.py -q
```

> 期望：末行 `NN passed`，无 `F`；耗时秒级（纯逻辑层）。

## 快照的父指针与 NULL 语义（v5.7.0）

### `parent_id` 的取值语义（v5.7.0，用户定）

只有两种值：**父快照的 id**，或者 **NULL**。NULL 的含义是"这是根"——项目的
第一条快照，它没有父。

> 为什么不用 `'ROOT'` / `'000…0'` 这类哨兵（用户亲自定的口径）：
>
> - 跟 **git 的根提交同构**：git 的 commit 对象里 `parent` 是可以有 0 行的，
>   根提交干脆不写这一行；我们这边就是"不存值"。整个 git 生态都是这么表达
>   根的（`git rev-list --max-parents=0` 找根），不需要一个 ROOT 常量。
> - 一列只有一种含义：要么是 id，要么是"没有"。哨兵会让同一列承载两种语义，
>   以后每处链逻辑、每次 join、每次合并判断都要多记一条特例。
> - SQL 里已经有现成的写法：`WHERE parent_id IS NULL` 就是找根，索引也能用。
> - 想给人看"根"这层皮，放在**展示层**（GUI / 导出 / CLI 渲染成 `ROOT`）
>   即可，不要写进数据。

推论三条，改代码前必须记住：

1. `parent_id` 为空 ⇒ 该快照是所在项目里最早的那条（或恢复/合并时原来那侧
   的父找不到了，见下条）；
2. 跨库搬家时父必须重挂：`db_copy` / `db_append` 按复制顺序串链、首条留
   NULL；`db_recycled` 走 old→new 映射，映射不到就落 NULL（这条成了新根，
   不猜一个错的父）；`db_merge` 同 id 原样复制，`append_latest_snapshot` 时
   若父只在 source 里就挂到 target 当前状态，target 没历史则 NULL；
3. 迁移 v3 回填老库时，每个项目的**第一条落 NULL**，其后按
   `(snapshot_at, rowid)` 逐条指向上一轮。

### 全量父指针表 `snapshot_parents`（v5.8.0）

```sql
snapshot_parents(snapshot_id, parent_id, seq)   -- 主键 (snapshot_id, seq)
```

- `seq = 0` 与 `snapshots.parent_id` 同值（冗余），所以**链遍历继续读 `parent_id`
  列，一行都不用改**；`seq = 1..` 是额外父，只有合并快照会有；
- 读接口：`db.parents_of(snapshot_id)` → 按 seq 排序的父 id 列表（根为空列表）；
  `db.merge_snapshot_ids(project_id)` → 该项目里父指针多于一个的快照 id 集合
  （项目详情时间线用它把「合并」那一版标出来）；
- 写入：所有单父路径（新建、跟进、复制、追加、回收站恢复、跨库合并）都走
  `db.record_parents(conn, sid, [父])`；删快照前用 `db.forget_parents(conn, pid)`
  清掉索引（回收站里的快照不留索引，恢复时按 `recycled_snapshots.parent_id` 重建）；
- 迁移 v4 把现有 `parent_id` 抄成 `seq=0`。

> 为什么不在 `snapshots` 上加 `parent2_id`：第三父（多路合并）没地方放；一张表
> 天然支持 N 父，且"第一父"仍由 `parent_id` 承担，老代码零改动。

## 库结构升级（v5.3.0）

- 版本号存 `PRAGMA user_version`，`db_migrate.CURRENT_VERSION` 与
  `MIGRATIONS` 步数保持一致；
- 新增一步：写 `_step_00N_xxx(conn, ctx)`，追加到 `MIGRATIONS`，
  `CURRENT_VERSION += 1`；迁移前会自动备份、失败回滚；
- **不要绕过迁移改表**：补列与行级/结构级
  演进一律走迁移阶梯；**也不要在业务代码里开自动迁移**——`Database(path)` 默认
  只检查版本，旧库提示"去跑 `python -m pm_workbench.core.db_migrate upgrade <库>`"；
- 迁移失败时程序拒绝启动（这是设计），排障看 stderr 里的版本号与备份路径。

## 验收

- [ ] 新增 / 改动的字段语义有空串、零值、`None` 三种输入的用例。
- [ ] 涉及删除 / 覆盖的路径有"只新增不覆盖"或"可恢复"的断言。
- [ ] 没有新增直接读写源码目录 `fields.json` / 真实 `.db` 的测试。

## 失败与例外

- 需要放宽"只新增不覆盖"或"拒绝覆盖"时：先备份目标 `.db`，在 PR 正文写明
  为什么放宽、如何回滚；由用户裁决（AGENTS.md ②-3）。
- 日期相关断言失败：先看 `db.normalize_date` 只做正则归一、不校验日历；
  真实日期校验要补 `date.fromisoformat`。
