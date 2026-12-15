# 任务：GUI 现代化（主题层 / DPI / 控件外观）

> 最后核对：2026-12-15（v6.34.0）
> 验证方式：`uv run python -m pytest tests/test_theme.py tests/test_gui_layout.py tests/test_view_modes.py tests/test_editor_wheel.py -q` + 人工看主窗口截图
> 用途：给现有 Tk 界面套统一现代主题、改窗口外观、加新窗口样式时必读；不适用（改数据/业务逻辑）时去对应 task。
> 相关红线：AGENTS ①-6（注释三层）、①-7（测试不碰真实 db/json）、①-13（配置校验单一来源）

## 1. 方案与分批

2026-12-14 用户定：**不引新依赖、不换 GUI 框架**，在 `tkinter/ttk` 上自建主题层
（方案 A）。配色是皮肤，**不新增 `fields.json` 配置键**；既有 `ui.*` 字号/行高/
窗口配置继续生效。分三批推进：

| 批次 | 范围 | 状态 |
|---|---|---|
| 第一批 | 主程序 GUI：`theme.py` / `widgets.py` / `app.py` / `calendar_gui.py` / `editor.py` / `reader.py` / `dialogs.py` + DPI 感知 | **v6.30.0 完成** |
| 第二批 | `pm_workbench/tools/mail/mail_gui.py` | **v6.31.0 完成** |
| 第三批 | 其余工具 GUI：6 个 `db_*`、`weekreport_clean`、`quick_config/edit_gui`（`show_icon` 闪屏是纯图标，不重画外观） | **v6.32.0 完成** |
| 追加 | 主窗口工具条减负：低频动作迁入顶部菜单栏（文件/视图/工具/帮助），右组（搜索 + 索引搜正文）先打包固定；帮助 → 关于本软件（图标/版本/作者联系方式/捐赠说明） | **v6.33.0 完成** |
| 配色回归 | 主程序 GUI 换回旧版 Tk 灰 + 黑字 + 日历彩色方案；工具包/邮件包先保留，后续按包逐个迁移 | **v6.34.0 主程序完成** |

## 2. 两个模块的职责

- `pm_workbench/ui/theme.py`
  - `PALETTE`：唯一色板来源（不要在其他 GUI 文件里写十六进制色值）。
    v6.34.0 起两套：`GRAY_PALETTE`（主程序：旧版 Tk 灰 #d9d9d9 + 黑字 #000000 +
    白输入框；`theme.apply(root, None, skin=True)` 自动选中）与 `LEGACY_PALETTE`
    （工具包/邮件包暂用的蓝灰；`theme.apply(root, "xxx", skin=True)` 默认仍走它）。
    **按包迁移**：后续把某个包改成 `theme.apply(self, "包名", skin=True, palette="gray")`
    并重拍该包截图；全部迁完再删 LEGACY_PALETTE。
  - `bootstrap()`：Windows 高 DPI 感知（`SetProcessDpiAwarenessContext(-4)`，
    回退旧 API）。**必须在第一个 Tk 窗口创建之前调用**；测试进程不得调用
    （否则高 DPI 机器上固定几何断言会漂移），所以只在 `entry.py` 的 GUI
    路径与 `ui/app.py:run()` 里调。
  - `apply(root, section=None, skin=True)`：套字体（`CFG` 的 `ui.<section>.font`
    或主程序的 `ui.font`）+ `clam` 主题 + `ttk` 样式 + `tk` 选项库默认值。
    全部 `*_gui.py` 现已直接调 `theme.apply(..., skin=True)` 并在真实入口先
    `theme.bootstrap()`；`gui_fonts.py` 仅保留为兼容壳（已无调用方，新代码别用）。
  - `apply_window()`：窗口尺寸读取既有 `ui.<section>.window`，按 DPI 缩放，并
    限制在屏幕内（高 DPI 逻辑屏幕变小，防止按钮被推出屏幕外）。
  - `dpi_factor()/px()`：`winfo_fpixels("1i")/96`，无显示/异常退回 1.0。
  - `font_spec()`：返回与配置一致的字号 + 字体族（Windows 应用微软雅黑 UI）。
- `pm_workbench/ui/widgets.py`
  - `button()`（kind: `primary / danger / soft / ghost / secondary`）、
    `label()`（kind: `body / muted / faint / accent / danger / success /
    title / subtitle`）、`card()`、`section_title()`、`configure_tree()`。
  - **返回的必须是 `tk.Button` / `tk.Label`**：测试用 `winfo_class()` 找控件，
    换成 `ttk` 会让布局用例成片失败。

## 3. 改 GUI 的硬规矩

1. 新窗口/新控件优先用 `widgets.*`；不要直接写 `tk.Button(..., bg="#xxx")`
   这类散落色值。
2. 前景/背景色从 `theme.PALETTE` 取；卡片用 `widgets.card()`（白底 + 细边），
   页面底色默认 `BG`。**标签放在卡片里时用 `widgets.label()`**——它会把
   `bg` 设成父容器颜色，避免出现底色方块。
3. 像素间距/行高/窗口尺寸用 `theme.px(widget, n)`，不要写死物理像素；
   字号用 `theme.font_spec(widget, ...)`。
4. 已有测试钉死的结构别动：`lrow` 仍要第一个 `pack(side="bottom")`、收藏夹
   横幅 `before=limit_lbl`、仅日历视图根窗口只有 2 个直接子部件（底栏 + 日历）、
   `ShortcutHelp` 的键名 Label 必须是 `Toplevel` 的直接子部件、reader 的
   `banner` 与 `left_wrap` 同父且 `before=left_wrap`、editor 的 `frm.master`
   是 canvas、文本框+滚动条是 Frame 的第 0/1 个孩子。
5. 配色/布局改动如果确实需要改测试，就在同一提交里改断言并写清原因；
   不要为了少改代码而保留旧外观。
6. 配置键维持不变：`ui.<程序名>.font.default / heading_size / tree_rowheight /
   weight`、`ui.<程序名>.window.*`。真想加配置键，按 AGENTS ①-13 四处同步。
7. **主窗口工具条不再往里塞低频按钮**（v6.33.0）：工具条只放高频按钮与搜索区，
   右组（`索引搜正文` + `搜索`）**先 `pack(side="right")` 占位**，再排左/中组，
   否则窗口变窄时右侧会被挤成 0 宽；低频动作（刷新/备份/今日推送/模式切换/
   导出周报等）一律进顶部菜单栏，菜单项状态（禁用/文案）由 `_sync_menu_state()`
   统一刷新；新增菜单动作先想清楚放「文件 / 视图 / 工具 / 帮助」哪一栏。

## 4. 验证

```bash
uv run mypy .
uv run python -m pytest tests/test_theme.py tests/test_gui_layout.py \
  tests/test_view_modes.py tests/test_editor_wheel.py -q
> 期望：全绿；test_theme 里 1 条 Windows 跳过（不在测试进程里调用 bootstrap）
```

人工：在 100% / 125% / 150% 缩放下启动 `uv run python main.py`，看主窗口/日历/
编辑器/详情窗/错误弹窗无裁切、字体清晰；表格斑马纹、按钮悬停、空状态提示正常。
截图脚本：`scripts/shoot_gui.py`（只用于工具 GUI，第三批时更新 `figure/gui/*.png`）。

**截图数据红线**：`figure/` 截图与示例库一律用明显虚构名——客户叫"示例客户甲 /
示例客户乙…"，产品叫"演示产品一 / 二…"，人员叫"示例人员甲…"，地区叫"示例一区…"，
说明文字以"演示记录："开头。**禁止**使用真实客户 / 公司 / 学校 / 机构 / 人名
（也不能从聊天记录、旧截图里搬）。拍完把 PNG 打开自查一遍再 commit；发现混入
真实名称要重做提交并 `git push --force-with-lease` 覆盖远程分支（见 AGENTS ②.1）。

## 5. 验收

- [ ] 新 GUI 代码只用 `theme.PALETTE` 与 `widgets.*`，没有散落十六进制色值。
- [ ] `bootstrap()` 只在真实入口调用，未在测试里调用。
- [ ] 既有 `fields.json` 的 `ui.*` 字号/窗口配置仍生效（测试用最小配置覆盖）。
- [ ] 全量 pytest + mypy 全绿；`git status` 干净。
- [ ] 若改了测试总数/基线 → 同步 `task_testing.md` §2 与 `tests/README.md`。

## 失败与例外

- GUI 用例报 `winfo_class()` 找不到控件：多半把 `tk.Button/Label` 换成了 ttk，
  改回 `widgets.*`。
- 高 DPI 屏上布局被裁：检查窗口尺寸是否走了 `theme.px()`，以及
  `bootstrap()` 是否在入口调用过。
- 工具 GUI 旧外观问题：第三批已全部切换；如发现某个工具有遗漏，查它是否还走
  `gui_fonts`（守门测试 `test_theme.py::test_tool_guis_use_theme_and_bootstrap` 会拦）。
- `scripts/shoot_gui.py`：截图尺寸按 DPI 放大并限制在屏幕内（超出屏幕的区域
  `PrintWindow` 会抓成黑块）；数据用「合成客户甲」等虚构名。
