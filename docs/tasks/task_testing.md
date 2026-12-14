# 任务：加 / 改测试（含"把测试全面审一遍"的做法）

> 最后核对：2026-12-14（v6.33.0）
> 验证方式：`uv run python -m pytest tests/ -q`（基线见 §2）
> 用途：新增/修改测试、动 `conftest`、调 GUI 用例，以及"全面审查测试"时必读。
> 相关红线：AGENTS ①-7（测试只读写临时目录；**不得修改 / 删除 / 覆盖 / 篡改已有的
> `.db` 与 `.json`**——见 §4.3）、①-5（`pytest.ini` 纯 ASCII）、
> ②（提交 >1 MiB 文件前必须停下）。

## 1. 分层与现状（2026-12-14：51 个测试文件、926 用例）

| 层 | 判据 | 代表文件 | 特征 |
|---|---|---|---|
| **L1 纯逻辑** | 不 import tkinter、不起子进程 | `test_db` / `test_config` / `test_roundtrip` / `test_snapshot_parent` / `test_fts_reindex` / `test_merge_*`（V2 三方合并）/ `test_quick_config_*` / `test_mail_*` / `test_big_files_guard` | 毫秒~秒级，改逻辑先跑这层 |
| **L2 GUI 防回归** | 真建 Tk 窗口；只断言 `winfo_*` / `pack_slaves` 几何 | `test_gui_layout` / `test_view_modes` / `test_merge_gui_layout` / `test_mail_gui` / `test_quick_config_gui` / `test_editor_wheel` | 需 DISPLAY；Windows 上必须 `update()` 才映射窗口 |
| **L2 子进程全链路** | `python -m ...` 跑在**源码树副本**里 | `test_workbench_ui` / `test_submodule_cli` / `test_db_analysis` / `test_db_migrate*` / `test_main_cli` / `test_recycled` / `test_quick_config_cli` | 每个进程 0.2~0.3s，占全量时间的大头 |
| **L3 手动冒烟** | `tests/smoke.py`，不入 pytest | `smoke.py` | 发布前人工跑：启动→翻页→搜索→收藏夹→导出→截图 |

`fixtures/` 放**历史版本的 golden 库**（`db_v0_legacy` / `db_v1` / `db_v2` / `db_v3`）：
加迁移步骤时必须同时加一个，见 `fixtures/README.md`。

## 2. 基线（改完测试就同步这里）

Windows 本机、`uv sync`（**不装** `--extra plot`）：

```
uv run python -m pytest tests/ -q
→ 926 passed, 6 skipped  ≈ 4 分钟
```

6 个 skip 分四类，都属正常：

| 数量 | 原因 |
|---|---|
| 3 | `matplotlib` 未安装（`--extra plot` 后这 3 条会跑起来） |
| 1 | `pty` 模块（Windows 没有 `termios`） |
| 1 | `setup.sh` 是 Linux/macOS 脚本，Windows 上跳过 |
| 1 | `test_theme::test_bootstrap_noop_off_windows`（Windows 上不许在测试进程调 `bootstrap()`，防高 DPI 几何漂移） |

数字会随版本涨——**涨了就在 PR 里写"新增 N 条"，并把这节更新**；掉了要能逐条解释。

## 3. 怎么跑

```bash
uv run python -m pytest tests/ -q                    # 全量（交付前必须绿）
uv run python -m pytest tests/test_db.py -q          # 单文件
uv run python -m pytest tests/ -q --durations=25     # 找慢用例
uv run python -m pytest tests/ -q -ra                # 看每个 skip 的理由
uv run python -m pytest tests/ -q -k "mail or merge" # 按名字挑
uv run python tests/smoke.py                         # L3 手动冒烟
```

Linux 无显示环境：`xvfb-run -a uv run python -m pytest tests/ -q`。
**交付以 Windows 本机跑通为准**，Linux 绿不算数。

## 4. `tests/conftest.py` 是正确性关键

### 4.1 冻结绑定必须补进 `_patch_cfg`

`from config import CFG` 是 import 时绑定；`db` 还用 `CFG.names` 冻结了
`SNAPSHOT_FIELDS` / `_SCHEMA`，`importer` / `exporter` 同样冻结了
`DATE/INT/FLOAT/ALIASES`、`COLS/HEADS`。所以每个用例构造 `Database` 前，
`_patch_cfg` 必须把 `config` / `db` / `importer` / `exporter` / `reader` /
`pm_workbench.entry` / `pm_workbench.ui.app` / `db_merge.merge_core` /
`core.diag` 里的模块级引用换成本用例的最小配置。
**新增同类冻结量必须同步补进去**，否则测试会悄悄用真实配置（看起来绿，其实测错）。

### 4.2 子进程沙箱：`copy_pkg` / `pkg` / `run_ui`（v6.25.1 收编）

子进程按 **cwd** 找 `fields.json` 与库，所以 CLI 用例要在"整棵源码树副本"里跑。
三个设施都在 `conftest.py`，别再各写一份：

| 名字 | 用途 |
|---|---|
| `copy_pkg(dst)` | 拷源码树到 `dst`；排除 `COPY_SKIP`（`.git` / `.venv` / `dist` / `build` / `logs` / `backups` / `exports` / `bin` / `shortcuts` / 缓存 / `*.db`） |
| `pkg`（fixture） | 建好副本、返回 `tmp_path/pkg` |
| `run_ui(pkg, *argv)` | 在副本里跑 `python -m pm_workbench.ui ...` |

**为什么必须排除 `.git` / `.venv`**：曾有一个用例自己拷整棵树（漏了排除项），
单条跑 **17.8s**，全量门禁被拖慢；收编后同一条 0.2s。
写新用例时**不要自己 `shutil.copytree`**，用 `pkg`。

### 4.3 数据红线：测试绝不改写"已存在的" db / json（v6.29.0 定）

一句话：**凡是测试开始前就存在的 `.db` / `.json`，测试结束后必须一个字节都没变。**
包括仓库根（开发者把仓库当数据目录用时这里就有真实库）、用户数据目录、
`tests/fixtures/` 下的 golden 库与全部配置样本。

| 要求的操作 | 唯一合法做法 |
|---|---|
| 测建库 / 写快照 / 回收站 / 迁移 / 升级 `fields.json` | 先用 `shutil.copy2()` 拷进 `tmp_path`（或用 `pkg` 沙箱），只动副本 |
| 读仓库里的 `fields.json` / `example/*.json` / `fixtures/*.db` | 只读；路径用 `PROJECT_ROOT` 拼绝对路径（§6 第 2 条） |
| 需要"旧版库" | 从 `fixtures/` 拷副本到 `tmp_path`，**不许原地升级 fixtures** |
| 需要改配置验证 | 在 `tmp_path` / `pkg` 里写新 `fields.json`，不许改仓库根那一份 |
| 子进程用例 | `cwd` 指向 `pkg` 沙箱；只跑 `--help` / argparse 报错这类不落盘路径才可 `cwd=PROJECT_ROOT` |

- `copy_pkg` 已排除 `*.db`，并用 `tests/fixtures/test_fields.json` 覆盖沙箱
  `fields.json`——本机的业务配置永远进不了测试。
- 禁止用 `PW_HOME`、`-C`、环境变量把测试指到真实数据目录；压力/性能测试用生成库。
- 违反这条的典型症状：跑完 `git status` 出现 `.db` / `*.json` 改动，或开发者
  自家库里多出"测试项目"。出现即视为测试缺陷，必须改成 `tmp_path` 方案。
- 已知良性例外（**不涉及 db/json**）：`test_show_icon_main_resamples_in_place`
  会原地重写 `scripts/show_icon.ps1` / `.sh`（CRLF，见 §9）；
  `test_setup_shims`（Linux）会建 `~/.local/bin` 软链。不要扩大这个口子。

## 5. GUI 用例规矩

- 禁用 `sleep`；等待用 `update()` / `update_idletasks()`。
- 断言只用 `winfo_*` / `pack_slaves` / `pack_info` 几何，不做像素对比。
- Windows 下窗口映射需显式 `update()`（X11 会自动 map）。
- 会弹 `messagebox` 的路径必须打桩——无窗口管理器时会永久阻塞。
- 用例结束 `destroy()`；Toplevel 记得 `grab_release()`。
- 视图切换、弹窗引用这类"重建"逻辑：断言引用被清空 + 之后还能再打开
  （参考 `test_gui_layout.py::test_switch_view_drops_help_window_reference`）。

## 6. 全面审查一遍：按这个顺序做（v6.25.1 定）

1. **全量 + `--durations=25` + `-ra`**：先看慢用例与每个 skip 的理由。
   单条 >2s 的必须有解释（子进程/大库/分析报告），否则找原因。
2. **找"读了仓库文件的"用例**：`grep -n 'check_file("fields.json")\|open("fields.json")' tests/*.py`。
   必须用 `PROJECT_ROOT` 拼**绝对路径**——相对路径只在"从仓库根跑 pytest"时成立。
   这类用例只许**读**仓库配置，且要能容忍用户改过 `fields.json`。
3. **找没有断言的用例**：

   ```bash
   uv run python - <<'PY'
   import ast, pathlib, re
   for p in sorted(pathlib.Path("tests").glob("*.py")):
       src = p.read_text(encoding="utf-8"); tree = ast.parse(src)
       for n in ast.walk(tree):
           if isinstance(n, ast.FunctionDef) and n.name.startswith("test_"):
               seg = ast.get_source_segment(src, n) or ""
               if not re.search(r"\bassert\b|pytest\.(raises|fail|skip|xfail)", seg):
                   print(p.name, n.lineno, n.name)
   PY
   ```

   允许的只有 §6.1 白名单那几条；新增"无断言用例"要在 docstring 写清"怎么算失败"。
4. **找 `sleep` / 真网络 / 真弹窗**：`grep -n "sleep(\|smtplib\|imaplib" tests/*.py`，
   网络必须打桩（mail 用例都用假的 IMAP/SMTP）。
5. **找重复设施**：同一个 helper 出现在 ≥3 个文件 → 收进 `conftest`（`copy_pkg` 就是这样来的）。
6. **查静默吞异常**：`pytest tests/test_silent_exceptions.py -q` ——
   新增 `except ...: pass` 必须在 `pass`/`except` 行写清理由；历史欠账在
   `tests/silent_exceptions_allow.json`（只许缩小）。
7. **查覆盖缺口**：列出 `pm_workbench/**` 里在 tests 中一次都没出现的模块，
   逐个判定"子进程端到端已覆盖"还是"真缺"。已知结论见 §7。
8. **跑完看 `git status`**：必须干净。已知例外只有 `scripts/show_icon.*` 被测试
   重写成 CRLF（`git checkout HEAD -- scripts/show_icon.ps1 scripts/show_icon.sh` 还原）。
9. **查有没有改写既有 db/json 的用例**（§4.3 红线）：

   ```bash
   grep -n "unlink()\|os.remove\|rmtree\|shutil.move\|os.replace" tests/*.py
   grep -n "write_text\|write_bytes\|json.dump\|\.save(\|open(.*[\"']w" tests/*.py
   ```

   逐条确认目标落在 `tmp_path` / `pkg` 里；`FIXTURES`、`PROJECT_ROOT`、`BASE_DIR`
   作**目标**的写入一律判缺陷。另外核对 `fixtures/` 未被原地升级：
   `git status tests/fixtures` 干净、`git diff --stat tests/fixtures` 为空。

### 6.1 允许"没有 assert"的用例（白名单，新增要说明理由）

| 用例 | 为什么可以 |
|---|---|
| `test_merge_apply_v2::test_fast_forward_target` | 断言在 `_assert_same()` 里 |
| `test_runlog_mailer::test_runlog_is_silent_when_unwritable` | 反向用例：**不抛**就是通过 |
| `test_show_icon::test_splash_window_shows_and_closes` | 几何断言在 helper 里 |
| `test_view_modes::test_calendar_reload_without_table` | 只验"不抛 + 弹窗能关" |

## 7. 已知覆盖取舍（别为覆盖率写空转用例）

- `db_split.split_core` / `db_assign.assign_core` / `weekreport_clean.clean_core` /
  `db_analysis.analysis_core` **没有模块级单测**，靠 `test_submodule_cli` /
  `test_weekreport_clean_cli` / `test_db_analysis` 的**子进程端到端**覆盖
  （真建库、真跑命令、校验输出文件）。要动这几个模块的核心算法时，先在对应
  CLI 用例里加一条断言，而不是另写 mock 单测。
- 各 `*_gui.py`（`db_copy` / `db_split` / `db_append` / `db_assign` / `db_recycled` /
  `weekreport_clean` 的界面）**不做像素级测试**，只测"能打开、按钮存在、
  回调不炸"这一层（`test_gui_subcommand` / `test_submodule_icon`）。
- `scripts/check_big_files.py` 有单测（`test_big_files_guard`）：它是"超 1 MiB
  停下等审核"那条红线的守门人，别再让它裸奔。

## 8. 验收（新增/改测试后逐条勾）

- [ ] 新用例属于哪一层写进了文件头 docstring，L2 有跳过保护
      （`importorskip("tkinter")` / `skipif(no DISPLAY)`）。
- [ ] 只写 `tmp_path` / `pkg`；读仓库文件一律 `PROJECT_ROOT` 拼绝对路径，且只读。
- [ ] **没有改写、删除、移动任何"测试开始前已存在"的 `.db` / `.json`**
      （含 `tests/fixtures/` 的 golden 库与仓库根配置，§4.3）。
- [ ] 没有新增 `sleep`、没有真网络、没有未打桩的 `messagebox`。
- [ ] 全量末行与 §2 基线一致，或差异在 PR 正文逐条解释；`--durations` 里
      没有无法解释的 >2s 用例。
- [ ] `git status` 干净（除已知的 `show_icon.*` CRLF）。
- [ ] 改了测试总数 / 基线 → 同步更新 §2 与 `tests/README.md`。

## 9. 失败与例外

- 跑完 `scripts/show_icon.ps1` / `show_icon.sh` 显示 modified：已知良性（测试重写
  成 CRLF），`git checkout HEAD -- scripts/show_icon.ps1 scripts/show_icon.sh` 还原。
- timeline 用例跨月失败：说明有用例把月份标签或"今天"写死了，按 `_rel()` /
  `_rolling_labels()` 的写法改（v4.0.1 的修法）。
- 中文 Windows 收集阶段崩：检查 `tests/pytest.ini` 是否混进非 ASCII 字节。
- `tests/fixtures/` 下任何 `.db` / `.json` 出现 modified：说明用例原地改写了
  golden 库/样本（违反 §4.3）。先 `git checkout HEAD -- tests/fixtures` 还原，
  再按"拷到 `tmp_path` 再动"改写该用例。
- `Database(...)` 后仓库根冒出 `sales_pm.db`：某个用例没传 `db=tmp_db`（mail 远程
  用例踩过），改成显式传入。
