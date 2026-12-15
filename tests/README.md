# tests/ · 自动化测试套件

> 规矩与审查流程在 [../docs/tasks/task_testing.md](../docs/tasks/task_testing.md)，
> 这里只放"有哪些文件、怎么跑"。

## 现状（2026-12-14，v6.33.0）

51 个测试文件、931 用例。Windows 本机全量：

```bash
uv run python -m pytest tests/ -q
# → 931 passed, 6 skipped ≈ 4 分钟（未装 --extra plot）
```

5 个 skip：3 个 `matplotlib` 未安装（`uv sync --extra plot` 后消失）、
1 个 `pty`（Windows 没有 `termios`）、1 个 `setup.sh`（Linux/macOS 脚本）。

## 有哪些文件

| 区域 | 文件 | 覆盖什么 |
|---|---|---|
| 数据层 | `test_db.py` / `test_snapshot_parent.py` / `test_fts_reindex.py` / `test_roundtrip.py` | 查询引擎、分页、状态联动、收藏夹 CRUD、父指针、全文索引、导入导出往返 |
| 配置层 | `test_config.py` / `test_quick_config_*.py` | `fields.json` 校验器、lint 行号、upgrade/init/edit、CLI 与 GUI |
| 迁移 | `test_db_migrate.py` / `test_db_migrate_tool.py` / `fixtures/` | 版本阶梯、golden 库、`upgrade` 只读检查与真迁移 |
| 跨库工具 | `test_db_merge.py` / `test_merge_*.py` / `test_recycled.py` / `test_submodule_cli.py` | 三方合并（plan / judge / approve / apply）、回收站、7 个 `db_*` 子命令端到端 |
| 分析 | `test_db_analysis.py` / `test_weekreport_clean_cli.py` | 饼图/卡方/时间线报告、周报清洗 |
| 邮件 | `test_mail_*.py`（remote / digest / log / gui / keyring / config_core） | 远程指令、日报零项目信息、流水账打码、GUI 配置器、凭据 |
| 主程序 | `test_main_cli.py` / `test_workbench_ui.py` / `test_gui_layout.py` / `test_view_modes.py` / `test_editor_wheel.py` / `test_smart_favorites.py` | CLI 全链路、三视图、布局防回归、收藏夹规则、编辑器滚轮 |
| 基础设施 | `test_code_style.py` / `test_errors.py` / `test_console_io.py` / `test_diag.py` / `test_runlog_mailer.py` / `test_big_files_guard.py` / `test_manual_pdf.py` / `test_show_icon.py` | 注释/注解规矩、错误文案、编码、诊断包、运行日志、大文件红线、手册 PDF、图标 |
| 主题层 | `test_theme.py` | 色板、DPI 缩放、clam/ttk、tk 选项库、控件构造器、斑马纹 |
| 手动冒烟 | `smoke.py`（不入 pytest） | 发布前：启动→翻页→搜索→收藏夹→导出→截图 |

## 怎么跑

```bash
uv run python -m pytest tests/ -q                    # 全量
uv run python -m pytest tests/test_db.py -q          # 单文件
uv run python -m pytest tests/ -q --durations=25     # 找慢用例
uv run python -m pytest tests/ -q -ra                # 看 skip 理由
uv run python tests/smoke.py                         # L3 冒烟（发布前人工）

# Linux 无显示环境
xvfb-run -a uv run python -m pytest tests/ -q
```

**交付以 Windows 本机跑通为准**，Linux 绿不算数。

## 给改代码的人

- 所有用例用 `conftest.py` 的**最小 `fields.json`** + 临时库，
  **绝不**读写源码目录的 `fields.json` 或真实 `.db`；确实要读仓库配置时
  用 `PROJECT_ROOT` 拼绝对路径，且只读。
- **测试开始前就存在的 `.db` / `.json` 一个字节都不许变**（含 `tests/fixtures/`
  的 golden 库）：要写/迁移/升级，先 `shutil.copy2()` 到 `tmp_path` 或 `pkg` 沙箱，
  只动副本。完整规则与审查命令见
  [../docs/tasks/task_testing.md](../docs/tasks/task_testing.md) 的 §4.3。
- `conftest._patch_cfg` 负责替换各模块里 `from config import CFG` 的冻结引用
  （含 `db._SCHEMA`、`importer` 的 `DATE/INT/FLOAT/ALIASES`、`exporter` 的
  `COLS/HEADS`）——**新增同类冻结量必须同步补进去**。
- CLI 子进程用例用 `conftest` 的 `pkg` fixture（源码树副本）与 `copy_pkg()`，
  **不要自己 `shutil.copytree`**：漏排 `.git` / `.venv` 会把单条用例拖到十几秒。
- 沙箱里的 `fields.json` 由 `copy_pkg()` 统一换成 `tests/fixtures/test_fields.json`
  （v6.29.1）——这样开发者本机把仓库当数据目录用（自有 fields.json / sales_pm.db /
  mail.json）时，测试照跑。产品配置本身的合法性由 `test_config` 与
  `test_quick_config_parse` 直接读仓库文件保证。**改产品默认字段时，记得同步这个冻结副本**。
- GUI 外观统一走 `pm_workbench/ui/theme.py` + `widgets.py`（配色/DPI/按钮/卡片），
  别在窗口里写散落色值；规矩见 `docs/tasks/task_gui_theme.md`。
- GUI 用例：禁 `sleep`，断言只用 `winfo`/`pack_slaves` 几何；
  `messagebox` 必须打桩，否则无窗口管理器时永久阻塞；Windows 需 `update()`。
- 双平台雷区：窗口映射、文件编码（ini/源码保持 ASCII 或显式 `encoding`）、
  路径分隔符（用 `pathlib`）。
