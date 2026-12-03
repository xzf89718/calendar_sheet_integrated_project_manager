# AGENTS.md

写给第一次接触本仓库的 AI 编码代理。读完这一份就能知道：这是什么软件、
代码怎么分层、配置怎么驱动、命令怎么跑、测试怎么写、发布怎么做。
更细的用法与背景在 `README.md` 与各子目录的 `README.md`、`FIELDS-CONFIG.md`、
`CHANGELOG.md` 里，本文不重复。

## 一、项目概览

**日历表格聚合项目跟进工作台**（内部名 pm_workbench，README 版本头
v3.16.1，`CHANGELOG.md` 最新 v3.17.2），MIT 许可，作者 Ken /
zifeng.xu@foxmail.com。

- 面向"一个人或小团队并行跟进大量项目"的**本地单机**工作台：
  Tkinter 图形界面 + **一个 SQLite `.db` 文件**存全部数据，不联网、
  不注册、无服务端。
- 核心数据模型：`projects`（项目主表，只管当前指针与开关状态）+
  `snapshots`（快照表，**一次跟进 = 一条完整快照，只增不改**）。
  任意两版快照可逐字段红色高亮对比。
- **字段、列、状态、日历类别、模板、界面尺寸全部由根目录
  `fields.json` 驱动**，"改配置不改代码"。同一套代码换一份 JSON 就是
  另一个产品：销售跟进（根 `fields.json`）、求职投递
  （`example/qiuzhi_fields.json`）、实验记录本
  （`example/shiyan_fields.json`）。
- 仓库双远程同步：Gitee `origin`
  （xu-zifeng/cal-sheet-combine-management-framework）、GitHub
  （xzf89718/calendar_sheet_integrated_project_manager）。日常分支
  `main`；每个版本在 `v3.x.y` 分支上开发后合回 `main`。

## 二、技术栈与运行环境

- **Python 3.8 ~ 3.14**（README 明确 3.15 目前装不上依赖，不要推荐；
  仓库根的 `.python-version` 钉在 3.14，uv 据此选解释器）。
- GUI 用**标准库 tkinter**，不是第三方 GUI 框架；数据库用标准库
  `sqlite3`；命令行用 `argparse`。
- **包管理/环境管理用 uv**（v4.0.0 起）。`pyproject.toml` + `uv.lock`
  是唯一的依赖来源；`requirements.txt` / `requirements-docs.txt` 已删除，
  不再有 `pip install -r` 的流程。`uv sync` 建仓库根 `.venv` 并装依赖，
  日常命令一律前置 `uv run`。
- 第三方依赖（`pyproject.toml` 的 `dependencies`）：
  - `openpyxl>=3.1`：xlsx 导入导出（必需）；
  - `scipy>=1.10`：`db_analysis chi2` 的卡方 p 值（v3.17.0 起必需）；
  - `windows-toasts>=1.1`：Windows 通知（只在 win32 且 Python>=3.9 装；
    装不上时 `notifier` 探测不到库，通知静默失效，不影响其他功能）；
  - `matplotlib`（`optional-dependencies` 的 `plot`）：`db_analysis pie
    --png` 出图，`uv sync --extra plot`。
- 依赖分组（PEP 735 `dependency-groups`）：`dev`（pytest，`uv sync`
  默认装）、`docs`（Sphinx + 主题，`uv sync --group docs`）、`exe`
  （PyInstaller，`uv sync --group exe`）。非默认组不会自动安装。
- **没有** `setup.py` / `package.json`，也**没有 CI 配置**（`.github/`
  不存在）。项目**不是可安装包**：`[tool.uv]` 里 `package = false`，
  所有入口都在仓库根目录以 `uv run python main.py` /
  `uv run python -m <包名>` 运行。**不要给它加 `[build-system]`**——
  一旦变成可安装项目，平铺在根目录的模块会被装进 site-packages，
  `from config import CFG` 那套 import 语义就变了。
- 改依赖的唯一流程：改 `pyproject.toml` → `uv lock` → 提交 `uv.lock`。
  不要手改 `uv.lock`，也不要再往 `.venv` 里 `pip install`（下次
  `uv sync` 会把它清掉）。
- 运行时目录锚定（`config.py` 顶部）：
  - 源码运行：`BASE_DIR` = 代码所在目录；
  - PyInstaller 冻结后：`BASE_DIR` = exe 所在目录（exe 在子目录时
    向上找一级共享 `fields.json`）。
  `fields.json`、数据库、`backups/`、`exports/` 全部锚到 `BASE_DIR`，
  保证"exe 旁边放 JSON、旁边长数据库"。

## 三、目录结构与模块划分

仓库是"根目录平铺核心模块 + 若干个自成一体的子包"。子包的大致形态：
`<name>/__init__.py`（导出纯逻辑）、一个不 import tkinter 的纯逻辑文件
（命名不完全统一：`copy_core.py`、`append_core.py`、`split_core.py`、
`assign_core.py`、`recycled_core.py`、`clean_core.py`、`bench_core.py`、
`analysis_core.py` + `algo_*.py`）、`<name>_gui.py`（多数有，图形界面）、
`__main__.py`（`python -m <name>` 的 argparse 入口）、`README.md`（用法）。

根目录核心（GUI 主程序）：

| 文件 | 职责 |
|------|------|
| `main.py`（约 2100 行） | 主程序 GUI 入口 `MainApp`：日历 + 按钮行 + 项目列表、三视图模式、周报模式、收藏夹、各种弹窗；`main()` 解析 `--view` / `--show-icon` / `--no-show-icon` / `--check-config` |
| `config.py` | 加载并校验 `fields.json`，import 时实例化全局 `CFG`；派生 `names` / `labels` / `display_cols` / `date_fields` / `status_options` 等；`validate_config_data()` 是纯校验函数 |
| `db.py` | 数据层 `Database`：schema 生成与补列、项目/快照 CRUD、筛选分页查询 `_build_where` / `query_projects`、收藏夹、日历/周报取数；以及字段校验 `validate_field_input` / `validate_snapshot_fields` / `check_date_bounds`（GUI 与 CLI 共用）。库备份内核 `backup_database` 在 `workbench_ui/bench_core.py`，GUI 按钮与 CLI `backup` 共用它 |
| `calendar_gui.py` | 通用日历组件，不认识任何业务（只吃 `get_entries` / 回调） |
| `editor.py` | 新建/编辑跟进表单（`SnapshotEditor`） |
| `reader.py` | 项目详情窗（当前状态 + 快照时间线 + 两版对比），只读 |
| `importer.py` / `exporter.py` | xlsx/csv 导入与导出（列序、别名、单元格转换） |
| `notifier.py` | Windows 通知（`windows_toasts` / `win10toast` 探测，非 Windows 静默） |
| `gui_fonts.py` | 各工具包独立 UI 配置应用器（`ui.<程序名>.font` / `window`） |
| `show_icon.py` | 品牌图标：终端字符画生成、`--show-icon` 参数注入、GUI 闪屏 |
| `fields.json` | **唯一配置文件**，销售形态默认配置 |
| `example/` | 另两个形态的 JSON 与 Excel 模板 |
| `scripts/` | 开发者脚本（文档体检、文档构建、一键分析、图标重采样） |
| `tests/` | pytest 套件 + `smoke.py` 冒烟 |
| `docs/` | Sphinx 文档源（`*.rst` + `conf.py`），产物在 `docs/build/` |
| `icon/`、`figure/` | 品牌图标、README 截图 |
| `setup.ps1` / `setup.sh` | 在 `bin/` 生成 `db_*` 等单字命令 shim 并挂 PATH |
| `build_exe.ps1` | PyInstaller 打包脚本 |

工具子包（README 说的"七件套" = 复制 / 追加 / 分拆 / 赋值 / 周报清洗 /
分析 / 回收站，外加命令行工作台）。它们都与主程序共享同一份
`fields.json` 与同一个数据库：

| 包 | 作用 | 入口 |
|----|------|------|
| `workbench_ui/` | **主窗口全部 GUI 功能的命令行版**（`bench_core.py` 纯逻辑 + `__main__.py` 打印），另可 `gui` 子命令进入 GUI | `uv run python -m workbench_ui <list/show/new/follow/import/export/weekly/backup/notify/cal/fav/gui>` |
| `db_copy/` | 把源库选中项目（含全部历史）追加进目标库，只新增不覆盖 | `uv run python -m db_copy A.db B.db 1 2 [--all] [gui]` |
| `db_append/` | 多源库依次整库追加进目标库（团队汇总场景） | `uv run python -m db_append 目标.db 源1.db [源2.db ...] [gui]` |
| `db_split/` | 按某列取值把源库拆成多个 `.db`（文件名配方在 `fields.json` 的 `split` 段） | `uv run python -m db_split 源.db --key 字段 [--dest 目录] [--preview] [gui]` |
| `db_assign/` | 全库某列统一赋值，**默认只预览**，`--yes` 才写 | `uv run python -m db_assign 库.db --field 列 [--value 值] [--yes] [gui]` |
| `db_recycled/` | 回收站查看 / 恢复 / 永久删除（`fields.json` 的 `recycle_bin.enabled` 开启） | `uv run python -m db_recycled 库.db [--restore ID\|all] [--purge ID] [--empty] [gui]` |
| `weekreport_clean/` | 清洗周报模式导出的 xlsx：只保留"写入日期出现在跟进记录里"的行 | `uv run python -m weekreport_clean preview\|clean <xlsx> [gui]` |
| `db_analysis/` | **只读**数据分析：`pie`（饼图/计数）、`timeline`（项目时间点 HTML）、`chi2`（卡方列联表）；铁律绝不写库 | `uv run python -m db_analysis pie\|timeline\|chi2 ...` |

关键分层约束：**GUI 层不写数据逻辑，数据层不认识 GUI**。校验函数
（`validate_field_input` / `validate_snapshot_fields` / `check_date_bounds`）
在 `db.py`，GUI（`editor.py`）与 CLI（`workbench_ui/bench_core.py`）共用
同一份实现，不要在两侧各写一套。

## 四、配置驱动与数据约定（改代码前必读）

- **字段不硬编码**。列名/显示名/类型/默认值/是否多行/列宽/顺序都来自
  `fields.json` 的 `fields` 段；`config.CFG` 在 import 时提供派生视图
  （`CFG.names`、`CFG.labels`、`CFG.date_fields`、`CFG.field_defaults`、
  `CFG.display_cols`、`CFG.choice_fields`、`CFG.status_options`、
  `CFG.status_field` 等）。新增逻辑优先读 `CFG`，不要在代码里写字段名。
  已被 GUI 硬编码引用的名字只有 `followup_note`（周报列 / 最新跟进），
  测试最小配置必须包含它。
- **JSON 注释约定**：`fields.json` 里所有 `_` 开头的键都是注释，
  `Config.__init__` 加载时直接剔除，程序内任何路径接触不到。
- **配置只在启动时读一次，运行期不变**。改配置的流程是"关软件 →
  改 `fields.json` → 重启"。配置损坏时 `config` import 即抛
  `ValueError`，`main.py` / `workbench_ui` 捕获后打印错误清单并退出，
  不建库、不弹窗、无 traceback。
- **表结构随配置自动补列**：`Database._reconcile_columns` 在启动时按
  `fields` 核对并补列；快照业务字段平铺在 `snapshots` 表里（便于外部
  SQLite 工具阅读和 diff），类型映射见 `db._SQL_TYPES`。
- **数据语义红线（v3.13.0）**：空字符串、零值、`None`（缺失）三种语义
  永不相混。写库统一走 `db._db_value`，**禁止用 truthiness 判断有值**；
  比较/排序用 `_cmp_value`。
- 快照只增不改：`Database.add_snapshot` / `create_project` 落一条完整
  快照，`projects.current_id` 指向当前版本；改动摘要由 `diff_summary`
  自动生成。
- 日期：`db.normalize_date` 只做前缀正则把中文/全角/斜杠日期统一成
  `YYYY-MM-DD`，**不校验日历合法性**；需要真实日期时再补
  `date.fromisoformat`（`db_analysis/__main__._norm_date` 就是这种严格版）。
- 回收站是"主表同构的独立表"（`recycled_projects` /
  `recycled_snapshots` / `recycled_collection_items`），回收后主表查询
  天然不命中；恢复时原 id 空闲则原位放回，否则重编 id。
- 库路径锚定：主程序、`workbench_ui`、`db_analysis` **没有也不接受
  `--db` 参数**，一律锚定 `fields.json` 同目录；`db_copy` / `db_append` /
  `db_split` / `db_assign` / `db_recycled` 接受显式库路径（跨库操作）。

## 五、常用命令

```bash
# 首次：建 .venv 并按 uv.lock 装依赖（Windows 有桌面；数据文件首次启动自动创建）
uv sync
uv run python main.py
uv run python main.py --view calendar        # 仅日历
uv run python main.py --view table           # 仅表格
uv run python main.py --check-config         # 只校验 fields.json；退出码 0/1

# 命令行工作台（与 GUI 同源）：筛选 --where 字段=值（英文字段名），
# 日期字段支持 起~止；导出/周报只接受目录，文件名自动生成
uv run python -m workbench_ui list --search 关键词 --sort start_date --desc
uv run python -m workbench_ui show 12 --hist 2
uv run python -m workbench_ui follow 12 --set city=上海 --note "已发正式报价"
uv run python -m workbench_ui export exports/ --csv
uv run python -m workbench_ui weekly --date-from 2026-11-30 --date-to 2026-12-06

# 分析（字段参数一律填 fields.json 的英文 name，不是中文 label）
uv run python -m db_analysis pie --field city --top 9
uv run python -m db_analysis timeline --split
uv run python -m db_analysis chi2 --row 分类字段A --col 分类字段B
# chi2 需要两个不同的 choice/status 字段；默认销售配置只有 status 一个，
# 直接跑会因"可用字段不足/同字段"被拒——先加分类字段或换 example 形态。

# 一键分析批处理（改文件头参数区；日期令牌 @today / @today-1m）
uv run python scripts/runmyanalysis.py

# 生成单字命令 shim（写入 bin/ 并挂 PATH），之后可用 db_split 等短命令
powershell -ExecutionPolicy Bypass -File setup.ps1   # Windows
bash setup.sh                                       # Linux/macOS
```

`setup.ps1` / `setup.sh` 生成的 shim 里是 `python -m <包>`，从系统
Python 起——装了 uv 后想让 shim 也用 `.venv`，把 shim 里的
`python` 换成 `uv run python` 即可（shim 在 `bin/`，已被 gitignore）。

**退出码约定（全部 CLI 统一）**：`0` 成功；`1` 业务错误（消息打印到
stderr，**不打 traceback**）；`2` argparse 参数错误。`workbench_ui` 的
业务错误统一是 `bench_core.BenchError`，`db_analysis` 是
`analysis_core.AnalysisError`。

**品牌图标开关**：所有 CLI 入口（`main.py`、`workbench_ui`、各 `db_*`
模块）都接受 `--show-icon` / `--no-show-icon`，覆盖 `fields.json` 的
`ui.show_icon`；CLI 下先播终端字符画再执行命令，GUI 下为 3 秒闪屏。
`python -m workbench_ui --show-icon` 单独用 = 只播图标后退出。

## 六、测试

```bash
uv sync                                # 运行依赖 + dev 组（pytest）
uv run python -m pytest tests/ -q             # Windows 有桌面，直接跑
xvfb-run -a uv run python -m pytest tests/ -q # Linux 无显示环境
uv run python tests/smoke.py                  # L3 冒烟：发布前人工跑，不在 pytest 里
```

- 分层（见 `tests/README.md`）：L1 纯逻辑（`test_db` / `test_config` /
  `test_roundtrip` 等，毫秒级）；L2 GUI 防回归（`test_gui_layout` /
  `test_view_modes` / `test_main_cli` / `test_workbench_ui` 等，需要
  DISPLAY，无显示时 importorskip/skipif）；L3 `smoke.py` 手动端到端。
- **`tests/conftest.py` 是测试正确性的关键**：它用临时目录里生成的
  **最小 `fields.json`** 构造 `Config`，再用 `_patch_cfg` 把
  `config` / `db` / `importer` / `exporter` / `reader` / `main` 里
  `from config import CFG` 绑死的模块级引用、以及 `db._SCHEMA`、
  `db.SNAPSHOT_FIELDS`、`db.STATUS_OPTIONS`、`importer` 的
  `DATE/INT/FLOAT/ALIASES`、`exporter` 的 `COLS/HEADS` 全部替换掉。
  **新增同类的模块级冻结量时必须同步补进 `_patch_cfg`**，否则测试会
  悄悄使用真实配置。
- **绝不读写源码目录的 `fields.json` 或真实 `.db`**，也绝不通过改源码
  目录的 `fields.json` 来跑测试。CLI 用例（`test_submodule_cli.py` 等）
  走 `subprocess` 起独立进程，使用真实配置 + 临时库。
- GUI 测试规矩：禁用 `sleep`，断言只用 `winfo_*` / `pack_slaves` 几何，
  不做像素对比；Windows 下窗口映射需要显式 `update()`；会弹
  `messagebox` 的路径必须打桩（无窗口管理器会永久阻塞）。
- `tests/pytest.ini` **必须保持纯 ASCII**（中文 Windows 上 pytest 用
  locale 编码读 ini，非 ASCII 字节会让整个收集阶段崩掉）；缓存已用
  `-p no:cacheprovider` 关闭。
- 双平台纪律：日常开发/沙箱在 Linux（xvfb），**最终交付以 Windows
  本机 `python -m pytest tests/ -q` + `python tests/smoke.py` 跑通为准**。
  写测试禁止依赖平台隐式行为（文件编码、路径分隔符、窗口映射）。
- 已知现状（2026-12-03 实测，uv 下）：`uv run python -m pytest tests/ -q`
  得到 **297 passed / 2 skipped / 5 failed**（装了 `--extra plot` 的前提；
  不装 matplotlib 时那 3 个饼图用例 skip，变成 294 passed / 5 skipped）。
  失败全部集中在
  `tests/test_db_analysis.py` 的 timeline 用例——它们把 rolling 窗口的
  起止月份写死了，实际输出随当月漂移，属既有测试的日期脆弱性，
  不是代码回归；改 timeline 相关代码时请顺带修正这些断言。
- 跑完整 pytest 后 `scripts/show_icon.ps1` / `scripts/show_icon.sh`
  可能被测试重写成 CRLF 而显示 modified，属良性，`git checkout --`
  还原即可。

## 七、代码风格与文档约定

- **源码 UTF-8**，每个 `.py` 文件首行 `# -*- coding: utf-8 -*-`；
  注释、docstring、提交信息、README 一律**中文**（PowerShell 脚本例外，
  见下）。代码本身用英文标识符、4 空格缩进、模块/函数 snake_case、
  类 CamelCase。
- **docstring 是硬要求**：`scripts/check_docs.py` 扫描仓库 `.py`（默认跳过
  tests/docs/build 等；`build_docs.ps1` 只传入 `docs/*.rst` 的 automodule
  列表），报告"缺 docstring""docstring 声明了返回值但函数体没有返回 /
  反之"，退出码 0=全绿、1=有问题（可接 CI）。docstring 用 **Sphinx 原生
  reST 风格**（`中文摘要 + 说明 + :param: / :type: / :return: / :rtype:`，
  `:raises:` 按需），不使用 Napoleon/Google 风格。改过被 `docs/*.rst`
  收录的模块后，交付前跑：
  ```bash
  uv run python scripts/check_docs.py
  powershell -File scripts/build_docs.ps1   # 先体检再 sphinx-build（内部走 uv sync --group docs）
  ```
- **不要给"显而易见"的代码加解释性注释**；本项目现有注释多用于记录
  设计约束、历史 BUG、版本决策（如"pack 顺序坑""v3.13.0 数据语义红线"）
  这类代码本身说不出的信息，沿用这个习惯，不要写复述代码的注释。
- **PowerShell 脚本（`.ps1`）保持纯英文/ASCII**，避免 Windows
  PowerShell 5.1 非 ASCII 编码问题；`pytest.ini` 同理。
- CSV 输出统一 `utf-8-sig` + 纯 LF（Excel 双击中文不乱码）；导入按
  同一编码对称读取。
- 错误处理：面向用户的错误消息写中文、进 stderr、退出码 1，不打印
  traceback；内部不可预期异常可让它们冒泡，但 CLI 入口要给出可读提示。
- 兼容性：目标 Python 3.8+，不要用 3.9+ 才有的语法（如内置泛型
  `list[str]` 运行时求值、`match`）。

## 八、文档与版本

- Sphinx 配置在 `docs/conf.py`（autodoc + viewcode，语言 `zh_CN`，
  reST 原生风格）；每个被文档化的模块对应一个 `docs/<module>.rst`
  （`.. automodule::`），并在 `docs/index.rst` 的 toctree 里登记。
  `scripts/build_docs.ps1` 会从 `docs/*.rst` 的 automodule 列表推导出
  要体检的文件，再构建到 `docs/build/html`。
- `CHANGELOG.md` **版本规则：修复动第三位，功能动第二位，结构动第一位**；
  每条记录写清改了什么、为什么、测试结果（如"297 测试通过，check_docs
  全绿"）。发布时同步更新 `README.md` 版本头与 `docs/conf.py` 的
  `release`、`pyproject.toml` 的 `version` 三处（v4.0.0 起三处都在
  v4.0.0，uv 迁移那次已对齐；以后改版本别只改一处）。
- 各子包目录都有自己的 `README.md`（用法、参数、示例、注意事项）；
  改 CLI 参数或行为时必须同步更新对应 README，项目把"接口与文档同步"
  当交付标准。

## 九、打包与部署

```powershell
# 可选：打包成 exe（先 uv sync --group exe）
pwsh ./build_exe.ps1
```

- 产物全部平铺在 `dist/`：`sales_pm.exe`（主程序）、`db_copy.exe`、
  `db_append.exe`、`weekreport_clean.exe`、`db_assign.exe`、
  `db_split.exe`，外加 `fields.json`。整个 `dist/` 拷走即用。
- 打包用 `--onefile --console`、`--collect-all windows_toasts`，图标为
  `icon/pm_workbench_icon.ico`；`build/<name>` 是 PyInstaller 工作目录
  （`.gitignore` 已忽略）。`build_exe.ps1` 用 `uv run --group exe
  pyinstaller` 跑，不依赖全局 PATH 里的 pyinstaller。
- 部署只需：Python 3.8~3.14 + `uv sync` + `uv run python main.py`；
  数据文件与程序同目录自动生成，备份 = 复制 `.db`
  文件（GUI/CLI 也有一键备份，走 SQLite 在线备份接口，同时备份
  `fields.json`）。
- 换产品形态：把 `example/` 里对应 JSON **复制并改名**为根目录
  `fields.json`，重启生效；建议同时改 `db_name` 用独立数据库。

## 十、安全与数据注意事项

- 软件**不联网、不上传、无遥测**；数据只在本机 SQLite 文件里。不要
  引入会外发数据的依赖或统计代码。
- 通知走本机 Windows API（`windows-toasts` / `win10toast`），未安装时
  静默跳过；`workbench_ui notify` 按设计只打印终端，不弹系统通知。
- 破坏性操作必须谨慎：`db_recycled --purge` / `--empty` 是物理销毁
  且命令行不给二次确认；`db_assign` 只有加 `--yes` 才写库；`db_split`
  目标文件已存在会拒绝覆盖。改这些默认值前先想清楚。
- `db_copy` / `db_append` 只新增、不覆盖，写失败回滚（`db_append` 按
  源库逐库回滚，已完成的源保留）；新增跨库逻辑要沿用这些约束。
- 仓库里不应出现真实客户名、人名等业务数据；README 截图用的是实验
  形态演示数据。测试和示例一律用虚构数据。
- `.gitignore` 已忽略 `*.db`、`*.pyc`、`__pycache__`、`.venv/`、`bin/`、
  `exports/`、`backups/`、`build/`、`dist/`、`docs/build/`、
  `db_analysis/pie/`、`db_analysis/timeline/`、`db_analysis/chi2/`——
  不要把数据库、导出物、构建产物提交进仓库。

## 十一、常见的坑（踩过就记在这里）

- `from config import CFG` 是 **import 时绑定**；`db.py` 还用
  `CFG.names` 冻结了 `SNAPSHOT_FIELDS` 和 `_SCHEMA`，`importer` /
  `exporter` 同样冻结了一批模块级常量。测试里靠 `conftest._patch_cfg`
  替换；新代码尽量在函数内通过 `config.CFG` / `db` 模块属性取值
  （`workbench_ui/bench_core.py` 与 `db_recycled/recycled_core.py` 就是
  这么写的），避免再制造冻结绑定。
- 配置只在启动时读：测试或脚本里改 `fields.json` 后必须重新构造
  `Config`，不要指望运行中的进程感知。
- Tkinter `pack` 顺序有历史 BUG（分页行必须先 `pack(side="bottom")`、
  收藏夹横幅用 `before=` 钉位），`test_gui_layout.py` 把这些布局钉死，
  动布局前先看测试与其中记录的历史版本号。
- `normalize_date` 不查日历，`2026-13-01` 也能通过；涉及真实日期比较
  时补 `date.fromisoformat`。
- 周报是只读视图，数据唯一入口是跟进表；周报口径是"写入时间落在
  本周"，导入/补录会污染，所以才有 `weekreport_clean`（按"写入日期
  是否出现在跟进记录里"过滤）。
- 命令行里的字段参数用 **`fields.json` 的英文 `name`**（如 `city`），
  不是界面中文 label；报错时会列出可用字段名。
- **uv 的坑（v4.0.0 起）**：
  - 所有入口必须 `uv run python ...`。直接 `python main.py` 会用系统
    Python，缺依赖或依赖版本与 `uv.lock` 不一致，跑出来的结果不可信。
  - `uv sync` 会按锁文件**修剪** `.venv`：手工 `pip install` 进去的包
    下次 sync 就没了。缺什么改 `pyproject.toml` 再 `uv lock`。
  - `docs` / `exe` / `plot` 都不是默认组，`uv sync` 不装。跑文档构建要
    `uv sync --group docs`，打包要 `--group exe`，出图要 `--extra plot`。
  - `requires-python` 是 `>=3.8`，所以 `uv lock` 做的是**全版本区间**
    的通用解析：给依赖加 `python_version` / `sys_platform` marker 时
    要保证 3.8 分支也能解出来（`windows-toasts`、`matplotlib` 就是
    这样加 marker 的），否则 `uv lock` 直接报无解。
  - 改依赖后忘提交 `uv.lock`，别人机器上解析出来的版本会不一样——
    `uv.lock` 必须进版本库。

