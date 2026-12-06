# 任务：已知的坑与排查顺序

> 最后核对：2026-12-05（v6.3.3）
> 验证方式：人工核对物——按"排查顺序"跑对应只读命令，看期望输出
> 用途：遇到"看着没问题但行为不对"时先查这里。改数据语义去
> [task_data_model.md](task_data_model.md)，测试相关去 [task_testing.md](task_testing.md)。
> 相关红线：AGENTS.md ①-3（uv run）、①-7（不碰真实库）

## 适用 / 不适用

- 适用：症状诡异、报错文案与原因不匹配、跨平台差异、测试莫名失败。
- 不适用：明确的功能需求（直接按 ④ 的索引找对应任务文件）。

## 变量

- 〔库〕：出问题的 `.db` 路径。
- 〔配置〕：出问题的 `fields.json` 路径。

## 排查顺序

1. 先确认跑的是 uv 环境，不是系统 Python：

```bash
uv run python -c "import sys; print(sys.executable)"
```

> 期望：路径里含仓库根 `.venv`；不是则命令漏了 `uv run`。

2. 再确认配置本身合法：

```bash
uv run python main.py --check-config
```

> 期望：退出码 `0`，打印字段数 / 数据库名 / 日历模式摘要。

3. 最后才看代码。下面是踩过的坑，按症状查：

| 症状 | 原因 | 处理 |
|------|------|------|
| 改了 `fields.json` 但行为没变 | 配置只在启动时读一次；或测试里有模块级冻结量没进 `_patch_cfg` | 重启软件；测试里重新构造 `Config` 并补 `_patch_cfg` |
| 界面某行跑到错误位置 / 横幅错位 | Tkinter `pack` 顺序有历史 BUG | 分页行必须 `pack(side="bottom")`，收藏夹横幅用 `before=` 钉位；`test_gui_layout.py` 钉死了布局，动前先看它 |
| `2026-13-01` 这类假日期混进查询、结果静默为空 | `normalize_date` 只做正则归一，不校验日历 | 需要真实日期时补 `date.fromisoformat`（参考 `db_analysis/__main__._norm_date`） |
| 周报里出现不该有的行 | 周报口径是"写入时间落在本周"，导入 / 补录会污染 | 用 `weekreport_clean` 按"写入日期是否出现在跟进记录里"过滤 |
| 空串 / 0 / 缺失三者行为混同 | 用了 truthiness 判断"有值" | 写库走 `db._db_value`，比较走 `db._cmp_value` |
| 字段参数报错说找不到字段 | 填了中文 label | 改填 `fields.json` 的英文 `name` |
| `uv sync` 后手装的包消失 | `uv sync` 按锁文件修剪 `.venv` | 缺依赖改 `pyproject.toml` 再 `uv lock` |
| `uv lock` 报"无解" | `requires-python` 区间里某个版本不被新依赖支持 | 给该依赖加 `python_version` / `sys_platform` marker |
| 跑完测试 `scripts/show_icon.*` 变 modified | 测试把它重写成 CRLF | `git checkout HEAD -- scripts/show_icon.ps1 scripts/show_icon.sh` |
| `db_analysis chi2` 拒跑 | 只有一个分类字段，或行列同字段 | 加分类字段 / 换 `example/` 形态 / 用不同字段 |
| 通知静默不弹 | 非 Windows，或 `windows-toasts` 未装 | 看 `notifier._load_backends()` 返回；缺库属设计降级（不影响其它功能） |
| 单字命令"时灵时不灵"：有时读到别的目录、有时直接报错 | `bin/` 里同时有无扩展名 bash shim 与 `.cmd`（PowerShell 会选错那个并当文档运行）；或 PATH 上还有旧副本的 `bin/` | 重跑 `scripts/setup.*`（现在只保留一种形态并扫描 PATH 告警）；按告警把旧副本的 `bin` 从 PATH 移除（v6.3.2） |
| 单字命令在数据目录里跑，却读了程序目录的 `fields.json` / `.db` | v6.3.1 之前 BASE_DIR 只看包位置，不看 cwd | 升到 v6.3.1+；或显式设 `PW_HOME=<数据目录>`。排查：看 `--selfcheck` 报的"基础目录" |
| 打开旧库 / 换过 `fields.json` 的库时程序直接退出，提示缺字段列 | v6.2.0 起**开库不改库**：缺列抛 `NeedSetup` | 按提示跑 `python -m pm_workbench.core.db_migrate upgrade \"<库>\"`（先备份）；只想看会改什么加 `--dry-run` |
| 库里某列还在、界面上却没有（或历史看着像丢了） | 字段改名：旧列留着、新列全空 | 改名不会搬数据；用 SQL / 导出把旧列值搬到新列，或把字段名改回去（`FIELDS-CONFIG` 10.3.1） |

## 验收

- [ ] 症状与上表某行对得上，且按"处理"列验证过。
- [ ] 若是新坑：把它补进本表（一行一症状），不要写进 `AGENTS.md`。

## 失败与例外

- 表里没有的新症状：先在 `tests/` 里写最小复现用例，再改代码；修完把
  一行症状补进本表。
- 涉及数据损坏的排查：**先复制一份 `.db` 再动**，不要在原库上试。

## 配置升级（upgrade）造出"驴唇不对马嘴"的段（2026-12-06）

- **现象**：`quick_config upgrade` 给三份真实配置都塞了一个 `status` 段；
  段里 `{"field","options","closed"}` 看着很合理
- **真相**：`Config` 的 `status_options` 来自 status **字段的 choices**、
  `status_closed` 来自**顶层键**，配置里那个 `status` 段**全仓没有一处读取**
- **教训**：给配置补段之前，先 `grep` 确认谁会读它；没人读的段一律不许写。
  现在有 `test_upgrade_on_real_configs_adds_only_what_is_used` 守门
- 细则见 [task_config.md](task_config.md) §1

## 堆叠 PR 导致提交落在非 main 分支（2026-12-06，两次）

- **现象**：!75 的 base 写成 `feat/next-four`，合并后 main 没拿到 v6.16.0；
  !77 又犯一次，PR 只能关掉重开
- **教训**：PR 只走"功能分支 → main"；合并后用 `merge-base --is-ancestor` 核实
- 清单见 [task_pr_discipline.md](task_pr_discipline.md)
