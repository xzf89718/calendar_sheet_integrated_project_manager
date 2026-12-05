# scripts/ —— 装配与出报告的脚本

这里不是"开发者专区"，是**每天都会用到的那几条命令的落点**：setup 把工具装成一字
命令、build_manual 拼手册 PDF、runmyanalysis 一键跑批、check_big_files 提交前体检。
全部脚本锚定仓库根的 `fields.json` 与数据库，无额外配置。

**先跑一次 setup**（装完依赖 `uv sync` 之后），之后就不用再记 `uv run python ...`：

```powershell
powershell -ExecutionPolicy ByPass -File scripts/setup.ps1     # Windows
```
```bash
bash scripts/setup.sh                                          # macOS / Linux
```

装出来的 13 条命令（11 个工具 + `runmyanalysis` + `build_manual`，Windows 再加
`build_exe`）以及每条该在什么时候用，
见 [docs/commands.md](../docs/commands.md)。

| 文件 | 作用 | 用法 |
|------|------|------|
| `setup.ps1` / `setup.sh` | **装一次就能一直用**：生成单字命令 shim 到 `bin/` 并加进 PATH：11 个工具（`workbench_ui` / `db_copy` / `db_merge` / `quick_config` / `db_migrate` …）+ `runmyanalysis`（一键跑批）+ `build_manual`（拼手册 PDF）+ `build_exe`（Windows 专用，转调 `build_exe.ps1`）。Linux/macOS 做前 13 个（打包脚本是 PowerShell） | `powershell -ExecutionPolicy ByPass -File scripts/setup.ps1` / `bash scripts/setup.sh`。装了包（`uv sync`）也可以直接用 `[project.scripts]` 里的命令，二选一 |
| `build_exe.ps1` | PyInstaller 打**一个** `pm_workbench.exe` 到 `dist/`（先 `uv sync --group exe`）；GUI 由第一个参数选（`pm_workbench.exe db_copy gui`），打完自动自检并出 zip | `pwsh ./scripts/build_exe.ps1`（跑过 `scripts/setup.ps1` 后有 `build_exe` 短命令） |
| `runmyanalysis.py` | 本地一键分析：四张任务清单（导出/周报/饼图/时间线），每行一个任务，参数全在行上，支持 `@today` / `@today-1m` 日期令牌；改文件头参数区即可 | `uv run python scripts/runmyanalysis.py`（跑过 `setup.*` 后有 `runmyanalysis` 短命令） |
| `myanalysis/` | runmyanalysis 的任务执行内核（common 工具 + export_all / pie / timeline / weekly 四个执行器），被 runmyanalysis.py 调用，一般不直接运行 | — |
| `build_manual_pdf.py` + `manual_pdf.json` | 把根 README、用户手册、各子包 README 按清单汇编成**一本 PDF**：`documents` 按顺序各成一章，页面/字号/目录/封面/页码/图片都在 JSON 里调。中文字体用 PDF 标准 CID 字体 STSong-Light 引用（不读系统字体文件、也不嵌入），只在 dev 依赖里有 reportlab | `uv run python scripts/build_manual_pdf.py`（产出 `docs/manual.pdf`）；`--check` 只校验清单与源文件，`--list` 打印章顺序，`--out X.pdf` 换输出路径。**生成物不入库**（已 gitignore） |
| `shoot_gui.py` | 重拍各子包 README 的 GUI 截图：造合成库 → 进程内开窗口、填好数据 → PrintWindow 抓像素 → 写 `figure/gui/<模块>.png`。截图用的临时配置会关掉多余显示列，免得窗口装不下界面 | `uv run python scripts/shoot_gui.py`（全拍）；给模块名只拍那几个，如 `db_split db_merge`。Windows + 桌面会话才能跑 |
| `check_big_files.py` | 提交前大文件体检：默认只看暂存区，超 1 MiB 就报（超限必须停下人工审核） | `uv run python scripts/check_big_files.py [--all] [--limit MIB]` |
| `show_icon.ps1` / `show_icon.sh` | 终端品牌字符画（纯薄脚本：ps1 走 [Console] 颜色 / sh 走 ANSI），CLI 启动时 `--show-icon` 只执行它们、零 PNG 解码 | 由 CLI 自动调用，也可手动运行看效果 |

注意：

- 品牌图标的重采样器在 `pm_workbench/ui/show_icon.py`（`uv run python -m
  pm_workbench.ui.show_icon`），换图标后必须重跑它再生上面两个薄脚本
  （脚本头部有 mtime/size 溯源标记可核对）；
- 跑过 pytest 后这两个薄脚本可能出现换行符污染（`git status` 显示
  modified），属良性，`git checkout --` 还原即可；
- 全部 PowerShell 脚本保持纯英文，避免 Windows PowerShell 5.1
  非 ASCII 编码问题。
