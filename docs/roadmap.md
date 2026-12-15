# pm_workbench 开发路线图（roadmap）

> 这份文件是**唯一**的路线图：阶段划分、顺序、每项的验收口径。
> 由汇总审核稿 v3 转为仓库内正式文档（2026-12-03）。
> 进度快照只改下面那张表，不重写正文；正文是计划，表格是事实。

## 进度快照（2026-12-05，main = v6.1.0）

> 下一轮的**执行队列**（按难度排好、逐项审批）在 [`plan-next.md`](plan-next.md)；
> 本文件只留阶段全景，不再往里堆细节。

| 阶段 | 状态 | 落地版本 | 备注 |
|---|---|---|---|
| 一 夯实打磨 | **已完成** | v4.0.1 ~ v5.1.2 | 3.5 GUI 高清化 用户确认早已做过，跳过 |
| 二 数据层演进 | **已完成** | v5.2.0 ~ v5.5.0 | UUID → 迁移引擎 → 删除墓碑 → 跨库合并 v1 |
| 二·延伸（计划外） | **已完成** | v5.7.0 ~ v5.23.1 | 快照父指针 + 三方合并 v2；v5.23.0 删掉 v1 覆盖式；v5.23.1 合并前按 fields.json 校对两库列 |
| 三 人性化配置 | **已完成** | v5.21.0 | `config_human` → `quick_config`（check / explain / gui / init） |
| 四 代码重构 | **已完成** | v5.22.0 ~ v6.1.0 | S1 拆 GUI → S2 删 merge v1 → S3+S4 进 `pm_workbench` 包（可安装可 import）→ S5 文档；v6.0.1 清理与交付件 |
| 三·交付就绪（计划外） | **进行中** | v6.1.0 起 | `--selfcheck` + 错误日志落盘 + 使用者手册 + 只读 plan + runmyanalysis 输出目录改环境变量 |
| 五 GUI 现代化 | **进行中** | v6.30.0 起 | 2026-12-14 用户拍板：自建主题层（零新依赖），分批做 ① 主程序（v6.30.0）② mail GUI（v6.31.0）③ 其余工具 GUI（v6.32.0）；见 [task_gui_theme.md](tasks/task_gui_theme.md) |
| 六 个人化跟进闭环 | **排期中** | — | 见 [`plan-next.md`](plan-next.md)：待跟进 / 智能收藏夹 / 性能 / 邮件提醒 / 分析三件套等 |

---

（原汇总审核稿 v3 的说明：同步 gitee 最新 main——v3.17.1/v3.17.2 已合并、
v4.0.0 已迁移到 uv；环境/门禁命令全面换 uv；阶段一第 1 项更新为「修复 main
上现存 5 个 timeline 日期脆弱性用例」；补 AGENTS.md 必读、依赖改动流程、
gui_fonts 既有机制等最新事实。v2 的三线平行版已作废。）

## 0. 工作模式（用户定）

- **单个 Kimi Code agent** 串行推进各阶段；模型接入 **DeepSeek
  V4.1 flash**。
- 分支名 = feature/项目名（不按版本号）。
- **频繁推送**：每写完一个小功能、测试通过，就 `git push origin`
  对应分支——不等分支做完。
- **一个分支里的重要方向完成，就开 PR 到 master 给用户审核**——
  不必等分支内所有条目做完；用户审完合并后 agent 基于新 master 继续。
- PR 合并由用户网页操作；**分支上不打 tag，tag 由用户在 PR 合并时
  统一按 CHANGELOG 打**。
- bundle 交付模式退役。

## 1. 仓库基线与运行环境（2026-12-03 实测）

- 基线：gitee main @ `28d70da`（v4.0.0，uv 迁移已合并）。**仓库根的
  `AGENTS.md` 是给 AI 编码代理的权威指南，开工第一件事通读它**，
  本稿不与 AGENTS.md 重复，冲突时以用户最新裁定为准。
- 包管理唯一来源：`pyproject.toml` + `uv.lock`。**没有
  `pip install -r` 流程**；`.python-version` 钉 3.14；**禁止给项目加
  `[build-system]`**（保持非可安装包，否则平铺模块 import 语义全变）。
- 改依赖唯一流程：改 `pyproject.toml` → `uv lock` → 提交 `uv.lock`；
  不手改 lock，不往 `.venv` 里 pip install（下次 uv sync 会被清）。
- 命令一律 `uv run python ...` 前缀；单字命令 shim 由 `setup.ps1` /
  `setup.sh` 生成（内部已是 uv run）。
- 测试基线（2026-12-03 实测）：`uv run python -m pytest tests/ -q` =
  **296 passed / 3 skipped / 5 failed**（未装 plot extra；装了为 297/2/5）。
  5 个失败全部集中在 `tests/test_db_analysis.py` 的 timeline 用例——
  rolling 窗口起止月份写死、随当月漂移的既有日期脆弱性，不是代码
  回归。

## 2. 开发顺序总览（串行，顺序可调，调整需用户确认）

1. 阶段一 夯实打磨（feature/hardening-polish）
2. 阶段二 数据层演进（feature/data-evolution，内部分步）
3. 阶段三 人性化配置（feature/human-config）
4. 阶段四 代码重构——先与用户讨论方案，审批后动工
5. 阶段五 现代化前端/GUI 调研——重构完成后调研、与用户讨论；
   主程序继续基于 Python

## 3. 阶段一：夯实打磨（feature/hardening-polish）

### 3.1 修 5 个 timeline 日期脆弱性测试（更新）

`tests/test_db_analysis.py` 中 5 个 timeline 用例把 rolling 窗口的
起止月份写死，实际输出随当月漂移。修法：窗口基准注入"今天"（参考
AGENTS.md：algo_timeline 的 `window_months(mode, today=...)` 已支持
传 today），断言改相对基准，保持测试意图不变。任意日期运行均绿——
这也是推送前门禁能干净通过的前提。

### 3.2 exporter.py truthiness 加固

审计 exporter.py 全部真假值判断：区分空串/None 与数值 0/0.0（金额、
概率为 0 是合法数据，不得被当成"没填"）。注意 v3.13.0 数据语义红线
已立：写库统一走 `db._db_value`，禁止 truthiness 判断有值——exporter
审计沿用同一条线。补回归测试（空串字段、0 值金额/概率的导出行为）。

### 3.3 【主项】导入导出数据类型与数据值检查全面审核加固

目标：所有数据进出软件的路径都有足够的类型检查与值检查，错误提示
友好（指出字段名 + 行/项目 + 原始值），让软件对脏数据可用而不是
silently 出错。步骤：

1. 先梳理盘点（产出写进 CHANGELOG 或 PR 描述）：列出全部数据入口
   （xlsx/csv 导入 importer.py、GUI 新建与跟进表单 editor.py、
   命令行 --set、周报模板）与出口（csv 导出、周报导出、db_analysis
   的 --dump），每字段按 fields.json 类型（text/status/int/float/
   date/multiline）对照现有检查，标注缺口清单。
2. 逐缺口修：
   - int/float 字段：非数字输入、越界、空串的解析与报错；
   - date 字段：normalize_date 失败时的友好报错（注意 normalize_date
     只规范形状不查日历，日历合法性按 _norm_date 模式补）；
   - status/choice 值域：写库前校验取值合法，非法值明确拒绝；
   - 导入时行级错误不中断整批：跳过坏行并汇总报告（异常可见，
     不给结论）。
3. 校验逻辑统一放数据层：db.py 已有 `validate_field_input` /
   `validate_snapshot_fields` / `check_date_bounds`，GUI（editor.py）
   与 CLI（workbench_ui/bench_core.py）共用——在 db.py 里加固这套，
   不要在两侧各写一套（AGENTS.md 关键分层约束）。

### 3.4 README 双远程改写（已核实无问题，2026-12-05）

README 中「Gitee 为只读镜像」描述与实际不符（实际是 origin 主库 +
github 镜像双远程），改写对齐。（注意 AGENTS.md 也可能有同句描述，
一并核对。）

### 3.5 GUI 高清化系列

涉及包：db_append → db_assign → db_copy → db_recycled → db_split →
weekreport_clean。注意根目录已有 `gui_fonts.py`（各工具包独立 UI
配置应用器，`fields.json` 的 `ui.<程序名>.font` / `window` 段）——
高清化先盘点这套既有机制的覆盖与默认值，再逐步：①字体调大一档；
②DPI 感知（Windows 下 shcore SetProcessDpiAwareness 或按屏幕 DPI
tk scaling）；③窗口尺寸校验不裁切（参照 editor 对话框 880x1020 的
教训）。每包一个独立 commit；出现跨包公共逻辑可扩 gui_fonts.py
（仍锚定 fields.json 同目录）。

### 3.6 甘特图删除

彻底移除甘特图代码与文档（docs/index.rst、README、CHANGELOG 同步，
CHANGELOG 历史条目除外）。定位文案（用户已定，如需保留一句说明
用此）：精兵强将团队用甘特图，pm_workbench 服务信息质量差的扁平
团队。验收：全库 grep 无 gantt/甘特 残留（历史 CHANGELOG 除外）。

## 4. 阶段二：数据层演进（feature/data-evolution，严格分步）

### 4.1 第 1 步：UUID 实施

项目/快照主键从自增整数换 uuid。先做波及面评估（作为 commit 推
PR 审定）：全部 db_* 工具、导入导出、外部 Excel 引用、测试夹具
（注意 conftest.py `_patch_cfg` 的模块级冻结量）、timeline/pie/chi2
只读分析；给出改动点清单、兼容性策略、风险与实施划分。评估审定后
实施。

### 4.2 第 2 步：迁移脚本实施 + 测试

目标：库结构演进时的迁移机制，为 uuid 落地及以后所有结构改动
兜底。实现要点：

- 版本存取用 `PRAGMA user_version`（SQLite 原生，不占业务表）。
- 迁移阶梯：按版本号递增执行迁移步骤序列，每步一个函数、
  一步一错可定位。
- 迁移前自动备份：复用 `workbench_ui/bench_core.py` 的
  `backup_database` 内核（GUI 按钮与 CLI 共用的那份），同目录
  时间戳副本库文件。
- 失败回滚：任一步失败即恢复备份、stderr 留痕、退出码 1。
- 首次运行把现有结构库标记为当前版本号（幂等）。
- GUI/CLI 启动路径接入迁移检查；迁移失败不许带病启动。
- 注意列级补列（v6.2.0 起归 `db_migrate.add_columns`，开库不再自动补）
  与行级/结构级演进的分工：前者不改 `user_version`，后者走迁移阶梯。

验收：造旧版结构库跑迁移升级，数据完整可核；人为注入一步失败
能回滚且备份与留痕齐全；既有全量测试不回退。

（注：用户定的顺序是 UUID 在前、迁移脚本在后；若实施中发现强
依赖需要调换顺序，必须先与用户确认再动。）

### 4.3 第 3 步：分支合并异步——完成前两步后再启动

前两步（UUID、迁移脚本）完成后：**先调研，与用户讨论，审批后再
动工**。目标：类似 git/fossil 的分支合并 + 多人/多设备异步支持。
数据模型至少回答：分支存哪、快照如何归属分支、合并冲突如何呈现
（给证据不给结论）、异步设备间如何对账。多人协作噪声更严重，
设计要更谨慎。

## 5. 阶段三：人性化配置（feature/human-config，方案先行）

fields.json 面向机器，新模块面向人：可读写、带注释、校验、友好
报错；锚定 fields.json 同目录，不出 --db 参数。注意既有机制：
fields.json 的 `_` 开头键是注释（加载时剔除），这是"面向人"的
第一块基石，设计时优先考虑在它的基础上扩展而非另起格式。设计
文档（commit 推 PR 审定）必须回答：

1. 配置文件格式选型：扩展现有「`_` 键注释 JSON」/ JSONC / YAML /
   自定义分段——对比可读性、Windows 编辑便利、解析依赖，给推荐。
2. 与 fields.json 的关系（关键决策）：单向生成还是双向同步
   （冲突如何处理）；推荐哪一种、为什么。
3. 校验与友好报错：解析失败、字段名拼错、类型不符时，报错指出
   文件、行号、字段名与期望值（面向零基础用户）；复用
   `validate_config_data()` 与 `--check-config` 通道。
4. 迁移路径：现有用户的 fields.json 零成本接入。
5. 模块边界：新代码放哪、与 config.py 的分工。

方案审定后实施；不破坏现有 fields.json 消费路径（config.CFG
行为不变）。

## 6. 阶段四：代码重构（前三阶段完成后）

完成阶段一、二、三后，**先与用户讨论重构方案**（目录结构、模块
边界、uuid 落地后的新结构如何配合），用户审批后动工。既有共识：
uuid 先行、重构一次到位，避免返工两次。注意 `[tool.uv] package =
false` 的平铺 import 语义是重构的硬约束之一。

## 7. 阶段五：现代化前端/GUI（2026-12-14 启动实施）

重构落地后，调研并与用户讨论更现代化的前端/GUI 方案；**主程序
继续基于 Python**。调研结论：不引入新依赖，在 tkinter/ttk 上自建主题层
（`ui/theme.py` + `ui/widgets.py`），按批次推进：第一批主程序
（v6.30.0）→ 第二批 mail GUI（v6.31.0）→ 第三批其余工具 GUI（v6.32.0）。细节与约束见
[docs/tasks/task_gui_theme.md](tasks/task_gui_theme.md)。历史上曾于
2026-12-05 暂缓（理由保留在 `plan-next.md`）。

## 8. 注释纪律（用户定，与 AGENTS.md 第七节一致）

- **减少不必要的注释**：不写复述代码的废话注释（如 "# 循环遍历
  列表"）、不写已能从命名看出的说明。
- 注释只记录三类信息：① 用户决策与红线（带日期，如"v3.17.0
  用户定"）；② 非显而易见的设计理由；③ 坑与教训。
- 函数 docstring 按 check_docs 要求保留（Sphinx 原生 reST 风格：
  中文摘要 + `:param:` / `:return:` 等），不在 docstring 里重复
  参数类型的赘述。

## 9. git / gitee 实操要求与限制

### 9.1 远程与命名

- gitee 主库远程名 = `origin`，GitHub 镜像远程名 = `github`；
  所有命令、文档、PR 描述里只写 origin / github，不出现 gitee 字样。

### 9.2 推送与 PR 节奏（用户定）

- 每完成一个小功能、测试通过即 push origin 当前分支（频繁小步）。
- 分支内一个重要方向完成即开 PR 给用户审核；PR 描述写明改动点 +
  测试结果 + 建议版本号。
- 用户合并后：本地 `git pull origin master` 同步，继续下一阶段；
  已合并分支按 9.4 清理。

### 9.3 分支基线

- 每个 feature 分支只从最新 master 切：`git pull origin master` 后
  `git checkout -b feature/xxx`；严禁从旧 master 或已废弃分支切。

### 9.4 硬性禁止（红线）

- 禁止 `git push --force` / `--force-with-lease` 到 origin / github
  的任何分支；修正历史只能本地改完走正常 push，已推错的提交用
  revert 反向提交处理。
- 禁止删除 master；远程分支删除仅限「已合并」的 feature 分支
  （网页勾选），删除前必须确认 PR 已合并。
- 禁止直接 push 到 master——master 只能由 PR 合并更新。
- gitee 侧建议对 master 加保护分支（禁强推 + 推送白名单留空）作为
  平台兜底；github 镜像同步加 branch ruleset。

### 9.5 命令块规范

- 所有交付给用户的 git 命令块以 `git status` 开头。
- 目标用户是 Windows：仓库内脚本一律 PowerShell 且纯英文（中文会
  报错）；`tests/pytest.ini` 必须保持纯 ASCII；命令块中的本机路径
  用 `~\` 写法。

## 10. 工程纪律与门禁（所有分支通用）

- 门禁：全量 `uv run python -m pytest tests/ -q`（Linux 无显示环境
  用 `xvfb-run -a` 前缀）+ `uv run python scripts/check_docs.py` 全绿
  才 push。阶段一 3.1 完成后，5 个 timeline 失败应清零——此后
  master 上 pytest 必须全绿才算过门禁。
- 新增模块级冻结量（config/db/importer/exporter 里 `from config
  import CFG` 绑死的引用、`_SCHEMA` 等）必须同步补进
  `tests/conftest.py` 的 `_patch_cfg`。
- 返回码 0 成功 / 1 业务错误 / 2 参数错误；业务错误 stderr 不打
  traceback。
- 只读铁律：db_analysis 绝不写库；库锚定 fields.json 同目录，
  不出 --db 参数（跨库的 db_copy/db_append/db_split/db_assign/
  db_recycled 例外，接受显式库路径）。
- 给证据不给结论；数据缺失是可见信号，不按 0 处理；修正留痕。
- JSON 等配置文件只做外科手术式最小修改，改格式前必须先问用户。
- 双平台纪律：开发可在 Linux（xvfb），**交付以 Windows 本机 pytest
  全绿 + `python tests/smoke.py` 冒烟通过为准**。
- 跑完测试 `scripts/show_icon.ps1/.sh` 若显示 modified 属良性
  （CRLF 重写），`git checkout --` 还原即可，不要提交。

## 7. 阶段五为什么暂缓（2026-12-05 用户定）

GUI 现代化（Tk 主题 / DPI / 布局重做）对**当前使用者的日常**没有帮助：
界面能用，问题是"客户能不能自己装起来、坏了能不能查"——那属于阶段三·交付就绪。
现代化界面的真正价值在后续那条线：**移动端 / 远程连接 / 服务器**（同一份数据
多种前端消费）。到那时再一起做调研，才不会做完又推翻。

调研可以随时提前做（只读、不改代码，产出 `docs/*-plan.md` 供审定），
但**实施**要等那条线立项。

## 11. 技术选型：为什么继续用 Python（2026-12-10 定）

用户问"是不是该换 C/C++"。结论：**骨架继续用 Python，C/C++ 用在热点函数上，
不做整语言重写。**

### 现状（判断依据）

- 包代码约 **2.0 万行**、测试 **1.4 万行**、脚本 2 千行；90 多个模块、875 条用例
- 重活都在 SQLite：查询、FTS5、事务都是 C 实现，Python 只负责传 SQL 与组装结果
- GUI 是表单 / 表格 / 日历，不是实时渲染；大表的解法是分页 + `render_limit`，不是算力
- 依赖很薄：`openpyxl`、`scipy`、`keyring`、`windows-toasts`（+ 可选 `matplotlib`）
- 交付形态是"客户自己装、自己跑"的桌面工具：`uv run` 迭代、PyInstaller 出 exe

### 为什么 Python 仍然合适

| 项目性质 | 原因 |
|---|---|
| 数据模型经常变（`fields.json` 一换就是另一个产品） | 动态读配置、动态拼列；C++ 每次模型变更都要改类型、重编译 |
| 单人维护 + 一个 AI 协作 | 迭代速度就是最大资产；改一处 = 改几个 `.py` + 跑 875 条测试 |
| 单机单文件、无服务端 | 不需要为吞吐/并发买单 |
| 邮件/Excel/凭据都是 IO 密集 | `imaplib`/`smtplib`/`openpyxl`/`keyring` 是标准件，C++ 要重新选型 |

### 已知短板（接受，不构成换语言的理由）

| 短板 | 现状 / 缓解 |
|---|---|
| Tkinter 大表渲染 | 分页 + 上限 300 行；真要提升应换 **GUI 框架**（Qt），不是语言 |
| 冷启动 1~2 秒 | 日常开着不关，感知弱；要优化先查"两次全表扫描"这类代码 |
| 打包体积 / 杀毒误报 | PyInstaller 单文件几十 MB；属于发布工程问题 |
| 类型安全靠 mypy | 87 文件全绿；编译器级别安全换不来同等迭代速度 |
| GIL（`mail watch` 轮询） | IO 等待型，影响可忽略 |

### 什么信号才重估（可量化，先写下来）

1. 快照数到**百万级**且 FTS5 + 分页仍慢（30 万实测可接受）
2. 需要**实时协作 / 服务端 / 移动端**（现架构完全不同，届时优先改架构而非语言）
3. GUI 卡顿成为**日常抱怨**而不是偶发
4. 分发包**反复被杀毒拦截**且签名也解决不了

四条现在一条都不成立。真到那天，优先换的也大概率是 **GUI 层**（PySide6/Qt）
而不是整语言——那会带来体积与部署成本，得单独评估。

### 替代路线：热点用 C 扩展（对应阶段六的性能条）

不换架构，一个函数一个函数来；收益可测、风险局部：

| 候选热点 | 现在 | 目标 |
|---|---|---|
| 批量导入的单元格转换（几万行） | 纯 Python 循环 | C 扩展 / Cython，5~20× |
| 非 FTS 路径的模糊匹配打分 | Python 逐条 | C 扩展（或 Rust + pyo3），10× |
| 统计（卡方等） | 已在 `scipy`（C 实现） | 不动 |
| 报告字符串拼装 | Python | 收益有限，不动 |

代价：一个扩展约 100~200 行 + 构建配置（Windows 需 MSVC）；只影响那一个函数，
测试与架构不动。**在真的测出瓶颈之前不写。**

### 一句话

语言选型在这个项目里已经不是瓶颈；整语言重写是用确定的 3~6 个月（还要重建
测试与文档体系）去换不确定的收益。要动，就动可测量的热点函数。
