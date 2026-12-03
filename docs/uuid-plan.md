# 方案：主键改 UUID（阶段二 · 线 2 第 1 步，实施前评估）

> 状态：**待审定**。按开发计划 4.1，评估审定后才动实施代码。
> 排期按用户最新裁定：**先 UUID，后迁移脚本**（迁移脚本负责把旧库升上来）。

## 1. 目标与边界

- 项目 / 快照 / 回收站三组表的主键从自增整数换成 UUID。
- 只换标识符，**不动**表结构的其他部分（字段、索引、业务列平铺都不变）。
- 不引入新依赖（标准库 `uuid`）。
- `_reconcile_columns`（按配置补列）职责不变，与本次改动正交。

## 2. 现状盘点（2026-12-03 实测）

| 位置 | 现状 |
|---|---|
| 表定义 | `projects.id INTEGER PRIMARY KEY AUTOINCREMENT`、`snapshots.id` 同、`snapshots.project_id INTEGER REFERENCES projects(id)`、回收站三表同构 |
| 代码里 id 的处理 | `db.py` 72 处、`db_recycled/recycled_core.py` 26、`main.py` 17、`reader.py` 12、`db_append/append_core.py` 10、`db_copy/copy_core.py` 8、`editor.py` 8、`workbench_ui/bench_core.py` 6、`db_analysis/*` 8 |
| 写入路径 | `create_project` / `_insert_snapshot` 靠 `cur.lastrowid` 取新 id |
| 跨库路径 | `db_copy` / `db_append` 复制时"在目标库拿全新 id"，`db_split` 按 id 分组写新库 |
| CLI 参数 | `db_copy <A.db> <B.db> <pid...>`、`db_recycled --restore ID`、`db_assign --pids` 类参数都按整数解析 |
| 外部可见 | 导出 xlsx 的 ID 列、列表"#12"、收藏夹项、回收站列表 |
| 测试 | 18 处写死整数 id（`run_ui(... "follow", "1")` 这类） |

## 3. 需要你拍板的五个决定

| # | 问题 | 我的建议 | 备选 |
|---|---|---|---|
| 1 | UUID 形式 | `uuid.uuid4().hex`（32 位小写十六进制，无横线） | 带横线 36 位（可读性好一点，占宽多 4 字符） |
| 2 | 列类型 | `TEXT`（SQLite 无原生 uuid） | BLOB（省 4 字节，调试不可读，不建议） |
| 3 | 排序依据 | 用 `created_at` / `snapshot_at` 排序，`id` 不再承担"天然有序"的职责 | 保留一个内部自增 `seq` 列做排序（多一列，迁移更复杂） |
| 4 | 主键形状 | **已定：方案 B** —— `project_id` 拌进快照哈希，`id` 保持全局唯一，主键形状不动 | 方案 A 复合主键 `(project_id, id)`（要给 `current_id` 的 13 处 join 全加条件，放弃）；方案 C 内部自增 seq + 哈希列（多一套标识，放弃） |
| 5 | 旧库打不开期间的体验 | `Database` 探测到"整数主键的旧库"时**直接报明确错误**（"此库是旧版本结构，需要迁移"），不静默写坏 | 自动就地升级（那就是把迁移脚本提前，与你的排期相反） |

> 第 5 条决定了中间态：合了 UUID 之后、迁移脚本合入之前，**旧库打不开**（有明确报错，不损坏）。
> 开发期只有一个本地 `sales_pm.db`（你刚删掉），所以风险可控；如果你希望这段时间旧库仍能读，
> 我可以把"只读打开"作为降级路径，但会多一层分支。

## 3.1 已定案的实现口径（v5.2.0）

```python
def new_id() -> str:                     # 项目 ID：随机
    return uuid.uuid4().hex              # 32 位小写 hex

def snapshot_fingerprint(project_id, snapshot_at, fields) -> str:
    # sha256(project_id  snapshot_at  按字段名排序的 name=typed_repr)
    return sha256(...).hexdigest()[:32]
```

- `snapshot_at` 由 Python 生成，**微秒精度**（`isoformat(sep=" ", timespec="microseconds")`），
  因为它进哈希必须可复现；
- `_typed_repr` 带类型标签：`<null>` / `<s>`（空串）/ `<n>0` / `<f>1.5` / `<t>文本`，
  保证 v3.13.0 的 None / "" / 0 三者不撞；
- `changed_by` / `change_summary` **不参与哈希**；
- 写入时若算出同 ID → 报错"这条跟进与已有快照完全相同"，不静默写第二条。

## 4. 改动点清单

| 文件 | 改动 |
|---|---|
| `db.py` | schema 三个 id 列改 TEXT；新增 `new_id()`；`create_project` / `_insert_snapshot` 生成 uuid（不再 `lastrowid`）；`current_id` 列类型 TEXT；回收站搬运时的 id 处理（原 id 空闲则原位放回 → 改成"uuid 不冲突则原样"）；列表排序去掉对 id 的依赖 |
| `db_recycled/recycled_core.py` | `restore_project` 的"原 id 空闲则原位放回，否则重编 id"逻辑改为 uuid 语义（几乎总能原位放回）；`_cmd_list` 的 id 展示 |
| `db_copy/copy_core.py`、`db_append/append_core.py` | 复制时在目标库生成新 uuid；`pids` 参数接受字符串 |
| `db_split/split_core.py` | 按新 uuid 写库；文件名配方里的 `key` 不变 |
| `db_assign/*` | `--pids` / 全库赋值的 id 处理 |
| `main.py`、`reader.py`、`editor.py` | 列表"#12"展示、收藏夹项、双击打开、删除确认里的 id；`--set id=...` 这类 | 
| `workbench_ui/*` | `show <pid>` / `follow <pid>` 参数改字符串；表格 id 列宽 |
| `db_analysis/*` | 按 `project_id` 分组的地方确认类型无关（预计零改动，需回归） |
| `tests/*` | 18 处写死整数 id → 改成"创建时拿返回值"；conftest 夹具调整 |
| `FIELDS-CONFIG.md`、各 README | CLI 参数说明里的 `<pid...>` 改成 `<项目 ID>`，示例换 uuid |

## 5. 实施切片（同一分支，按顺序提交）

| 片 | 内容 | 验证 |
|---|---|---|
| S1 | `db.py`：schema + `new_id()` + CRUD + 排序 | `tests/test_db.py` 绿 |
| S2 | 回收站（`recycled_core` + GUI 展示） | `test_db.py` 回收站用例 + `test_submodule_cli` |
| S3 | 跨库三件（copy / append / split）+ assign | 各自 CLI 用例 |
| S4 | GUI / CLI 参数与展示 | `test_workbench_ui` / `test_main_cli` / `test_gui_layout` |
| S5 | 分析层回归（预计零改） | `test_db_analysis` |
| S6 | 测试夹具与 18 处写死 id | 全量 |

每片都跑 `uv run mypy .` + 全量 pytest；全绿后再开 PR 给你审。

## 6. 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| 中间态旧库打不开 | 你本地的旧库暂时不可用 | 明确报错 + 备份提示；迁移脚本紧随其后 |
| 导入 xlsx 里旧 ID 失效 | 用 ID 做外部引用的表格会对不上 | 导入本来就忽略 ID 列（按行新建），导出 ID 仅供人看；CHANGELOG 记一句 |
| 测试大面积返工 | 18 处写死 id + 若干断言 `#1` | 先改夹具，让"新建即拿 id"，用例跟着拿返回值 |
| `lastrowid` 假设散落 | 漏改会写坏库 | 全仓 grep `lastrowid`，只允许出现在迁移/自增辅助里 |

## 7. 验收

- 全量 pytest 绿（当前基线 312 passed / 2 skipped）+ mypy 全绿；
- 新建库的 `projects.id` 是 32 位 hex；`snapshots.project_id` 与之一致；
- 复制 / 追加 / 拆分 / 赋值四件工具在新库上往返可核（含历史快照数）；
- 导出 → 导入往返后项目数与快照数不变；
- 旧结构库打开时报明确错误，且库文件字节未变（可用 sha256 比对）。
