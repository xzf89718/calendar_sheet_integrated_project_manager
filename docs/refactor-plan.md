# 方案：代码重构（阶段四）——分层、拆 main、可 import

> 状态：**待审定**。用户要求：`main` 改为整个包的接口、向"可作为包 import"迈进；
> `ttk` 的 GUI 搬进 `workbench_ui`；按职责分文件夹。
> 依据：2026-12-04 在 `5ae6cb9`（v5.20.1）上实测的行数与依赖。

## 1. 现状盘点（实测）

### 1.1 根目录是"三合一"的平铺目录

| 模块 | 行数 | 职责 | 层 |
|---|---|---|---|
| `main.py` | **1678** | `MainApp`（1015 行）+ 7 个弹窗类 + argparse + `--check-config` | UI + 入口 |
| `db.py` | 964 | 连接、建表/迁移钩子、快照 CRUD、查询引擎、收藏夹、回收站搬运、日历/周报取数 | 数据 |
| `show_icon.py` | 423 | PNG 解码（zlib）+ 终端字符画 + GUI 闪屏 + 生成 ps1/sh 脚本 | 工具 + UI |
| `config.py` | 333 | 读配置、派生视图 | 配置 |
| `config_rules.py` | 253 | 校验规则（纯函数） | 配置 |
| `db_migrate/__init__.py` | 330 | 迁移引擎 | 数据 |
| `reader.py` | 303 | 项目详情窗 + 对比窗 | UI |
| `calendar_gui.py` | 198 | 月历控件 | UI |
| `editor.py` | 192 | 表单编辑器 | UI |
| `exporter.py` / `importer.py` / `notifier.py` / `gui_fonts.py` / `console_io.py` | 136 / 136 / 90 / 61 / 66 | 导出 / 导入 / 通知 / 字体 / 编码 | 数据 / UI / 工具 |

**结果**：`core`、`ui`、`cli` 三层在同一个目录里。`import db` 这种写法能work，只是因为
cwd 恰好是仓库根；换个目录跑 `python -c "import db"` 就失败。

### 1.2 main.py 里 GUI 与入口逻辑混在一起

`MainApp`（1015 行）里既有界面编排，也有入口参数处理；文件末尾还有
`_resolve_view` / `_print_cfg_summary` / `_run_check_config`（这三个是 CLI 关注的事）。

七个弹窗类也都在 `main.py`：`SearchPopup` / `WeeklyReportDialog` / `TemplatePicker` /
`RangeFilterPopup` / `FilterPopup` / `FavoritesDialog` / `DayWindow`。

### 1.3 workbench_ui 现在是"CLI + 一层薄壳"

| 文件 | 行数 | 现状 |
|---|---|---|
| `bench_core.py` | 541 | 主窗口全部能力的纯逻辑（list/show/new/follow/import/export/weekly/backup/fav/cal） |
| `__main__.py` | 412 | argparse 分派 |
| `gui.py` | 12 | 只有一句 `import main` 然后调 `main.main()` |

也就是说：**"主窗口 UI"其实住在 `main.py` 里，`workbench_ui` 只是它的一个转发壳。**
名字与内容正好相反。

### 1.4 其它可清理的点

- ~~`db_merge/merge_core.py` **1180 行**：`FORMAT=1`（覆盖式）的 `build_plan` /
  `apply_plan` / `render_review` 仍在~~ —— **S2 已清理**（v5.23.0，merge_core
  913 行，旧格式计划文件改为明确拒绝）。
- 弹窗类各写一份：`FilterPopup` / `RangePopup` / `SidePanel` 在 `main.py` 与
  `db_copy/copy_gui.py` 各有一套（`FilterPopup` 两处同名）。
- `show_icon.py` 一个文件三个职责，且它的"生成 ps1/sh 脚本"属于发布工具。
- 打包：`[tool.uv] package = false` + 平铺 import，所以**装不上**（`pip install .` 装不了），
  也就没法 `import`。这正是"向可作为包 import 迈进"要解决的根因。

## 2. 三条路线

| | 甲：只搬 GUI | 乙：完整分层包（推荐） | 丙：分目录不建顶层包 |
|---|---|---|---|
| 做什么 | `MainApp` + 7 弹窗搬进 `workbench_ui/app.py`、`dialogs.py`；`main.py` 只剩 argparse | 建顶层包 `pmwb/`，内分 `core/`、`ui/`（=workbench_ui）、`cli/`、`tools/`；`package = true` | 根目录下建 `core/`、`ui/`、`tools/` 三个包，没有统一父包 |
| `import` 体验 | 不变（仍靠 cwd） | `import pmwb` / `from pmwb.core import db` 随处可用；`pip install -e .` 可装 | 仍需把仓库根加进 `sys.path`；`from core import db` 很怪 |
| 改动面 | main.py + workbench_ui | 全仓：所有 import、测试、setup、PyInstaller 入口 | 介于两者之间 |
| 风险 | 低 | 中（但可分步，每步门禁全绿） | 中 |
| 能解决"作为包 import" | 否 | **是** | 半 |

**推荐乙，但按 5 步走**，每步都是独立可合的 PR；任何一步都可以停在那里用。

## 3. 目标形态（方案乙）

```
pmwb/                        ← 顶层包（名字见 §5-1）
  __init__.py                ← 暴露 __version__、Database、CFG、open_db()
  __main__.py                ← python -m pmwb（= 现在的 main()）
  core/                      ← 纯逻辑，绝不 import tkinter
    config.py  config_rules.py  db.py  db_migrate/  importer.py  exporter.py
    notifier.py  console_io.py
  ui/                        ← 现在的 workbench_ui 升级为"UI 层"
    __init__.py
    app.py                   ← MainApp（从 main.py 搬来）
    dialogs.py               ← 7 个弹窗类（从 main.py 搬来）
    editor.py  reader.py  calendar_gui.py  gui_fonts.py  widgets.py（新增，公共弹窗）
    bench_core.py  __main__.py   ← CLI 侧保持
  cli/                       ← 非 GUI 的命令行
    quick_config/            ← 原 quick_config/
  tools/                     ← 会改别人库的子工具
    db_copy/ db_append/ db_split/ db_assign/ db_recycled/ db_merge/ db_analysis/
    weekreport_clean/
main.py                      ← 兼容薄壳：from pmwb.__main__ import main
fields.json  icon/  tests/  docs/  scripts/（含 setup.* 与 build_exe.ps1）
```

配套：

- `pyproject.toml`：`[tool.uv] package = true`、`[project.scripts] pmwb = "pmwb.__main__:main"`、
  `[project] version` 与 `pmwb.__init__.__version__` 单一来源
- 每个子工具仍可用 `python -m pmwb.tools.db_copy ...`（`__main__.py` 不变）
- 单字命令（`db_copy` / `quick_config` …）由 `setup.*` 生成的垫片继续提供，只是
  命令体改成 `python -m pmwb.tools.db_copy`
- PyInstaller 入口从 `main.py` / `x/__main__.py` 改成包内路径（8 个）

## 4. 分步实施（每步一个 PR，可单独回退）

| 步 | 内容 | 验收 |
|---|---|---|
| **S1** | `MainApp` + 7 弹窗搬进 `workbench_ui/`（`app.py` / `dialogs.py`）；`main.py` 瘦成 argparse + `--check-config` + 调 `workbench_ui.app`；`workbench_ui/gui.py` 改为直接起 `app.MainApp`（不再反向 import main） | 全量测试绿；`python main.py` 行为不变；`test_gui_layout` 的布局断言原样通过 |
| **S2** | 删掉 `db_merge` 的 `FORMAT=1` 覆盖式路径（`build_plan` / `apply_plan` / `render_review` 及其 md 分支），`merge_core` 预计瘦 400 行；旧格式计划文件改成"提示重新生成" | 合并相关测试全绿；`FORMAT=2` 端到端不变 |
| **S3** | 建 `pmwb/` 包，先搬 `core/`（config / config_rules / db / db_migrate / importer / exporter / notifier / console_io）；根目录留**兼容 shim**（`db.py` 内容变成 `from pmwb.core.db import *` 之类）让未搬的模块与测试继续工作 | 全量测试绿；`python -m pmwb.core.db` 可跑 |
| **S4** | `ui/`、`cli/`、`tools/` 搬完；`package = true` + `[project.scripts]`；`setup.*` / `build_exe.ps1` / 测试的 `copy_pkg` 同步；干掉 shim；`main.py` 变成 3 行薄壳 | 全量测试绿；`pip install -e .` 后 `import pmwb` 成功；8 个 exe 能构建（手工验一次） |
| **S5** | 收尾：`AGENTS.md` ③/④、`docs/`、README 的目录说明与命令、`docs/roadmap.md` 进度更新 | 文档无旧路径；守门测试全绿 |

### 4.1 进度

- **S1 已完成**（v5.22.0）：`WorkbenchWindow` + 7 个弹窗全部搬进
  `workbench_ui/app.py`，`main.py` 143 行。与上表的差异有两处：① 弹窗没另开
  `dialogs.py`，全放 `app.py`（要改布局时一处能看全，也少一层 import）；
  ② `workbench_ui/__main__.py` 的 `gui` 子命令仍转调 `main.main()`（用户定的
  "只跳转、不在这里实现"），所以并不存在 `workbench_ui → main → workbench_ui.app`
  的反向依赖问题——`main.main()` 内部才延迟 import `app`。

- **S2 已完成**（v5.23.0）：`db_merge/merge_core.py` 1180 → 891 行。删掉
  `FORMAT=1` 的 `build_plan` / `_summarize` / `approve_plan` / `apply_plan` /
  `_check_preconditions` 与 `render_review` 的 v1 分支；`load_plan` /
  `render_review` 遇到 `format=1` 明确拒绝并说明"请重新生成计划"。
  顺带补了 v2 的一个漏：跨库搬快照后若父指针悬空（父只在更早的 fork 里），
  现在复用 v1 的规矩——接在本库现有历史的尾巴上，链不许指空。

- **S3 / S4 已完成**（v6.0.0，一个 PR）：核心 9 个模块 → `pm_workbench/core/`，
  界面 → `pm_workbench/ui/`，`quick_config` → `pm_workbench/tools/quick_config/`，
  8 个 `db_*` 与 `weekreport_clean` → `pm_workbench/tools/`，`main.py` 的入口逻辑
  → `pm_workbench/entry.py`（根目录 `main.py` 变三行壳）。`package = true` +
  hatchling + 12 个 `[project.scripts]`；`setup.ps1` / `setup.sh` /
  `build_exe.ps1` 同步。S3 期间的根目录转发壳在 S4 末尾**删干净**，
  并且 `tests/test_code_style.py` 现在对账"AGENTS ③ 的可执行子包清单 vs 真实目录"。
  实测：`pip install -e .` 后 `import pm_workbench` 成立（uv 自身就是以可编辑方式装）。

- **S5 已完成**（v6.0.0）：AGENTS ③ 的数据流/分层/目录约定、② 的命令与期望数字、
  README 的版本与 README 链接、`docs/tasks/*` 里的模块路径、CHANGELOG 全部对齐；
  守门测试改扫 `pm_workbench/` 的包结构。

## 5. 需要你拍板的事（已定）

- 包名：**`pm_workbench`**
- 根目录 `python main.py`：**保留**（薄壳，老快捷方式与文档继续用）
- `db_merge` 的 v1 覆盖式：**删**（S2）
- GUI 公共组件：**不抽**（Tkinter 复用率低，各写一份可接受）
- `workbench_ui` 名字：进包后改名 **`ui`**（`pm_workbench.ui`）
- `copy_pkg`：**不动**（整树复制继续用，S4 时再单独复核）


1. **包名**：`pmwb/`（短，但意义不明）/ **`pm_workbench/`**（与项目名一致，我倾向这个）/
   `calendarsheet/`？
2. **是否保留根目录 `python main.py` 兼容**：保留（老快捷方式/文档继续用）还是彻底改成
   `python -m pm_workbench`？我建议保留薄壳，成本 3 行。
3. **`db_merge` 的 v1 覆盖式要不要删**（S2）：删了少了 400 行和一套并行的语义；
   代价是老计划文件必须重新生成（我会给一句提示）。
4. **GUI 公共组件抽不抽**（S1 之后）：`main.py` 与 `db_copy` 各有一套
   `FilterPopup` / `RangePopup` / `SidePanel`，抽到 `ui/widgets.py` 能少写一份，
   但要改两个 GUI 的调用点（有测试兜着）。
5. **`workbench_ui` 这个名字**：搬进 `ui/` 后它已经是"UI 层"，是否改名 `ui/`
   （即 `pm_workbench.ui`）？还是保留 `workbench_ui` 这个名字？
6. **测试改造方式**：`copy_pkg` 现在整树复制；搬到包结构后建议改成
   "只复制 `pm_workbench/` + `fields.json` + `icon/`"，用例数不变、跑得更快。

## 6. 风险与对策

| 风险 | 对策 |
|---|---|
| 平铺 import → 包 import 时，`conftest._patch_cfg` 里按模块名 patch 的冻结量（`config.CFG`、`db.SNAPSHOT_FIELDS`、`importer/exporter` 的常量）全部失效 | S3 一次改完 patch 列表，并加一条守门测试：`_patch_cfg` 覆盖的模块必须都存在 |
| 测试 `copy_pkg` 依赖目录结构；`test_gui_layout` / `test_db_migrate` 的 e2e 都靠它 | S4 同步改 `copy_pkg`，先跑 subset 再全量 |
| PyInstaller 8 个入口 + `setup.*` 垫片 | S4 里一次性改完，手工构建一次 `dist/` 验证（不入门禁） |
| `main.py` 的布局被 `test_gui_layout` 钉死（pack 顺序、横幅钉位） | S1 只搬文件不改代码；搬完原样跑那个测试 |
| 用户本地脚本/文档写的是 `python main.py` | 保留薄壳（§5-2） |
| 一次搬太多导致 PR 巨大、review 困难 | 按 S1~S5 分片，每片都全绿再合 |

## 7. 我建议的推进顺序

先做 **S1**（把 GUI 搬进 `workbench_ui`）——这正好是你说"很想做改动"的那块，风险最低，
效果最直观：`main.py` 从 1678 行降到 ~150 行，`workbench_ui` 名副其实。
然后再看 S2（删 v1 合并）与 S3~S5（建包），逐步推进。
