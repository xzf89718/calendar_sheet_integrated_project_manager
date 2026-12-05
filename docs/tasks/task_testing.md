# 任务：加 / 改测试

> 最后核对：2026-12-05（v6.3.3）
> 验证方式：`uv run python -m pytest tests/ -q`（期望见下"步骤"里的基线）
> 用途：新增测试、改 `conftest`、动 GUI 用例前必读。改被测逻辑本身时先看对应任务文件。
> 相关红线：AGENTS.md ①-7（不碰真实库）、①-5（pytest.ini 纯 ASCII）

## 适用 / 不适用

- 适用：写用例、调 `tests/conftest.py`、处理平台相关失败、跑发布前冒烟。
- 不适用：只想确认某子命令行为（去 [task_cli.md](task_cli.md)）。

## 变量

- 不适用（用例自带临时目录与最小配置）。

## 步骤

1. 分层（见 `tests/README.md`）：L1 纯逻辑（`test_db` / `test_config` /
   `test_roundtrip`，毫秒级）；L2 GUI 防回归（`test_gui_layout` /
   `test_view_modes` / `test_main_cli` / `test_workbench_ui` 等，需 DISPLAY，
   无显示时 `importorskip` / `skipif`）；L3 `tests/smoke.py` 手动端到端，不入 pytest。
2. `tests/conftest.py` 是正确性关键：用临时目录生成的**最小 `fields.json`**
   构造 `Config`，再用 `_patch_cfg` 替换 `config` / `db` / `importer` /
   `exporter` / `reader` / `pm_workbench.entry` / `pm_workbench.ui.app` /
   `db_merge.merge_core` / `core.diag` 里 `from config import CFG` 的模块级引用，
   以及 `db._SCHEMA`、`db.SNAPSHOT_FIELDS`、`db.STATUS_OPTIONS`、`db.MILESTONES`、
   `importer` 的 `DATE/INT/FLOAT/ALIASES`、`exporter` 的 `COLS/HEADS`。
   **新增同类冻结量必须同步补进 `_patch_cfg`**。子进程用例（`python -m ...`）
   注意：子进程按 **cwd** 导入包、按 cwd 找 `fields.json`（v6.3.1），
   跨配置的用例要用 `conftest.mod_path()` + pkg 沙箱，别靠静默补列。
3. GUI 用例规矩：禁用 `sleep`；断言只用 `winfo_*` / `pack_slaves` 几何，不做
   像素对比；Windows 下窗口映射需显式 `update()`；会弹 `messagebox` 的路径
   必须打桩（无窗口管理器会永久阻塞）。
4. `tests/pytest.ini` **必须保持纯 ASCII**（中文 Windows 上 pytest 用 locale
   编码读 ini，非 ASCII 会让收集阶段崩），已用 `-p no:cacheprovider`。
5. 双平台纪律：日常开发可在 Linux（`xvfb-run`），**交付以 Windows 本机跑通为准**；
   用例不得依赖平台隐式行为（文件编码、路径分隔符、窗口映射）。
6. 跑全量：

```bash
uv run python -m pytest tests/ -q
```

> 期望（2026-12-05 基线，装了 `--extra plot`）：`546 passed / 2 skipped`；
> 不装 matplotlib 时多 3 个 skip（`546 passed / 5 skipped`）。timeline 的日期脆弱性已在
> v4.0.1 修掉（数据相对今天构造），此基线应随月份变化保持全绿。

```bash
uv run python tests/smoke.py
```

> 期望：启动→翻页→搜索→收藏夹→导出全流程走完并打印截图路径（发布前人工跑）。

## 验收

- [ ] 新增用例属于 L1 还是 L2 已在文件名 / docstring 里体现，L2 有跳过保护。
- [ ] 用例只写 `tmp_path`，未读写源码目录 `fields.json` 与真实 `.db`。
- [ ] 全量末行与基线一致，或差异在 PR 正文里逐条解释。

## 失败与例外

- 跑完 `scripts/show_icon.ps1` / `show_icon.sh` 显示 modified：已知良性（测试
  重写成 CRLF），`git checkout HEAD -- scripts/show_icon.ps1 scripts/show_icon.sh` 还原。
- timeline 用例再出现跨月失败：说明有用例把月份标签或"今天"写死了，按
  `_rel()` / `_rolling_labels()` 的写法改（v4.0.1 的修法）。
- 中文 Windows 收集阶段崩：检查 `tests/pytest.ini` 是否混进了非 ASCII 字节。
