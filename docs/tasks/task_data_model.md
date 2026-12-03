# 任务：数据模型与数据语义

> 最后核对：2026-12-03（v4.0.0）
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

1. 先读 `db.py` 顶部的 schema 生成与 `_reconcile_columns`：表由配置推导，
   业务字段平铺在 `snapshots` 里，类型映射见 `db._SQL_TYPES`。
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
4. 回收站是三张与主表同构的表；回收后主表查询天然不命中；恢复时原 id
   空闲则原位放回，否则重编 id。
5. 库路径：主程序、`workbench_ui`、`db_analysis` **没有也不接受** `--db`，
   一律锚定 `fields.json` 同目录；`db_copy` / `db_append` / `db_split` /
   `db_assign` / `db_recycled` 接受显式库路径（跨库操作）。
6. 备份内核 `backup_database` 在 `workbench_ui/bench_core.py`，GUI 按钮与
   CLI `backup` 共用它（走 SQLite 在线备份接口，同时备份 `fields.json`）。
7. 跑测试：

```bash
uv run python -m pytest tests/test_db.py tests/test_roundtrip.py -q
```

> 期望：末行 `NN passed`，无 `F`；耗时秒级（纯逻辑层）。

## 库结构升级（v5.3.0）

- 版本号存 `PRAGMA user_version`，`db_migrate.CURRENT_VERSION` 与
  `MIGRATIONS` 步数保持一致；
- 新增一步：写 `_step_00N_xxx(conn, ctx)`，追加到 `MIGRATIONS`，
  `CURRENT_VERSION += 1`；迁移前会自动备份、失败回滚；
- **不要绕过迁移改表**：`_reconcile_columns` 只负责"按配置补列"，行级/结构级
  演进一律走迁移阶梯；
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
