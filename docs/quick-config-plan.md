# 方案：人性化配置（阶段三，实施前评估）

> 状态：**待审定**。按开发计划第 5 节，方案审定后才动实施代码。
> 目标读者：客户（无编程基础）、实施 / 售后、后续接手的人。
> 依据：2026-12-03 在 `f88c2ce` 上实测的现状。

## 1. 目标与边界

- **做**：让不写代码的人能改 `fields.json`——改得对（有注释可看）、改错了知道
  错在第几行、怎么改（友好报错）、能提前自检（校验入口）。
- **不做**：换掉 `fields.json` 这个数据源；不改 `config.CFG` 的消费语义
  （GUI / CLI / 子模块读取方式不变）；不提供 `--db` 这类路径参数（沿用
  "库锚定 `fields.json` 同目录"）。
- **不做**（本阶段）：一次性把配置改成"图形化配置中心"。理由见 §6。

## 2. 现状盘点（实测）

| 项 | 现状 |
|---|---|
| 文件体量 | `fields.json` 431 行，32 个顶层键，12 个字段；`example/` 另有两份示例 |
| 注释方式 | `_` 开头的键当注释：顶层 12 个（如 `"_name_fields说明": "项目名由哪几列按序拼接…"`），`fields` 项内 1 个 |
| 注释的生效机制 | `config.py:237` 只剔除 **`fields` 项内**的 `_` 键；顶层 `_` 键**代码从不读取**，等于惰性注释 |
| 校验器 | `config.py:43 validate_config_data(data) -> list[str]`，只回错误文本，**不含位置** |
| 校验入口 | `main.py:1587 _run_check_config()` / `main.py:1648 --check-config`；**只校验锚定目录下的那一份**，没有 `--path` |
| 依赖 | `pyproject.toml` 只有 openpyxl / scipy / windows-toasts（可选 matplotlib）；**没有 PyYAML**；`requires-python >= 3.9`，**没有 `tomllib`（3.11+ 才有）** |
| 人读文档 | `FIELDS-CONFIG.md` 377 行，逐键说明——但它是**文档**，改配置时人得在编辑器和文档之间来回切 |

### 2.1 三类报错原文（这版最该修的东西）

**① JSON 语法错**（用户最常犯：多一个逗号）

```
Expecting property name enclosed in double quotes: line 2 column 12 (char 13)
```

英文、无中文、不说"这一行多了个逗号"、不打印出问题的上下文行。

**② 配置语义错**（中文，但没有位置）

```
- 字段 start_date 的 type 无效：'txt'（可选：date/int/float/text/choice/status）
- fields 里字段名重复：customer
- 缺少 status_closed 段（允许空数组 []，但段必须在）
- calendar_dates 的 start 绑定的字段必须是 date 类型：start_date
```

措辞已经不错，缺的是**在第几行**。「字段名重复：customer」也没说是第几项和第几项
重复——431 行里靠肉眼找，客户会直接放弃。

**③ 校验入口够不着**

客户改的是"我电脑上这份"，`--check-config` 却只认软件目录下的那一份。想校验
手上这份，得先覆盖过去，或者喊人跑一段 `_run_check_config(path=...)` 的内部代码。

## 3. 拍板结果（用户 2026-12-03）

| # | 问题 | 结论 |
|---|---|---|
| 1 | 配置格式 | **维持纯 JSON + `_` 键注释**（方案 A）。用户原话："JSONC 完全是画蛇添足"。自写解析器不做、尾逗号不容忍、注释不新增语法——**本阶段唯一的格式相关收益是"行号级友好报错"** |
| 2 | 与 `fields.json` 的关系 | **单向只读**：软件读配置、校验、给建议；写回仍由人编辑文件 |
| 3 | 校验报错怎么带位置 | **位置扫描器**：不重写解析器，在 `json.loads` 之后跑一遍轻量扫描，记下每个键的行号（`fields[3].type` → 行号），校验器报错带上 `第 N 行` + 片段 + 期望值 |
| 4 | 模块边界 | **新子包 `quick_config/`**，与 `db_copy` / `db_merge` 同构；`config.py` 只在最后一步换成新内核 |
| 5 | `check` 命令与库列预检 | **都做**：`check` 是客户自检入口；`check` 顺带做"库列兼容性预检"（`fields.json` 的字段 vs 库里已有的列，提示"新增 N 个字段，需要跑 db_migrate upgrade 补列"） |
| 6 | `--annotate` | **砍掉**：它原本是把 `_xxx说明` 转成 `//` 注释的 JSONC 版本；格式不动，它就没有存在意义 |

> 迁移成本因此为零：现有 `fields.json` 一个字节都不用改。

## 4. 落成什么样

### 4.1 客户侧看到的三条命令（`python -m pm_workbench.tools.quick_config ...`，exe 里做成 shim）

```bash
python -m pm_workbench.tools.quick_config check                 # 校验锚定目录的 fields.json
python -m pm_workbench.tools.quick_config check --path 我的配置.json   # 校验手上这一份
python -m pm_workbench.tools.quick_config explain city          # 某个键/字段是干什么的、能填什么
```

`check` 通过时退出码 0，失败 1；错误**一律中文 + 行号 + 片段 + 怎么改**：

```
配置第 37 行有语法错：这里多了一个逗号
  36 |   "type": "text",
  37 |   "label": "城市",
  38 | },
     ↑ 建议删掉第 37 行末尾的逗号，或补一个键值对

配置第 12 行：字段 customer 重复定义了（第 12 行与第 4 行同名）
  12 |     "name": "customer",
      ↑ 字段名必须唯一；改名，或删掉多余的那一项

配置第 88 行：calendar_dates 的 start 绑定到了「开始日期」，但它的 type 是 text
  88 |     "field": "start_date",
      ↑ 日期类别只能绑定 type=date 的字段；把该字段的 type 改成 date
```

### 4.2 位置扫描器怎么做（`parse_core.py`）

- 输入：文件文本；输出：`(data, pos)`，`pos[键路径] = 行号`，路径形如
  `fields[3].type`、`calendar_dates[0].field`、`ui.io.import_format`。
- **不自己解析 JSON**：`json.loads` 负责语法，扫描器只在文本上走一遍，跟踪
  字符串/对象/数组的嵌套，把"键名"与它所在的行号配对。因为不承担取值语义，
  它比自写解析器短得多（约 100 行）也稳得多。
- 语法错交给 `json.loads` 的 `JSONDecodeError`（它带 `lineno` / `colno`），
  只做**中文翻译 + 片段 + 建议**：尾逗号、缺逗号、少冒号、字符串没闭合、
  中文标点（`，` `“”`）等都是客户实际会踩的。
- 与 `json.loads` 的一致性天然成立（它就是唯一解析器）——测试只需验证
  "同一个文件，扫描器给的行号指对了键"。

### 4.3 校验器怎么改（`lint_core.py`）

`validate_config_data()` 的**规则一条不改**，只把返回值从 `list[str]` 升级成
`list[Issue]`：`Issue = (行号, 级别, 消息, 修复建议)`。`config.py` 启动路径保持
"取 `Issue.消息` 拼成现有格式"，`ValueError` 的文案与退出行为不变——现有测试
（`test_config`）应原样通过。

### 4.4 与 `_` 键注释的关系

**只有它了**。格式不动意味着 `_xxx说明` 就是本项目唯一的"注释"机制，继续
忽略、继续保留；`explain` 命令把 `_` 键里的说明与字段语义合起来展示。

## 5. 分步实施（每步一个小 PR，任何一步都可单独回退）

| 步 | 内容 | 验收 |
|---|---|---|
| S1 ✅ | `quick_config/parse_core.py`：位置扫描 + 语法错中文翻译（v5.14.0 已完成） | `fields.json` / `example/*.json` 的键路径行号全部指对（取该行看是否含该键）；6 类语法错 + 中文标点都有中文提示；17 个用例 |
| S2 ✅ | `config.py` 拆出 `validate_config_issues()`（带键路径）＋ `quick_config/lint_core.py`（行号 + 片段 + 建议）（v5.15.0 已完成） | 四类典型错误（重复字段 / type 非法 / 日期类别绑错 / 缺段）都指对行；lint 消息与启动路径逐字一致 |
| S3 ✅ | `check [--path]` + `check --db`（库列预检，只读）+ `explain` + `quick_config/README.md`；`FIELDS-CONFIG.md` 顶部加命令与期望（v5.16.0 已完成） | 14 个用例；库预检用 `mode=ro` 打开并断言库文件 mtime 不变 |
| S4 ✅ | 启动路径改走 `parse_core`（语法错带行号、语义错补"（第 N 行）"）；`--check-config` 同口径；校验规则抽到 `config_rules.py` 断掉"配置坏了就 import 不了规则"的循环（v5.18.0 已完成） | 全量测试 + `--check-config` 与 `quick_config check` 输出一致；mypy 全绿 |

（原 S5 `--annotate` 已砍。）

## 6. 图形编辑器：从"暂不做"改成"只做安全子集"（v5.19.0）

原计划本阶段不做 GUI 编辑器（理由：GUI 都在 main.py、阶段四要重构、客户改配置
频率低）。用户明确要"带检查的编辑器"后，按**方案 B**落地——关键是把范围砍到
"只改值"：

- **能改**：产品名/库名、字段的 label/choices/max_lines、**新增字段**（纯增量，
  补列需显式跑 db_migrate）、日历类别的显示名/颜色/是否上日历、开关类
- **不能改**：字段 `name`（改名等于换列，历史数据看不到）、字段 `type`（历史值
  可能不再合法）、删字段、`status` 字段、日历类别的 key 与绑定字段、
  `templates` 与 `display_mainsheet` 顺序——这些一律灰掉并给一句理由
- **写回**：全量重写，但 `_` 注释键与键顺序原样保留（`json.dumps(indent=1)`，
  与仓库里的 fields.json 同格式）
- **三保险**：改完先校验（不合法拒绝保存）→ 弹 diff 让人确认 → 写前备份
  `fields.json.bak_时间戳`（保留最近 10 份）

这样做仍然绕开了原来的两个顾虑：编辑器是独立子包、不碰 `main.py`（阶段四重构
时基本不用搬）；写回只动值，不涉及"保留任意手写格式"的难题。

结构编辑（增删字段之外的结构改动）仍留给手工编辑 + `check` 自检。

## 7. 风险与对策

| 风险 | 对策 |
|---|---|
| 位置扫描器把行号指错 | 不承担取值语义，只跟踪嵌套；用 `fields.json` 与 `example/*.json` 全路径断言"行号上的文本确实是该键" |
| 位置映射在重复键时指错行 | 重复键本身是错误，直接报"第 X 行与第 Y 行同名" |
| 老客户习惯 `_` 键注释 | 不迁移、不强制，两种注释共存 |
| `config.py` 换内核导致启动行为变化 | S4 单独一个 PR，只换 `json.load` → `parse_core.load`，全量测试守门 |

## 8. 已定与未定

**已定**（见 §3）：格式维持纯 JSON、单向只读、`quick_config/` 子包、
`check` 与库列预检都做、`--annotate` 砍掉。

**还没定的一件事**：`check` 通过时的输出要多详细？
- a 只打「配置校验通过：fields.json 无错误」；
- b 再列一份摘要（字段数、状态字段、日历类别、回收站/收藏夹开关）；
- c 在 b 之上再做提示级检查（如"status_closed 里的值都不在 status 的可选值里"）。
我推荐 **b**：客户跑 check 是为了确认"我改的东西被认了"，摘要比一句话有说服力；
c 属于新规则，容易误报，先不做。
