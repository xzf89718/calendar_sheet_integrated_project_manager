# tests/ · 自动化测试套件（v3.0.0 起）

分层结构（详见 development_project.md「测试约定」）：

| 文件 | 层 | 内容 |
|------|-----|------|
| `test_db.py` | L1 纯逻辑 | 查询引擎 `_build_where`、分页、命名兜底、状态联动、收藏夹 CRUD、周报/日历供给、日期归一化 |
| `test_config.py` | L1 纯逻辑 | fields.json 校验器全部错误分支 + Config 装载行为 |
| `test_roundtrip.py` | L1 纯逻辑 | 导入导出往返一致性、单元格转换规则 |
| `test_gui_layout.py` | L2 GUI | 布局防回归（lrow 第一个 pack/bottom、收藏夹横幅钉位、reader 历史横幅钉位），需 DISPLAY |
| `smoke.py` | L3 冒烟 | 发布前手动跑：启动→翻页→搜索→收藏夹→导出→截图存档，不入 pytest |
| `fixtures/` | 数据 | **历史版本的 golden 库**（`db_v0_legacy.db` / `db_v1.db` / `db_v2.db`），见 [fixtures/README.md](fixtures/README.md)。加迁移步骤时必须加一个 |

## 运行

### 依赖安装（首次）

```bash
# 运行依赖 + dev 组（pytest）；openpyxl/scipy 等与主程序同一份 pyproject.toml
uv sync

# Linux 无显示环境跑 GUI 用例（test_gui_layout / test_view_modes /
# test_main_cli / test_workbench_ui 的 gui 相关用例）需要虚拟显示：
#   Debian/Ubuntu:  apt-get install xvfb
#   然后 xvfb-run -a uv run python -m pytest tests/ -q
# Windows 有真实桌面，不需要 xvfb，直接 uv run python -m pytest tests/ -q
```

### 跑测试

```bash
# L1（毫秒级，无 GUI 依赖）
uv run python -m pytest tests/ -q --ignore=tests/test_gui_layout.py

# L2 + 全量（Linux/沙箱需虚拟显示）
xvfb-run -a uv run python -m pytest tests/ -q

# L3 冒烟（发布前）
xvfb-run -a uv run python tests/smoke.py        # Windows 去掉 xvfb-run
```

## 给改代码的人

- 所有测试用 **conftest.py 的最小 fields.json 配置** + 临时库，
  **绝不**读写源码目录的 fields.json / 真实 .db；
- conftest 的 `_patch_cfg` 负责替换四个模块里 `from config import CFG`
  绑死的模块级引用（含 db._SCHEMA、importer 的 DATE/INT/FLOAT/ALIASES、
  exporter 的 COLS/HEADS）——**新增同类模块级冻结量时必须同步补进那里**；
- GUI 用例禁用 `sleep`，断言一律 `winfo`/`pack_slaves` 几何，不做像素对比；
- 弹 `messagebox` 的路径在无窗口管理器下会永久阻塞，测试里必须打桩；
- **双平台纪律**：开发/日常运行在 Linux（沙箱 xvfb），最终交付以
  Windows 本机跑通为准。写测试时禁止依赖平台隐式行为——已知雷区：
  窗口映射（Windows 需 `update()` 才 map，X11 自动）、文件编码
  （ini/源码保持 ASCII 或显式 encoding）、路径分隔符（用 pathlib）。
  每次交付前由用户在 Windows 上跑一遍 `pytest -q` + `smoke.py`
  作为最终确认。
