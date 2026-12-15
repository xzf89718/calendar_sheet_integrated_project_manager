# 日历表格聚合项目跟进工作台 v6.33.3

<img src="icon/pm_workbench_icon.png" width="300" alt="日历、表格、分析">

**面向大量并行项目的轻量级跟进工作台。** 所有项目数据存在**一个
SQLite 数据库 .db 文件**里——复制即备份，任何 SQLite 工具可打开，
不注册、不联网、不上传。

- 数据 = 单个 `.db` 文件；30 万条实测启动约 5 秒
- 一个项目可挂多个日期（开始/跟进/关闭/自定义），日历上点击直达
- 表格内容全部由 `fields.json` 配置，**改配置不改代码**
- 每次跟进存一条完整快照——谁改的、改了什么、什么时候、为什么，永久可查
- 七件套工具：复制 / 追加 / 分拆 / 赋值 / 跨库合并 / 周报清洗 / 回收站
- 软件免费开源（MIT），基于 git 版本控制开发

**联系作者：zifeng.xu@foxmail.com**（BUG 报告 / 功能讨论 / 捐赠与
模板定制咨询；业余时间开发，BUG 会尽快修复）

---

## 安装与启动

需要 Python **3.9 ~ 3.14**（python.org 官方版，自带 tkinter）。
**3.15 目前装不上依赖，暂不建议使用**（仓库里的 `.python-version` 钉在 3.14）。

包管理与环境管理统一用 [uv](https://docs.astral.sh/uv/)

```powershell
# 1. 装 uv（一次即可）。Windows PowerShell 官方安装脚本：
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
#    也可以用 winget：winget install --id=astral-sh.uv -e
#    装完重开一个终端（安装脚本会把 uv 放进 PATH）；以后升级用 uv self update
```

```bash
# 1'. macOS / Linux（bash）官方安装脚本：
curl -LsSf https://astral.sh/uv/install.sh | sh
#    没有 curl 就用：wget -qO- https://astral.sh/uv/install.sh | sh
```

```bash
# 2. 解压后进入这个文件夹，按 pyproject.toml + uv.lock 建 .venv 并装依赖
uv sync

# 3. 启动
uv run python main.py
```

**4. 再跑一次 setup，把 13 个命令装成一字命令**（Windows 另有 `build_exe`）（强烈建议，别跳过——
往后文档里的命令都按这个写法；不做也能用，就是每条前面得补
`uv run python -m ...`）：

```powershell
# Windows（PowerShell）
powershell -ExecutionPolicy ByPass -File scripts/setup.ps1
```

```bash
# macOS / Linux（bash）
bash scripts/setup.sh
```

重开一个终端，然后就能直接敲：

| 优先级 | 命令 | 干什么 |
|---|---|---|
| **每天** | `workbench_ui` | 打开主界面 |
| **每天** | `workbench_ui due` | 今天/本周/逾期该跟进谁 |
| **每天** | `db_migrate upgrade 库.db` | 新版提示旧库要升级时跑它（先备份再动） |
| 改配置后 | `db_migrate reindex 库.db` | 改了 `search.fts_fields` 才需要：按配置重建全文索引（不动快照数据） |
| 整理数据 | `db_copy` / `db_append` / `db_split` / `db_assign` / `db_recycled` | 复制、追加、分拆、批量赋值、回收站 |
| 整理数据 | `db_merge check/plan/approve/apply` | 跨库三方合并：先出中间文件人审，批准才写库 |
| 出报告 | `db_analysis` / `weekreport_clean` / `runmyanalysis` | 饼图 / 时间线 / 卡方 / 周报清洗 / 一键跑批 |
| 出文档 | `build_manual` | 把仓库里所有 README 汇编成一本 PDF |
| 改配置 | `quick_config check/gui/init/explain` | fields.json 体检与图形化编辑 |
| 打包 | `build_exe` | PyInstaller 出 `dist/`（仅 Windows，先 `uv sync --group exe`） |

每条命令的用法、典型场景和例子见 **[docs/commands.md](docs/commands.md)**；
命令自带的 `--help` 里有全部开关。

数据文件首次启动自动创建，与程序同目录。这些命令按"当前目录优先"找配置：
在哪个目录里跑，就用那个目录的 `fields.json` 与 `.db`；当前目录没有
`fields.json` 才回退到仓库根。想强制指定数据目录，设环境变量 `PW_HOME`。

出问题先跑自检；更省事的办法是打一个**诊断包**（自检 + 最近 3 个错误日志 +
配置摘要 + 库结构，只含计数与结构、不含业务内容）：

```bash
uv run python main.py --selfcheck     # 打包版：pm_workbench.exe --selfcheck
uv run python main.py --doctor        # 打包版：pm_workbench.exe --doctor
```

看当天/本周该跟进谁（跑过 setup 就直接 `workbench_ui due`）：

```bash
workbench_ui due          # 逾期 / 今天 / 本周 / 未排期
workbench_ui due --json   # 给脚本或手机端用
```

安装、备份、升级、排障的完整说明见 **[docs/user-guide.md](docs/user-guide.md)**。

## 让 AI 帮你部署

不会装环境也没关系——把下面这段提示词发给任意 AI Agent
（Kimi、ChatGPT、Claude、Cursor 等），它会帮你完成下载、装依赖、
启动和排障：

```text
请帮我部署 pm_workbench（日历表格聚合项目跟进工作台）：
1. 从仓库获取源码（主库 Gitee：https://gitee.com/xu-zifeng/cal-sheet-combine-management-framework
   ；GitHub 镜像：https://github.com/xzf89718/calendar_sheet_integrated_project_manager）；
2. 按仓库 README.md 的「安装与启动」一节安装依赖并启动（需要 Python 3.9~3.14）；
3. 启动失败时阅读报错并修复，可参考 README 的排障段落与 FIELDS-CONFIG.md；
4. 部署完成后告诉我：如何启动、数据文件在哪、如何备份。
```

> **免责声明**：AI 会在你的机器上执行命令，关键操作（删除、覆盖、
> 修改系统配置）请自行核对后再放行；作者不为 AI 执行结果导致的
> 问题负责。发给 AI 的上下文可能包含你的业务信息——**敏感信息
> （客户隐私、个人身份信息、薪资、未公开业务数据）不要发给 AI**；
> 软件本身不联网、不上传任何数据，但发给第三方 AI 服务的内容
> 离开本机后不受本软件控制。

## 文档地图

| 想看什么 | 去哪看 |
|----------|--------|
| **拿到就能用**：装 / 备份 / 升级 / 出问题怎么办 / 常见问题 | [docs/user-guide.md](docs/user-guide.md) |
| **全部命令速查**：13 个一字命令的用途、场景、例子（装完就该看这页） | [docs/commands.md](docs/commands.md) |
| **功能总览**：主窗口、快捷键、新建与跟进、追溯、周报、分析、七个工具 | [docs/features.md](docs/features.md) |
| 三个产品形态（销售/求职/实验，换形态教程） | [example/README.md](example/README.md) |
| fields.json 逐条配置详解 + SQL 速查 | [FIELDS-CONFIG.md](FIELDS-CONFIG.md) |
| 命令行工作台（全部 GUI 功能的 CLI 版）+ 界面/日历/列表操作详解 | [pm_workbench/ui/README.md](pm_workbench/ui/README.md) |
| 表单配置工具（`quick_config`） | [pm_workbench/tools/quick_config/README.md](pm_workbench/tools/quick_config/README.md) |
| 复制 / 追加 / 分拆 / 赋值 / 跨库合并 / 周报清洗 / 分析 / 回收站 | `pm_workbench/tools/<模块>/README.md` |
| 脚本本体（setup 装了什么、手册 PDF 清单怎么写、大文件体检） | [scripts/README.md](scripts/README.md) |
| 想一次读完所有文档 | 跑 `uv run python scripts/build_manual_pdf.py` → 生成 `docs/manual.pdf`（清单见 [scripts/manual_pdf.json](scripts/manual_pdf.json)） |
| 开发计划与路线图 | [docs/plan-next.md](docs/plan-next.md)、[docs/roadmap.md](docs/roadmap.md) |
| 全部版本更新历史 | [CHANGELOG.md](CHANGELOG.md) |

## 仓库地址

- **Gitee（主库）**：https://gitee.com/xu-zifeng/cal-sheet-combine-management-framework
  ——开发、PR、issue 都在这里
- **GitHub（镜像）**：https://github.com/xzf89718/calendar_sheet_integrated_project_manager
  ——只同步 `master` 与 tag，不接收 PR/issue；两边内容可能短暂不一致，以 Gitee 为准

## 设计哲学（简写）

**起点是对 Excel 项目管理的反思**：消耗精力的不只是项目本身，
还有记录、查找、更新、回顾这些信息管理工作。三个主张：

1. **让记录融入工作**——在工作发生的时刻就记录，让记录足够快、
   足够顺，而不是事后重建。
2. **让软件承担信息汇总**——导入、日常记录、历史、日历/表格视图、
   周报导出构成闭环，周报是日常记录的自然产物。
3. **历史追溯是低频但重要的兜底**——历史不为翻旧账，而是异常、
   复盘时保留查清"为什么变了"的可能。

日历管时间安排与跟进节奏，表格管查看、搜索、筛选、汇总——时间
维度和集合维度两种理解工作的方式。本工作台服务"异步共享"的扁平
团队：不做实时协作与并发写入，价值由真实用户的长期使用检验。

---

LICENSE: MIT（Copyright (c) 2026 Ken）。开发历史由 git 管理，
主库在 Gitee（`origin`），GitHub 只做 `master` 与 tag 的镜像。
