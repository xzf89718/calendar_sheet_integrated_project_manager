# 任务：库结构迁移（版本账本）

> 最后核对：2026-12-05（v6.3.3）
> 验证方式：`uv run python -m pytest tests/test_db_migrate.py -q`（期望全绿）+ 本文表格与
>   `db_migrate.MIGRATIONS` 的守门测试
> 用途：动数据库结构、加迁移步骤时必读。改字段配置（加字段）不用走这里，见
>   [task_fields_config.md](task_fields_config.md)。
> 相关红线：AGENTS.md ①-7 / ①-11（测试不碰真实库）、② 危险动作

## 谁能迁移（v5.20.0 起的铁律）

- **主程序与所有子模块只检查、不迁移**：`Database(path)` 发现旧库就抛
  `db_migrate.NeedMigration`、发现缺字段列就抛 `db_migrate.NeedSetup`
  （后者是前者的子类，入口不用改），各入口打印 `db_migrate.hint(e)` 后退出码 1；
  GUI 弹同一个提示。**库文件一个字节都不动**，也不留备份（v6.2.0 起连补列都不做）。
- **唯一的迁移入口**是工具：

```bash
python -m pm_workbench.core.db_migrate status  <库>                      # 只读：现在第几版、要升几步
python -m pm_workbench.core.db_migrate upgrade <库> --dry-run            # 只读：会跑哪几步
python -m pm_workbench.core.db_migrate upgrade <库> [--yes] [--keep N]   # 真正迁移（先备份，失败回滚）
python -m pm_workbench.core.db_migrate reindex <库> [--dry-run] [--yes]  # 按配置重建全文索引（v6.19.0）
```

> `reindex` 不属于"迁移"，它只重建 FTS5 索引表、不动快照数据：改了
> `search.fts_fields` 才需要跑（原因见 [task_fields_config.md](task_fields_config.md) 的
> §10.13 与下方"全文索引列固定"）。`status` 会在索引列与配置不一致时提示跑它。

> 期望：`status` / `--dry-run` 前后库文件 sha256 不变；`upgrade` 成功后在库旁边
> 留一份 `<库>.backup_YYYYmmdd_HHMMSS.db`。
> 打包版有 `db_migrate.exe`；`scripts/setup.sh` / `scripts/setup.ps1` 会装
> `db_migrate` 单字命令（装了包之后 `[project.scripts]` 里也有）。

`Database(path, migrate=True)` 只给迁移工具与迁移专项测试用——业务代码里出现
它就说明有人在偷偷升级别人的库。

## 版本账本（单一真相）

| 版本 | 日期 | 改了什么 | 出现在程序版本 |
|---|---|---|---|
| 1 | 2026-12-03 | 整数主键 → uuid 内容寻址（项目随机、快照 sha256 前 32 位） | v5.3.0 |
| 2 | 2026-12-03 | 新增删除墓碑表 `deletions`，并回填回收站里的历史删除 | v5.4.0 |
| 3 | 2026-12-03 | 快照加 `parent_id` 父指针（首条为 NULL），按 (snapshot_at, rowid) 回填历史链 | v5.7.0 |
| 4 | 2026-12-03 | 新增 `snapshot_parents(snapshot_id, parent_id, seq)` 全量父指针表，`seq=0` 回填自 `parent_id` | v5.8.0 |
| 6 | 2026-12-05 | 全文索引 `snapshots_fts`（trigram，只索引 followup_note/brief；不用触发器，写入侧同步、删除靠查询 JOIN 过滤，rebuild 压实） | v6.14.0 |
| 5 | 2026-12-05 | 收藏夹加 `rule` 列（智能收藏夹：`due:overdue` / `due:today` / `due:week`），并预置这三条规则夹 | v6.5.0 |

> 加新步骤时必须同时改这张表和 `db_migrate.MIGRATIONS`，守门测试会双向对账。

### 全文索引列是固定的（v6.19.0 起有 `reindex`）

`snapshots_fts` 是 FTS5 虚拟表，列在建表那一刻定格；第 6 步用
`CREATE VIRTUAL TABLE IF NOT EXISTS`，对已存在的表什么都不做，且只在
结构版本 < 6 时跑。所以**改了 `search.fts_fields`，`upgrade` 帮不上忙**
（它会说"已经是最新结构"），必须走 `reindex`：DROP 旧表 → 按配置重建 →
`INSERT … VALUES('rebuild')` 回填。对账函数有两个，`status`、`--doctor`、`quick_config check --db`、`reindex` 都用它们，
别各写一份：

- `db_migrate.fts_plan(conn) -> (现有列 | None, 目标列, 是否需要重建)` —— 列对不对
- `db_migrate.fts_coverage(conn) -> dict` —— 行数够不够。用
  `fts5vocab(main, snapshots_fts, 'instance')` 数 `count(DISTINCT doc)`，
  与"有可索引内容的快照数"比；**别用 `count(*) FROM snapshots_fts`**，
  外部内容表数的是内容表，永远对。

**谁负责写索引**：正常写入走 `db._insert_snapshot()`（内部调 `_fts_index`）。
批量写快照的工具（`db_copy` / `db_append` / `db_recycled` 恢复）是裸 INSERT，
必须在**同一个事务内**收尾调 `db.rebuild_fts_index(conn)`；放事务外等于没提交。

## 适用 / 不适用

- 适用：改列类型、列改名、删列、加约束、需要回填数据的结构改动。
- 不适用：**纯新增字段**不需要写迁移函数——但也不会自动发生：缺列时开库抛
  `NeedSetup`，由 `python -m pm_workbench.core.db_migrate upgrade <库>` 用
  `db_migrate.add_columns()` 补（同一把工具，会先备份）。

## 变量

- 〔N〕：新步骤的目标版本号 = 当前 `CURRENT_VERSION + 1`。
- 〔一句话〕：这一步做了什么（会写进 `MIGRATIONS` 的说明与本文表格）。

## 步骤

1. **判断要不要迁移**：纯补列用 `add_columns()`（不改 user_version）；
   改类型 / 改名 / 删列 / 回填 / 加约束才是迁移。
2. **写步骤函数**：`db_migrate._step_00N_<做了什么>(conn, ctx) -> None`
   - `ctx` 里有 `schema` / `new_id` / `fingerprint` / `snapshot_fields`；
   - **只允许操作"这个版本当时已存在"的列**：读旧行用 `row.keys()` 判空，
     不要假设后续版本才有的列；
   - 一步只做一件事；"为什么改"写进 `MIGRATIONS` 的说明文字与本文账本
     （按 AGENTS ①-6，函数级不写 docstring）；
   - **非主 schema 的表要自己建**：`ctx["schema"]` 只有 `projects` /
     `snapshots`；`recycled_*` 由 `ctx["recycled_schema"]`、
     `collections` / `collection_items` 由 `ctx["fav_schema"]` 提供，都要在
     往它们回填之前先 `executescript`。v1 步骤漏了这一步，导致"整数主键 +
     回收站/收藏夹有数据"的库迁移直接报 `no such table`（v5.7.0 修）；
   - 迁移期间外键已由引擎关闭、整段在一个事务里，**不要自己 commit**。
3. **登记**：`MIGRATIONS` 追加 `(N, "一句话", _step_00N_xxx)`，
   `CURRENT_VERSION = N`，并更新本文上面的版本账本。**同时**更新
   `db_migrate.detect_version()`——它按结构特征回推版本（丢版本号的 `.dump` 库
   全靠它）；漏改会让 dump 库被当成旧版重复迁移、或误盖成最新。
4. **留 golden 库**：把升级前的真实结构库存成 `tests/fixtures/db_v<N-1>.db`
   （几 KB），让"从历史版本升到当前"这条路径永久可回归。
5. **跑门禁**：

```bash
uv run python -m pytest tests/test_db_migrate.py -q
```

> 期望：末行 `NN passed`；其中包含"版本号与步数一致""每步有说明""文档表格与代码
> 双向对账""从 golden 库升级后数据完整"四类断言。

6. **真开库验证**（发布前人工）：拿一份旧库副本，`uv run python -m pm_workbench.ui list`
   确认能读出数据、`<库>.backup_YYYYMMDD_HHMMSS.db` 已生成。

## 验收

- [ ] `CURRENT_VERSION == len(MIGRATIONS)`，版本号连续无跳号。
- [ ] 新步骤有 docstring，本文账本已加一行。
- [ ] `tests/fixtures/` 有升级前的 golden 库，且"升级后数据完整"的断言通过。
- [ ] 迁移失败时：库回滚到迁移前、备份在、stderr 有版本号与备份路径。

## 失败与例外

- **用户报"数据库升级失败"**：看 stderr 里的版本号与备份路径；备份是迁移前原貌，
  可原样拷回继续用（旧程序照常能开）。
- **`user_version` 丢失**（`.dump` 恢复、手工重建）：结构已是 uuid 主键时，
  `migrate()` 会按结构特征直接盖章，不跑迁移；如果是别的半旧半新状态，
  宁可让它失败也不要猜。
- **库版本比程序新**：直接拒绝启动是设计行为，不要为了"能打开"去绕过——
  降级读新结构会静默丢数据。
