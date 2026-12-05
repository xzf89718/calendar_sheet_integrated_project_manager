# 任务：fields.json 配置驱动与 CFG

> 最后核对：2026-12-05（v6.3.3）
> 验证方式：`uv run python -m pytest tests/test_config.py -q`（期望末行 `NN passed`）
> 用途：改 `fields.json` 相关逻辑、动 `config.CFG` 派生视图、处理配置校验前必读。
> 动库结构时去 [task_data_model.md](task_data_model.md)。
> 相关红线：AGENTS.md ①-1（客户能独立用）、①-7

## 适用 / 不适用

- 适用：往 `config.py` 加派生字段、改 `validate_config_data`、改字段类型 / 显示列 /
  状态联动、加 `fields.json` 配置段（`ui` / `split` / `recycle_bin` / `io` …）。
- 不适用：只改某个形态的 JSON 内容（去 `FIELDS-CONFIG.md` 与 `example/README.md`）。

## 变量

- 〔字段名〕：`fields.json` 里 `fields[].name`（英文，程序内唯一标识）。
- 〔显示名〕：`fields[].label`（中文，只在界面上出现）。

## 步骤

1. 记住"改配置不改代码"：列名 / 显示名 / 类型 / 默认值 / 是否多行 / 列宽 / 顺序
   全部来自 `fields.json` 的 `fields` 段；新逻辑优先读 `CFG`，不在代码里写死字段名。
2. `CFG` 在 import `config` 时实例化，提供只读派生视图：`names` / `labels` /
   `display_cols` / `date_fields` / `field_defaults` / `choice_fields` /
   `status_options` / `status_field` / `cal_labels` 等。
3. 已被 GUI 硬编码引用的字段名只有 `followup_note`（周报列 / 最新跟进），
   测试的最小配置必须包含它。
4. 所有 `_` 开头的键都是注释，`Config.__init__` 加载时剔除，程序内接触不到。
5. 配置**只在启动时读一次**：改配置的流程是"关软件 → 改 JSON → 重启"。
   损坏时 import 即抛 `ValueError`，`pm_workbench.entry`（`--check-config`）与
   `pm_workbench.ui.app`（GUI 主窗口）捕获后打印错误清单退出（不建库、不弹窗、
   无 traceback）。
6. **冻结绑定陷阱**：`from config import CFG` 是 import 时绑定；`db.py` 还用
   `CFG.names` 冻结了 `SNAPSHOT_FIELDS` 与 `_SCHEMA`，`importer` / `exporter`
   同样冻结了 `DATE/INT/FLOAT/ALIASES`、`COLS/HEADS`。新代码在函数内取
   `config.CFG` / `db` 模块属性（参考 `pm_workbench/ui/bench_core.py`、
   `db_recycled/recycled_core.py`），别再制造新的冻结绑定。
7. 测试里必须走 `tests/conftest.py` 的 `_patch_cfg`；新增同类模块级冻结量时
   **同步补进 `_patch_cfg`**，否则测试会悄悄用真实配置。
8. 跑测试：

```bash
uv run python -m pytest tests/test_config.py -q
uv run python main.py --check-config
```

> 期望：pytest 末行 `NN passed`；`--check-config` 退出码 `0` 并打印字段 / 数据库摘要。

## 验收

- [ ] 新增派生视图有对应断言；损坏配置的错误分支有用例。
- [ ] 没有在代码里新写死字段名（`followup_note` 除外）。
- [ ] 新增冻结量已补进 `conftest._patch_cfg`。

## 失败与例外

- `--check-config` 报字段错误但 JSON 看着正常：检查是否有 `_` 前缀键被当成
  真字段、或 `status` 联动配置缺字段。
- 测试拿到的还是真实配置：说明有新的模块级冻结量没进 `_patch_cfg`。
