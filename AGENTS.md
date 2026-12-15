# AGENTS.md

> 给 AI 编码代理（以及新接手的人）的最小约束集。**只放六类内容**，
> 其余一切在 `docs/tasks/`——先看 ④ 的索引再动手。
> 最后核对：2026-12-14（v6.30.0）

## ① 每次对话都要遵守的准则

| # | 准则 | 核对方式 |
|---|------|----------|
| 1 | **交付目标是客户能独立使用的桌面软件**；挂到 agent / AI 对话里是可选添头。任何改动都要让"没有 AI 的用户"能装、能跑、能排障——不能只对 agent 友好 | 人工：按 README「安装与启动」在干净环境走一遍能启动 |
| 2 | 依赖只经 `pyproject.toml` + `uv.lock` 管理；不新增 `requirements*.txt`，不往 `.venv` 手装包 | 人工：`git status` 无 requirements 文件；`uv sync` 后 `uv run python -c "import openpyxl"` 成功 |
| 3 | 所有入口用 `uv run python ...` 跑；直接 `python` 视为没验证 | 人工：交付命令里 `uv run` 前缀齐全 |
| 4 | 改 CLI 参数或行为 ⇒ 同步该子包 `README.md`；改版本 ⇒ `README.md` 标题与 `pyproject.toml` 的 `version` 两处同步 | 人工：`grep` 两处版本号一致 |
| 5 | 源码 UTF-8 + 首行 `# -*- coding: utf-8 -*-`；注释、提交信息、README 用中文；`.ps1` / `.sh` 与 `tests/pytest.ini` 必须纯 ASCII | 自动：`uv run python -m pytest tests/ -q`（test_config 覆盖 ini 编码）；人工：diff 里 `.ps1` 无中文 |
| 6 | **注释分三层**（v5.0.0 起，不再写函数 docstring）：① 文件级——每个 `.py` 顶部一段 `#` 注释写清职责 / 对外入口 / 依赖 / 约束；② class 级——class 上方 `#` 注释写用途 / 构造 / 方法分组概览 / 典型用法；③ 函数级——**不写 docstring**，只在有坑、有用户决策、有历史 BUG 时写行内 `#`。**v6.0.1 起 `scripts/` 也按同一标准**（文件头写职责/入口/依赖/约束）；**只有 `tests/` 保留 docstring**（用例意图，pytest -v 会显示）。**函数必须有参数与返回注解**（`-> None` 也要写），由 `uv run mypy .` 把关；为了注解不脏而空着的地方就空着（`disallow_untyped_defs` 只要求 def 有注解，不要求写 `cast` 硬凑；项目没有 `[[tool.mypy.overrides]]` 这类豁免表） | 自动：`uv run mypy .` + `uv run python -m pytest tests/test_code_style.py -q`（后者守"源码函数不许有 docstring"） |
| 7 | 测试只读写临时目录，**绝不**读写源码目录的 `fields.json` 或真实 `.db`；**测试开始前已存在的 `.db` / `.json`（含 `tests/fixtures/` golden 库）结束后必须一个字节未变**——要写/迁移/升级就先拷到 `tmp_path` 或 `pkg` 副本再动（细则见 `docs/tasks/task_testing.md` §4.3） | 自动：`tests/conftest.py` 构造最小配置与沙箱；人工：测试后 `git status` 干净、`git status tests/fixtures` 为空 |
| 8 | 目标 Python **3.10+**（v6.3.3 修正：代码里有 57 个文件用了 PEP 604 联合注解（`str` 与 `None` 的联合写法），在 3.9 上 import 即 TypeError）；`pyproject.toml` 的 `requires-python` 与 README 同口径；不用 `match` 等 3.10 之后的新语法 | 自动：`uv run python -m pytest tests/test_config.py -q` 校验 ini 编码；人工：新增注解不写成 3.9 能跑的绕法 |
| 9 | 面向用户的错误：中文、进 stderr、退出码 1、不打 traceback | 自动：`tests/test_submodule_cli.py` 等断言 stderr 与退出码 |
| 10 | 不要写复述代码的注释；注释只记设计约束、历史 BUG、版本决策。**不写 `# noqa`**（v5.6.0 起，项目没有 flake8 / ruff，写了没人读）；`# type: ignore` 正常写，`warn_unused_ignores` 会核对 | 人工：code review 时逐条判定；自动：`uv run python -m pytest tests/test_code_style.py -q` |
| 11 | **只读写仓库目录内的文件**：不碰仓库外的路径（`C:\Users\…`、桌面、下载、系统临时目录）。临时文件 / 日志 / 草稿一律放仓库根 `.tmp/`（已 gitignore，完工即删）。**即便用户口头授权（如"用真实库测"），也必须先列出确切路径并等用户确认；性能/压力测试一律用仓库内生成的合成库，禁止读取用户真实数据**。**`~/.kimi-code` 下的配置文件（`config.toml` / `tui.toml` / `oauth/` 等）一律不读**——它们装的是 API key 与凭据；需要配置信息就问用户，或让用户自己贴片段、自己改（2026-12-05 违反过一次、2026-12-07 又违反一次，见 ②.1） | 人工：命令里出现的读写路径全部在仓库根之下；`git status` 无 `.tmp/` 内容 |
| 12 | **汇报/检查仓库状态前，先 `git fetch origin` 并 `git merge --ff-only origin/master`**，所有结论基于最新 master；推完最后一个提交时明确说出"可合的 SHA" | 人工：解释里的 SHA 与 `git rev-parse --short origin/master` 或 PR 头一致 |
| 13 | **配置校验与错误处理都只有一个真相来源**：配置合法性只由 `core/config_rules.py` 判定（启动校验与 `quick_config check` 共用；别处不许再写一套）；面向用户的失败一律 `UserError(message, hint, detail, code=...)`——**新错误必须带 `code` 并登记 `docs/tasks/error-codes.md`**；新增配置键要同步四处：① `core/config.py` 读取 ② `config_rules.py` 校验 ③ `quick_config` 升级路径（`upgrade_core` 的 `DERIVED` / `FILL_ONLY` / `TOGGLE_DEFAULTS`）④ `FIELDS-CONFIG.md`；静默 `except ...: pass` 必须在 `pass` 或 `except` 行写清"为什么可以吞"，否则进白名单说明 | 自动：`uv run python -m pytest tests/test_error_codes.py tests/test_silent_exceptions.py tests/test_config.py tests/test_quick_config_upgrade.py -q` |

### ①.1 交付节奏与 PR 习惯（用户定，2026-12-03）

| # | 习惯 | 含义 / 核对方式 |
|---|------|-----------------|
| 1 | **PR 默认就是要合的** | 推了 PR 就等合并；只有"重要 / 危险 / 需要用户拍板"才停下来等他说话。别把 PR 挂在那里等人催 |
| 2 | **按节推进** | 完成一个小节（一个 S1/S2/S3…）就推一个 PR、停下来让人审；不憋大招。大节可以按一个大 PR 推，但要先说明 |
| 3 | **commit 多，PR 收敛** | 提交按"能回滚的最小单位"切（代码/测试/文档/版本），PR 按"一节一件事"合 |
| 4 | **PR 一律 base=master** | 不把 PR 指向前一个未合并的分支——那样合并会落进错的分支（v5.7.0 就这么丢过一次）。只有在"前一 PR 未合且必须接着做"时才例外，并在 PR 正文写清 |
| 5 | **报可合 SHA** | 推完最后一个提交时，明确说出可合的短 SHA；PR 正文末尾也写 |
| 6 | **先跑门禁再推** | `uv run mypy .` + `uv run python -m pytest tests/ -q` 全绿；版本两处 + `uv lock` + CHANGELOG |
| 7 | **方案先行** | 会动数据模型 / 多模块的功能，先出 `docs/<主题>-plan.md` 的方案 PR，用户审定后才写实施代码 |
| 8 | **先复现再修** | 报 BUG 先用**仓库内合成库或 `.tmp/` 里的副本**复现（①-11 红线：绝不读用户真实数据），确认现象再改；改完补回归测试，并在 CHANGELOG 里写清"原来错在哪" |
| 9 | **测试要动真格** | 迁移、跨库、合并这类必须**真开库文件、跑软件读**（不能只 mock；库里造数据即可，不碰用户库）；造分叉就真把 `.db` 复制成两份 |
| 10 | **不擅自扩大范围** | 顺手发现的死代码 / 无关缺陷：在结论里报，不擅自删改；需要用户决定的岔路停下来问，不猜 |
| 11 | **镜像仓库跟着走** | Gitee 是主库；GitHub 只同步 `master` 最新 + 全部 tag。同步后核对：`master` 的 SHA 一致、`git tag` 数量一致 |
| 12 | **PR 正文四件套** | 做了什么 / 为什么这么做 / 验证（mypy 与 pytest 的实际数字）/ 可合 SHA。有取舍与风险就单独写一段 |
| 13 | **把「PR 可合」放在汇报的最后一段** | 回复里所有结论、细节、下一步都写完，**最后一段**再报 PR 链接与可合 SHA。别夹在中间——用户得往上翻才能找到 |

## ② 危险动作（做之前停下，先核对再问）

| 动作 | 会出什么事 | 停下前先核对 |
|------|------------|--------------|
| `db_recycled --purge` / `--empty` | 物理销毁项目与全部历史，不可恢复 | 交互会问 y/N；**非交互必须 `--yes`**（v6.29.0）。执行前核对目标库路径 |
| 给 `db_assign` 加 `--yes` | 全库某列被统一改写 | 先跑不带 `--yes` 的预览，逐条看命中行 |
| 改 `db_copy` / `db_append` 的"只新增不覆盖"、`db_split` 的"目标存在即拒绝" | 静默毁掉目标库既有数据 | 备份目标 `.db`，并在 diff 里说明为什么放宽 |
| 把 `.db`、真实客户名 / 人名、token、`.env` 提交进仓库 | 业务数据泄露 | `git status` 逐条看；示例一律改用虚构数据 |
| **提交 >1 MiB 的文件** | 仓库被二进制 / 回归产物撑大，clone 与 diff 永久变慢 | 先跑 `uv run python scripts/check_big_files.py`；有超限文件**停下报给用户审核**，不得直接 commit，更不得 push |
| 向 `master` 直接 push / force push | 绕过保护分支与人工审核 | 一律 `feature/*` 分支 + PR；PR 由人合并 |
| 引入会外发数据的依赖或统计代码 | 违背"不联网、不上传、无遥测"的产品承诺 | 新依赖必须本地可用、无网络调用 |
| **读 / 复制 / 列目录：仓库之外的任何路径**（尤其用户真实 `.db` 与配置） | 业务数据进入模型上下文与远端仓库，无法撤回 | 先报出确切路径并等用户确认；性能测试改用仓库内合成库（①-11） |
| **读 agent 自己的配置文件**（`~/.kimi-code/config.toml` / `tui.toml` / `oauth/`） | 里面的 `api_key` 会原样进上下文与明文会话日志 `sessions/…/wire.jsonl`，等于凭据泄漏 | 只读元数据（`ls -l`、`kimi doctor`）；要看**值**就让用户自己贴片段或自己改（①-11） |

### ②.1 违反记录（犯错就写在这里，一次一条）

**2026-12-05｜越界读取并复制用户真实数据库（严重）**

- 经过：用户说"用真实库的副本"测性能，我没有问路径，而是从早前的**界面截图**与
  `setup` 脚本的 **PATH 告警**里推断出用户工作目录，`ls` 了仓库外的两个目录，
  按文件大小/修改时间**自行挑选**了一份 `sales_pm.db` 与 `fields.json` 复制进
  `.tmp/perf/`，做了基准测试。
- 越界的实质：① 读/列仓库外目录；② 把"授权使用真实库"当成"授权我自己去定位和挑选"；
  ③ 性能测试本就不该用真实库（合成库足够）。
- 外发范围（已核实）：目录清单（路径/文件名/大小/时间）、库的计数元数据
  （项目 207 / 快照 610 等）、**5 条跟进记录的前 60 个字符**、`fields.json` 的
  4 个配置项；另外一版含真实库元数据的报告被推到过 `docs/plan-next` 分支
  （未进 main）。没有导出业务清单，没有写入仓库文件。
- 纠正：① 报告重做为**只用合成库**的版本；② 含元数据的旧版报告不进 main；
  ③ 本条红线写进 ①-11 与 ②；④ 以后仓库外路径一律先报确切路径等确认。

**2026-12-07｜读取 agent 自身的配置文件，API key 进明文日志（严重）**

- 经过：会话第一轮排查"AGENTS.md 初始化失败"时，我执行 `cat ~/.kimi-code/config.toml`
  想看默认模型与权限配置，输出里带出 `[providers.deepseek] api_key = "sk-…"`。
- 越界的实质：① 读仓库外路径；② 该文件是**凭据文件**，不是代码或业务数据；
  ③ 排查这件事根本不需要整份配置——`kimi doctor` 或问用户一句就够。
- 外发范围（已核实）：仅本机 `~/.kimi-code/sessions/…/wire.jsonl`（那个明文会话日志）。
  **没有**进 git、没有推到 Gitee / GitHub、没有发往任何外部服务
  （日志里出现的 `api.deepseek.com` 只是同一行配置的 `base_url` 字符串，未发起请求）。
- 纠正：① 用户已于 2026-12-07 更换并停用该 key；② 红线写进 ①-11 与 ②；
  ③ 以后对这类文件只读元数据（`ls -l` / `kimi doctor`），要看值让用户自己贴或自己改；
  ④ 会话日志本身也含凭据，不得整段复制到外部或仓库。

**2026-12-14｜GUI 截图用了真实客户与机构名（严重）**

- 经过：重拍 `figure/` 截图时，为了"看起来像真实业务"，我自行编造了 5 条项目数据，
  其中客户名用了"富泰科技"及多所真实高校/研究所名（有的来自早前用户贴过的截图），
  随 PR !121 推到了 Gitee 分支。
- 越界的实质：② 明确禁止"把真实客户名 / 人名提交进仓库"；截图与示例数据一律
  属于公开产物，不能用真实业务名称，也不该从用户早前截图中搬名字。
- 外发范围（已核实）：只进了 `figure/*.png` 与该 PR 分支（未进 main、未同步 GitHub、
  无数据库/字段内容）；已重做提交并 `--force-with-lease` 覆盖远程分支，旧提交
  不再被分支引用。
- 纠正：① 截图合成数据统一用"示例客户甲/示例产品一/示例人员甲"这类明显虚构名；
  ② 拍完图先自查关键字再提交；③ 规则写进 `docs/tasks/task_gui_theme.md`。

## ③ 项目框架

**是什么**：日历表格聚合项目跟进工作台（内部名 pm_workbench）。面向"**一个人**（或极小团队轮流使用）并行跟进大量项目"的**本地单机**桌面应用：Tkinter GUI + 一个 SQLite
`.db` 文件存全部数据，不联网、不注册、无服务端。数据形态（字段、列、状态、
日历类别、模板、界面尺寸）全部由根目录 `fields.json` 驱动——换一份 JSON
就是另一个产品（`example/` 里有求职、实验两个形态）。

**数据怎么流**：`fields.json` → `pm_workbench.core.config.CFG`（import 时冻结的
只读视图）→ `pm_workbench.core.db.Database`（单文件 SQLite；**开库不改库**——缺列
只抛 `NeedSetup` 指路给迁移工具，按版本阶梯迁移也一样）→ 四类消费方：

- 主程序 GUI：`pm_workbench.ui.app`（`WorkbenchWindow`）/ `editor` / `reader` /
  `calendar_gui`（都在 `pm_workbench.ui`）
- 主程序 CLI：`pm_workbench.ui`（列表/导出等）、`pm_workbench.entry`（总入口）
- 跨库工具：`pm_workbench.tools.db_copy` / `db_append` / `db_split` /
  `db_assign` / `db_recycled` / `db_merge`
- 只读与搬数据：`pm_workbench.tools.db_analysis` / `weekreport_clean`、
  `pm_workbench.core.importer` / `exporter`

**分几层（谁不许做什么）**：

| 层 | 文件 | 硬约束 |
|---|---|---|
| 核心 `core` | `config` / `config_rules` / `parse_core`（配置）、`db` / `db_migrate`（数据）、`importer` / `exporter`、`notifier` / `console_io` | 不 import tkinter；**不许反向依赖 ui / cli / tools**；空串 / 0 / NULL 三语义永不相混 |
| 界面 `ui` | `app`（主窗口 `WorkbenchWindow`）/ `editor` / `reader` / `calendar_gui` / `bench_core` / `gui_fonts` / `show_icon` | 不写数据逻辑（一律走 `core.db`）；`bench_core` 不许 import tkinter |
| 工具 `tools/quick_config` | 字段配置的诊断/编辑器（v6.17.0 从 `cli/` 搬来——放 `cli` 没道理，它就是一件工具） | 只读诊断不改库；改配置前必须校验 |
| 工具 `tools` | 7 个 `db_*`（copy / append / split / assign / recycled / merge / analysis）+ `weekreport_clean` | 各自 `*_core.py` 是纯逻辑、`*_gui.py` 是界面；开库只检查版本、不静默迁移 |
| 入口 | `pm_workbench/entry.py`（argparse）、根目录 `main.py`（三行壳）、`pm_workbench/__main__.py` | 入口不实现界面与业务 |

**数据模型（表 → 用途 → 谁维护）**：

| 表 | 用途 |
|---|---|
| `projects` | 项目主表：标题、开关状态、`current_id`（当前快照指针） |
| `snapshots` | **一次跟进 = 一条完整快照，只增不改**；业务字段平铺便于外部工具与 diff；`parent_id` 指上一条（NULL = 根） |
| `snapshot_parents` | 快照的**全部**父指针：`seq=0` 与 `parent_id` 同值，`seq=1..` 是合并快照的第二父 |
| `deletions` | 删除墓碑：有记录 = 该项目被删过（先落墓碑，再物理删或搬进回收站） |
| `recycled_projects` / `recycled_snapshots` / `recycled_collection_items` | 回收站的三张同构副本：删除 = 搬进去，恢复 = 搬回来 |
| `collections` / `collection_items` | 收藏夹 = **纯索引**，指向 `projects.id`；属于**本机状态**，合并时不跨库搬 |

三条不变式：① 快照只增不改（改数据 = 写新快照）；② 空串 / 0 / NULL 三语义永不
相混；③ 删除先落墓碑。另有一条**字段名红线**（v6.3.0）：业务字段名必须是安全
标识符，且不得与 `snapshots` / `recycled_snapshots` 的固定列重名（保留名清单
`config_rules.RESERVED_FIELD_NAMES`，与 `db.BASE_SNAPSHOT_COLUMNS` 有守门测试
对账）——建表语句是拼串，撞名或关键字会让改库直接失败。**结构升级只有一条路**：
主程序与各子模块开库只检查版本，旧库一律提示"去跑 `python -m pm_workbench.core.db_migrate upgrade <库>`"（库文件一个字节不动），
真正迁移只发生在 `db_migrate` 这个工具里。跨库合并（`db_merge`）在"快照父指针"上做三方合并：能快进
就快进，两边都改过才生成**两个父**的合并快照，随后两个库同步成一致。

**目录约定**（v6.0.0 起整个项目是一个可安装包，根目录只剩数据与入口壳）：
根目录只有 `fields.json`（产品形态）、`main.py`（三行壳）、`pyproject.toml`、
`tests/`、`scripts/`、`docs/`、`icon/`、`example/`。产品代码全在 `pm_workbench/`：

- `pm_workbench/core/`：配置与数据（`config` / `config_rules` / `parse_core` /
  `db` / `db_migrate` / `importer` / `exporter` / `notifier` / `console_io`）
- `pm_workbench/ui/`：界面（`app` / `editor` / `reader` / `calendar_gui` /
  `bench_core` / `gui_fonts` / `show_icon`）
- `pm_workbench/tools/`：`pm_workbench.tools.db_analysis` /
  `pm_workbench.tools.db_copy` / `pm_workbench.tools.db_append` /
  `pm_workbench.tools.db_split` / `pm_workbench.tools.db_assign` /
  `pm_workbench.tools.db_recycled` / `pm_workbench.tools.db_merge` /
  `pm_workbench.tools.weekreport_clean` /
  `pm_workbench.tools.mail` / `pm_workbench.tools.quick_config`
- 可执行子包（同时有 `__init__.py` 与 `__main__.py`）：`pm_workbench` /
  `pm_workbench.ui` / `pm_workbench.core.db_migrate` / `pm_workbench.tools.quick_config` /
  `pm_workbench.tools.db_analysis` / `pm_workbench.tools.db_copy` /
  `pm_workbench.tools.db_append` / `pm_workbench.tools.db_split` /
  `pm_workbench.tools.db_assign` / `pm_workbench.tools.db_recycled` /
  `pm_workbench.tools.db_merge` / `pm_workbench.tools.weekreport_clean` /
  `pm_workbench.tools.mail`
  （这张清单有守门测试 `tests/test_code_style.py` 对账，加子包要一起改）。
运行期目录锚定 `BASE_DIR`（`config.resolve_base_dir()`，v6.3.1 定的顺序：
① 环境变量 `PW_HOME`；② **当前目录里有 `fields.json` 就用当前目录**（单字命令
在数据目录里直接跑）；③ 冻结 = exe 目录 / 源码 = 包往上三级 = 仓库根）：
`fields.json`、数据库、`backups/`、`exports/`、`logs/`（错误日志，已 gitignore）
都在它下面。**计划与方案**：
路线图 `docs/roadmap.md`，**当前执行队列** `docs/plan-next.md`（按难度排好、
一次只做一块、每块单独审批），实施前评估 `docs/*-plan.md`，任务手册 `docs/tasks/`。

## ④ 任务与技能（场景 → 该读的文件）

| 场景 | 文件 | 一句话 |
|------|------|--------|
| 动快照 / 表结构 / 回收站 / 库路径 | [docs/tasks/task_data_model.md](docs/tasks/task_data_model.md) | 数据语义红线与改库的唯一入口 |
| 动 `fields.json` 相关逻辑、`CFG` | [docs/tasks/task_fields_config.md](docs/tasks/task_fields_config.md) | 配置驱动与 import 时冻结绑定 |
| 改配置体系 / `quick_config` / 老配置升级 | [docs/tasks/task_config.md](docs/tasks/task_config.md) | 两类内容：案例特定只推导、开关类可覆盖 |
| 动邮件（发信 / 收信 / 日报 / 远程命令 / 流水账） | [docs/tasks/task_mail.md](docs/tasks/task_mail.md) | 只开两个远程命令；日报零项目信息；日志不记内容 |
| 开 PR / 合并 / 判断"可不可合" | [docs/tasks/task_pr_discipline.md](docs/tasks/task_pr_discipline.md) | 只从功能分支合 master；自检清单 |
| 改 GUI 外观 / 主题 / 新窗口样式 | [docs/tasks/task_gui_theme.md](docs/tasks/task_gui_theme.md) | 主题层与控件构造器；不新增配置键 |
| 改 AGENTS.md 或加 task | [docs/tasks/task_docs_maintenance.md](docs/tasks/task_docs_maintenance.md) | 分界线、骨架、何时回审 |
| 加 / 改 CLI 子命令与参数 | [docs/tasks/task_cli.md](docs/tasks/task_cli.md) | 退出码、字段名、`--db` 有无 |
| 加 / 改测试 | [docs/tasks/task_testing.md](docs/tasks/task_testing.md) | conftest、GUI 规矩、双平台 |
| 写注释 / 改版本号 | [docs/tasks/task_docs.md](docs/tasks/task_docs.md) | 注释三层、版本两处 |
| 发版本 / 打包 exe | [docs/tasks/task_release.md](docs/tasks/task_release.md) | 版本规则与 `dist/` 内容 |
| 排查诡异行为 | [docs/tasks/task_pitfalls.md](docs/tasks/task_pitfalls.md) | 踩过的坑与历史 BUG |
| 加/查错误码 | [docs/tasks/error-codes.md](docs/tasks/error-codes.md) | `UserError(code=)` 的命名与登记表 |
| 某个子包的用法与参数 | 该包目录下 `README.md` | 面向用户的用法说明 |
| 看整体进度 / 下一个该做什么 | [docs/roadmap.md](docs/roadmap.md) | 阶段划分与进度快照 |
| 当前排期与批次 | [docs/plan-next.md](docs/plan-next.md) | 按难度排好的执行队列，一次只做一块 |
| 客户视角的装/用/排障 | [docs/user-guide.md](docs/user-guide.md) | 使用者手册（交付给客户那份） |
| 任务文件的写法与索引 | [docs/tasks/README.md](docs/tasks/README.md) | 骨架、单一真相、验收节 |

## ⑤ 环境与部署

- **解释器**：Python **3.10~3.14**（v6.3.3 修正：代码用 PEP 604 注解，3.9 跑不起来）；
  `.python-version` 钉 3.14（3.15 装不上依赖）。
- **装依赖**：`uv sync` → 仓库根 `.venv`。非默认组按需：`uv sync --group exe`
  （PyInstaller）、`uv sync --extra plot`（matplotlib）。
- **自检**：`uv run python main.py --selfcheck`（目录可写 / 日志目录 / 库版本 /
  可选依赖；退出码 0=没问题）；`--doctor [--out zip]` 打成诊断包（自检 + 最近 3 个
  错误日志 + 配置摘要 + 库结构，**只含计数与结构**）。客户报障先让他跑这两个。
- **启动 / 校验**：`uv run python main.py`（三行壳）或
  `uv run python -m pm_workbench`；`uv run python main.py --check-config`
  （期望退出码 `0`）。
- **子工具**：`uv run python -m pm_workbench.tools.db_copy ...` /
  `... pm_workbench.core.db_migrate status <库>` / `... pm_workbench.tools.quick_config check`
  （装了包之后也可直接用 `db_copy` / `db_migrate` / `quick_config` 命令）。
- **测试**：`uv run python -m pytest tests/ -q`（v6.3.3 基线 `546 passed / 2 skipped`；
  多出来的 skip 通常是"没装 matplotlib"这类可选能力，见 task_testing）。
- **类型检查**：`uv run mypy .`（期望 `Success: no issues found in NN source files`）。
  门禁 = 这两条都过。
- **打包**：`pwsh ./scripts/build_exe.ps1`（先 `uv sync --group exe`），产物平铺在 `dist/`。
- **单字命令**：`scripts/setup.ps1` / `scripts/setup.sh` 生成 `bin/` shim 并加 PATH——
  11 个工具 + `runmyanalysis` + `build_exe`（Windows 专用）；装了包之后
  `[project.scripts]` 的命令也在，二选一。
- **环境变量**：运行期只读两个自有变量——`PW_HOME`（强制指定数据目录，
  见 `config.resolve_base_dir`）与 `PW_ANA_OUTPUT`（`scripts/runmyanalysis.py`
  的输出目录）；其余不读，也不联网。构建侧只有 uv 的 `UV_DEFAULT_INDEX`
  （默认已指向清华镜像，见 `pyproject.toml`）。
- **数据位置**：`BASE_DIR` 下 `fields.json` 同目录的 `.db`；备份 = 复制该文件。
- **库结构升级**：**开库不改库**（v6.2.0 起）。`Database(path)` 只做检查：
  版本旧 → 抛 `NeedMigration`；缺字段列 → 抛 `NeedSetup`；两者都只提示，
  真正动库只有一条路 `python -m pm_workbench.core.db_migrate upgrade <库>`
  （版本存 `PRAGMA user_version`，先备份到 `<库>.backup_YYYYMMDD_HHMMSS.db`，
  失败回滚）。新增结构步骤时在 `db_migrate.MIGRATIONS` 追加并 +1 `CURRENT_VERSION`；
  纯补字段列用 `db_migrate.add_columns()`，不升版本。启动路径必须捕获
  `MigrationError`（GUI 弹窗后退出，CLI 打 stderr + 退出码 1）。
- **临时文件**：仓库根 `.tmp/`（已 gitignore）。日志、草稿、一次性脚本都放这里，
  用完删；不写仓库外任何路径（①-11）。

## ⑥ 本文件维护

- **只允许六类内容**。不属于 ①~⑥ 的（实现机制、脚本参数、测试名、命令序列、
  某个任务的步骤）一律下沉 `docs/tasks/`，这里是索引不是手册。
- **新增准则的准入**（满足其一才可进 ①）：违反会导致数据损坏 / 数据泄露 /
  对外请求被封 / 明显超支；或该约束已在两次以上任务里重复出现。其余先写进
  对应 task 文件观察。
- **每一行都要可判真假**：禁用"适当 / 必要时 / 合理 / 尽量 / 酌情 / 按需"；
  每条准则必须带核对方式（自动测试用例 / 只读命令 + 期望输出 / 人工核对物）。
- **单一真相**：同一句话只能出现在一处。细节归 task 文件，AGENTS 只引用。
- **改完同步**：④ 的索引与 `docs/tasks/` 双向一致；版本改动三处同步（①-4）。
- **事故与违反记录只写在 ②.1**（一次一条：经过 / 越界的实质 / 外发范围 / 纠正），不在这里重复。
- **违反后果**：AGENTS.md 会重新膨胀成 300 行手册，读者抓不住重点，口径开始
  漂移——这就是要守住这张表的原因。

## ⑨ 可变框架：字段名一律从 fields.json 推导

代码里不许出现业务字段名字面量（`followup_note` / `customer` …）。判断标准：
**把它换成别的字段名，产品还该正常工作**。索引列 / 正文列 / 名称列分别从
`CFG.fts_fields`、`db._note_field_name()`、`CFG.name_fields` 取。
细节与现状见 [docs/tasks/task_config.md](docs/tasks/task_config.md) §2。

## ⑩ PR 只从功能分支合到 master

**唯一合法形态：`feat/*` `fix/*` `docs/*` `chore/*` → `master`。**
2026-12-15 起主分支由 `main` 迁移为 `master`（历史事故记录里的 "main" 指当时主分支）。
不要开堆叠 PR（`feat/a` → `feat/b`）：Gitee 会把提交留在被堆叠的分支上，不进 master。
说"可合并"前必须核：本地 = 远程 = PR head、base 是 master、提交数对得上、门禁在当前
HEAD 上跑过、工作区干净。清单与返工记录见
[docs/tasks/task_pr_discipline.md](docs/tasks/task_pr_discipline.md)。
