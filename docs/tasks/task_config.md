# 任务：配置体系（fields.json / quick_config / upgrade）

> 动 `fields.json` 的结构、`quick_config` 的任何子命令、或"升级老配置"时，先读这页。
> 数据侧红线见 [task_data_model.md](task_data_model.md)，配置驱动的运行时约定见
> [task_fields_config.md](task_fields_config.md)。

## 1. 配置里有两类内容，处理方式完全不同

这是 2026-12-06 用三份真实配置（`fields.json` + 两份 `example/`）实测后定下的口径，
**upgrade 的任何改动都必须遵守**。

### ① 案例/用户特定：只推导，不覆盖

`display_mainsheet` / `calendar_dates` / `search` / `templates` / `default_sort` /
`name_fields` / `status_closed`

- 有**前后继承关系**：列的顺序与别名、哪些字段进搜索、日历哪列算"跟进/关闭"、
  模板的列与 `kind`——这些只有客户自己知道
- 规则：**整段缺失时才按现有字段推导；已有就一个字不改**
- 反例（踩过）：给三份配置都塞 `status` 段。应用根本不读它（`status_options` 来自
  status 字段的 `choices`，`status_closed` 来自顶层键），等于往客户配置里写死数据

### ①.1 段内纯开关：只补缺、不覆盖（v6.25.0）

`search.fts_search`（搜索框默认勾不勾「索引搜正文」）贴在 ① 的 `search` 段里：
`search.fields` 是案例特定的（一字不改），但这个布尔项不改变任何已有内容。口径：

- 段存在但缺这一项 → **补 `false`**，并在升级清单里报
  `补开关默认值：search.fts_search`（以前段内补键不进清单，等于"动了但没说"）
- 用户已经设了 `true` → **永远保留**（这点与 ② 的"覆盖成最新默认"不同：
  它是用户偏好，不是产品决定）

### ② 显示与功能开关：直接覆盖成最新默认值

`ui` / `favorites` / `recycle_bin` / `analysis` / `backup` / `date_check` /
`calendar_mode` / `import_default_status`

- 与具体业务无关，**覆盖通常没有问题**（用户明确要求"放心按最新版本来"）
- 默认表里没有的、用户自加的键**原样保留**（只覆盖已知项，不删东西）

## 2. 代码里不许出现业务字段名字面量

判断标准：**把这个字面量换成别的字段名，产品还该正常工作**。做不到就是硬编码。
现状与来历见 AGENTS ⑨；具体位置：

| 用途 | 正确来源 |
|---|---|
| 全文索引索引哪些列 | `CFG.fts_fields`（`search.fts_fields`，缺省=所有 `text`/`longtext`） |
| 跟进正文字段 | `db._note_field_name()`（weekly 模板映射 → 约定名 → longtext → text） |
| 下次跟进日期角色 | `db.followup_field_name()`（`calendar_dates` 的 `followup` 项） |
| 项目名组合 | `CFG.name_fields`（缺省=前三个 text 字段） |

## 3. `quick_config` 子命令分工

| 子命令 | 干什么 | 会不会写盘 |
|---|---|---|
| `check [--path]` | 校验 + **configcheck 审计**（开关项是否还是最新默认值） | 否 |
| `explain <key>` | 解释某个字段或顶层键 | 否 |
| `init [--out]` | 生成**新**配置模板（`template_fields.json`） | 是（新文件） |
| `gui [--path]` | 图形编辑器：只改值，保存前校验并备份；工具栏有「补全配置…」 | 是（先备份） |
| `upgrade [--path] [--dry-run]` | 按上面两类规则补全/覆盖 | 是（先备份） |

`upgrade` 的产出必须**过 lint 才落盘**；校验不过就一行都不写。
统一格式化（`format_data`）按 `KEY_ORDER` 重排顶层键，但 **`_xxx说明` 键跟着它所在
的那一段走**——v6.25.0 以前它们会被统一甩到文件末尾，跑一次 upgrade 就把
"这段是什么意思"和它解释的段拆散了。

## 4. configcheck 的口径

`check` 里同时做两件事，**结论要分开**：

- **错误**（缺段、类型不对、引用不存在的字段…）：退出码 1，挡人
- **落后**（开关项不是最新默认值）：只提示，不挡；`upgrade` 之后提示自动消失
- 段内缺失的纯开关（如 `search.fts_search`）同样由 `upgrade` 补，并写进升级清单

新增任何"版本演进中加过的配置段"时，两处都要动：

1. `upgrade_core.FEATURE_DEFAULTS`（或 `DERIVED`）
2. `config_rules.validate_config_issues`（能指出错在哪个键）

## 4.1 加了一个配置键，就一定要问"upgrade 认不认得它"（v6.25.0 教训）

**打脸现场**：给主窗口加了 `search.fts_search`（搜索框默认勾不勾全文索引），
`config.py` 读它、`config_rules` 校验它、`FIELDS-CONFIG.md` 写了它——
**唯独忘了 `quick_config`**。结果：

| 漏的地方 | 后果 |
|---|---|
| `_search()` 对已存在的 `search` 段"一个字都不动" | 新键**永远不会**被补进老配置，用户升级完还是得手点 |
| `FILL_ONLY` / `FEATURE_DEFAULTS` 里没有它 | `check` 的审计**报不出来**，等于这个键对老配置不存在 |
| `plan()` 只列顶层新增键 | 段内补键时清单是空的——"升级了但没说动了什么" |
| `format_data()` 把未知键追加到末尾 | `_xxx说明` 被甩到文件末尾，跑一次 upgrade 说明就和段落分家 |

**所以，动配置键时的完整清单**（顺序照着做，一步都别省）：

| # | 改动 | 位置 | 漏了会怎样 |
|---|---|---|---|
| 1 | 运行时读它 | `core/config.py`（`CFG.xxx` + 缺省值） | 配置写了没人读，等于没加 |
| 2 | 校验它 | `core/config_rules.py` | 写错类型不报错，静默按"没配"处理 |
| 3 | **决定它属于哪一类** | `upgrade_core`：`DERIVED`（案例特定）/ `FILL_ONLY`（段内开关，只补缺）/ `TOGGLE_DEFAULTS`（纯开关，覆盖）/ `KEY_ORDER`（排序位置） | 老配置永远补不上；审计报不出来 |
| 4 | 新模板要不要带 | `quick_config/init_core.build_template()` | `init` 出的模板缺这一项，新用户看不到 |
| 5 | 人话解释 | `FIELDS-CONFIG.md`（§10.x 的表格行 + 示例） | 用户得读代码才知道有这个键 |
| 6 | 三份真实配置跟着升 | 跑 `upgrade --path ...`（`fields.json` + 两个 `example/`） | 仓库自带的形态落后于代码，拿它当样例的人踩坑 |

**怎么判"属于哪一类"**（一句话）：

- 它跟**客户的业务内容**绑定吗（哪些字段、哪几列、什么顺序）→ `DERIVED`，只推导不碰
- 它是**用户偏好**吗（默认视图、默认勾不勾）→ `FILL_ONLY`，只补缺、永不覆盖
- 它是**产品决定**吗（收藏夹/回收站默认开不开）→ `TOGGLE_DEFAULTS`，覆盖成最新

**已有守门**：`test_upgrade_on_real_configs_adds_only_what_is_used`（真实配置只加不改）、
`test_upgrade_is_idempotent_and_formats_cleanly`（重复跑一字不变）、
`test_format_keeps_note_keys_next_to_their_section`（说明键跟随）、
`test_audit_reports_missing_fts_search`（段内缺项能报出来）。
**它们只管"已经想到的键"**——新键漏了第 3 步，测试全绿也发现不了。这一步只能靠人。

## 5. 校验归属：只许 quick_config 说了算（v6.18.2 准则）

| 要求 | 落地位置 | 守门 |
|---|---|---|
| 规则只有一份 | `core/config_rules.validate_config_issues()` | `config.py` 与 `lint_core` 都调它 |
| 读文件只有一个入口 | `quick_config/lint_core.load(path)` | `test_fields_json_only_read_through_one_gate` |
| 合法读取方只有两个 | `core/config.py`（启动）+ `lint_core.load()`（工具） | 同上 |
| 写盘前必须校验 | `upgrade` / `init` / `gui` 保存前跑 lint | 不通过不写盘 |
| 坏文件给人话 | 行号 + 列号 + 片段 + 怎么办 | `lint_core.format_issue` |

新增一条配置规则时：**只改 `config_rules`**，然后跑
`quick_config check` 与 `pytest tests/test_config.py`，两处看到的文案应当一致。

## 6. 验收（每次改 upgrade 都要跑）

```bash
uv run python -m pm_workbench.tools.quick_config check
uv run python -m pm_workbench.tools.quick_config upgrade --path fields.json --dry-run
uv run python -m pm_workbench.tools.quick_config upgrade --path example/qiuzhi_fields.json --dry-run
uv run python -m pm_workbench.tools.quick_config upgrade --path example/shiyan_fields.json --dry-run
uv run python -m pytest tests/test_quick_config_upgrade.py tests/test_config.py -q
```

- 三份**真实**配置再跑 upgrade 必须"配置已经完整"（幂等）
- `tests/test_quick_config_upgrade.py::test_upgrade_on_real_configs_adds_only_what_is_used`
  是这条的守门人：谁再往 upgrade 里加凭空造段的逻辑，它立刻红
