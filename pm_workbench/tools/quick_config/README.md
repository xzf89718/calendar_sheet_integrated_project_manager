# quick_config —— 把 `fields.json` 读给人听

<img src="../../../figure/gui/quick_config.png" alt="quick_config 图形编辑器：只改值，保存前校验并自动备份">

改配置不用改代码，但改错了要能看懂错在哪。这个子包做五件事：**校验报错带行号**、
**字段/键能查说明**、**图形编辑器（只改值）**、**生成配置模板**。配置格式没动——
还是纯 JSON，`_` 开头的键照旧当注释。

## 四条命令

```bash
# ① 校验（默认校验程序目录下的 fields.json）
python -m pm_workbench.tools.quick_config check
python -m pm_workbench.tools.quick_config check --path 我的配置.json
python -m pm_workbench.tools.quick_config check --db 我的库.db          # 顺带做库列预检

# ② 查某个字段 / 顶层键是干什么的
python -m pm_workbench.tools.quick_config explain city
python -m pm_workbench.tools.quick_config explain recycle_bin
python -m pm_workbench.tools.quick_config explain ui.io

# ③ 图形界面（只改值，保存前校验、写前备份）
python -m pm_workbench.tools.quick_config gui
python -m pm_workbench.tools.quick_config gui --path 我的配置.json

# ④ 生成一份新的配置模板（换产品时的起点）
python -m pm_workbench.tools.quick_config init
python -m pm_workbench.tools.quick_config init --out template_fields.json --force
```

退出码：`0` 通过 / `1` 业务错误（校验没过、找不到键；原因进 stdout 或 stderr）/
`2` 参数错误。

## 校验长什么样

```
配置校验未通过：2 处问题
第 16 行：fields 里字段名重复：start_date
   ↑ 字段名必须唯一；改名，或删掉多余的那一项
  >>   16 | "name": "start_date",
第 375 行：calendar_dates 的 start 绑定的字段必须是 date 类型：start_date
   ↑ 日期类别只能绑定 type=date 的字段
  >>  375 | "field": "start_date",
```

- **语法错**（尾逗号、缺逗号、少冒号、字符串跨行、多一个 JSON、中文标点）也会带
  行号 + 三行上下文 + 怎么改；
- **段级问题**（缺 `status_closed`、根节点不是对象）没有行号，显示「（整个文件层面）」；
- 启动程序时看到的那份错误清单与这里**同一套规则、同一份文案**。

## 库列预检（`check --db`）

**只读**：不建库、不迁移、不改文件。把 `fields.json` 的字段与库里
`snapshots` 表的列对一遍：

```
库预检：库里的 snapshots 表缺 1 个字段对应的列：budget
库预检：  补齐要显式跑一次迁移工具（v6.2.0 起开库不再自动补列）：
库预检：  python -m pm_workbench.core.db_migrate upgrade "库路径"
库预检：库里有 1 个列在 fields.json 里已不存在：qty
库预检：  可能是字段改名：旧数据还在那一列里，本工具不搬；SQLite 不支持删列
```

`check` 同时守住**字段名的规矩**（v6.3.0）：只能是英文标识符、不能与程序保留
列名（`id` / `project_id` / `snapshot_at` …）重名、不能是 SQL 关键字、
重名不分大小写——详见 `FIELDS-CONFIG.md` 10.3.1。

## 图形编辑器（`edit`）

四个页签：**基本信息**（产品名 / 库名）、**字段**（label、choices；name 与 type
只读）、**日历类别**（显示名、颜色、是否上日历；key 与绑定字段只读）、
**开关与界面**（图标、启动视图、导入导出格式、每日条数、收藏夹、回收站）。

**能改什么、不能改什么**：

| 能改 | 不能改（灰掉并给理由） |
|---|---|
| 产品名、库名 | 字段 `name`（改名等于换列，历史数据看不到） |
| 字段的 label / choices / max_lines | 字段 `type`（历史值可能不再合法） |
| **新增字段**（纯增量，需跑 `db_migrate upgrade` 补列） | 删字段、改 `status` 字段 |
| 日历类别的显示名 / 颜色 / 上不上日历 | 日历类别的 key 与绑定字段 |
| 开关类：图标、视图、格式、每日条数、收藏夹、回收站 | `templates`、`display_mainsheet` 顺序 |

保存是**三保险**：① 改完先跑一遍校验，不合法直接拒绝并列出问题；
② 弹窗列出"改了哪些项、旧值 → 新值"，确认才写；③ 写前自动备份
`fields.json.bak_时间戳`（保留最近 10 份）。

## 模板（`init`）

`python -m pm_workbench.tools.quick_config init` 生成 `template_fields.json`：一份能直接过校验、
带 `_` 说明键的最小配置（一个文本列、金额、日期、状态列 + 四个法定日历类别）。
换产品时复制它、改成自己的字段，再 `check` 一遍即可。默认不覆盖已有文件。

## 文件

| 文件 | 职责 |
|---|---|
| `parse_core.py` | 位置扫描（键路径 → 行号）+ 语法错中文翻译 |
| `lint_core.py` | 规则带上行号 + 出错片段 + 修复建议（规则本体在 `config_rules.py`） |
| `edit_core.py` | 编辑器内核：可编辑模型、改值、写回（校验 + 备份） |
| `edit_gui.py` | 编辑器界面（Tkinter，四个页签） |
| `init_core.py` | 生成配置模板 |
| `__main__.py` | `check` / `explain` / `edit` / `init` 四条命令 |

## 为什么不是 JSONC

配置格式维持纯 JSON + `_` 键注释（用户 2026-12-03 定的口径）。JSONC 要自写解析器、
要容忍尾逗号，收益只是"注释能写成 `//`"；而客户真正踩的坑是**改错了不知道错在哪**，
所以只做行号级报错。校验规则与配置口径见 [docs/tasks/task_config.md](../../../docs/tasks/task_config.md)。

## 补全 / 升级配置（v6.15.0）

老配置只有表格名和字段，缺 `display_mainsheet` / `calendar_dates` / `search` /
`templates` / `status` 这些段落时，不用手写：

```bash
quick_config upgrade --dry-run     # 只看会补哪些段落，不写盘
quick_config upgrade               # 补上（先备份 fields.json.bak_<时间>）
```

- **只加不改**：已存在的键一个都不覆盖，你调过的 alias / 开关原样保留
- 补全规则：列 = 全部字段（alias 取 label）；日历 = 所有 date 字段；
  搜索 = 所有 text/longtext；status 段取第一个 status 字段的 choices
- **新功能检测**：`FEATURE_DEFAULTS` 列出「开关类」配置段（`favorites`、
  `recycle_bin`、`calendar_mode`、`backup`、`import_default_status`、`date_check`、
  `ui`、`analysis.health`），缺哪段由 `missing_features()` 点名；`check` 末尾还会
  用 `audit()` 报"不是最新默认值"的开关（只提示，不改）
- **不在检测范围**：`search` / `templates` / `display_mainsheet` 这类**案例特定**的段
  ——缺了不算缺陷（升级时只按字段类型推导，绝不覆盖你调过的值）
- **统一格式化**：键按固定顺序排列（`product_name` 最前、`analysis` 最后），
  两格缩进、行尾 LF——两次运行结果一字不变
- 产出必须过 `lint` 才落盘；校验不过就一行不写

## 约定名：`followup_note`（跟进记录的正文字段）

工具需要知道"哪一列是跟进正文"（周报模板、待跟进清单的"最后一条记录"、健康度的摘要都靠它）。
判定顺序是**四层退让**，实现在 `core/config.py` 的 `CFG.note_field`（全仓唯一一份）：

| 顺序 | 依据 | 说明 |
|---|---|---|
| ① | 字段名叫 **`followup_note`** | 约定名，最可靠；老配置都这么写 |
| ② | 已有 weekly 模板里第一个 `text`/`longtext` 列 | 客户自己在模板里指过 |
| ③ | 第一个 `longtext` 列 | 类型退让 |
| ④ | 第一个 `text` 列 | 再退让 |
| — | 都没有 → **留空** | 宁可不填也不猜（猜错会把客户名当跟进记录导出） |

`upgrade` 认不出时会在结果里提示，可用 `quick_config upgrade --note-field <字段名>` 指定。

**为什么要有约定名**：它是"同一个字段在不同产品形态里都叫这个名字"的最小成本约定——
不必再引入一层 `roles` 配置，客户看得懂自己的字段该叫什么。

## 准则：**校验 fields.json 是 quick_config 的职责**

- **规则只有一份**：`core/config_rules.validate_config_issues()`。
  `quick_config` 侧（`lint_core`）与启动侧（`core/config.py`）都调它，文案逐字一致；
  **别处不许再写一套判断**，新增规则只改 `config_rules`
- **读文件只有一个入口**：`lint_core.load(path) -> (data|None, result)`。
  语法错（带行号列号片段）与规则错都从它出来。
  除 `core/config.py`、`lint_core.py`、`core/parse_core.py` 外，
  全仓不许出现 `json.load(` —— 有守门测试盯着
- **只有两个合法读取方**：启动路径 `core/config.py`（必须能直接拉起程序）与
  工具路径 `lint_core.load()`（check / gui / upgrade / init 都走它）
- **写盘前必须校验**：`upgrade` / `init` / `gui` 保存前都跑 lint，不通过一个字不写
