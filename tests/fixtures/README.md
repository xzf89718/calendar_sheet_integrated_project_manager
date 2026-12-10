# tests/fixtures · 迁移用的 golden 库

这些 `.db` 是**历史版本的真实结构**，用来让"从任意历史版本升到当前"永久
可回归。迁移的坑几乎都在结构差异上——代码临时拼一个库测不出来，v5.7.0 就
这么漏掉了"旧库带回收站/收藏夹数据时直接崩"。

| 文件 | user_version | 结构 | 用来验证 |
|---|---|---|---|
| `db_v0_legacy.db` | 0 | 整数主键（v5.2.0 之前），无 `parent_id`、无 `deletions` | 完整阶梯 1→2→3：uuid 化 + 墓碑回填 + 父链回填 |
| `db_v1.db` | 1 | uuid 主键（v5.3.0），有 `deletions`，无 `parent_id` | 早期手工产物，v5.3.0 那次迁移的落地形态 |
| `db_v2.db` | 2 | uuid 主键（v5.4.0 ~ v5.6.0），有 `deletions`，无 `parent_id` | 跑 v3+v4：补 `parent_id` 并回填链，再建父指针表 |
| `db_v3.db` | 3 | uuid 主键（v5.7.0），有 `parent_id`，无 `snapshot_parents` | 只跑 v4：建 `snapshot_parents` 并把 `parent_id` 抄成 `seq=0` |

三个库装着**同一批业务数据**，便于横向比较：

- 3 个项目（2 进行中 / 1 已关闭）+ 6 条快照（3 / 1 / 2 条）
- 回收站 1 个项目：2 条快照 + 1 条收藏夹索引（`recycled_collection_items`）
- 收藏夹 1 个夹子「重点跟进」：2 项（都指向活着的项目——已删项目的索引由
  回收站那张表存，主表不留指向回收站的引用，这是 `_recycle_project` 的规则）

时间戳与 id 全部写死，重跑产物逐字节一致（SQLite 版本变化除外）。

## 怎么重新生成

```bash
uv run python tests/fixtures/make_db_fixtures.py
```

`db_v0_legacy.db` 与 `db_v2.db` 由脚本生成；`db_v1.db` 是 v5.3.0 时期的手工
产物，脚本不重建它（它的价值就是"当时真的长这样"）。

## 什么时候要加一个新的

**每次加了迁移步骤（`db_migrate.MIGRATIONS` 多一行）就加一个**：把升级前的
真实结构存成 `db_v<N>.db`。步骤是：

1. 在 `make_db_fixtures.py` 里加 `_v<N>_schema()` + `build_v<N>()`，
   在 `BUILDERS` 里登记；
2. 跑脚本生成；
3. `tests/test_db_migrate.py` 的 `test_upgrade_from_each_golden_fixture`
   是参数化的（glob `db_v*.db`），**新文件会自动被带上**，不用改测试；
4. 本文档表格加一行。

## 断言口径

测试只认**行数**与**链的完整性**，不认具体 id：

- 迁移前后 `projects` / `snapshots` / `recycled_projects` /
  `recycled_snapshots` / `collections` / `collection_items` 每个表行数不变；
- 每个项目都有 `current_id` 能读出来；
- 主表与回收表的父链都是「首条 NULL，其余逐条相扣」；
- 版本号到 `db_migrate.CURRENT_VERSION`，且动过结构时留了备份。

为什么不对 id 做断言：v0 走 uuid 化会重编项目 id（`new_id()`），快照 id 由
"新项目 id + 时间 + 内容"重算，这是设计，不是丢失。

## test_fields.json（v6.29.1）

冻结的测试用 `fields.json`：`copy_pkg()` 把它写进每个子进程沙箱，替换掉仓库根目录
那份。原因是开发者本机经常把仓库当数据目录用（自己的 fields.json / sales_pm.db），
而按字段名造数据的 CLI 用例不该被本机配置左右。

**改产品默认字段时同步这里**；仓库配置本身是否合法由 `test_config` /
`test_quick_config_parse` 直接读根目录文件保证。
