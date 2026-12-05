# 任务：CLI 子命令（pm_workbench.ui、db_* 七件套、db_analysis、weekreport_clean）

> 最后核对：2026-12-05（v6.3.3）
> 验证方式：`uv run python -m pytest tests/test_submodule_cli.py tests/test_workbench_ui.py -q`
> 用途：加 / 改 CLI 子命令、参数、输出前必读。改库语义时去
> [task_data_model.md](task_data_model.md)。
> 相关红线：AGENTS.md ①-3（uv run）、①-4（文档同步）、①-9（错误处理）

## 适用 / 不适用

- 适用：新增 `python -m <包>` 的参数、改输出、改退出码、改字段参数规则。
- 不适用：GUI 交互与布局（去 `pm_workbench/ui/README.md` 与该包 README）。

## 变量

- 〔字段名〕：`fields.json` 的英文 `name`（如 `city`），**不是**界面中文 label；
  报错时会列出可用字段名。
- 〔库路径〕：仅跨库子命令需要（见下表）。

## 步骤

1. 命令全集（一律前置 `uv run`）：

```bash
uv run python -m pm_workbench.ui list|show|new|follow|import|export|weekly|backup|notify|cal|fav|gui
uv run python -m pm_workbench.tools.db_copy 源.db 目标.db 1 2 [--all] [gui]
uv run python -m pm_workbench.tools.db_append 目标.db 源1.db [源2.db ...] [gui]
uv run python -m pm_workbench.tools.db_split 源.db --key 字段 [--dest 目录] [--preview] [gui]
uv run python -m pm_workbench.tools.db_assign 库.db --field 列 [--value 值] [--yes] [gui]
uv run python -m pm_workbench.tools.db_recycled 库.db [--restore ID|all] [--purge ID] [--empty] [gui]
uv run python -m pm_workbench.tools.weekreport_clean preview|clean <xlsx> [gui]
uv run python -m pm_workbench.tools.db_analysis pie|timeline|chi2 ...
```

> 期望：每条 `--help` 退出码 `0` 并打印参数表。

2. 退出码三档（全部 CLI 统一）：`0` 成功；`1` 业务错误（中文消息进 stderr，
   **不打 traceback**）；`2` argparse 参数错误。`pm_workbench.ui` 的业务错误统一是
   `bench_core.BenchError`，`db_analysis` 是 `analysis_core.AnalysisError`。
3. 库路径规则：主程序、`pm_workbench.ui`、`db_analysis` **没有** `--db`（按
   `config.resolve_base_dir()`：`PW_HOME` → 当前目录有 `fields.json` 就用它 →
   程序目录）；`db_copy` / `db_append` / `db_split` / `db_assign` /
   `db_recycled` 必须显式给库路径。
4. `--where` 语法：`字段=值`，日期字段支持 `起~止`；`--from` / `--to` 走
   `_window` 共用层（`--from` 晚于 `--to` 报区间错误，不静默出空结果）。
5. 品牌图标开关：所有入口接受 `--show-icon` / `--no-show-icon`，覆盖
   `fields.json` 的 `ui.show_icon`；CLI 播终端字符画，GUI 为 3 秒闪屏；
   `uv run python -m pm_workbench.ui --show-icon` 单独用 = 只播图标后退出。
6. 改完必须同步该子包的 `README.md`（AGENTS.md ①-4），并跑：

```bash
uv run python -m pytest tests/test_submodule_cli.py tests/test_workbench_ui.py -q
```

> 期望：末行 `NN passed`；若给测试新增用例，用例内断言 stderr 首行中文提示与退出码。

7. 可选的"单字命令"shim（把 `python -m pm_workbench.tools.db_split` 变成 `db_split`）：

```bash
powershell -ExecutionPolicy ByPass -File scripts/setup.ps1   # Windows：bin\*.cmd + 挂用户 PATH
bash scripts/setup.sh                                       # Linux/macOS：bin/ + 软链到 ~/.local/bin
```

> 期望：逐个打印 `created ...\bin\<包>`，末尾提示已挂 PATH；之后 `db_split --help`
> 退出码 `0`。shim 内部是 `uv run --project <仓库根> python -m <包>`，前置条件是
> uv 在 PATH 且跑过一次 `uv sync`（缺 `.venv` 时 shim 会现场同步）。

## 验收

- [ ] 新参数写了 `--help` 文案并进了对应 README。
- [ ] 业务错误路径有退出码 + stderr 断言，未抛 traceback。
- [ ] 跨库子命令仍要求显式库路径，未新增隐式默认库。

## 失败与例外

- `db_analysis chi2` 报"可用字段不足 / 同字段"：默认销售配置只有 `status`
  一个分类字段，需先加分类字段或换 `example/` 形态。
- 字段参数报错：调用方可能填了中文 label，改填英文 `name`。
