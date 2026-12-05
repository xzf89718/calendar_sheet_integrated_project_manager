# 使用者手册（客户/售后用）

> 面向"拿到软件就用"的人：装、启动、备份、升级、出问题怎么办。
> 给开发者的说明在 `AGENTS.md` 与 `docs/tasks/`；功能全貌见 `README.md`。

## 1. 装与启动

**绿色包方式（推荐给客户）**：把 `dist/` 整个文件夹拷到任意位置，双击
`pm_workbench.exe` 即可。同目录必须有 `fields.json`（产品形态配置），换一份
就是另一个软件。

- 配套工具都在这一个 exe 里，靠第一个参数选：`pm_workbench.exe db_copy` —— 复制/导出子集、
  `db_append`（追加）、`db_split`（分拆）、`db_assign`（批量赋值）、
  `weekreport_clean`（周报清洗）、`quick_config`（改配置）、
  `db_migrate`（升级库结构）。双击都会开图形界面；`quick_config` 与
  `db_migrate` 是命令行，双击后按提示敲参数。
- 数据只有一个 `.db` 文件，默认在 exe 同目录（`fields.json` 的
  `db_name` 决定文件名）。**拷走这个文件就是备份**。
- 命令行工具（`db_copy` / `quick_config` / `workbench_ui` …）按"当前目录优先"
  找数据：在数据目录里打开命令行再跑，它就用这个目录的 `fields.json` 与 `.db`；
  这个目录里没有 `fields.json` 才会去用程序目录那份。想固定指定：设 `PW_HOME`。

**源码方式（自己改配置 / 用命令行工具的人）**：见 `README.md` 第一节——
`uv sync` 装依赖 → `uv run python main.py` 启动 → **再跑一次 `scripts/setup.ps1`
（Windows）或 `scripts/setup.sh`（macOS/Linux）**，把 13 个工具装成一字命令。
装完就能直接敲 `workbench_ui` / `db_migrate upgrade 库.db` / `db_merge check ...`
这些命令，不用再记 `uv run python -m ...`。每条命令干什么、什么时候用，
见 `docs/commands.md`。

## 2. 我的东西都在哪

| 东西 | 位置 | 说明 |
|---|---|---|
| 全部项目数据 | `sales_pm.db`（同目录） | 单个 SQLite 文件，拷走即备份 |
| 自动备份 | `backups/` | 手动点"备份"或合并/清理前自动生成 |
| 导出的表 | `exports/` | 导出按钮默认落这里 |
| 字段与界面配置 | `fields.json` | 改完重启生效 |
| 出错日志 | `logs/error-*.log` | 程序崩了会写，发这个文件给作者 |

## 3. 备份与恢复

- **手动备份**：主界面按钮行里的「备份」，会在 `backups/` 留一份带时间戳的副本。
- **恢复**：关掉软件 → 把 `backups/` 里那份拷回原位并改回 `sales_pm.db`
  （先把坏的改名留底，别直接覆盖）→ 重新打开。
- 建议：每周备份一次到 U 盘/网盘；换电脑、升级软件前一定先备份。

## 4. 升级

- **换程序**：直接替换 exe / `dist/` 文件夹，`.db` 与 `fields.json` 不用动。
- **库结构升级**：新版打开旧库会提示"这个库需要先升级，数据没有动"。
  按提示在命令行跑一次
  `db_migrate upgrade "库路径"`（或 `python -m pm_workbench.core.db_migrate upgrade`）。
  它会**先备份**，失败自动回滚。升级完再用新版打开。
- 升级后如果发现不对，用第 3 节的恢复办法回到升级前的备份。

## 5. 出问题怎么办

按顺序试这三步，多数问题能自己定位：

```powershell
# ① 自检：目录可写 / 日志目录 / 库版本 / 依赖，一条命令看全
pm_workbench.exe --selfcheck

# ② 配置体检：fields.json 改坏了会指出第几行、哪个键
quick_config check

# ③ 看日志：logs/ 里最新的 error-*.log
```

- 界面里报"出错了"：日志已经写好了，把 `logs/` 里最新的 `.log` 发给作者。
- 打不开、没反应：先 `--selfcheck`；`数据库是旧结构` 就按第 4 节升级；
  `基础目录不可写` 通常是放到了 `C:\Program Files` 这类需要管理员权限的目录
  ——挪到桌面或 `D:\` 下就行。
- 中文乱码：用 `pm_workbench.exe` 启动（不是 `python main.py`）；命令行场景下
  我们的程序自己会切 UTF-8。

## 6. 常见问题

**Q：能多人同时用一个库吗？**
不能。这是一个 `.db` 文件，给"一个人或小团队轮流用"设计。多人/多设备
协作靠 `db_copy` / `db_merge` 交换库文件再合并（合并会先让你逐条审批，
删除一律算冲突）。

**Q：换电脑怎么办？**
拷 `dist/` 文件夹 + `.db` + `fields.json` 三样过去即可。

**Q：字段想改（改名、加字段、改下拉选项）？**
用 `quick_config`：`check` 体检、`gui` 图形改、`explain 字段名` 看含义、
`init` 生成一份新模板。改完重启主程序；**新增字段不会再自动补列**——启动会提示缺哪几列，按提示跑一次
`db_migrate upgrade "库路径"` 补上（会先备份）
（界面会提示补了哪几列）。

**Q：能给多人做权限/登录吗？**
不能，也不打算做——本软件不联网、无服务端，数据就在你自己的文件里。

**Q：库文件越来越大？**
正常。多年的跟进历史都留在里面（只增不改是设计目标），
30 万条记录实测启动约 5 秒。真要瘦身，用 `db_split` 按时间/字段拆成几个库。
