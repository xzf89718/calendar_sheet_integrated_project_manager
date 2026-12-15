# 更新日志

版本规则：修复动第三位，功能动第二位，结构动第一位。

- **v6.34.0**（2026-12-15，主程序配色回归旧版 Tk 灰 + 黑字 + 日历彩色方案）
  - 用户定：保留现代主题的布局/圆角/间距/加粗字体，但配色回到旧版 Tkinter 的
    灰色 + 黑色字，搭配日历条目的彩色方案，长时间看更舒服。
  - `theme` 拆两套色板：`GRAY_PALETTE`（主程序：`#d9d9d9` 灰底、黑字、白输入框、
    灰色按钮黑字、淡红危险按钮黑字、灰色选区、旧版警告色）与 `LEGACY_PALETTE`
    （工具包/邮件包暂用）；`theme.apply(section=None)` 自动主程序灰、工具包旧蓝灰；
    迁移某包时显式传 `palette="gray"`。
  - 主程序：菜单/工具条/卡片/按钮/输入框/表格/编辑器/详情/弹窗全部切灰+黑字；
    日历回到白格 + 深灰网格线 + 黑字（今天黑体加粗），条目保持彩色（绿/蓝/红/紫）
    白字；「还有N条」灰底黑字。新增 `FIELD_BG` / `ACCENT_TEXT` / `DANGER_TEXT` 色板键。
  - 重拍主程序相关 `figure/` 截图；新增
    `test_theme.py::test_main_uses_gray_palette_tools_keep_legacy`。
  - 后续：各工具包/邮件包按包逐个迁移到灰色方案。

- **v6.33.6**（2026-12-15，日历字体加粗 + 底色柔和）
  - 日历格子的日期数字、条目文字统一**加粗**（今天仍蓝色高亮加粗），非本月日期
    由淡灰改为常规灰，降低小字号细体的视觉疲劳。
  - 格子底色：本月由纯白改为 `SURFACE_ALT`（#f8fafc）、非本月用 `HEADER_BG`
    （#eef2f7），整月大面积白底不再刺眼。
  - 新增 `test_gui_layout.py::test_calendar_fonts_bold_and_soft_bg`。

- **v6.33.5**（2026-12-15，修复点日历日期/格子报 TypeError）
  - `CalendarWidget._day(ds)` 被 `bind("<Button-1>", partial(self._day, ds))` 调用时
    Tk 会把 event 作为额外实参传入 → `TypeError: _day() takes 2 positional arguments
    but 3 were given`；点空白格子 `cell.bind(... on_day_click ...)` 同样多传 event。
  - 修复：`_day(self, ds, _e=None)` 接受并忽略 event，格子绑定统一走 `_day`。
  - 新增 `test_gui_layout.py::test_calendar_day_and_cell_clicks_pass_event_without_error`
    （真实 event_generate 点日期数字 + 点格子空白处）。

- **v6.33.4**（2026-12-15，编辑器默认窗口高度受屏幕限制）
  - 编辑器默认按 `fields.json` 的 `editor.height`（缺省 940）打开，高 DPI 下
    逻辑屏变矮，窗口底部的固定「保存/取消」条被推到屏幕外看不到。
  - 新增 `theme.clamp_size()`：编辑器与详情窗的默认尺寸限制在屏幕内（横留 40 /
    纵留 120 逻辑像素）并居中打开；高 DPI 小屏也能直接看到底部按钮。
  - 新增 `test_editor_wheel.py::test_editor_default_window_fits_screen`。

- **v6.33.3**（2026-12-15，编辑器/详情窗操作按钮固定在底部 + 内容滚动）
  - 新建/编辑跟进表单：原来「保存 / 取消」放在可滚动表单末尾，表单长或窗口矮时
    要滚到底才看得到；现在固定在窗口底部操作条，只有字段区滚动。
  - 项目详情窗：原来「编辑/添加跟进 / 删除项目」在左侧当前状态滚动画布末尾；
    现在固定在左侧面板底部，只有字段内容滚动。
  - 新增回归：`test_editor_wheel.py::test_editor_buttons_fixed_outside_scroll`、
    `test_gui_layout.py::test_reader_buttons_pinned_outside_scroll`。

- **v6.33.2**（2026-12-15，修复仅日历模式「还有N条」被裁掉 + 直接启动白屏）
  - 仅日历视图每格最多显示 `max_per_day_view` 条，窗口高度不够时原来按顺序
    pack 的「还有N条 ▸」是最后一个子部件，会被挤出格子不可见/只露一部分。
    现改为先 `pack(side="bottom")` 钉在格底，条目再多/窗口再矮也能看到并点开当天全部。
  - 修复直接以 `--view calendar` / `default_view=calendar` 启动时日历不刷新
    （`autorefresh=False` 且仅 `switch_view` 路径会 `reload`，启动分支补一次 `reload()`）。
  - 新增 `test_calendar_more_link_visible_when_cell_short` 与
    `test_calendar_view_startup_loads_data`。

- **v6.33.1**（2026-12-15，修复 5 周月份日历底部多出一整行空白）
  - 日历 6 行网格的 `rowconfigure` 原来在 `_build()` 里写死全部 `weight=1 uniform="r"`，
    5 周月份 `grid_remove()` 第 6 行后该行仍按 uniform 占一整行高度，导致日历与
    工具条之间出现空白条（Dec 2026 实测约 118px@150%）。
  - 改为在 `refresh()` 按实际周数重设行权重：显示行 `weight=1 uniform="r"`，
    隐藏行 `weight=0 uniform=""`；6 周月份行为不变。
  - 新增 `test_gui_layout.py::test_calendar_hidden_week_row_takes_no_space`
    （5 周无空白 + 6 周恢复 6 行）。

- **v6.33.0**（2026-12-14，主窗口工具条减负 + 顶部菜单栏）
  - 新增顶部菜单栏：**文件 / 视图 / 工具 / 帮助**——新建/导入/导出/导出周报进
    「文件」，刷新/周报模式（周报模式下变「跟进表模式」）进「视图」，
    今日推送/备份进「工具」，快捷键进「帮助」；菜单项状态随视图与模式联动
    （仅日历视图禁用模式切换；非周报模式禁用导出周报）。
  - 工具条只留高频按钮：新建项目、导入、导出、查看/跟进、显示已关闭、清除筛选、
    收藏夹；右侧「搜索 + 索引搜正文」**先打包固定**，窗口变窄不再被挤掉；
    按钮内边距收紧，900 逻辑像素宽下所有控件完整可见不被压窄。
  - 修复：高 DPI / 窄窗下「索引搜正文」消失、导出周报/搜索/周报模式被裁切的问题。
  - 重拍 `figure/main_window.png`；`docs/features.md` 与 `pm_workbench/ui/README.md`
    同步菜单栏说明。
  - 「帮助 → 关于本软件…」：显示项目图标、项目名、版本、开源协议（MIT）与
    作者邮箱 zifeng.xu@foxmail.com（可一键复制），并提示欢迎 BUG 上报、功能建议、
    捐赠与模板定制咨询。
  - 测试：新增 `test_menubar_carries_low_freq_actions`、
    `test_toolbar_controls_visible_at_900`、`test_help_about_shows_author_icon_and_version`；
    视图切换用例适配菜单栏常驻。

- **v6.32.0**（2026-12-14，GUI 现代化第三批：其余工具 GUI）
  - 6 个 `db_*`（copy / append / split / assign / recycled / merge）、`weekreport_clean`、
    `quick_config` 配置编辑器全部接入统一主题：`theme.apply(..., skin=True)` +
    入口 `theme.bootstrap()`（高 DPI）；卡片分区、主/次/危险按钮、统一输入框与表头、
    表格斑马纹、空态/状态条风格。
  - `db_copy` 双库对照：高 DPI 逻辑屏变窄时按比例收列宽，两栏不再被右侧裁掉；
    筛选/区间弹窗统一风格。
  - `theme.apply_window()` 增加屏幕边界限制（高 DPI 下窗口初始尺寸不超出屏幕）；
    `widgets` 新增 `entry()` 控件构造器，色板补 `DANGER_SOFT`。
  - `scripts/shoot_gui.py`：修复 fields.json 写入晚于 config import 的顺序 bug、
    合成数据兼容严格校验、截图尺寸按 DPI 放大并限制在屏幕内；重拍
    `figure/gui/*.png` 8 张（数据均为「合成客户甲」等虚构名）。
  - 测试：新增 `test_tool_guis_use_theme_and_bootstrap`（全部工具 GUI 守门）与
    `test_merge_window_uses_modern_theme`；既有布局/保存/合并用例全部保持。

- **v6.31.0**（2026-12-14，GUI 现代化第二批：mail 配置与流水账界面）
  - `mail_gui` 接入统一主题：`theme.apply(self, "mail", skin=True)` + 高 DPI 引导
    （`run_gui()` 建窗前 `theme.bootstrap()`）；Notebook 页签、配置表单、流水账、
    日报预览统一卡片/按钮/输入框样式。
  - 配置页放进可滚动容器（高 DPI / 小屏不裁切）；流水账工具条与统计标签、日志框
    配滚动条；保存/预览/测试连接按钮分主次。
  - 新增 `tests/test_mail_gui.py::test_mail_window_uses_modern_theme`；既有
    校验/备份/密码不落盘/日志过滤用例全部保持。
  - `ui/theme.py` 补 `TNotebook` / `TNotebook.Tab` 样式。

- **v6.30.0**（2026-12-14，GUI 现代化第一批：主程序界面 + 主题层）
  - **主题层**：新增 `pm_workbench/ui/theme.py`（浅色现代色板 `PALETTE`、字体、
    ttk `clam` 样式、tk 选项库默认值、DPI 缩放 `px()` / `bootstrap()`）与
    `ui/widgets.py`（按钮/标签/卡片构造器，仍返回 `tk.Button`/`tk.Label`）。
    **零新依赖**；`fields.json` 既有 `ui.*` 字号/行高/窗口配置继续生效，不加新键。
  - **高 DPI**：入口（`entry.py` GUI 路径、`ui/app.py:run()`）在第一个 Tk 窗口前
    声明 Per-Monitor V2 感知；窗口尺寸/行高/间距/字号按 `winfo_fpixels("1i")/96`
    缩放，100%/125%/150% 下不裁切。测试进程不调用 `bootstrap()`，几何断言稳定。
  - **主窗口**：工具条卡片化（新建/导入导出/查看筛选/推送备份/周报分组 + 分隔线）、
    主/次按钮配色与悬停态、状态栏式分页行、表格斑马纹与统一表头、空状态居中提示、
    日历控件现代化（表头、边框、今日高亮）、搜索/筛选/模板/周报/收藏夹/快捷键弹窗
    统一间距与按钮层级。
  - **编辑器 / 详情 / 错误弹窗**：表单控件统一样式（扁平输入框 + 焦点环）、
    分区标题、主/次/危险按钮；详情窗卡片化、时间线样式；错误弹窗配色与按钮重排。
  - **测试**：新增 `tests/test_theme.py`（DPI 缩放、色板、主题应用、控件构造、斑马纹）
    与 `tests/test_gui_layout.py::test_main_window_uses_modern_theme`；既有 GUI 布局
    用例未放宽（`lrow` 钉底、视图切换、编辑器滚轮等全部保持）。
  - **后续批次**：第二批 `mail_gui`；第三批其余工具 GUI（7 个 `db_*`、
    `weekreport_clean`、`quick_config/edit_gui`、`show_icon`）。规矩见
    `docs/tasks/task_gui_theme.md`。

- **v6.29.0**（2026-12-10，错误处理三批一起：P0 + P1 + P2）
  - **P0-1 回收站确认**：`db_recycled --purge/--empty` 现在交互问 `y/N`，
    非交互必须 `--yes`（AGENTS ② 那条"无二次确认"的欠账补上）
  - **P0-2 静默吞异常审计**：新增 `tests/test_silent_exceptions.py` +
    `silent_exceptions_allow.json`（现有 37 处 / 33 个函数变成可审计清单）；
    以后新增 `except: pass` 必须在 `pass`/`except` 行写清理由，或进白名单说明
  - **P0-3 `--doctor` 带复现线索**：诊断包多一份 `last-failure.txt`（最近一次错误日志
    头部）；错误日志新增**脱敏后的命令行**（`--password/--token` 等值打码）
  - **P1-4 校验下沉到数据层**：`db.create_project()` / `add_snapshot()` 默认
    `_strict=True`，内部再跑一遍类型/选项/日期/范围校验（GUI/CLI/mail 各自的早期提示
    保留；`_strict=False` 只给内部迁移类调用用）
  - **P1-5 动库前自动备份**：`db_assign` / `db_copy` / `db_append` 写目标库前生成
    `xxx.db.backup_时间戳.db`；`db_split` 先写 `.part` 成功后再原子改名
  - **P2-6 错误码（已补全）**：**37 处 `UserError` 全部带 `code=`**，共 18 个码
    （`DB-*` / `IO-*` / `MAIL-*`），`render()` 在问题行尾标 `[CODE]`，日志 context
    带"错误码"；新增 `tests/test_error_codes.py` 三向对账（源码 / 格式 / 文档表），
    表在 `docs/tasks/error-codes.md`
  - **P2-7 体验**：`core/atomic_io.py`（文本/字节/图表原子写，报告不再留半截文件），
    导入每 200 条打一行进度，GUI 同一错误 5 分钟内只弹一次（日志照写）
  - 新增测试 24 条（回收站确认、备份、`.part`、strict 开关、原子写、进度、错误码、
    命令行脱敏、诊断包、静默异常扫描、弹窗节流）
  - **测试沙箱与"本机数据目录"解耦**：`copy_pkg()` 把沙箱里的 `fields.json` 换成
    冻结的 `tests/fixtures/test_fields.json`，并排除 `mail.json`；`test_main_cli`
    的子进程统一 `PYTHONIOENCODING=utf-8` 且改在沙箱里跑 `--check-config`。
  - **测试数据红线写成规则**：`docs/tasks/task_testing.md` 新增 §4.3——测试开始前
    已存在的 `.db` / `.json`（含 `tests/fixtures/` golden 库与仓库根配置）结束后必须
    一个字节未变；要写就拷到 `tmp_path` / `pkg` 副本再动。审查清单与 `git status`
    验收同步写进去。
    这样开发者把仓库当数据目录用（自有 fields.json / sales_pm.db）时测试照跑
    ——以前会成片失败：字段名对不上、前置断言"源码目录不该有库"直接红、CMD/PowerShell
    下输出 GBK 而测试按 UTF-8 解码

- **v6.28.9**（2026-12-10，TEMPLATE 改成"只有列名"的填空卷）
  - 字段区**一律 `列名=`**，只有 `fields.json` 里有 `default` 的才填默认值；
    不再把 `YYYY-MM-DD` / `数字` / 选项列表塞在等号后面
  - **解释与可选值全部上移到开头**：正文规则、必填字段、每个 choice/status 的可选值，
    不再压在字段清单底下
  - 新增/调整测试：字段行只有 `列名=`（无类型占位）、无 default 时为空、
    选项写在开头、必填在字段清单之前

- **v6.28.8**（2026-12-10，归档与"跟进记录"的三处修）
  - **归档副本要是已读**：`mark_done()` 原来只 `COPY` → `\Deleted`，没标 `\Seen`；
    IMAP 的 `COPY` 会把旗标一起复制，所以挪进 `pm_workbench` 的那份仍是未读。
    顺序改成 `STORE (\Seen)` → `COPY` → `DELETE`
  - **签名不许污染「跟进记录」**：显式写了 `跟进记录=`（哪怕空）就以它为准，
    不再被正文覆盖；以前正文（常带签名）会把这一列顶掉
  - **冒号开头的未知行当正文**：签名里的 `手机：138…`、`地址: …` 以前会被当成
    字段赋值 → 「不认识的字段」整封拒收；现在只有 `字段=值` 的未知键才报错
  - 签名分隔线识别放宽到 `- _ — = *` 的任意 2 个以上连写
  - 新增测试 6 条：先标已读再复制、显式空/非空跟进记录、正文兜底与签名切分、
    冒号行归正文、`=` 未知键仍报错

- **v6.28.7**（2026-12-10，归档补齐：回信进夹、去重修真）
  - **修：去重其实一直没生效**——`remember()` 里又哈希了一次，写成 `hash(hash(id))`，
    而查询比的是 `hash(id)`。只因为处理完就归档、下一轮 SEARCH 看不到它才没暴露；
    同一封重投或归档失败留在 INBOX 时就会**重复执行**
  - 同一轮里收到同 Message-ID 的多份副本也会当场认出（`seen` 快照补进本轮新处理的键）
  - **去重命中时补一次归档**：上次处理过但 `COPY/STORE` 失败的信，不会再永远挂在
    "还有 1 封指令待处理"
  - **发出去的回信也归档**：SMTP 发完的信不落在任何邮箱里，现在用 IMAP `APPEND`
    复制一份进 `remote.processed_folder`（补发队列重发时同样处理）
  - 修一条时间炸弹测试：`max_age_hours` 用例写死了 2026-12-07 当"新信"，今天已过期
  - 新增测试 4 条：回信 APPEND、去重命中补归档、同轮重复投递跳过、去重真生效

- **v6.28.6**（2026-12-10，回信成功也进流水账）
  - 以前 `mail log` 里只看得到"收到了什么请求"（`remote_ok`），看不到"回没回"：
    成功回信一行都不记，只有失败（`reply_failed`）与补发才有记录
  - 现在成功回信记一条 `reply_ok`（只带 Message-ID 哈希），与 `remote_ok` 能对上；
    失败仍是 `reply_failed` + 入队
  - 隐私不变：主题里带口令、正文是回执，两者都不进流水账
  - 新增测试 2 条：成功记 `reply_ok` 且不含主题/正文、失败只记 `reply_failed`

- **v6.28.5**（2026-12-10，"还有 N 封待处理"只数指令）
  - `count_unseen()` 原来数的是**全部未读**，把厂家来信也算进去——于是会出现
    「本次处理 0 封 / 还有 1 封待处理」连着刷，其实那封永远不会被执行
  - 现在按 `subject_tag` 只数**带标记的未读**；服务器不认 `SUBJECT` 检索时才退回全部未读
    （宁可多报，不能谎报 0）
  - 终端文案改成「还有 M 封**指令**待处理」，`status` 里那一行同口径
  - 新增测试 2 条：厂家来信不计入 remaining、SUBJECT 不被支持时退回 UNSEEN

- **v6.28.4**（2026-12-10，TEMPLATE 不再截断字段）
  - 回信**把所有字段逐行列全**（以前只列前 12 个，再附一句"还有 N 个没列出，
    见 fields.json"——回信本来就是给人照着填的，不该让人再去翻配置）
  - 字段再多也只是邮件长一点；仍然每行 `列名=`、带 `fields.json` 的默认值、
    末尾点名必填
  - 新增测试：15 个字段的配置要全部出现在回信里，且不再出现"还有 N 个"

- **v6.28.3**（2026-12-10，NEW 的字段值校验：错了就不写、一次说全）
  - **以前 `NEW` 直接 `create_project`，不做值校验**：`金额=abc`、`阶段=乱写`、
    `2026-02-30` 都会被 SQLite 动态类型原样塞进库（GUI 有校验，邮件这条路漏了）
  - 现在走与 GUI 同一套：`validate_snapshot_fields()`（整数/数字/选项/日期真实性）+
    `check_date_bounds()`（`date_check` 的日期范围）
  - 任何一处不对 → **整封拒收、不写库**，回信一次列全：
    「这封邮件有 3 处要改（没有写进库）/ 1) 「金额」必须是数字…；2) …」+「改好后重新发一封即可」
  - 校验通过的值会**归一化后再写**（`2026/3/5` → `2026-03-05`，`12.5` → 数字）
  - 新增测试 6 条：数字/选项/不存在日期被拒、多处错一次列全、合法值归一化、
    `date_check` 越界被拒

- **v6.28.2**（2026-12-10，回信挂在原邮件下面）
  - 回信一直有 `In-Reply-To`，但**主题没有 `Re:`**、`References` 也只放原信一封——
    Outlook / QQ / 163 的网页端除了看头部，还会按主题归并，于是常被显示成"一封新邮件"
  - 现在：主题 `Re: pm_workbench …`（保留标记，方便筛）、`References` = 原信的引用链 +
    原信（不截断会话）、收信时多取一个 `References` 头
  - 原信没有 `Message-ID` 时无法串会话：不加 `Re:`、不伪造 `In-Reply-To`
  - 回执队列补发时用同一套标题与引用链（补发出去也挂在原会话里）
  - 新增测试 4 条：标题带 `Re:`、`In-Reply-To`/`References` 正确、无 Message-ID 不串、
    队列里的主题与补发一致

- **v6.28.1**（2026-12-10，TEMPLATE 回信更像"填空卷"）
  - **每行都带 `=`**：以前没类型的字段（`终端客户`）连等号都没有，用户得猜这行要不要填；
    现在一律 `列名=`（有提示就写提示，没有就空着）
  - **带上 fields.json 的默认值**：字段写了 `default` 就把默认值填在等号后面
    （`状态=跟进中`、`成单概率(%)=30`），模板与实际配置说的一致
  - 末尾点名**必填字段**（默认是日历 `start` 绑的那个，如 `—— 必填：开始日期`）
  - 修：回信第一行的标记以前写死 `pm_workbench`，改了 `remote.subject_tag` 的人会拿到
    错示例；现在用你配的标记
  - 新增测试 4 条：每行都有等号、默认值带出来、标记跟着配置走、必填点名

- **v6.28.0**（2026-12-09，回执本地队列：确认不发出去不算完）
  - **回信失败不再等于"没人知道"**：写库成功后 SMTP 失败，回执存进
    `logs/mail-outbox.jsonl`，**下一轮开头先补发**（以前库改了、邮件已读、用户什么都没收到）
  - 发出去就删；失败累加 `attempts`，**试满 5 次或超 48 小时**丢弃并记
    `reply_drop`（ERROR）；同一份回执按 收件人+主题+原信 Message-ID 去重
  - 授权码都没取到时不算"试过失败"，不烧重试次数
  - 新增流水账事件：`reply_queued` / `reply_flush` / `reply_retry` /
    `reply_retry_ok` / `reply_drop`；`mail remote status` 显示「回执队列：N 条待发」
  - 新增测试 8 条：入队与去重、补发成功清空、失败累加、到上限丢弃、超 48 小时丢弃、
    没密码不烧次数、`_safe_reply` 失败入队

- **v6.27.2**（2026-12-09，切视图不再重置搜索/筛选/排序）
  - F2/F3/F4 切视图是"拆了重建"，v6.25.0 里**搜索词、列筛选、排序、FTS 勾选全被冲掉**
    ——用户刚筛好的东西一按 F4 就白筛了。现在切之前存进 `_view_state`、重建后恢复；
    经停"仅日历"（那边没有这些控件）也先冻着，切回来照样在
  - 修：恢复排序时 `_refresh_headings()` 会去碰"仅日历"视图里已销毁的 `self.tree`
    （`TclError: invalid command name "…treeview"`）——恢复逻辑在该视图直接返回
  - 分页与列宽仍回初始态（渲染态，重建即复位；这是有意的）
  - 新增测试 2 条：三视图来回切（含经停仅日历）后搜索/筛选/排序不变、
    手动勾上的 FTS 不被配置默认值重置

- **v6.27.0**（2026-12-09，`mail config upgrade`：本地配置跟上新版本）
  - **新增 `mail config upgrade` / `--upgrade`**（带 `--dry-run`）：把新版本加的键补进
    本机 `mail.json`。只说"补缺"，一个已有值都不动；身份与地址类
    （host / user / password / smtp_* / to / from）**绝不代填占位值**
  - 先备份 `mail.json.bak_时间戳`（已 gitignore），原子写，写完再校验；幂等
  - **`mail config --check` 通过后提示**「有 N 个新版本加的键没配（不影响使用），
    跑 `mail config upgrade` 可补齐」——只提示、不挡人
  - 兼容写法：`mail config upgrade` 与 `mail config --upgrade` 等价（argv 映射）
  - 新增测试 7 条：只补缺不动值、不填身份键、不动未知键、备份与幂等、dry-run、
    坏 JSON 拒绝、check 提示、CLI 别名

- **v6.26.1**（2026-12-09，收信默认与并发）
  - **默认听 `mail.json` 的 `remote.mode`**：`mail remote` / `get` / `watch` 不带参数时
    按配置来（以前恒为 dry-run，配置里写 `mode: apply` 也得每次加 `--apply`）。
    优先级：`--dry-run` > `--apply` > 配置
  - **修：`--apply` 其实没生效**——`handle()` 里还有一道 `mode != "apply"` 判断把
    `--apply` 吞了，终端提示"本轮按 --apply 真写库"是假的。现在 caller 定，handle 只认
    `dry_run` 参数
  - **并发说人话**：撞上另一轮时以前报「收信是关着的」，现在报
    「另一轮正在跑（或刚结束没清锁）…（status 看是谁）」，退出码 1
  - **只允许一个 `watch`**：新增 `mail-watch.pid` 心跳槽位，第二个 watch 直接拒绝启动
    并给出占位 pid；超过 `max(2×轮询间隔, 30)` 分钟没心跳的残骸自动接管
  - `mail remote status` 多一行「常驻：正在跑（pid=…，N 分钟前有心跳）/ 没在跑」
  - 新增测试 6 条：默认听配置、`--apply` 真写库、busy 文案、watch 槽位拒绝/接管、
    第二个 watch 的 CLI 提示

- **v6.26.0**（2026-12-09，mail CLI 重新设计：remote 是一组动作）
  - **`remote` 原本只有一个 `token` 子命令，主命令自己兼职"跑一轮"**，读起来像
    "remote 只能生成口令"。重新设计为明确的四个动作：
    - `mail remote` / `mail remote get` —— 取一轮未读（默认 dry-run）
    - `mail remote watch` —— 常驻：每 N 分钟取一轮
    - `mail remote gentoken` —— 生成 16 位口令
    - `mail remote status` —— **新**：不联网看现状（开关 / 模式 / 口令长度 /
      授权码来源 / 白名单人数 / 并发锁 / 上一轮处理了多少），专门给
      "watch 怎么没动静"排障
  - **旧写法全部仍可用**（入口处 argv 映射，不挂别名子命令——否则 help 会打出
    `==SUPPRESS==` 噪音）：`mail watch` → `remote watch`、
    `mail remote token` → `gentoken`、`mail remote run` → `get`
  - `--limit / --apply / --dry-run` 三种位置都认：`remote --apply`、
    `remote get --apply`、`remote --apply get`
  - 文档里所有 `mail remote token` 的说法批量改成 `gentoken`
  - 新增测试 5 条：子命令分发与参数优先级、旧写法映射、gentoken、
    status 三种情形（正常 / 口令长度不对 / 没有配置）、help 无 SUPPRESS 噪音

- **v6.25.2**（2026-12-09，收信兼容性 + 错误留痕）
  - **修 `UID command error: BAD [b'invalid command or parameters']`**：QQ/163 一类
    服务器不认 `(UNSEEN SUBJECT "标记")` 这种括号分组，imaplib 还会把 `BAD` 当异常
    抛出来，整轮收信直接崩。现在按兼容性退三种写法（无括号 → 有括号 → 只筛未读 +
    本地按主题过滤），任何一步被拒就换下一种
  - **单封取信失败只跳那一封**：`UID FETCH` 被拒以前会连带整轮失败，现在记
    `remote_skip reason=fetch_error` 继续下一封
  - **常驻不再一轮失败就退出**：`mail watch` 每轮用 try 包住，终端打
    「这一轮没跑成：…（下一轮自动重试）」，流水账记 `ERROR`
  - **收信链路的错误进流水账**（原来只往终端抛，`mail log` 里一条没有）：
    `remote_err`（stage=connect / round）+ `remote_round` ERROR
  - **`mail log` 明细前先给汇总**：`最近 1 天：37 条，其中异常 2 条（只看异常：
    mail log --level ERROR）`；`--event` 的帮助补全收信的五个事件名
  - 新增测试 5 条：SEARCH 退路、单封 FETCH 失败跳过、常驻扛住一轮失败、
    传输错误落盘、`mail log` 汇总行

- **v6.25.1**（2026-12-09，测试全面审查：提速、收编、补缺、立规矩）
  - **提速**：`test_main_cli` 的坏配置用例原本自己拷整棵源码树、漏了 `.git` /
    `.venv` 排除，单条 **17.8s**；改用共享的 `pkg` fixture 后 **0.2s**
  - **收编重复设施**：`copy_pkg()` / `pkg` fixture / `run_ui()` 统一进
    `tests/conftest.py`，删掉 5 个文件里各写一份的拷贝与 fixture
  - **补缺**：`scripts/check_big_files.py`（AGENTS ② 的"超 1 MiB 停下"守门人）
    以前零测试，新增 7 条（严格大于、降序、缺文件不炸、仓库基线干净、
    `--limit` 非法退出码 2、超限退出码 1、干净退出码 0）
  - **修脆弱用例**：`test_real_fields_json_passes` 以前读相对路径 `fields.json`，
    只从仓库根跑才成立；改成 `PROJECT_ROOT` 拼绝对路径（换 cwd 也能跑）
  - **立规矩**：`docs/tasks/task_testing.md` 重写为"分层与现状 + 基线 + 怎么跑 +
    conftest 关键点 + GUI 规矩 + **全面审查七步法** + 无断言白名单 + 已知覆盖取舍"；
    `tests/README.md` 换成真实的文件地图与数字（原文只列了 5 个文件、基线还停在
    546 passed）
  - 基线：**829 passed, 5 skipped**（新增 7 条）

- **v6.25.0**（2026-12-09，视图快捷键 + 搜索默认走 FTS + upgrade 对齐）
  - **`F2` / `F3` / `F4` 切换视图**：聚合（日历+列表）/ 仅日历 / 仅表格。
    以前视图只能在启动时用 `--view` 定（代码注释写着"运行中不切换"），想换就得
    关掉重开。现在按一下就好：拆掉当前部件、按新视图重建，数据库连接、
    收藏夹状态、筛选配置都留着；分页与列宽回初始态
  - 切到「仅日历」自动退出收藏夹模式——那里没有横幅，留着会变成看不见的筛选
  - 弹窗（F1 速查、搜索框、收藏夹面板）随重建一起关掉，引用同步清空
  - **`search.fts_search`（v6.25.0，缺省 false）**：主窗口「索引搜正文」复选框
    启动时默认勾上，不用每次手点。`search.fts=false` 时配 true 会被
    `quick_config check` 拦下（索引都没建，勾了只会走 LIKE）
  - 顺带补上 `Ctrl+F` 在仅日历视图下的空引用（以前那边没有搜索按钮）
  - **`quick_config upgrade` 与新增配置项对齐**：`search.fts_search` 纳入"只补缺、
    不覆盖"的段内开关；补的键会写进升级清单（以前段内补键等于"动了但没说"）
  - **修：统一格式化把 `_xxx说明` 键全甩到文件末尾**——跑一次 upgrade，字段说明就
    和它解释的那一段分家。现在说明跟着所在段走
  - 用 upgrade 更新了仓库三份配置：只新增 `search.fts_search` 与 `ui.default_view`，
    其余是纯按 `KEY_ORDER` 重排（逐键核对过：无删除、无值变更）；主配置
    `fields.json` 设成 `fts_search: true`（照你的用法：打开就走上索引搜索）
  - 新增测试 4 条：三视图来回切换、切换时弹窗引用被清、fts_search 生效、
    缺省不勾；另 5 条覆盖 upgrade（补 fts_search、不覆盖 true、审计能报、
    说明键跟随、真实配置只加不改）
  - **教训写进任务文件**：`docs/tasks/task_config.md` §4.1「加了一个配置键，就一定要
    问 upgrade 认不认得它」+ 六步同步清单与三类归属判据；
    `docs/tasks/task_fields_config.md` 步骤 8 与验收清单同步加一条

- **v6.24.0**（2026-12-08，安全加固三项 + 威胁模型）
  - **远程口令固定 16 位**（64 bit）：`remote.token` 长度不再接受 8~15 位，
    `mail config --check` 会提示"旧口令已不再支持，重新生成：mail remote token"；
    主题解析同步收紧，长度不对整封拒收
  - **`remote.max_age_hours` 默认 0 → 72**：旧信重投不再无限期有效；
    想恢复"不检查"仍可显式写 0
  - **明文授权码提示**：`mail config --check` 在 `password_source=file` 时给一句
    "建议迁到系统凭据管理器"，不阻止使用、不改配置
  - **威胁模型落文档**：`docs/tasks/task_mail.md` §4.5 写清"信什么 / 不信什么"
    与"明确不做"清单（端到端加密、HMAC、时间戳 nonce），以及"别把未过滤的收件箱
    喂给会执行指令的 AI/agent"
  - 新增测试 6 条：16 位硬约束、旧短口令被拒、新口令合法、默认 72 小时窗口、
    明文密码提示出现/不出现

- **v6.23.3**（2026-12-08，远程 NEW 校验必填字段）
  - `NEW` 建项目前先查**必填字段**：缺了整封拒收、回信点名（「这封邮件缺必填字段：
    开始日期」），**不写库**
  - 必填来自配置，不写死字段名：字段项写 `"required": true` 即为必填；一个都没写时
    回落到 `calendar_dates` 里 `start` 类别绑定的日期字段（通常就是"开始日期"）
  - 新增 `CFG.required_fields`；`config_rules` 校验 `required` 必须是布尔
  - 只影响邮件新建，本地 GUI 不加必填门槛
  - 新增测试 3 条：缺开始日期被拒且不写库、`required` 覆盖 start 回落、回落规则本身

- **v6.23.2**（2026-12-08，收回 FOLLOW / 清理 REPORTS）
  - **FOLLOW 不再开放**：代码保留（实现、字段白名单、测试都在），但
    `COMMANDS` 里标 `implemented=False`、默认关；配置里写 true 直接报错，
    邮件里发 `FOLLOW` 只回「命令未开放」，不执行
  - **`reports` 从命令表移除**：它不是邮件动词，报表归档只有 CLI 的 `mail reports`；
    老配置里残留的 `reports` 键被**静默忽略**（不报错），读配置时直接丢掉
  - `TEMPLATE` 回信改成教 `NEW` 的写法（以前教 FOLLOW，已经关了就误导人）
  - 远程现在只有两个动作：**TEMPLATE（要模板）+ NEW（新建项目）**
  - 新增测试 2 条：follow 不能开启、老 reports 键被容忍

- **v6.23.1**（2026-12-08，阶段 B：FOLLOW 字段白名单 + 回执操作 id）
  - **B1 FOLLOW 只写跟进类字段**：新增 `remote.follow_fields`（默认「跟进记录 +
    下一个跟进日期」）；邮件里写客户/金额/阶段这类主数据 → **整封拒绝**，
    回信列出允许的字段（以前能悄悄改掉主数据）
  - 正文写入也受同一白名单约束；认不出跟进列时给「怎么补」的提示
  - **B2 回执带操作 id**：`操作：ab12cd34`（去重键前 8 位），能在流水账里定位同一封
  - **C-B1 太旧的邮件不执行**：`remote.max_age_hours`（默认 0 = 不检查），只看 `Date` 头，
    粗粒度防线，防"翻出旧指令再发一遍"
  - 新增测试 6 条：主数据字段被拒、只允许跟进字段、回执操作 id、太旧被拒、新邮件放行、
    配置校验

- **v6.23.0**（2026-12-08，阶段 A：评审确认的六个问题一起修）
  - **A1 GUI 复选框绑错变量**：`variable=var` 改成 `variable=bvar` / `rvar`
    —— 以前勾了不生效、保存读的是默认值；远程收信开关同款
  - **A2 凭据迁移立刻落盘**：配置写入改成**原子写**（临时文件 + `os.replace`，
    POSIX 600）；GUI 设置授权码后**立即写盘**，不再等用户点保存；
    备份挪到 `logs/backups/`，旧文件含明文时提示跑 `--purge-backups`
  - **A3 命令能力表**：`mail_core.COMMANDS` 成为唯一来源（实现状态 + 默认开关 + 说明），
    默认值、校验、README 都引用它；`list` / `reports` **未实现，配置里开了直接报错**；
    `handle()` 对未实现动词回「还没实现，不会执行」（以前静默忽略）
  - **A4 不再回退整封**：服务器不支持 `HEADER+TEXT` 分段取时，**跳过并记
    `remote_skip no_partial`**；以前会回退 `BODY.PEEK[]`，附件先进内存再比大小
  - **A5 并发锁**：`run_once()` 先抢 `logs/mail-remote.lock` 再开库；拿不到就退出并提示
    「另一轮正在处理」；超过 10 分钟的残留锁自动接管
  - **A6 空 Message-ID 也去重**：用「主题 + 正文前 512 字 + Date + 发件人」的哈希兜底
  - 新增测试 16 条（命令表/未实现回信/不回退整封/锁占用/残留锁/空 Message-ID/
    GUI 复选框绑定/设置授权码立即落盘/备份位置）

- **v6.22.19**（2026-12-08，配置说明全面对账）
  - **mail 侧**：`mail config --explain` 的 `remote.token` 还写着"32 位随机串、
    每封信最后一行写口令=…"——已改成「8~16 位，写在**主题**里」；补齐
    `remote.subject_tag` / `max_mail_kb` / `max_writes_per_hour` / `max_writes_per_day` /
    `bad_token_replies_per_hour` 五项说明；`remote.commands` 注明动作写大写、本期只开两个
  - `tls` 说明补一句"收信（IMAP）一律要求 TLS，none 只可能用于本机 SMTP"
  - 源码里三处过时注释（`mail_core` 模板注释、`new_remote_token` 的"32 位"、
    `command_core`/`remote_core` 的"口令=… 单独一行"）一并改掉
  - `mail remote token` 的输出提示改成主题写法
  - **quick_config 侧**：`search.fts_fields` 的报错示例不再写死 `followup_note`/`brief`
    （改用占位名），并补"改完要跑 db_migrate reindex"；README 里虚构的
    `KNOWN_FEATURES` 换成真实实现 `FEATURE_DEFAULTS` / `missing_features()` / `audit()`，
    并写清"哪些段属于案例特定、不在检测范围"
  - `docs/tasks/task_mail.md` 里三处 32 位/最后一行同步更新

- **v6.22.18**（2026-12-08，`--ask-password` 在 Git Bash 下读不到键盘）
  - 根因：Windows 的 `getpass` 走 `msvcrt` 读**控制台**，在 mintty/Git Bash 里拿不到按键，
    用户敲完回车只看到"没读到内容"，或者干脆以为存进去了
  - 现在：① `stdin` 不是交互终端时**直接说明并给出两条路**（`mail gui` 或 CMD/PowerShell），
    不再假装能输入；② 连续两次读不到就**改用可见输入**（明确告知"你打的字会显示"）；
    ③ 空输入不再往下走（以前会拿空串去比对确认，白折腾一轮）
  - 新增测试 2 条：非交互终端拒绝、可见输入兜底

- **v6.22.17**（2026-12-08，`mail config --forget-password`）
  - 新增删凭据命令：`mail config --forget-password [--user 邮箱] [--yes]`
  - 交互时先问一句 y/N；答 n 一个字节都不动；`--yes` 直接删（脚本用）
  - 删成功提示「下次收发信前要重新 mail config --ask-password」；
    没有这条凭据时明确说"没有"，退出码 1
  - 账号来源：`--user` 优先，其次读 `mail.json` 的 `user`
  - 新增测试 4 条：正常删、没有凭据、缺账号、答 n 不删

- **v6.22.16**（2026-12-08，`--ask-password` 的输入体验）
  - **原来**：只有一个 `getpass` 提示，屏幕上什么都不显示——用户不知道自己到底输了没
  - 现在：先说明「输入时屏幕不显示任何字符，这是正常的」；**输两次比对**（不一致重输，
    最多 3 次）；终端不支持隐藏时明确提示"你打的字会显示出来"
  - 存完报「账号 + 长度 N 位」（**不打印内容**），并提示可用 `mail config --show` 核对来源
  - 新增 5 条测试：两次一致、不一致重输、三次失败放弃、首次空输入、只报长度不回显

- **v6.22.15**（2026-12-07，处理夹默认名微调）
  - `remote.processed_folder` 默认从 `pm-workbench` 改成 **`pm_workbench`**（与包名一致，
    少一个容易打错的连字符）；已有配置里的值不受影响

- **v6.22.14**（2026-12-07，安全审查后的加固）
  - **H1 幂等顺序修正**：指令合法时**先落 Message-ID 再写库**，回信失败也记一笔
    `reply_failed` 继续跑——以前回信失败会让同一封邮件下一轮再建一个项目
  - **M1 写库频率上限**：`max_writes_per_hour`（20）/ `max_writes_per_day`（50），
    超了回信「暂时不写了」并记 `rate_limited`
  - **M2 IMAP 命令字符校验**：`folder` / `processed_folder` / `subject_tag` 里
    不许有引号、反斜、换行；检索值同样清洗
  - **M3 取信不再拉附件**：改成 `BODY.PEEK[HEADER] + BODY.PEEK[TEXT]`，
    单封超过 `max_mail_kb`（默认 256KB）直接跳过并记 `remote_skip`
  - **M4 已处理清单会滚动**：`mail-remote-seen.txt` 超过 5000 行只留最近一半
  - **M5 From 解析**：`张三 <boss@example.com>` 能对上白名单（以前永远匹配不上）
  - **L2 错口令回信节流**：同一发件人每小时只回一次（`bad_token_replies_per_hour`）
  - **L3 报表归档只认自己发出的**：别人的同名主题信不归档
  - **L4 日志权限**：POSIX 下 `logs/mail-*.log` 写成 600
  - **H3 新增 `mail config --purge-backups`**：清掉 `mail.json.*.bak`
    （里面可能留着迁移前的明文授权码）；`--migrate` 后会提示
  - 新增测试 12 条：幂等不重复写、频率上限、危险名字、超大信跳过、清单滚动、
    错口令节流、备份清理、报表只有自己、From 带显示名、校验拦住危险文件夹

- **v6.22.13**（2026-12-07，主题加第 4 段「标识」）
  - 主题格式定为 **`pm_workbench <动作> <口令> [标识]`**——标识是**不带空格**的一段文字
    （项目 8 位 id 或标题关键词），在邮箱列表里一眼能认出是哪一条
  - `FOLLOW` 的项目选择器就用主题里的标识；没写标识时退回正文第一行（兼容）
  - 主题超过四段（标识里带空格）直接拒绝并说明
  - `TEMPLATE` 回信按四段格式给示例
  - 测试：标识解析、缺标识回退、四段以上报错、FOLLOW 用标识定位

- **v6.22.12**（2026-12-07，主题只有三样：标记 / 动作 / 口令）
  - 主题固定为 `pm_workbench <动作> <口令>`；**正文不再放口令**（口令只认主题）
  - 口令长度收紧到 **8~16 位**（`mail remote token` 生成 16 位）；写错长度回信说明
  - `FOLLOW` 的项目选择器改到**正文第一行**（主题只留三样东西）
  - `TEMPLATE` 回信同步改：先教主题怎么写，再列可比对的字段键
  - 解析顺序：主题不合规但口令对 → 报主题问题；口令不对 → 只报口令问题
  - 收信异常处理把 `imaplib` 的异常类提前抓下来（替换 IMAP 对象时不再炸）
  - 测试整组重写为「主题三件套」口径，29 条

- **v6.22.11**（2026-12-07，共享邮箱：只认带标记的信）
  - **主题过滤下推到 IMAP**：`UID SEARCH UNSEEN SUBJECT "pm_workbench"`，
    厂家来信连正文都不拉，也不占 `max_per_run` 的名额；
    服务器不支持复合检索时回落普通 `UNSEEN`，客户端再按主题筛一遍
  - 没标记的信**静默忽略**：不回信、不写库、不标已读（
    之前会回「主题必须以…开头」——共享邮箱里那等于给厂家发骚扰信）
  - 标记支持三种写法：`pm_workbench NEW …`、`[pm_workbench] NEW …`、
    `【pm_workbench】NEW …`；邮箱过滤器用「主题包含」即可命中
  - 顺手修：没配 `subject_tag` 时主题不再被当成指令解析（只看正文）
  - 新增测试 3 条：厂家来信静默忽略、四种括号写法、检索条件真的带 SUBJECT

- **v6.22.10**（2026-12-07，主题必须带标记，动词写进主题）
  - 新增 `remote.subject_tag`（默认 `pm_workbench`）：**主题必须以它开头**，
    不带标记的邮件直接拒绝并回信说明——这样在邮箱里不打开就能筛出"发给程序的信"
  - 动词可以写在主题里：`pm_workbench NEW 甲方集团报价单` / `pm_workbench TEMPLATE`；
    正文第一行写动词仍然认（兼容），但标记不能省
  - 回信主题自动带 `pm_workbench` 前缀，整条对话在邮箱里是一串
  - 解析顺序调整：**先抠口令再校验主题**，这样主题写错时也能判出"口令对不对"，
    不会把内容问题误报成口令问题
  - 新增测试 5 条：主题缺标记被拒、动词取自主题、标记大小写不敏感、
    主题只有标记时动词可写正文、回信主题带标记

- **v6.22.9**（2026-12-07，指令一律大写写）
  - 文档、模板回信、示例统一用**大写**动词：`TEMPLATE` / `NEW` / `FOLLOW` / `LIST`
  - 解析对大小写不敏感（`Follow`、`template` 也认），只是**写的时候用大写**更醒目、
    不会被当成正文
  - 模板回信首行改成 `FOLLOW <…>`，并补一句「要新建就第一行写 NEW」
  - 新增测试 3 条：大写解析、小写仍可、模板回信用大写并提示 NEW

- **v6.22.8**（2026-12-07，`mail config` 变成体检工具，类比 quick_config）
  - `mail config`（不带参数）＝**打印生效配置**：收信/发信/收件人/日报区块/远程开关，
    授权码只报来源、远程口令打码；**配置没填全也能看**（不抛异常）
  - `mail config --explain <键>`：解释某个键干什么、能填什么（30 个键的说明表）；
    不认识的键直接说"没找到"并列出可查的键，不猜
  - `mail config --check`：只校验 JSON 与规则（不连接、不发信），等价 `mail check`
    的离线部分
  - 写配置的老用法（`--user/--password/--ask-password/--migrate`）一个不变
  - 新增 `tools/mail/config_core.py`（describe / describe_file / explain / check_file）
  - 新增测试 8 条：口令打码、已开命令列表、explain 命中与未命中、校验通过/失败、
    没密码也能看、坏 JSON、CLI 三种只读动作

- **v6.22.7**（2026-12-07，远程动词改成英文并与 workbench_ui 对齐）
  - 动词改为 **`template` / `new` / `follow` / `list`**——后三个与 `workbench_ui`
    的子命令同名，`template` 是邮件专属（要一份可填写的跟进模板）
  - **本期只开 `template` 与 `new`**：`follow` / `list` 留接口，配置里默认 false，
    收到回「命令未启用」
  - 新增 `new` 的写库实现：字段直接建项目（`Database.create_project`），
    回信「项目 8 位 id / 状态 / 下次跟进」；`dry-run` 下只回演练结果
  - 中文（新建 / 跟进 / 查 / 模板）保留为别名，文档一律用英文
  - 新增测试 5 条：动词与 workbench_ui 对齐、中文别名、`new` 写库、`new` dry-run、
    默认只开 template+new

- **v6.22.6**（2026-12-07，mail 有了独立图形界面）
  - 新增 `mail gui`（`tools/mail/mail_gui.py`）：**配置编辑器 + 流水账查看器**，
    一个窗口两个页签
  - 配置页：服务器/端口/加密/TLS/主题前缀/三个开关、远程收信的邮箱与模式、
    日报区块勾选；保存前过 `validate()`、**自动备份** `mail.json.<时间戳>.bak`
  - 凭据区：「设置授权码…」弹窗掩码输入直接写凭据管理器并清空文件字段；
    「明文迁移到凭据管理器」等价 `mail config --migrate`
  - 底部动作：保存配置 / 预览日报（按勾选区块渲染，不联网）/ 测试连接
  - 流水账页：按天与级别过滤 `logs/mail-*.log`，显示总数与异常数
  - 打包启动器加 `9-Mail`（`mail gui`），setup 之后也能 `mail gui`
  - 新增测试 5 条：打码、保存前校验与备份、授权码只进凭据管理器、窗口两页签、
    按级别过滤

- **v6.22.5**（2026-12-07，DMARC 与签名剥离）
  - 身份校验再加一项：`Authentication-Results` 里 **`dmarc=fail` 也丢弃**——
    SPF 只看信封发件人、DKIM 只看签名域，只有 DMARC 把 `From` 域名与两者对齐，
    少了它"用自己的域签名、`From` 写成你"的伪造信能溜过去
  - 解析前**剥掉邮件签名与引用块**（`-- ` / `——` / `发自我的…` / `Sent from my…` /
    `在 2026年… 写道：` / `On … wrote:` / `>` 引用行 / `-----原始邮件-----`），
    否则签名会混进"跟进记录"。只从第一个标记处截断，正文中间的短横线不受影响
  - 新增测试 4 条：dmarc 拒绝、三类签名标记、中文引用头、正文内短横线不误切

- **v6.22.4**（2026-12-07，报表邮件收回本地）
  - 新增 `mail reports [--since 30d] [--out DIR] [--limit N]`：按主题前缀
    （`subject_prefix`）把发出去的日报/周报从邮箱取回，正文落到
    `exports/mail-reports/`，文件名用邮件日期
  - **只存正文，不下载附件**（用户定）；HTML 不解析
  - 每收回一批记一条 `reports` 到流水账

- **v6.22.3**（2026-12-07，常驻轮询与积压语义）
  - 新增 `mail watch [--interval 30] [--limit N] [--apply]`：电脑开着时每 N 分钟处理一轮
  - 每轮结束报「本次处理 N 封 / 还有 M 封待处理」，并记一条 `remote_round` 到流水账
  - 一轮只用一个 IMAP 连接：取未读（UID 升序 = 收信时间正序）→ 逐封处理 → 数剩余
  - `mail remote`（手动补一轮）也带积压数，两个入口共用同一套去重日志

- **v6.22.2**（2026-12-07，`跟进` 能真写库了）
  - `remote.mode=apply` + `commands.followup=true` 时，邮件里的 `跟进` 会真的落一条快照
  - **字段继承**：先拿当前快照的全部字段做底，再用邮件里给的覆盖——远程只写一句话时，
    客户名/金额这些列不会被写成 NULL（这是远程写入最容易造成的静默数据损坏）
  - 项目定位三级：8 位 id 前缀 → 标题全等 → 关键词模糊；**多命中一律不猜**，
    回信列出候选 id 让人带 id 再发
  - 回信只给三项（用户定）：`快照：xxxxxxxx` / `状态：…` / `下次跟进：…`
  - 空内容拒绝（正文和字段都空 → 回信「这封邮件没内容」，不写库）
  - 新增测试 6 条：按 id 前缀写、按标题/关键词定位、多命中不写、项目不存在、
    dry-run 不写、空内容拒绝

- **v6.22.1**（2026-12-07，收信骨架 + 两个远程命令）
  - 新增 `tools/mail/inbox_core.py`：IMAP 收信（**只走 TLS**，明文连接直接拒绝），
    取未读、只取 text/plain 正文、处理完挪进 `processed_folder`（挪不了就标记已读）
  - 新增 `tools/mail/command_core.py`：指令解析（纯函数）——只认 `模板` / `跟进`；
    字段键认 `fields.json` 的 name / 中文 label / 导入别名，不认识的键整条报错
  - 新增 `tools/mail/remote_core.py`：三道身份关（白名单 + 口令 +
    `Authentication-Results`）、收件人校验、拒绝转发/自动回复/列表邮件；
    `Message-ID` 幂等；先记日志再回信
  - 新增命令：`mail remote [--limit N] [--dry-run|--apply]`、`mail remote token`
  - `mail.json` 加 `remote` 段：默认 `enabled=false`、`mode=dry-run`，
    `commands` 逐项开关（本期只有 template 默认开）
  - 本期**不写库**：`跟进` 在 dry-run 下只回演练结果，`apply` 留到下一步
  - 顺手修 README 里重复的小标题与重复段落
  - 新增测试 14 条：明文 IMAP 拒绝、starttls 走证书校验、白名单/转发/自动回复/收件人、
    口令错只回信、模板字段来自配置、假 IMAP 端到端、Message-ID 去重、命令未启用回信

- **v6.22.0**（2026-12-07，授权码改存系统凭据管理器）
  - **keyring 变必装依赖**：`uv sync` 自动装；打包脚本 `--collect-all keyring`，
    打后自检会打印凭据后端名，后端不可用直接算「问题」
  - `mail.json` 不再存明文授权码：新增 `password_source`（`auto` / `keyring` /
    `env` / `file`），默认 `auto`。解析顺序：**keyring → 环境变量 → 明文兜底**
  - 环境变量 `PW_MAIL_PASSWORD` **默认关闭**，要用必须 `"allow_env_password": true`
  - `mail config --ask-password`：交互输入（不回显），直接写凭据管理器
  - `mail config --migrate`：旧版明文密码一键搬进凭据管理器，并清空文件字段
  - `mail check` 多一行「授权码来源」，明文时直接提醒跑 `--migrate`
  - 取不到密码报「取不到邮箱授权码」+ 三条路，不吐 traceback
  - 新增测试 13 条：来源优先级、环境变量默认关、迁移、取不到密码的人话、
    配置校验、fail 后端识别
- **v6.21.0**（2026-12-07，日报改版：只出计数，零项目信息）
  - **改了行为**：`build_digest()` 以前会列「逾期：<项目标题>（N 天）」最多 10 条，
    现在**正文不含任何项目级信息**——没有项目标题、客户名、产品名、项目 id。
    邮件正文对服务商与收件箱长期可见，日报不值得带业务明细
  - 正文改成五个可配区块：`due`（四档计数）/ `health`（跟进天数分档 + 停滞数）/
    `stats`（本周 vs 上周的新增、跟进、关闭）/ `funnel`（各阶段数量与转化率）/
    `trend`（近 N 月计数）；`mail.json` 的 `digest.sections` 增删即生效
  - `digest` 段支持 `sections` / `max_lines_per_section` / `trend_months`（2~24），
    写错区块名或越界会在配置校验里报出来
  - `mail preview` 不再要求凭据填全：没有合法 `mail.json` 时只读 `digest` 段渲染
  - 复用分析模块的 compute 层（`algo_health` / `algo_stats` / `algo_funnel` /
    `algo_trend`），不解析 CLI 文本
  - 新增测试 8 条：正文无项目信息、区块开关、计数对账、健康度分档、空库不炸、
    配置校验、预览不需要凭据

- **v6.20.0**（2026-12-07，mail 模块有了可查的流水账）
  - 新增 `tools/mail/mail_log.py`：一行一条纯文本，追加到
    `logs/mail-YYYYMMDD.log`（保留 30 天）。格式沿用 `logs/run-*.log`：
    `时间 级别 事件 k=v ... pid=N`，`grep` 直接看，**不是 JSON**
  - 一行能读出：什么时间、哪个动作、成功/失败、影响多少条、耗时多少、哪个进程
  - 新增 `mail log`：`--days` `--event` `--level` `--limit` `--stats` `--prune`
  - 接入点：`send()` 成功/认证失败/网络失败各记一笔（含耗时与收件人数）、
    `preview`、`digest`、`serve_start`、`skip`（周末）
  - **只追加不覆盖**：按天分文件往后写，同一事件两次就是两行
  - **隐私红线落在代码里**：正文/主题/字段值/附件名/口令一律不写（`DENY_KEYS`
    直接丢弃）；邮箱打码成 `a***@example.com`；Message-ID 只存 12 位哈希；
    值超 120 字截断
  - 写盘失败静默；测试 11 条覆盖追加语义、查询、汇总、打码、截断、静默失败与
    "内容一个字都没写"

- **v6.19.5**（2026-12-06，预览命令改名）
  - `mail dry-run` → **`mail preview`**：这是"看一眼要发什么"，不是"演练一遍发送"，
    dry-run 这个词用在这里不合适
  - `mail send --dry-run` 现在也支持（等价于 `preview`）——习惯写参数的人不用换命令
  - 旧名 `dry-run` 直接退役（写它会被 argparse 拒，退出码 2）

- **v6.19.4**（2026-12-06，`tls = none` 加硬护栏）
  - **风险**：`tls = none` 之前是合法配置，配上公网 SMTP 就等于把第三方授权码
    以明文（base64）发出去。改成：发信服务器不是本机（`localhost` / `127.0.0.1`
    及其变体）时**直接拒绝发送**，报「拒绝用明文发信」并给出改法
  - 真要内网自建服务器明文发信，得显式 `mail config --allow-plaintext`
    （落盘可审计，默认关）；`validate()` 也把这种配置当错误报，`mail check` 能看出
  - 护栏放在 `send()` 与 `check_connection()` 入口，程序里直接传 `conf` 也拦得住
  - 新增测试 5 条：公网明文被拒且不连服务器、回环放行、显式放开后放行、
    `check_connection` 同样拒、`validate` 报错口径

- **v6.19.3**（2026-12-06，`mail` 不带子命令不再直接发信）
  - **原错**：`pm_workbench/tools/mail/__main__.py` 里 `cmd = a.cmd or "send"`。
    setup 之后顺手敲一个 `mail`（想看看用法），**当场把邮件发出去了**
  - 改成不写子命令就打印用法、退出码 2，末尾提示 `mail preview` / `mail send`
  - 这是一次全仓排查的结果：其余 8 个入口（`workbench_ui`、`quick_config`、
    `db_migrate`、`db_merge`、`db_analysis`、`weekreport_clean`、`db_copy` /
    `db_append` / `db_split` / `db_assign` / `db_recycled`）在缺参数时都是
    报错或打印用法，只有 `mail` 把"没有子命令"当成了"发信"
  - 回归测试 2 条：不带子命令退出 2 且不调 `send`；显式 `mail send` 仍走发送逻辑

- **v6.19.2**（2026-12-06，补齐全文索引的三处漏写）
  - **原错**：`db_copy` / `db_append` / `db_recycled` 恢复都是裸
    `INSERT INTO snapshots`，不走 `db._insert_snapshot`，因此**不写全文索引**。
    后果是静默的：复制/追加/恢复进来的项目在 `--fts` 搜索里查不到，
    而 LIKE 兜底也救不了（缺的正是被索引的那两列）。实测：源库 MATCH 2 行，
    复制后目标库 MATCH 0 行，`rebuild` 后 2 行
  - 修：三个工具收尾各调一次 `db.rebuild_fts_index(conn)`（同一事务内，
    放到事务外等于没提交，关库就回滚——第一版就是这么错的）
  - 新增 `db_migrate.fts_coverage(conn)`：用 `fts5vocab(..., 'instance')`
    数出索引里到底有多少条，与"有可索引内容的快照数"比（trigram 只对 ≥3
    字符出词，短串不算）。`count(*) FROM snapshots_fts` 数的是内容表，不能用
  - `db_migrate status` / `--doctor` 都报覆盖率；缺行时点名跑 `reindex`
  - `reindex` 现在也修"列对但缺行"：以前遇到这种库会说"不用重建"
  - 顺带：`--doctor` 的"索引 N 条"确实是内容表条数，现在后面跟"覆盖 x/y 行"
  - 新增测试 8 条（复制 / 追加 / 恢复后能搜到 + status 报缺行 + reindex 修缺行
    + 自检报缺行）

- **v6.19.1**（2026-12-06，F1 变成开关键）
  - `F1` 速查窗以前再按一次会**再开一个**：窗口不抢焦点，焦点还在主窗口，
    主窗口的 `F1` 绑定又走了一遍"新建"。现在主窗口留着窗口引用，
    第二下 `F1` 就关掉；窗口自己的 `F1` / `Esc` / 「关闭」按钮也统一走
    `ShortcutHelp.close()`，关掉时把引用清空（不然再按会去碰已销毁的窗）
  - 回归测试：`test_gui_layout` 新增 2 条（F1 连按四次开-关-开-关 / 窗口自关也清引用）

- **v6.19.0**（2026-12-06，全文索引列可以对账了）
  - 新增 `db_migrate reindex <库>`：按当前 `fields.json` 的 `search.fts_fields`
    重建 `snapshots_fts`（DROP 旧表 → 按配置建 → `rebuild` 回填）。**只动索引，
    快照数据一个字节都不碰**；支持 `--dry-run` / `--yes`
  - 起因：FTS5 虚拟表的列在建表那刻固定，迁移用的是
    `CREATE VIRTUAL TABLE IF NOT EXISTS`，改 `search.fts_fields` 后 `upgrade`
    只会说"已经是最新结构"——老库换索引列以前**没有任何命令**能做
  - `db_migrate status` 与 `quick_config check --db` 都新增对账提示：索引列与配置
    不一致时指出该跑 `reindex`；配置关了索引但库里还有索引表也会说一句
  - 对账只有一份实现：`db_migrate.fts_plan(conn) -> (现有列|None, 目标列, 是否需要重建)`
  - 文档补正：`FIELDS-CONFIG.md` §10.13 原来只写 `search.fts`，还留着"只索引
    followup_note/brief"的旧说法——现在把 `search.fts_fields` 写清，
    说明"不写 = 所有 text/longtext 都进索引"（默认比想象的大）
  - 新增 `tests/test_fts_reindex.py`：建索引 / 换列重建 / 已一致不重建 /
    dry-run 不动 / 关闭时拒绝 / status 报不一致

- **v6.18.4**（2026-12-06，主界面滚轮狂报 TclError）
  - 根因：`editor.py` / `reader.py` 用 `canvas.bind_all("<MouseWheel>")` 绑滚轮。
    `bind_all` 是**全局**绑定，窗口销毁后仍挂在解释器上，之后在主界面滚一下
    就拿已销毁的 canvas 回调一次：`TclError: invalid command name
    ".!snapshoteditor.!canvas"`（一直滚一直报）
  - 改绑在各自 Toplevel 上：子控件的事件照旧冒泡上来，窗口一关绑定自动消失
  - 回归测试钉死：`bind("all", "<MouseWheel>")` 必须为空；关窗后滚轮不再触发回调

- **v6.18.3**（2026-12-06，两个交互小毛病）
  - `quick_config` 不带子命令改为**打印用法并退出 2**：以前默认开图形界面，
    在终端里敲一下命令就被弹个窗口，等于没法用 `--help` 之外的"我忘了参数"场景。
    要界面得自己写 `gui`（双击启动器里已经带了）
  - `db_migrate upgrade` 的确认提示去掉了多余的一次 `input("")`：以前要先空按一次
    回车才看见 `[y/N]`；现在直接问，答 n 就原样不动库
  - 各加两条回归测试（不开界面 / 只问一次 / 答 n 不动库）

- **v6.18.2**（2026-12-06，配置读取收口）
  - 准则写进 `quick_config/README` 与 `docs/tasks/task_config.md`：**校验 fields.json
    是 quick_config 的职责**（规则一份、读入口一个、写盘前必校验）
  - `.gitignore` 加 `fields.json.err`（排障时留底的坏配置副本，不入库）
  - 读 `fields.json` 只留两个入口：`core/config.py`（启动）与
    `quick_config/lint_core.py`（工具）；`lint_core.load()` 统一语法错与规则错
  - `edit_gui._upgrade`、`config.py` 的 open 失败都改走这套人话文案
  - 守门测试：全仓除那三个文件外不许出现 `json.load(`（merge 计划与 mail.json 除外）

- **v6.18.1**（2026-12-06，upgrade 不再踩用户的配置）
  - `upgrade` 的默认值分两类：**纯开关覆盖**（`favorites.enabled` / `recycle_bin.enabled`）、
    **带用户内容的段只补缺**（`calendar_mode` / `backup` / `import_default_status` /
    `date_check` / `ui` / `analysis`）——修复把备份路径、导入默认状态、`date_check`
    整个字典覆盖掉的问题
  - 新增 `quick_config upgrade --diff`：升级前后逐键对比报告（`+`/`-`/`~`），不写盘
  - 跟进正文列统一到 `CFG.note_field` 三层判定（约定名 → weekly 模板列 → 类型），

- **v6.18.0**（2026-12-06，趋势进阶）
  - `db_analysis trend` 加**同比**（与去年同月比）：新增/跟进两列都带"环比 / 同比"
  - 新增 `--health`：**健康度走势**——每月末对当时在跟进的项目算"距上次跟进天数"，
    按 `analysis.health.buckets` 分档计数；大库会慢几秒，故默认不开
  - `--csv` 一并导出同比两列与健康度分档
  - 实测：造 13 个月、每月 5 项目 × 2 跟进，手查 SQL 与输出逐月对齐
    （2026-10 新增 5 / 跟进 10，等等），健康度分档随月末正确退化
- **v6.17.0**（2026-12-06，可变框架收口 + 配置体系）
  - **去掉写死的业务字段名**：FTS 索引列改读 `CFG.fts_fields`（`search.fts_fields`，
    缺省=所有 text/longtext）、跟进正文列改按 weekly 模板/约定名/类型推导、
    `name_fields` 缺省改"前三个 text 字段"
  - **配置分两类**：案例/用户特定（列、日历、搜索、模板、名称、`status_closed`）
    只推导不覆盖；显示与开关（`ui`/`favorites`/`recycle_bin`/`analysis`/…）
    直接覆盖成最新默认。`upgrade` 不再凭空造 `status` 段（应用根本不读它）
  - **configcheck 进 quick_config**：`check` 末尾审计开关项是否落后于最新默认值
    （只提示不挡），`config_rules` 同时校验 `search.*` / `analysis.health.*` 的取值
  - `quick_config` 从 `cli/` 搬到 `tools/`，`pm_workbench/cli/` 整个删除
  - 文档：新增 `docs/tasks/task_config.md` / `task_pr_discipline.md` /
    `task_docs_maintenance.md`，AGENTS ⑨⑩ 压成一句话 + 指向 task
  - 测试 653 passed / 5 skipped

- **v6.16.0**（2026-12-05，配置补全升级版：新功能检测 + 统一格式化）
  - `quick_config upgrade` 现在会**检测新功能的配置段**：`KNOWN_FEATURES` 记录历次
    版本新增过的段（`search.fts` / `analysis.health` / `favorites` / `recycle_bin` /
    `ui` / `date_check` …），缺哪段补哪段并在结果显示里点名
  - **统一格式化**：键按 `KEY_ORDER` 排列（产品名最前、analysis 最后），两格缩进、
    行尾 LF；**幂等**——第二次跑一字不变
  - 测试 +3，并用三种真实形态的 fields.json（只有 fields / 半成品 / 完整）实测
  - 版本 6.16.0
- **v6.15.0**（2026-12-05，FTS 收口 + 趋势分析 + 打包分发 + 配置补全）
  - **`quick_config upgrade`**：老配置只有表格名/字段时，一条命令补全
    `display_mainsheet` / `calendar_dates` / `search` / `templates` / `status` /
    `default_sort` / `backup` / `favorites` / `recycle_bin`——**只加不改**，
    先备份、过 lint 才落盘，`--dry-run` 可预览
  - **FTS 收口**：主窗口按钮行加「索引搜正文」勾选框（走 FTS5 ∪ LIKE 并集，仍只看当前快照），
    `search.fts=false` 时置灰；`diag.fts_status()` 与 `--check-config` 报索引状态
  - **趋势分析 `db_analysis trend [--months 6] [--csv]`**：近 N 个月的新增 / 跟进 / 关闭，
    带环比（`+3 +50%` / `持平`）
  - **打包与分发**：新增 `scripts/version_file.py`（从 pyproject 读版本生成 PyInstaller
    版本资源，exe 右键属性可见）；`build_exe.ps1` 打完自动跑 `sales_pm.exe --selfcheck`
    并把结果写进 `dist/README.txt`，同时压出 `pm_workbench-v<版本>.zip`
  - **索引优化不做**（实测两版均负收益，见 perf §7 与本版说明）；迁移保持 v6

- **v6.14.0**（2026-12-05，H 批：FTS5 全文检索 + 迁移 v6）
  - **迁移 v6**：建 `snapshots_fts`（`trigram` 分词，只索引 `followup_note` / `brief`），
    回填全部历史；新库也直接建。30 万条实测 **+32% 体积（225 → 298 MB）、回填 2.5 s**
  - **不用触发器**：快照表会做 DROP/ADD COLUMN（迁移与配置演进），触发器一改列就报错；
    改成写入侧同步（`_insert_snapshot` 里补索引），删除留下的孤儿行由查询 JOIN 过滤，
    下次 rebuild 压实——结果永远正确
  - **并集搜索** `core/search_fts.deep_search`：FTS 命中 ∪ 未索引列的 `LIKE` 命中，
    **只搜当前快照**（v6.14.1 按用户口径改回，不含历史）；
    索引列 2~5 ms（30 万条），未索引列几百毫秒；没编 FTS5 的 SQLite 自动整体回落 LIKE
  - `workbench_ui list --fts`（旧名 `--deep` 保留为别名）：走索引搜当前快照正文
  - **索引开关 `search.fts`**（fields.json，默认 `true`）：关掉就不建索引、
    `--deep` 退回 `LIKE`（库不增大、搜索变慢）；`quick_config gui` 的字段页可改，
    FIELDS-CONFIG 补 10.13；改完要重跑一次 `db_migrate upgrade` 才生效
  - 测试 +1（迁移后索引条数一致、跨历史命中、未索引列走 LIKE、新库自带索引）
  - 文档写清索引范围：只索引 `followup_note` + `brief`；短字段（客户/城市/产品/状态）
    不进索引（重复度高、体积换不来收益）；并注明 trigram 查询词需 ≥3 字符，
    1~2 字自动回落 `LIKE`

- **v6.13.1**（2026-12-05，mail：只在工作日推送）
  - `mail.json` 新增 `weekdays_only`（默认 `true`）：周六周日不推送
  - `mail serve` 到点先判工作日，非工作日跳过并记 `run-*.log`
  - `mail schedule install` 改为 `schtasks /SC WEEKLY /D MON..FRI`（cron `* * 1-5`）——
    周末根本不启动，比"每天跑再跳过"干净
  - `mail config --weekdays-only` / `--any-day` 一键切换
  - 手工 `mail send` 不受限制（想周末手动发一次照样发）

- **v6.13.0**（2026-12-05，G 批：阶段漏斗）
  - 新增 `db_analysis funnel`：按 fields.json 的 status 顺序统计各阶段项目数、
    转化率、平均停留天数（进入下一阶段为止；还没走的算到今天）
  - 配置外的历史状态自动附在末尾并标「（配置外）」，不静默丢数据
  - 测试 +1（阶段顺序、转化率、停留天数）

- **v6.12.0**（2026-12-05，F 批第二半：周期统计）
  - 新增 `db_analysis stats`：本周（周一~周日）vs 上周的新增/跟进/关闭三组数字与差值
  - 客户 TOP 10（按项目数，金额取 fields.json 里第一个 float 字段）
  - 近 6 个月月度跟进量横向条形
  - 测试 +1（周界按周一切、两周区间、金额字段自动识别）

- **v6.11.0**（2026-12-05，F 批第一半：跟进健康度）
  - 新增 `db_analysis health`：距上次跟进天数分档（0-7 / 8-30 / 31-60 / 61-90 / >90）
    + 停滞 TOP N（默认 ≥30 天、取 10 条、带最后跟进摘要前 40 字）+ `--csv` 导出
  - **分档与阈值可配置**：`fields.json` 的 `analysis.health`（`stale_days` / `top` /
    `buckets`），改完即生效、不用迁移；段缺失或写坏整段回落默认值；
    命令行 `--stale-days` / `--top` 仍可临时覆盖
  - 只读；空库给一句人话
  - 测试 +2（分档边界 / 停滞阈值与截断 / 空库）

- **v6.10.0**（2026-12-05，E 批第二半：邮件计划任务）
  - `mail schedule install --at 09:00`：Windows 用 `schtasks` 注册名为
    `pm_workbench_mail` 的每日任务，跑的是 `"<当前解释器>" -m pm_workbench.tools.mail send`
    ——**不依赖 PATH 上的短命令**，换终端/换 shell 都能跑
  - `mail schedule status` / `uninstall`：查状态、卸掉；任务不存在时给人话而不是报错
  - macOS/Linux **不擅自改 crontab**：`status` 把该加的那行打出来，用户自己 `crontab -e`
  - 失败一律「问题 + 怎么办」（权限不足 → 用管理员重开终端），不吐 traceback
  - `mail schedule pause` / `resume`：临时停一天（今天 pause、明天 resume），无需卸掉重装
  - cron 行去掉引号（cron 不认引号，会照字面解析）
  - **配置体检 `mail check [--connect]`**：一次报全所有问题（不是遇到第一个就停）——
    协议/tls 取值、端口范围、host 带协议或空格、协议与收信 host 不匹配、
    邮箱格式、授权码为空、拼错的键名；`--connect` 真连 SMTP 登录但不发信
  - `serve --at` 也校验 HH:MM（原来是裸 `int()`，写错会抛 traceback）
  - 测试 +5：命令行与 cron 行 / install 的 schtasks 参数 / 失败转人话 / 未注册时的 status /
    pause 与 resume 各调一次 /Change

- **v6.9.0**（2026-12-05，E 批第一半：运行日志 + 邮件提醒）
  - **运行日志 `core/runlog.py`**：`logs/run-YYYYMMDD.log` 一行事件一条流水，
    只记事实（启动耗时、项目数、发信结果），**不记业务内容**；按天分文件、
    保留 14 天自动清理；写不进去一律静默，绝不连累主流程。主窗口启动/关闭
    各记一笔（`mail send` 发完也记）
  - **邮件提醒独立成 `pm_workbench/tools/mail/`**（与 db_copy 等并列，不再挂在
    `workbench_ui` 下面）：`mail init` / `mail config ...` / `mail dry-run` /
    `mail send` / **`mail serve --at 09:00`**（常驻，每天定点发）；配置是**独立的 `mail.json`**（与 fields.json 同目录、
    已 gitignore，凭据不跟版本库走）；`protocol` 支持 imap（默认）/ pop3 / smtp，
    发信一律 SMTP，密码填**第三方授权码**；`mail init` 生成模板、
    `mail config --user/--password/--to ...` 直接写、`--dry-run` 只看正文；
    认证失败 / 连不上 / 缺凭据都翻成「问题 + 怎么办」
  - FIELDS-CONFIG.md 补 10.11 一节（mail.json 全字段表）
  - 测试 +13（runlog 5：格式/空字段/换行/轮转/写失败静默；mailer 8：
    模板生成与拒绝覆盖/改键后按协议预设端口/三类配置报错/缺授权码/
    发信参数/网络错误转人话/正文两条路径）
  - **未做（E 批第二半）**：计划任务（Windows 任务计划注册 + `schedule` 子命令）

- **v6.8.0**（2026-12-05，D 批：健壮性收口——错误出口 / 弹窗 / 空状态 / 崩溃提示）
  - **新增 `core/errors.py`**：`UserError`（一句话 + 怎么办 + 只进日志的 detail）、
    `render()`、`translate()`（坏路径 / 没权限 / 磁盘满 / 旧库 / 缺列自动翻人话）、
    `run_main()` 统一兜底。11 个命令行入口（`workbench_ui`、`db_*`、`quick_config`、
    `db_migrate`）尾部那堆重复的 `try/except NeedMigration` 全换成
    `sys.exit(errors.run_main(main))`——**用户再也看不到 traceback**
  - **所有错误都落日志，带类型可检索**：文件名 `error-<时间>-expected.log` /
    `error-<时间>-unexpected.log`，首行写"类型：可预期（配置/路径/环境问题）"
    或"类型：未预期（程序缺陷，请报给作者）"；可预期错误把"怎么办"也记进去，
    未预期才把 traceback 写全。日志目录里 `ls logs/*-unexpected.log` 一眼看出
    是不是程序缺陷，`*-expected.log` 用来回看"他到底怎么点的" 
  - **新增 `ui/dialogs.py`**：`error()`（问题 / 怎么办 / **复制详情**一键拷走）、
    `info()`、`confirm_destructive()`（默认焦点在"取消"，红字标不可恢复）。
    主窗口 `report_callback_exception` 改用它；回收站的「永久删除 / 清空」改用
    `confirm_destructive`
  - **空状态文案**：列表 0 条时按情形说清原因与下一步（还没有项目 / 这个收藏夹还
    没有项目 / 没有匹配的项目，清筛选 Ctrl+L）
  - **崩溃可追溯**：正常关窗口写 `logs/last_exit.txt`；启动时若最近的
    `error-*.log` 比它新，主界面的提示行标红显示"上次异常退出过，日志：…"
  - 测试 +14：`test_errors.py` 11 条（两行文案 / 5 类异常翻译 / 兜底不吐 traceback /
    SystemExit 透传 / Ctrl-C / 崩溃标记往返）；`test_gui_layout` +3（弹窗可复制详情 /
    空状态文案 / 干净退出戳）

- **v6.7.0**（2026-12-05，手册 PDF 汇编器 + 定时器泄漏修复 + 性能复测报告）
  - **新增 `scripts/build_manual_pdf.py` + `scripts/manual_pdf.json`**：把根 README、
    用户手册、功能总览、fields 配置、各子包 README 按清单汇编成**一本 PDF**
    （A4 / 封面 / 目录带页码 / 页眉页脚 / 表格 / 代码块灰底 / 内嵌 `figure/*.png`）。
    中文字体用 PDF 标准 CID 字体 `STSong-Light` **引用**，不读系统字体文件也不嵌入，
    符合"不读写仓库外路径"的红线；内置解析器只吃本项目用得到的 Markdown 子集
    （标题/段落/列表与续行/表格/代码块/引用/图片/内联强调与链接），不认识的语法按
    普通文本印出，绝不吞内容。`--check` 校验清单、`--list` 看章顺序、`--out` 换路径；
    reportlab 进 **dev 依赖**（`uv sync` 就有），生成物 `docs/manual.pdf` 已 gitignore
  - 修 **定时器泄漏**：`_date_watch_loop`（60s）/`_notify_loop`（30min）/`_notify_today`
    与搜索防抖的 `after` 从来没人 cancel，窗口销毁后照样回调，Tk 往 stderr 打
    `invalid command name "..._notify_today"`。现在统一登记在 `_after_ids`，`destroy()`
    逐个 `after_cancel`；实测反复开关 8 次窗口：修前 8 条噪声，修后 0 条
  - **性能复测报告**（`docs/perf-profile.md` §6）：用 `git worktree` 取基线代码，
    同一批合成库、同一份脚本 A/B 对拍——30k 切月 208→150ms、全年 2477→1811ms、
    GUI 构造 906→431ms、GUI 合计 1076→603ms。**三项原目标仍未达**，原因与下一步
    写进 §6.4
  - 测试：`test_gui_layout` +2（销毁后 `_after_ids` 空 / `_after_drop` 幂等）；
    新增 `test_manual_pdf.py` 13 条（清单校验 4 / 块解析 3 / 内联 3 / 端到端出 PDF 1 /
    默认清单与真实文件对账 1）
  - setup：`setup.ps1` / `setup.sh` 增 `build_manual` 短命令
  - **文档重排：命令提到前台**。新增 [`docs/commands.md`](docs/commands.md)——13 个
    一字命令按"每天都用 / 整理数据 / 出报告 / 出文档 / 改配置 / 打包"分优先级，
    每条给典型用法与例子；根 README 的安装改成**四步**（装 uv → `uv sync` →
    启动 → **跑一次 setup**），装完给一张带优先级的命令表；`scripts/README.md`
    不再自称"开发者脚本 / 普通用户别碰"，改口径为"每天都会用到的那几条命令的落点"；
    `docs/user-guide.md` 的源码路线、`docs/features.md` 的分析示例、
    `pm_workbench/ui/README.md` 都改成短命令并链到命令速查
  - 手册 PDF 版式：章首用 `PageBreakIfNotEmpty`（不再留空白页）、图与图注统一居中、
    紧跟图片的粗体短行按图注居中；清单加进 `docs/commands.md`（共 17 篇 / 56 页）
  - 修**图片比例**：`Image(path, width=W)` 会保留原始高度、横向压扁（880×1025 的表单
    截图被画成 380×1025）。改成先取原图尺寸算好比例，再按"宽优先、太高按高、都等比"
    缩放；上限走配置项 `max_image_height_mm`（默认 110mm）。实测 7 张图缩放后比例与
    原图一致（1.701 / 1.711 / 1.579 / 1.400 / 0.859 / 0.842）
  - 测试 +2：带 width 的图仍保持比例 / 超版心与超高只缩放不拉伸（共 15 条）
  - **每个子包 README 补上自己的 GUI 截图**（`figure/gui/` 8 张：db_copy / db_append /
    db_split / db_assign / db_merge / db_recycled / weekreport_clean / quick_config，
    外加主窗口那张挂到 `pm_workbench/ui/README.md`）。截图由新增的
    `scripts/shoot_gui.py` 生成：进程内起窗口、塞合成库、PrintWindow 抓窗口自身像素，
    不受遮挡影响；合成数据与临时配置全在 `.tmp/gui/`，不读仓库外任何文件
  - 修 **db_copy 图形界面加载即崩**：`rowdict()` 取 `r["snaps"]`，而库里那列叫
    `snap_count`，`sqlite3.Row` 直接抛 `IndexError: No item with that key`——打开两库
    就报错。改成虚拟列单独填
  - 测试 +1：文档里所有 `<img src>` / `![]()` 引用的图片必须真实存在（截图改名或搬目录
    时立刻报）
  - 修**手册 PDF 里剩下的乱码**：
    - 字形：`STSong-Light`（Adobe-GB1）没有 emoji 与部分符号，🔽/🔴 会映射到错误的
      CID 变成别的汉字，▸/▶/− 直接空白。文档里一律换成 GB1 有的 `▼` `●` `-`，
      `⚠️` 改成写"注意"；`·` 这类间隔号改成顿号或斜杠
    - 表格里的 `<br>`：reportlab 只认 `<br/>`，之前原样印出来；现在统一转换
    - `FIELDS-CONFIG.md` 有个列表项在 " + " 处折行，被当成新列表项，后半句的 `**`
      就露出来了；改成在 "+" 前折行
  - 测试 +1：汇编进 PDF 的文档不许出现 CID 字体没有的字形（emoji 与已知空白符号），
    共 17 条

- **v6.6.0**（2026-12-05，C 批：日历 SQL 下沉 + GUI 启动优化 + README 拆分）
  - **日历取数下沉 SQL**：`db._calendar_rows` 把月份条件写进 `WHERE`
    （`substr(cur.<日期列>,1,7)=?`），不再整表取回再用 Python 过滤；
    `_entries_from_rows` 逐值再按 prefix 兜一遍（行级月份条件会让跨月项目的
    其它日期串月，实测抓到的 bug）。`calendar_entries_for(ids,y,m)` 变成
    `calendar_entries_filtered` 的三行委托，`query_project_ids → 取数` 两步并作一步
  - **关键词兜底**：`keywords` 有、`search_fields` 空时用
    `CFG.search_fields ∩ SNAPSHOT_FIELDS`（原来静默不过滤）
  - **GUI 启动不再重复扫表**：`CalendarWidget(autorefresh=False)`，构造期
    不再自己刷一遍（30k 项目原来启动扫两遍全表）
  - **实测（仓库内合成库，3k / 30k 项目）**：切月 11.6→3.6ms / 276→**120ms**；
    全年 140→39ms / 4097→**1436ms**；GUI 构造 118→52~109ms / 1384→**379ms**；
    启动合计 296→267~313ms / 1603→**565ms**。
    **未达原目标的两项**：30k 切月 120ms（目标 60ms，`substr()` 用不上索引，
    要再加日期列索引得走一次迁移）、30k 启动 565ms（目标 500ms，接近）
  - **动态收藏夹快捷键 `Ctrl+Alt+1/2/3` → `Alt+1/2/3`**：与 `Ctrl+1..9`
    静态夹、`Ctrl+0` 退出彻底分开，两套键各自独立
  - **`render_limit` 默认 600 → 300 行/页**（`fields.json` 与 example 同步）
  - **README 拆分**：根 README 只留入口（安装三步 + 文档地图 + 设计哲学），
    「基本使用」「分析」搬进新的 [docs/features.md](docs/features.md)；
    顺手修掉 `db_analysis/README.md`、`db_recycled/README.md` 等随重构失效的链接
  - 测试：`test_db` +3（月份条件进 SQL / filtered 生效 / `calendar_entries_for`
    不回归）、`test_gui_layout` +3（calendar_gui 无 SQL 守门 / `Alt+数字` 已绑且
    `Ctrl+Alt` 已解绑 / `render_limit == 300`）

- **v6.5.2**（2026-12-05，主窗口必要快捷键）
  - 用户定："至少要给主程序 GUI 一系列必要快捷键"。按"每天常规动作都能键盘完成"
    设计，**不碰**已有的收藏夹 `Ctrl+数字` / `Ctrl+Alt+数字`
  - 新增：`Ctrl+N` 新建、`Enter`/双击 打开详情、`Ctrl+F` 搜索（并聚焦输入框）、
    `Ctrl+L` 清筛选与搜索词、`Ctrl+B` 备份、`Ctrl+I` 导入、`Ctrl+S` 导出、
    `Ctrl+T` 日历回今天、`F5` 刷新、`Esc` 退出收藏夹、**`F1` 快捷键速查窗**
  - 统一"输入框里打字不抢键"的判定（Entry/Text/Spinbox 上自动让路）
  - 未做：`Alt+1/2/3` 切视图——**视图仍是启动时选定、运行中不切换**（既有设计，
    切换要重建整块布局，留到 C 批的 GUI 优化一起评估）；`Ctrl+E` 直接进编辑
    也留到项目详情页那轮
  - 测试：`test_gui_layout` 新增 3 条（快捷键都绑上且未占用 Ctrl+数字 / F1 速查窗
    列出全部键 / Esc 退出收藏夹模式）

- **v6.5.1**（2026-12-05，收藏夹快捷键：三条动态规则夹独立按键）
  - 用户定：三条动态收藏夹要有快捷键，但**不能和 `Ctrl+1..0` 重复**，逻辑类似即可
  - 现在：`Ctrl+0` 退出收藏夹模式；`Ctrl+1..9` 只编号**静态**收藏夹（跳动态夹，老手感不变）；
    **`Ctrl+Alt+1/2/3`** 进入三条动态规则夹（顺序同列表：逾期未跟进 / 今日待跟进 / 本周待跟进）
  - 解析抽成模块级纯函数 `app.fav_hotkey_target(n, alt, rows, rules)`（便于单测）；
    收藏夹面板列表里直接标出可用按键
  - 测试：新增 2 条（静态编号跳过动态夹 / `Ctrl+Alt` 三档与 `Ctrl+Alt+0` 不接管退出）；
    文档 `pm_workbench/ui/README.md` 增加"收藏夹快捷键"表

- **v6.5.0**（2026-12-05，B 批：智能收藏夹——今日 / 本周 / 逾期）
  - `collections` 加 `rule` 列（空 = 原来的静态收藏夹）；**迁移步 v5**：加列并为
    老库预置三条规则夹（按 `rule` 判重，用户改名/删掉后不会自动复活）
  - **规则夹成员实时算**（`db.rule_members` / `collection_members` 走 `due_projects`）：
  今日待跟进 / 本周待跟进（周一~周日）/ 逾期未跟进——不写 `collection_items`，
    所以永远跟着日期走，也不需要后台刷新
  - 规则夹**禁止手工增删**（`collection_add` / `collection_remove` 抛 ValueError）；
    GUI 与 CLI 都把它转成人话提示；列表里标注"动态，实时计算"
  - CLI：`fav list` 对动态夹显示"（动态，N 个项目）"并用短 id
  - 测试：新增 `tests/test_smart_favorites.py` 6 条（预置 / 三档成员 / 拒绝手工增删 /
    静态夹不受影响 / CLI 标注 / v4→v5 迁移加列并预置）；`test_db_migrate` 的
    golden 对账改为"业务表严格不变 + 收藏夹只新增预置规则夹"，并在版本账本补 v5 行

- **v6.4.0**（2026-12-05，A 批：诊断包 + 待跟进三档 + 合并前结构校对）
  - **`--doctor [--out zip]`**：把自检、最近 3 个 `logs/error-*.log`、配置摘要
    （字段名/类型/label，**不含模板正文**）、库结构（版本/表与行数/列名/缺列/多余列/
    备份清单）打成 zip。**只含计数与结构，不含任何业务行内容**；客户发一个文件就能定位
  - **待跟进三档** `db.due_projects(today=None)`：逾期（按天数降序）/ 今天 /
    本周（**周一起算**，到周日）/ 未排期；脏日期算未排期，已关闭项目不参与。
    通知文案从"今天没有项目时间节点"改成「逾期 N / 今天 N / 本周 N」+ 前几条明细
  - **CLI `due`**：`python -m pm_workbench.ui due [--today YYYY-MM-DD] [--json]`，
    `--json` 供脚本/邮件/后续手机端复用；`notify` 也走同一口径
  - **合并 apply 前结构校对**：plan 里记两侧 `snapshots` 列指纹（列名+类型），
    apply 前重算，结构变了就拒绝；**没有这段指纹的旧计划直接要求重新生成**
    （用户 2026-12-05 定，安全优先）
  - 测试：新增 `tests/test_batch_a.py` 9 条（三档分组互不重叠 / 周一换周 /
    脏数据与已关闭 / 文本与通知文案 / 指纹记录 / 结构漂移拒绝 / 旧计划拒绝 /
    doctor 四件套且无业务行 / doctor 带错误日志）；`test_workbench_ui` 的
    notify 断言随文案更新，并新增 `due` 的表格与 JSON 用例
  - 文档：AGENTS ⑤ 自检段补 `--doctor`；README 补诊断包与 `due`；
    `docs/plan-next.md` 标记 A 批完成

- **v6.3.4**（2026-12-05，文档审计：AGENTS 与 8 个 task 文件对齐事实 + 事故记录 + Python 版本口径修正）
  - **事故记录**：AGENTS 新增 **②.1 违反记录**，记下 2026-12-05 越界读取/复制用户
    真实数据库的经过、越界实质、外发范围与纠正；①-11 与 ② 同步收紧为"即便口头授权，
    也要先列确切路径等确认；性能/压力测试一律用合成库"
  - **AGENTS 全量审计**：① 表编号顺序修正（11/12 颠倒）；①-6 的 `scripts/` 例外
    过时（v6.0.1 起脚本与源码同标准，只 `tests/` 保留 docstring）；`[[tool.mypy.overrides]]`
    的说法删除（项目里没有这张表）；①.1-8/9 的"真实库复现"改成"合成库或 `.tmp/` 副本"；
    ③ 定位改成"一个人（或极小团队轮流用）"；④ 索引补 `plan-next` 与使用者手册；
    ⑤ 重写"库结构升级"（v6.2.0 起开库不改库、缺列抛 `NeedSetup`）、环境变量
    （只读 `PW_HOME` / `PW_ANA_OUTPUT`）、测试基线 546/2
  - **Python 版本口径修正（重要）**：代码里 57 个文件用了 `str | None` 这类 PEP 604
    注解、没有 `from __future__ import annotations`，**3.9 上 import 即 TypeError**。
    于是 `requires-python` 由 `>=3.9` 改为 `>=3.10`，README 与 AGENTS ①-8/⑤ 同步；
    `[tool.mypy] python_version` 也从 3.9 改到 3.10
  - **8 个 task 文件对齐**：`workbench_ui` → `pm_workbench.ui`、`db._SQL_TYPES` →
    `db.SQL_TYPES`、`setup.ps1` / `build_exe.ps1` → `scripts/` 下、测试基线
    302/299 → 546/2、`_patch_cfg` 的模块清单补 `entry` / `ui.app` / `merge_core`；
    `task_pitfalls` 新增 4 条真实坑（shim 时灵时不灵 / 命令读错数据目录 /
    开库缺列被拒 / 字段改名残留列）
  - 纯文档 + `pyproject.toml` 的 `requires-python` 与 mypy 目标版本；无业务代码改动

- **v6.3.3**（2026-12-05，命令行认 uuid 前缀：`show b5d0d29a` 这种写法能用了）
  - 现象：GUI 里一直显示 id 前 8 位，但命令行拿这 8 位去查常常"找不到项目"——
    `show` / `follow` 虽然调了 `resolve_project_id`，**只 resolve 了局部变量**，
    后面仍用原样前缀去 `get_project` / `get_snapshots`；`db_copy` 的 pids 压根没 resolve
  - 改法：`bench_core` 拆出 `_resolve_pid()`，`_require_project()` 改成
    **返回 (完整 id, 当前快照)**，`show` / `follow` / 收藏夹加删都用返回值；
    `db_copy` 的 `pids` 逐个 `resolve_project_id()`（前缀歧义/太短照旧报错）
  - 覆盖：`workbench_ui show|follow|fav-add|fav-remove`、`db_copy <src> <dst> <前8位>`；
    `db_recycled` 的 `--restore/--purge` 本来就有自己的前缀解析（回收站表）
  - 测试：show/follow 用前 8 位走通、少于 4 位报"至少 4 位"、db_copy 用前 8 位复制成功

- **v6.3.2**（2026-12-05，修 setup 生成的单字命令"时灵时不灵"）
  - 现象：明明修好了路径（v6.3.1），`workbench_ui list` 还是**有时候**读错目录
  - 根因两个，都在 shim 层：
    1. **同一条命令有两种 shim 文件**：`setup.sh` 写无扩展名的 bash 脚本，
       `setup.ps1` 写 `.cmd`，两者落在同一个 `bin/`。Windows 的 PowerShell 会先选中
       那个无扩展名文件、当作文档"运行"直接报错；CMD/PowerShell/Git Bash 谁赢
       取决于调用方式——看起来就是"时灵时不灵"
    2. **PATH 上有别的副本**：`Get-Command workbench_ui` 实测解析到
       `Downloads/pm_workbench_v3.7.1/bin` 这类旧副本时，跑的是**旧代码**，
       v6.3.1 的路径修复自然不生效
  - 改法：
    · `setup.ps1` 写 `.cmd` 后**删掉同名的无扩展名旧 shim**
    · `setup.sh` 在 Git Bash / MSYS / Cygwin 上直接写 `.cmd`（一种形态通吃
      PowerShell / CMD / Git Bash），并删掉同名 `.cmd`/无扩展名的对立形态
    · 两个脚本结束时**扫描 PATH**，把还在提供同名命令的其他目录列成 WARNING
      （排除自己的 `bin/` 与 `~/.local/bin`），并给出"只留一份"的处理建议
    · `~/.local/bin` 建不了符号链接时只提示，不再中断脚本（Windows 需要开发者模式）
  - 实测：`bin/` 现在只有 `.cmd`；Git Bash 与 PowerShell 在"数据目录 / 嵌套数据目录 /
    普通目录"三种 cwd 下都指向正确（数据目录长库、普通目录回退仓库根）

- **v6.3.1**（2026-12-05，修 setup 生成的单字命令读错数据目录）
  - 现象（用户实测）：跑过 `setup.ps1` / `setup.sh` 之后，在任何目录用 `db_copy` /
    `workbench_ui` 这类命令，读的都是**仓库根**那份 `fields.json` 与 `sales_pm.db`，
    不是当前数据目录里的；在数据目录里跑还会往仓库根长库
  - 原因：`BASE_DIR` 只按"包在磁盘上的位置"算（源码运行 = 包往上三级 = 仓库根），
    完全没看当前工作目录；`pwsh`/`bash` shim 只设了 `PYTHONPATH` 与 `--project`
  - 改法：新增 `config.resolve_base_dir()`，锚定顺序改成
    **① 环境变量 `PW_HOME` → ② 当前目录里有 `fields.json` 就用当前目录 →
    ③ 冻结 = exe 目录 / 源码 = 包往上三级**。`pm_workbench.entry --check-config`
    与 `scripts/myanalysis` 也按同一顺序（都不依赖 import config，配置坏了照样能定位）
  - 于是：在数据目录里跑命令 → 用那个目录的 JSON 与 `.db`；目录里没有
    `fields.json` → 回退程序目录（老行为不变）；想固定 → `PW_HOME=...`
  - 测试：`resolve_base_dir` 四条纯函数用例（env / cwd / 回退 / 冻结）+
    一条端到端（只有 `fields.json` 的目录里跑 `workbench_ui list`，库长在该目录）
  - 文档：AGENTS ③ 的锚定说明、README、`docs/user-guide.md` 同步

- **v6.3.0**（2026-12-05，fields.json 引入「保留字段名」+ 字段名合法性校验）
  - 背景：业务字段的 `name` 直接当数据库列名用（建表语句是拼串，不做引号转义）。
    写成 `id` / `project_id` 会撞上 `snapshots` 自己的固定列（`CREATE TABLE` 直接
    报 duplicate column），写成 `order` / `客户名` / `accept date` 会让建表/补列语法错，
    而 `customer` 与 `CUSTOMER` 在 SQLite 里是同一列——这些以前都不拦
  - `config_rules` 新增 `RESERVED_FIELD_NAMES`（id / project_id / snapshot_at /
    parent_id / changed_by / change_summary / recycled_at / rowid）与
    `SQL_KEYWORDS`、`FIELD_NAME_RE`，`validate_config_data` 逐条拦：
    非安全标识符 / 保留名 / SQL 关键字 / **重名不分大小写**
  - 守门测试：`RESERVED_FIELD_NAMES` 必须覆盖 `db.BASE_SNAPSHOT_COLUMNS`
    与 `recycled_at`（防两边漂移）；仓库 `fields.json` 与 `example/` 两份
    形态仍全部通过校验（不过度收紧）
  - 文档：`FIELDS-CONFIG.md` 新增 10.3.1「name 的规矩」（含保留名与关键字），
    `quick_config` README 的 `check` 说明补上这条；AGENTS ③ 数据模型加字段名红线
  - 新增 6 条配置校验用例（保留名 / 大小写重名 / 非法标识符 / SQL 关键字 /
    正常新字段仍可加 / 保留名单对账）

- **v6.2.0**（2026-12-05，开库不再改库：缺列要人明确补，改库只走 db_migrate）
  - **问题**：`Database()` 一开库就按当前 `fields.json` 给缺的字段列
    `ALTER TABLE ADD COLUMN`。方便，但三个场景会咬人——换错一份配置（库被
    补成混合 schema）、字段改名（旧列还在、新列全空，看着像数据丢了）、
    别人传进来的库被顺手改。v6.1.0 只加了行 stderr，等于没解决
  - **改法**：`Database.__init__` 不再补列（也不再对已有库建表/盖章）。
    版本没问题但缺列时抛 **`db_migrate.NeedSetup`**（`NeedMigration` 的子类，
    所以十几个入口一行都不用改），`hint()` 给出缺的列、多出来的列，以及
    `db_migrate upgrade` 的用法；`--selfcheck` 与 `db_migrate status` 同样报告
  - **改库的唯一入口**：`python -m pm_workbench.core.db_migrate upgrade <库>`
    ——先备份，再补列（`db_migrate.add_columns()`），结构迁移仍在同一条阶梯里
  - **旧列只报告不迁移**：库里存在配置已没有的列时，提示"可能是字段改名，
    旧数据还在那一列里"，由人决定怎么处理（用户定的口径）
  - 全新库仍按配置一次建全表；`Database(path, migrate=True)` 保留为迁移工具
    内部路径；`Database(path, readonly=True)` 连版本都只查不写
  - 沿路改的测试：`test_db` 三条换成"拒绝补列 / migrate=True 才补 / 新库建全列"；
    `test_db_analysis` 两个 timeline 用例改成"先改配置再建库"；
    `test_recycled` 两个 CLI 用例改用 pkg 沙箱（子进程与测试进程共用一份配置）
  - 文档：AGENTS ③ 数据流、`docs/tasks/task_data_model` /
    `task_db_migrations`、`docs/roadmap`、`FIELDS-CONFIG`、`example/README`、
    `quick_config/README`、`docs/user-guide` 全部改成"新增字段需显式补列"

- **v6.1.0**（2026-12-05，交付就绪：自检、错误日志、使用者手册 + 几处收口）
  - **`--selfcheck` 自检**（`pm_workbench/core/diag.py`）：目录可写 / 日志目录 /
    数据库版本（旧库直接点名"先跑 db_migrate upgrade"）/ 可选依赖，一条命令看全，
    退出码 0=没问题 1=有问题。客户报障第一步就让他跑这个
  - **错误日志落盘**：GUI 回调异常（`report_callback_exception`）与启动期崩溃
    都写 `logs/error-YYYYMMDD_HHMMSS.log`——带版本、系统、解释器、基础目录、
    库路径与完整 traceback，然后弹窗告诉用户"把这个文件发给我"。`logs/` 已 gitignore
  - **使用者手册** `docs/user-guide.md`：装/启动、东西都在哪、备份与恢复、升级、
    出问题怎么办（自检 → 配置体检 → 看日志三条）、6 个常见问题；README 文档表补入口
  - **db_merge 的 plan 改成只读打开**：`Database(readonly=True)`（URI `mode=ro`，
    跳过建表/补列/`user_version` 盖章），plan 与 GUI 的"生成合并计划"都用它，
    apply 才读写——"plan 绝不写库"从此名副其实
  - **补列不再静默**：`_reconcile_columns` 往 stderr 打一行"缺 N 个字段，已补列：…"
  - **`runmyanalysis` 输出目录改环境变量** `PW_ANA_OUTPUT`（缺省 `<仓库根>/analysis_out`，
    不再硬编码 `D:\pm_analysis`）：必须是绝对路径、不存在时交互询问是否创建、
    非交互环境直接报错退出、空值/非法路径报错退出
  - `docs/roadmap.md`：进度快照更新到 v6.1.0；**阶段五 GUI 现代化标为暂缓**
    （用户定：对当前使用没帮助，留给"移动端 / 远程连接 / 服务器"那条线一起做）
  - 测试：新增 `tests/test_diag.py`（4 个：日志内容/写不出去返回 None/自检正常/
    旧库点名升级）

- **v6.0.1**（2026-12-05，清理：脚本注释统一、setup/打包脚本收进 scripts/）
  - `scripts/` 全部按源码的注释标准改写（v6.0.1 起与 `pm_workbench/` 同标准）：
    模块 docstring 换成文件头 `# 职责 / 对外入口 / 依赖 / 约束`，删掉函数级
    docstring 与复述代码的行内注释，只留"坑 / 用户决策 / 历史 BUG"那类；
    `tests/` 仍保留 docstring（pytest -v 要显示用例意图）
  - `scripts/` 收拢到一处：`setup.ps1` / `setup.sh` / `build_exe.ps1` 从根目录
    搬进来（脚本里"仓库根 = 上一级"，用法改成 `scripts/...`），README、
    `scripts/README.md`、AGENTS ②、`docs/refactor-plan` 的路径同步
  - 删掉 `DELETED-FILES.txt` 与 `apply-deleted.ps1`（当年迁移遗留的临时件，
    已无用）
  - 守门测试：`tests/test_code_style.py` 的"函数不许有 docstring"现在覆盖
    `scripts/`（只留 `tests/` 例外），并新增"每个脚本开头要有 `# 职责` 文件头"
    与"测试模块要有 docstring"两条对账
  - `scripts/setup.ps1` / `setup.sh` 生成的单字命令补上 `runmyanalysis`（跑一键分析）
    与 `build_exe`（Windows 专用，转调 `build_exe.ps1`）；`build_exe.ps1` 开头
    `Set-Location $Root`——从 `bin/` 里的 shim 调用时也能找对 `dist/` 与 `fields.json`
  - README 的装 uv 说明换成官方安装脚本（不再推荐 `pip install uv`）：
    Windows 用 `powershell -ExecutionPolicy ByPass -c "irm
    https://astral.sh/uv/install.ps1 | iex"`（或 `winget install
    --id=astral-sh.uv -e`），macOS/Linux 用
    `curl -LsSf https://astral.sh/uv/install.sh | sh`，升级用 `uv self update`
  - mypy 全绿；pytest 全绿

- **v6.0.0**（2026-12-05，重构 S3+S4：整个项目收进 `pm_workbench` 包，可 `import`）
  - **目录**：产品代码全部搬进可安装包 `pm_workbench/`，根目录只剩
    `fields.json`（产品形态）、`main.py`（三行壳）、`pyproject.toml`、`tests/`、
    `scripts/`、`docs/`、`icon/`、`example/`：
    - `pm_workbench/core/`：`config` / `config_rules` / `parse_core` /
      `db` / `db_migrate` / `importer` / `exporter` / `notifier` / `console_io`
    - `pm_workbench/ui/`：`app`（`WorkbenchWindow`）/ `editor` / `reader` /
      `calendar_gui` / `bench_core` / `gui_fonts` / `show_icon`
    - `pm_workbench/tools/quick_config/`：原 `quick_config` 整个子包
    - `pm_workbench/tools/`：8 个 `db_*` 与 `weekreport_clean`
    - `pm_workbench/entry.py`：原 `main.py` 的 argparse 与 `--check-config`
  - **可安装**：`pyproject.toml` 加 `[build-system]`（hatchling）+
    `[tool.uv] package = true` + `[project.scripts]`（12 个命令，与 `setup.ps1`
    造的单字命令同名）；`pip install -e .` 后 `import pm_workbench` 成立，
    `uv run` 时包以**可编辑**方式装进 `.venv`
  - **命令兼容**：`python main.py` 仍是三行壳（行为不变）；新增
    `python -m pm_workbench`（= 主程序）。**平铺的 `python -m db_copy` 这类命令
    不再可用**，改用 `python -m pm_workbench.tools.db_copy`（或安装后的
    `db_copy` 命令）——`setup.ps1` / `setup.sh` / `build_exe.ps1` 已同步
  - **运行期锚定**：`BASE_DIR` 与 `--check-config` 的锚定都改成"包往上两级/三级"，
    源码运行仍指向仓库根，冻结后仍是 exe 目录；`fields.json`、数据库、
    `backups/`、`exports/` 位置没变
  - **分层约束**（写进 AGENTS ③）：`core` 不许 import tkinter，也不许反向依赖
    `ui` / `cli` / `tools`；`ui` 不写数据逻辑；`bench_core` 不碰 tkinter
  - **兼容壳的取舍**：S3 阶段根目录留过转发壳（`import db` 得到的就是实现模块），
    S4 把全部 import 改成 `pm_workbench.*` 之后**删干净**——仓库里不再有同名影子模块，
    `tests/test_code_style.py` 加了对账（AGENTS ③ 的可执行子包清单 vs 真实目录）
  - **测试**：约 60 个测试文件改成包内路径；新增 `conftest.mod_path()` 把
    `python -m <短名>` 统一映射到包内路径；`copy_pkg` 仍整树复制（不动）
  - 门禁：mypy 全绿；pytest 518 passed / 5 skipped（跳过的 5 个是
    "matplotlib 未装"这类可选能力，`uv sync --extra plot` 后为 2 skipped）

- **v5.23.1**（2026-12-05，修跨库合并的"字段一致性"检查——它从来没生效过）
  - 现象：`build_plan_3way` 开头是 `fp_t, fp_s = fields_fingerprint(CFG),
    fields_fingerprint(CFG)`，两边比的是同一个进程里的同一份配置，那个
    `if fp_t != fp_s` 永远不成立；v1 里也是同样写法。等于"两个库来自不同
    fields.json"完全没人拦——而合并时按当前配置取列，对面独有的列会静默丢掉
  - 改成**直接看库文件**：`check_schema(库, fields.json)` 用 `mode=ro` 只读打开，
    读 `PRAGMA table_info(snapshots)`，逐列核对 fields.json 要求的名字与类型。
    必须只读：`Database.__init__` 一开库就 `_reconcile_columns()` 按配置补列，
    写模式打开会把"缺列"这个事实自己抹掉，检查必然通过
  - 口径：**缺列 / 类型不符**就拒绝；库比 json **多**列不算问题（历史残留字段，
    合并只按 json 取列）。`--fields` 可以给两次（target、source 各一份），给了
    两份时顺带核对这两份自己的字段定义是否一致
  - 新增子命令 `python -m pm_workbench.tools.db_merge check --target A.db --source B.db
    [--fields F]`：只看能不能合，退出码 0/1；`plan` 与 GUI 的"生成合并计划"
    都先跑这一步，对不上就不产出计划
  - 顺带：`db._SQL_TYPES` 改名公开的 `db.SQL_TYPES`（校对要按字段类型算期望列类型），
    测试的 `_patch_cfg` 补上 `merge_core.CFG`（它也是 import 时冻结的）
  - 新增 7 个用例：能合 / 缺列 / 类型不符 / 多列不算问题 / 两份 json 交叉核对 /
    `check` 退出码 / `plan` 在开库前就拒绝（并断言库文件 sha256 没变）
  - mypy 全绿；pytest 全绿

- **v5.23.0**（2026-12-05，重构 S2：删掉跨库合并的旧覆盖式路径）
  - `db_merge/merge_core.py` **1180 → 891 行**。v5.11.0 之前那套"target 权威 +
    整段覆盖 source"的 `FORMAT=1` 实现全部删除：`build_plan` / `_summarize` /
    `approve_plan` / `apply_plan` / `_check_preconditions`，以及
    `render_review` 的 v1 分支；`db_merge/__init__.py` 的导出改成 `*_3way`
    （CLI 早就只走三方合并，这次把并行的第二套语义一并清掉）
  - **旧计划文件明确拒绝**：`format=1` 的计划文件在 `load_plan` /
    `render_review` 里直接报"这是 v5.11.0 之前的老格式（覆盖式，会丢 source
    历史），语义已废弃，请用 `python -m pm_workbench.tools.db_merge plan` 重新生成"——不再是
    含糊的"格式不支持"
  - 顺带补上 v2 的一个漏：跨库搬快照时，若某条快照的父只存在于更早的 fork 里
    （两边都没有），`_copy_snapshots_only` 现在把它接到本库现有历史的尾巴上
    （本库没有快照时落 NULL=根）。规矩还是"链不许指空"——原来只有 v1 的
    `append_latest_snapshot` 做了这件事
  - 测试：`tests/test_db_merge.py` 从 v1 的 10 个用例收成 4 个（plan 只读、
    字段指纹稳定/敏感、旧格式被拒、未知格式被拒），v1 的覆盖面已由
    `test_merge_plan_v2` / `test_merge_apply_v2` / `test_merge_approve_v2`
    接管；`test_apply_overwrites_source_history`（断言覆盖会丢 source 历史）
    连同语义一起删掉；`test_snapshot_parent` 里那条悬空父指针用例改走 v2
  - mypy 全绿（62 个文件）；pytest 全绿

- **v5.22.0**（2026-12-05，重构 S1：主界面 GUI 从 `main.py` 分出去）
  - `main.py` 从 1678 行砍到 143 行：只剩**入口 + 参数解析**（`--view` /
    `--check-config` / `--show-icon`）、`--check-config` 的自检内核、图标闪屏；
    文件头注释明写"**不要在这里实现界面**"
  - 主窗口 `MainApp` → `WorkbenchWindow`，连同 7 个弹窗（搜索 / 周报 / 模板 /
    区间筛选 / 列筛选 / 收藏夹 / 当天明细）整体搬进 `workbench_ui/app.py`
    （1554 行），新增 `run()` 作为"起窗口 + mainloop"的唯一实现
  - 老命令**行为不变**：`python main.py` 与 `python -m pm_workbench.ui gui` 都仍然
    可用，两条路最后都落到 `workbench_ui.app.run()`；`workbench_ui` 的 gui 入口
    只做转调，不在这里实现界面
  - 为什么这么拆：为后续把平铺模块收进 `pm_workbench` 包做准备——入口与界面
    分开后，包内 `core / ui / cli / tools` 的分层才有落点
  - 测试同步：`test_gui_layout` / `test_view_modes` / `smoke` 改从
    `workbench_ui.app` 取 `WorkbenchWindow` / `FavoritesDialog`；`conftest` 的
    配置打桩同时打 `main` 与 `workbench_ui.app` 两个模块的 `CFG`
  - mypy 全绿；pytest 全绿

- **v5.21.0**（2026-12-04，配置子模块改名 `quick_config`，`edit` 命令改叫 `gui`）
  - 用户定：`config_human` 不好记，改叫 **`quick_config`**；图形编辑器的子命令
    `edit` 统一叫 **`gui`**（与 `db_merge` 等子包一致）
  - 命令变成 `python -m pm_workbench.tools.quick_config check|explain|gui|init`
  - 目录 `config_human/` → `quick_config/`，`import config_human` 全部改成
    `import quick_config`（项目内 22 个文件）；测试改名 `tests/test_quick_config_*.py`
  - `setup.sh` / `setup.ps1` 的单字命令、`build_exe.ps1` 的 exe 名同步改成
    `quick_config` / `quick_config.exe`；AGENTS ③ 的子包清单同步（守门测试对账）
  - 文档：`docs/human-config-plan.md` → `docs/quick-config-plan.md`，
    `FIELDS-CONFIG.md` 与子包 README 的命令示例同步
  - 兼容性：**不保留旧名别名**——`python -m config_human`、`... edit` 会报
    "No module named" / 参数错误；项目内部调用点已全部更新。只有自定义的
    `ui.config_human` 字体配置键会失效（缺省即用默认字体，不影响功能）

- **v5.20.2**（2026-12-04，合并计划的动作编号改成"一眼看出类型"）
  - 用户反馈：`A01`/`A02`/`A03` 是纯流水号，看不出是什么动作、重新生成还会变
  - 编号改成 **类型前缀 + 该类型内序号**：`IMP` 并入新项目、`SRC` 补进 source、
    `FFS`/`FFT` 快进、`MRG` 生成合并快照、`DEL` 删除冲突、`FLD` 字段冲突、
    `UNR` 历史不相干（例：`DEL-01`、`FLD-02`）
  - 计划 md 的"类型"列改成中文名（不再出现 `fast_forward_source`），顶部加一行
    编号对照；GUI 表头"动作"改叫"编号"，类型列同样显示中文
  - **向后兼容**：老计划文件里的 `A01` 照样能裁决/执行（只按 id 字符串匹配）
  - 新增 3 个测试：编号带类型前缀且同类型内不重复、md 只出现中文类型名、
    老式 `A0x` 仍可裁决


- **v5.20.1**（2026-12-04，修跨库合并 GUI 看不到「执行合并」按钮）
  - 现象（用户截图）：合并窗口里只有表格，**底部红字规则与「执行合并」按钮被
    挤到窗口外**，等于没有合并按钮
  - 原因：`merge_gui._build` 先 pack 了 `fill="both", expand=True` 的表格区，
    之后才 pack 红字规则与底部栏——pack 的空间已被表格吃光。与项目里记录过的
    v2.7.3「横幅钉位」是同一类坑
  - 修法：先把底部两块 `side="bottom"` 钉住，再让表格 `expand` 填剩余空间；
    顺带把标题里写死的 `v5.12.0` 去掉（版本由程序自己管）
  - 同一模式预防性修 `config_human/edit_gui`：底部「保存」也改成先钉住
  - 新增 `tests/test_merge_gui_layout.py` 5 个用例（执行按钮/勾选/状态/红字规则
    都在窗口内、表格不压底部、按钮可用）+ 编辑器的「保存可见」1 个；**反向验证**
    过：把 merge_gui 还原成旧顺序，这 5 个用例会全红
  - mypy 全绿（61 个文件）

- **v5.20.0**（2026-12-04，数据库迁移改成"只提示、专门的工具才迁移"）
  - 用户定：**静默升级风险太大**。原来 `db.Database.__init__` 每次开库都就地
    跑迁移——客户升级程序后一双击，库就被悄悄升级了。现在两件事拆开：
    - 主程序与所有子模块（15 个入口）开库**只检查版本**：旧库抛
      `db_migrate.NeedMigration`，入口打印一句人话（"还是旧结构 v3 → v4、
      **数据没有动**、去哪跑工具"，见 `db_migrate.hint()`）后退出码 1；GUI 弹
      同一个提示。**库文件一个字节都不动**，也不再留备份
    - 真正改结构的**唯一入口**是新工具：`python -m pm_workbench.core.db_migrate status <库>`
      （只读）/ `upgrade <库> [--dry-run] [--yes] [--keep N]`（先备份、失败回滚）
  - `db_migrate.py` 从单文件改成子包 `db_migrate/`（`import db_migrate` 不变），
    新增 `detect_version()` 按结构特征回推版本——`db_v1` 那种"uuid 但没墓碑表"
    的库现在能被准确认成 v1（原来会被当成 v2、跳过建墓碑那一步）
  - `Database(path, *, migrate=False)`：默认不迁移；`migrate=True` 只给迁移工具
    与迁移专项测试用，业务代码里出现它就说明有人在偷偷升级别人的库
  - `setup.sh` / `setup.ps1` 加 `db_migrate` 单字命令；`build_exe.ps1` 加
    `db_migrate.exe`（控制台，共八个 exe）
  - AGENTS ③ 补一条硬规矩：结构升级只有一条路；子包清单加 `db_migrate`
    （守门测试对账）
  - 新增 `tests/test_db_migrate_tool.py` 15 个用例（四类 golden 库的版本识别、
    默认不迁移且 sha 不变、`hint()` 文案、`plan()` 只读、比程序新的库被拒、
    CLI status/upgrade/dry-run/幂等/缺文件）；端到端改成"先提示 → 跑工具 →
    软件读得到"的新流程
  - mypy 全绿（61 个文件）

- **v5.19.0**（2026-12-03，人性化配置：图形编辑器（方案 B）+ 配置模板）
  - 新增 `python -m config_human edit`：四个页签的图形编辑器——基本信息
    （产品名/库名）、字段（label/choices/max_lines）、日历类别（显示名/颜色/
    是否上日历）、开关与界面（图标、启动视图、导入导出格式、每日条数、
    收藏夹、回收站）
  - **只改值**：字段 `name`/`type`、`status` 字段、删字段、日历的 key 与绑定
    字段、`templates`、`display_mainsheet` 顺序一律灰掉，并在 `readonly_reason()`
    里给一句人话理由（改名等于换列，历史数据看不到）
  - **新增字段是唯一放行的结构改动**：纯增量，首次启动自动 `ALTER TABLE` 补列，
    旧数据原样保留
  - 保存三保险：① 改完先跑一遍校验，不合法直接拒绝并列出问题（原文件不动）；
    ② 弹窗逐条列出"旧值 → 新值"，确认才写；③ 写前自动备份
    `fields.json.bak_时间戳`（同一秒多次自动加序号，只保留最近 10 份）
  - 写回保持 `indent=1` 与原键顺序，`_` 注释键原样保留
  - 新增 `python -m config_human init`：生成 `template_fields.json`——一份能直接
    过校验、带 `_` 说明键的最小配置（文本/金额/日期/状态列 + 四个法定日历类别），
    换产品时复制它改字段即可；默认不覆盖已有文件（`--force` 才覆盖）
  - `config_human/README.md` 补四条命令与"能改/不能改"对照表；
    `FIELDS-CONFIG.md` 顶部命令清单同步；方案文档 §6 从"本阶段不做 GUI 编辑器"
    改写成"只做安全子集"并说明绕开了哪两个顾虑
  - 试用反馈修两处（同版追加）：
    - **第四页"模式空了"**：`ui.default_view` 在仓库的 fields.json 里本来就没写，
      编辑器按"配置里没有"渲染成空白下拉。现在缺省项一律按程序内置默认值显示，
      并在旁边标「（配置里没写，默认 aggregate）」；改了才写进配置
    - **字段没法设多行**：字段页加「多行行数（0=单行）」控件，写回时 0 会把这个键
      删掉（回到单行），>0 写 `max_lines`
  - 再追加一条：编辑器顶部加**「生成模板…」按钮**——选个路径就生成
    `template_fields.json`；目标已存在会先问要不要覆盖；生成成功后问"要现在打开
    它继续编辑吗"，点是就切到新模板（标题、字段、日历一并刷新）
  - 新增 21+6 个测试（`edit_core` 15+3 / 界面 6+3 / CLI 4 的 init 与 edit 部分）：
    只改值、结构改动被拒、越界值早退、不合法不落盘、备份与裁剪、
    模板能过校验且能被编辑器打开、界面改值真的进文件、重名新增字段被挡
  - mypy 全绿（60 个文件）；pytest 485 passed / 2 skipped

- **v5.18.0**（2026-12-03，人性化配置 S4：启动路径也用上位置内核）
  - 启动时（`Config.__init__`）读配置改走 `config_human.parse_core`：语法错
    直接给"中文 + 第 N 行第 M 列 + 三行片段 + 怎么改"，语义错每条后面补
    "（第 N 行）"——与 `python -m config_human check` 看到的一致
  - `main.py --check-config` 也改成走 `lint_core.check_text`：同样的中文与行号，
    不再是那句笼统的"不是合法 JSON"
  - **把校验规则抽到 `config_rules.py`**（纯函数、无副作用）：原来规则与
    "import 时实例化 CFG" 绑在同一个模块里，配置一坏 `import config` 就抛
    ValueError——而"配置坏了"恰恰是校验器要诊断的场景。现在 `config.py` 只做
    转发（`config.validate_config_data` 等老引用照旧可用），`config_human`
    直接依赖 `config_rules`，断了这个循环
  - `ConfigSyntaxError` 多暴露 `.zh`（不含片段的中文那一句），供上层组合输出
  - 两个测试按新文案更新（旧断言写的是"不是合法 JSON"与"配置第 N 行"）
  - mypy 全绿（57 个文件）；pytest 460 passed / 2 skipped

- **v5.17.0**（2026-12-03，CLI 中文编码：Windows 的 Git Bash / mintty 不再乱码）
  - 现象：在 Git Bash（mintty）里跑 `python -m config_human check` 等命令，中文
    显示成 `����У��ͨ��`；同样的命令在 PowerShell / conhost 里正常
  - 原因：Windows 上 Python 默认按**本地代码页**（中文系统 = GBK）往 stdout 写
    字节；真实控制台里 Python 走宽字符 API 没问题，而 mintty 这类 pty 按 UTF-8
    解释字节，于是中文成乱码
  - 新增 `console_io.py`：`needs_utf8()` / `enable_utf8()`。判定：Windows 且当前
    编码不是 UTF-8，且**在 Git Bash / MSYS 上下文里**（`MSYSTEM` / `MINGW_PREFIX` /
    `MINTTY_SHORTCUT` / `TERM=xterm`）——注意那里的**管道也是 UTF-8**，所以被外层
    程序捕获（`isatty=False`）时同样要切，否则读侧按 UTF-8 解码就是乱码
    （第一版只在 tty 时切，用户实测仍乱码，据此放宽）
  - 真实控制台（conhost / Windows Terminal）与纯 Windows 管道保持原样：它们的
    编码本来就是 utf-8 或本地代码页，改了反而乱
  - 顺带修 `show_icon` 的品牌字符画：PowerShell 往管道里按本地代码页写，直接继承
    stdio 会乱码；现在改成**由 Python 转一次再写出**（先按 UTF-8、再按本地代码页
    解码），Git Bash 下也正常
  - 11 个命令行入口的 `main()` 开头统一调用：`main.py` + `workbench_ui` /
    `db_analysis` / `db_copy` / `db_append` / `db_assign` / `db_split` /
    `db_recycled` / `db_merge` / `weekreport_clean` / `config_human`
  - 判定函数做成可传参（stream / env / osname），测试直接递假对象——不去 patch
    全局 `sys.stdout`（pytest 的 capture 会把它抢回去）
  - 新增 10 个测试：mintty 中文系统要切、`TERM=xterm` 也要切、已是 utf-8 不切、
    Git Bash 里的管道也要切、纯 Windows 管道不切、无终端环境变量不切、非 Windows
    不切、两个流都切成 utf-8+replace、不需要时不动、**11 个入口都调了**
    （守门：以后加子包忘了调会红）
  - 测试侧：所有抓子进程输出的地方统一 `env=sub_env()`（子进程 `PYTHONIOENCODING`
    钉成 utf-8）+ 父进程按 utf-8 解码，两端各按各的来必然乱码或解码报错
  - mypy 全绿（56 个文件）

- **v5.16.0**（2026-12-03，人性化配置 S3：check / explain 两条命令）
  - 新增 `config_human/__main__.py`：
    - `check [--path 文件]`：默认校验程序目录下的 `fields.json`（源码运行 =
      仓库根，冻结后 = exe 目录），报错带行号 + 片段 + 建议
    - `check --db 库`：**库列兼容性预检**——`fields.json` 的字段与库里
      `snapshots` 表的列对一遍，提示"缺 N 列，下次启动自动补"与"多出 N 列，
      配置里已删但 SQLite 不支持删列"。**只读**：以 `mode=ro` 打开，不建库、
      不迁移、不改文件（有测试断言库文件 mtime 不变）
    - `explain <键>`：字段显示 label / type / choices / default 等；顶层键显示
      当前值；支持 `ui.io` 这种点路径；找不到时列出可查的字段名与顶层键
    - 坏配置下 `explain` 会先提示"先跑 check 修好"，不吐 traceback
  - `lint_core` 的规则 import 改成**延迟导入**：配置文件坏了的时候 import
    `config` 本身就会抛 ValueError，而"配置坏了"恰恰是 check 要诊断的场景
  - 新增 `config_human/README.md`（两道命令、输出样例、库列预检口径、
    "为什么不是 JSONC"）；`FIELDS-CONFIG.md` 顶部加这两条命令与期望输出
  - 新增 14 个测试（`tests/test_config_human_cli.py`）
  - mypy 全绿（55 个文件）

- **v5.15.0**（2026-12-03，人性化配置 S2：校验报错带行号）
  - `config.py` 的校验规则**一条没重写**，只把内部结构从 `list[str]` 升级成
    `validate_config_issues()` 的结构化清单（`path` / `message` / `hint`）；
    `validate_config_data()` 变成取 message 的薄封装，启动路径的文案与行为不变
    （`test_config` 47 个用例原样通过）
  - 每条错误都带上了**键路径**（`fields[3].type`、`calendar_dates[0].field`…），
    供"错在第几行"定位；段级错误（缺 `status_closed`、根节点不是对象）没有行号，
    渲染成「（整个文件层面）」
  - 新增 `config_human/lint_core.py`：
    - `check_text()` / `check_file()`：先解语法（语法错也带行号），再跑规则，
      最后把每条问题补上行号
    - `format_issue()`：`第 N 行：<消息> / ↑ <怎么改> / >> 那一行的原文`
    - `render_report()`：一次性渲染全部问题（S3 的 CLI 直接用它）
  - 每个问题都带一句**修复建议**（如"字段名必须唯一；改名，或删掉多余的那一项"）
  - 新增 9 个测试：正常配置通过、重复字段指到第二条 name、type 非法指到 type 行、
    日期类别绑错指到 field 行、缺段无行号、语法错带行号、片段与建议都渲染、
    lint 消息与 `validate_config_data` 逐字一致、仓库 fields.json 零问题
  - mypy 全绿（54 个文件）

- **v5.14.0**（2026-12-03，人性化配置 S1：位置扫描 + 语法错中文翻译）
  - 用户拍板：**格式维持纯 JSON + `_` 键注释**（原话"JSONC 完全是画蛇添足"），
    自写解析器不做、尾逗号不容忍；本阶段只解决"改错了知道错在第几行、怎么改"
  - 新增子包 `config_human/`，S1 落地 `parse_core.py`：
    - `scan_positions()`：在 `json.loads` 之后跑一遍轻量扫描，记下每个键的行号，
      路径形如 `fields[3].type`、`ui.io.import_format`；转义键名会还原
      （`"a\"b"` → `a"b`），保证与 `data` 里的键对得上
    - `load_text()` / `load_file()`：语法错抛 `ConfigSyntaxError`，消息是
      **中文 + 行号 + 三行上下文片段 + 怎么改**；覆盖尾逗号、缺逗号、少冒号、
      字符串跨行、多一个 JSON、中文标点六类（含 Python 3.12+ 的新措辞）
    - `describe_error()`：没收录的 json 措辞也中文打头，英文原文放括号里供人搜
    - `line_of(pos, 路径)`：查某个键在第几行，找不到返回 None
  - 解析结果与 `json.loads` 完全一致（扫描器不碰取值语义）；`fields.json` 与
    `example/*.json` 全部键路径的行号都被"取那行看是否含该键"断言过
  - 新增 17 个测试（`tests/test_config_human_parse.py`）
  - 方案文档按拍板结果改写：§3 变拍板表、§4.2 改"json.loads + 位置扫描器"、
    §5 实施表重排（S5 `--annotate` 砍掉）
  - mypy 全绿（53 个文件）

- **v5.13.0**（2026-12-03，三方合并 S6：收尾）
  - 项目详情的时间线给**合并快照**加 `【合并】` 前缀：它有两个父，是合并产生的，
    不这么标用户会以为是自己的记录。数据侧新增 `db.merge_snapshot_ids(project_id)`
    （父指针多于一个的快照 id 集合），一次查询搞定，不逐行查
  - 方案实施表 S6 标成完成；CLI 各子命令的 `--help` 与 `db_merge/README.md`
    逐条对照过（`--all` 只同意非字段冲突、`--take-*`/`--set` 的说明都在）
  - **收藏夹与回收站在合并里的三个洞**（用户提问后实测发现）：
    ① `_overwrite_history` 删项目行会 `ON DELETE CASCADE` 掉该项目的
    `collection_items`，旧覆盖路径会把目标库的收藏**静默清空**；现在先存后补
    ② 批准"source 删了"复活项目时，回收站里的收藏索引被一起删掉、没搬回主表，
    用户标的重点凭空消失；现在复活时搬回 `collection_items`
    ③ 批准"target 删了"后，两边回收站里的副本不一致（source 后来记的跟进只在
    它自己的回收站里），在哪台机器上清空回收站都可能永久丢数据；现在两边的
    `recycled_snapshots` 并成一份（收藏索引**不并**：`collection_id` 是每台
    机器自己的，跨库搬会串）
  - 收藏夹的口径写进文档：它是**本机状态**（这台机器上标了重点），合并时
    不跨库搬；库内被删/复活/覆盖时必须保住
  - 新增 4 个测试：合并快照标记、回收站副本并齐、复活保住本机收藏、
    旧覆盖路径保住目标库收藏
  - 至此三方合并 S1~S6 全部落地：父指针表 → 判定内核 → 计划层 → 执行层 →
    CLI/GUI → 时间线标记
  - mypy 全绿

- **v5.12.0**（2026-12-03，三方合并 S5：CLI / GUI 切到 FORMAT=2）
  - `plan` 改用 `build_plan_3way`；`apply` 按计划格式分派到 `apply_plan_3way`；
    旧的 `FORMAT=1` 计划仍可审可执行（不会把已有的计划文件作废）
  - `approve` 支持组合参数：`--only` / `--skip`（删除、不相干）、
    `--take-target` / `--take-source`（字段冲突取边）、`--set ID=值`（手填第三值，
    按字段类型转换并当场校验）
  - **`--all` 只同意删除/不相干这类，不替人决定字段值**——字段冲突必须逐条裁决；
    参数用错类型（拿 `--only` 点字段冲突、拿 `--take-target` 点自动动作）直接报错
  - CLI 的红字规则重写：不再说"会丢失历史"，改成"快进 / 合并快照 / 回写同步，
    历史不会丢"；`plan` 结束会打印还有几条待裁决、下一步该跑什么
  - GUI 重做：表格分「自动执行 / 需裁决」（自动行灰、冲突行红），按钮有
    同意选中 / 跳过选中 / 取 target / 取 source / 手填…/ 同意全部删除冲突；
    执行前三道闸（勾"我已理解"、冲突全裁决、二次确认），每次裁决立即写回 plan.json
  - `db_merge/README.md` 全面改写（规则、命令、动作表、安全设计）
  - 新增 7 个测试（`tests/test_merge_approve_v2.py`）：`--all` 不动字段冲突、
    取两边、手填值转换与非法值、id 不存在、类型用错、`--all` 与其它参数互斥、
    删除冲突的同意与跳过
  - 端到端手工验证：真库分叉 + 删除冲突，CLI 走完 plan→approve→apply，
    两边快照集合 / current / 父指针 / 墓碑四项全等，手填 135 正确落库
  - mypy 全绿

- **v5.11.0**（2026-12-03，三方合并 S4：执行层）
  - `merge_core` 新增 `apply_plan_3way()` + `_check_plan_3way()`：S3 产出的
    计划现在能真正执行。旧的 `apply_plan()`（覆盖式）保留，CLI/GUI 还没切
  - 前置校验：格式、动作指纹、两个库的状态指纹，以及**所有冲突已裁决**
    （字段冲突看 `resolution`，其余看 `approve`）；手填值先过
    `db.validate_field_input`，非法值在动库之前就拒
  - 五类动作怎么执行：
    - `import_project` / `import_to_source`：搬项目行 + 整段快照
    - `fast_forward_source` / `fast_forward_target`：搬快照并把 current 前移，
      **不产生合并快照**
    - `merge_project`：先把 source 的新历史搬进 target（第二父要查得到），
      按 base/target/source 三方结果 + 人工裁决算字段值，写一条**两个父**的
      合并快照（`changed_by="合并"`，摘要自动写"取 target N 个字段 / 取 source
      M / 人工裁决 K"），再把 target 的历史回写同步到 source
    - `deletion_conflict`：同意 = 按方向执行（删掉 source 里那份 / 用 target
      复活），不同意 = 跳过不动
    - `unrelated_project`：字段以 target 为准，source 历史留作第二父
  - **强性质（方案 §10.1）逐条被测试断言**：两边该项目的快照集合相同、
    `current_id` 相同、每个快照的父指针列表相同、墓碑一致、第二父那条线走得通
  - 修一处执行器的判定错误：字段冲突没有 `approve` 字段，原来会被当成"未批准"
    直接跳过，等于裁决了也不落值；现在按 `resolution` 判是否已裁决
  - 新增 14 个测试（`tests/test_merge_apply_v2.py`）：两个方向的快进、合并快照
    的两个父与字段取值、冲突取 source / 手填值（含类型转换与非法值拒绝）、
    未裁决与指纹不符与库已变动三种拒绝、两个方向的删除裁决、双向并入、备份落盘
  - mypy 全绿

- **v5.10.0**（2026-12-03，三方合并 S3：计划层）
  - `merge_core` 新增 `build_plan_3way()`（`FORMAT=2`），用 S2 的判定内核产出
    三方合并计划；旧的 `build_plan()`（`FORMAT=1` 覆盖式）原样保留，CLI/GUI
    还没切过来——**本版零行为改动**
  - 动作分两类：**自动**（`import_project` / `import_to_source` /
    `fast_forward_source` / `fast_forward_target` / `merge_project`）与
    **需裁决**（`deletion_conflict` / `field_conflict` / `unrelated_project`）
  - `field_conflict` 带 `base / target / source` 三列值与 `resolution`
    （`null` = 未裁决；`"target"` / `"source"` / 手填字面值），并用 `of` 指向
    它所属的 `merge_project`
  - `actions_fingerprint` 把 `resolution` 与 `approve` 一起排除：裁决结果不该
    让计划失效，改动作内容才该
  - md 重写：摘要 + **自动执行**表 + **需要你裁决**表 + 字段冲突三列表 +
    三种裁决命令（`--take-target` / `--take-source` / `--set`）
  - 修一个会丢数据的分类错误：删除后项目行已不在 `projects` 里，原判据用了
    "两边都有这个项目"，导致"target 删过、source 还活着"掉进 `import_project`，
    会把已删除的项目偷偷搬回 target。现在只看墓碑 + 另一侧是否还有
  - 新增 9 个测试（`tests/test_merge_plan_v2.py`）：动作分类、同项目无动作、
    两个方向的删除冲突、字段冲突三列值、合并动作带入的历史条数、
    指纹忽略裁决、md 三列表、写盘读回
  - mypy 全绿

- **v5.9.0**（2026-12-03，三方合并 S2：判定内核）
  - 新增 `db_merge/judge_core.py`：**纯函数**，只读库不算钱，不碰 GUI/CLI
  - `classify()` 六种判定：`same` / `ff_to_source` / `ff_to_target` / `diverged` /
    `unrelated` / 两边缺项目；快进与分叉靠 `parent_id` 算，**不认时间戳**
    （"谁更晚"不等于"谁更新过"）
  - `ancestors()` 沿父指针 BFS，**合并快照的两个父都会走到**（为 S4 的多父铺路）
  - `common_ancestor()` = 两条链上最近的共同快照（BFS 由近到远取第一个命中）
  - `effective_values()`：每个字段沿链找**最近一次非 NULL**。历史快照允许部分
    字段为 NULL（"没传"不等于"改成空"），不先求有效值会把没动过的字段误判成冲突
    ——原型阶段真踩过这个坑
  - `three_way()` 四类决策：`same` / `take_target` / `take_source` / `conflict`；
    比较一律走 `db._cmp_value`（空串与 NULL 同义，**0 是合法值**，实测过
    100→0 必须判成"改过"）
  - `judge_project()` 把上面拼成一个项目的完整判定（关系 + base + 逐字段决策）
  - 新增 10 个测试（`tests/test_merge_judge.py`）：五类关系、缺项目、共同祖先、
    部分快照 NULL 的有效值、四类字段决策、0 与空串语义、分叉项目的完整判定
  - 纯地基：还没有任何 CLI/GUI 用到它，行为零变化
  - mypy 全绿（51 个文件）

- **v5.8.0**（2026-12-03，三方合并 S1：`snapshot_parents` 全量父指针表）
  - 按方案 [docs/merge-3way-plan.md](docs/merge-3way-plan.md) 的 S1 落地：合并快照
    需要两个父（第一父 = target 原 HEAD，第二父 = source 原 HEAD），单列装不下
  - 新增 `snapshot_parents(snapshot_id, parent_id, seq)`，主键 `(snapshot_id, seq)`；
    **`seq=0` 与 `snapshots.parent_id` 同值（冗余）**，所以链遍历继续读 `parent_id`
    列，`snapshot_ancestors()` 一行没改
  - 读接口 `db.parents_of(sid)`（按 seq 排，根为空列表）
  - 写入：所有单父路径（新建 / 跟进 / 复制 / 追加 / 回收站恢复 / 跨库合并）统一走
    `db.record_parents()`；删快照前走 `db.forget_parents()` 清索引（回收站里的快照
    不留索引，恢复时按 `recycled_snapshots.parent_id` 重建）
  - 迁移 **v4**：建表 + 把现有 `parent_id` 抄成 `seq=0`；`.dump` 丢版本号的库现在
    要同时看 `parent_id` 与 `snapshot_parents` 在不在，缺哪个从哪一版起跑
  - golden 夹具加 `db_v3.db`（v5.7.0 结构：有 `parent_id`、无该表），参数化升级用例
    自动带上
  - 新增 5 个测试：表与 `parent_id` 同值、回收+恢复后重建、物理删除不留孤儿、
    复制/追加都记父、迁移 v4 回填
  - mypy 全绿

- **v5.7.0**（2026-12-03，快照父指针 parent_id）
  - 用户定：每条快照（首条除外）记下它的父快照，为后续的合并历史、跨库
    时间线、两版 diff、分叉可视化留地基
  - `snapshots` / `recycled_snapshots` 各加一列 `parent_id TEXT`
    （NULL = 首条快照），新建索引 `idx_snap_parent(project_id, parent_id)`
  - **根用 NULL 表示**（用户定）：不引入 `ROOT` 之类哨兵字符串——与 git 的
    根提交同构（git 那边是干脆不写 `parent` 行，这边是不存值），一列只有
    "id 或没有"一种含义，`WHERE parent_id IS NULL` 即可找根；将来要给人看
    "根"这层皮，放在展示层渲染成 `ROOT`。口径与三条推论写进
    `docs/tasks/task_data_model.md`
  - 写入时父 = **当时的 `projects.current_id`**，不是"按时间排序的前一条"
    ——真正回答"这条是谁生出来的"
  - **父指针不进内容哈希**：进了会让所有历史快照 id 全变，跨库复制与去重
    全乱；它是结构信息，不是内容（`test_parent_is_not_part_of_fingerprint` 守）
  - 跨库四条路径都要重挂父：`db_copy` / `db_append`（新项目新 id，按复制
    顺序串链）、`db_recycled` 恢复（走 old→new 映射，映射不到就落 NULL，
    不猜）、`db_merge`（同 id 原样复制；`append_latest_snapshot` 时若父只在
    source 里，挂到 target 当前状态上，链不许指空）
  - 新增读 API：`get_snapshot(sid)`、`snapshot_ancestors(sid)`（沿 parent
    回溯到首条，自带环保护）
  - 迁移 **v3**：加列 + 按 `(snapshot_at, rowid)` 把历史串成一条链（老库没有
    真实的父子信息，只能按时间序重建；同一秒多条时靠 rowid 保插入序）
  - 顺带修一个隐患：`.dump` 恢复丢 `user_version` 的库，原来只凭"是 uuid
    主键"就直接盖章到最新版——现在要看全结构（有没有 `parent_id`），缺列
    就退到 v2 起跑增量步骤，否则会盖出"版本是新的、列是旧的"的僵库
  - **修一个会挡住老客户的迁移失败**（本轮实测发现）：整数主键（v5.1.x 及
    更早）且**回收站或收藏夹里有数据**的库，v1 迁移直接失败——
    `no such table: recycled_projects` / `collections`。原因：这两组表由
    `_ensure_recycled_tables` / `_ensure_fav_tables` 按配置创建，不在主
    schema 里，而 v1 步骤是"先改名旧表、只建主 schema、马上去回填"。
    现在 ctx 多传 `recycled_schema` / `fav_schema`，旧表存在就先建新表再
    回填；失败时引擎本来就回滚并留备份，所以**不会损坏数据**，但这个库在
    修好前根本打不开。新增回归测试（旧库 + 回收站 2 条快照 + 收藏夹 1 项）
  - 新增 9 个测试（`tests/test_snapshot_parent.py`）；`test_db_migrate.py`
    里两个写死 v2 的断言改成 `CURRENT_VERSION`，`.dump` 用例拆成"缺列要迁移"
    与"结构已最新直接盖章"两条
  - **修合并的一个空操作**（用户点名要修）：`source_deleted` 冲突的说明写着
    "批准 = 覆盖（撤销 source 的删除）"，但 `apply` 里只有 `target_deleted`
    的分支，`build_plan` 又在 `source_deleted` 处 `continue` 掉了
    `overwrite_source_history`——结果**批准等于什么都没做**，source 里项目
    还是删着的、墓碑还在。现在批准会真正复活：清墓碑 → 清回收站里的副本
    （开回收站时删除是"搬进回收站"，不清会同时活在两张表里）→ 用 target 的
    历史重写项目行与整段快照（id 与 parent 链原样保留）。不批准仍然是跳过。
    新增 3 个测试：回收站关时复活、回收站开时不留重复副本、不批准时原样不动
  - mypy 全绿

- **v5.6.0**（2026-12-03，全量注释排查）
  - **排查口径**（用户定）：只留三类——文件头四段、class 上方、必要的
    "解释功能 / 输入输出 / 坑 / 版本决策"行内注释；复述代码或函数名的删掉；
    拿不准的一律保留。`# ---------- 段标题 ----------` 导航线与 `scripts/`
    `tests/` 的 docstring 保留
  - 删除 7 行纯复述注释：`main.py`（值清单 / 全选按钮行）、
    `calendar_gui.py`（星期表头）、`reader.py`（屏幕居中）、
    `db_append/append_gui.py`（目标库 / 源库列表 / 日志）——正下方就是
    对应的控件构建或 Label 文本
  - 删除 78 处**失效的 `# noqa`**（源码 65 + `tests/` 8 + `scripts/` 5）：项目
    从没有 flake8 / ruff 配置，也没有 lint CI，这些抑制标注永远不会被读到
  - 新增守门测试 `test_no_lint_suppressions_in_source`（含 `tests/` 与
    `scripts/`，比 docstring 那条更严），防止 `# noqa` 长回来；
    `# type: ignore` 不受影响（mypy 会读，`warn_unused_ignores` 会核对）
  - 其余 400+ 条注释逐条过完，全部保留：`config.py` 的 95 条是字段语义、
    `db.py` 的 `v1.5.5 起停用（保留代码仅供考古）` 一段是历史决策记录、
    `main.py` 的 126 条是 pack 顺序 / IME / 横幅钉位等坑与用户决策
  - `docs/tasks/task_docs.md` 补两条口径（禁 `# noqa`、段标题线保留），
    `AGENTS.md` ①-10 同步；顺带修掉该文件里重复的步骤编号
  - 无行为改动：mypy 全绿，342 测试通过 / 2 skipped

- **v5.5.0**（2026-12-03，阶段二第 3 步：跨库合并 db_merge）
  - 新增独立子模块 `db_merge/`（`merge_core` 纯逻辑 / `merge_gui` 界面 /
    `__main__` 命令行 / README），形态与 `db_copy` 等一致
  - **两阶段**：`plan` 只读比对两个库并产出 `<target>.merge_plan_<时间>.json`
    + **同名 `.md`**（人和机器都能审批）；`apply` 校验后执行
  - 合并规则（用户定）：**target 权威** —— source 最新快照若更新则先写入
    target 一条，随后 target 的整段历史覆盖 source；**source 独有的历史会丢弃、
    source 里的删除会撤销**，因此 CLI 每次运行与 GUI 界面都醒目标注
    "forking 可以合并，但会丢失历史，谨慎使用"
  - **删除一律视为冲突**：`deletion_conflict` 动作，`approve` 必须人工裁决
    （`target_deleted` 批准=删掉 source 里该项目；`source_deleted` 批准=覆盖
    即撤销删除、不批准=跳过）
  - 安全：plan 不写库；apply 前校验动作指纹 + 两个库的状态指纹（生成计划后库
    有变动即拒绝）、拒绝未审动作；执行前强制备份 target 与 source；两边
    `fields` 数据定义段（name+type 集合）不一致直接拒绝
  - 审批三种方式等价（都写同一份 JSON）：改 `approve` 字段 / `approve` 命令 /
    GUI 勾选；默认全部未审
  - 新增 7 个测试：plan 只读且产出 md、动作清单构成、删除列为冲突、
    未审批拒绝执行、库变动拒绝执行、覆盖后 source 历史变化、fields 指纹
  - setup.ps1 / setup.sh 的 shim 名单加入 db_merge；fields.json 的
    `ui.db_merge` 字体/窗口配置
  - 清理：本版新写的 54 个函数又带了 docstring，按 ①-6 全部去掉（文件头与
    class 注释保留）；新增 `tests/test_code_style.py` 守门，防止再犯
  - 342 测试通过 / 2 skipped，mypy 全绿

- **v5.4.0**（2026-12-03，阶段二第 3 步 S1：删除墓碑）
  - 新增 `deletions` 表（`project_id` 主键 + `deleted_at` / `deleted_by` /
    `reason`），与回收站开关无关、数据库初始化即建
  - `delete_project` 无论走回收站还是物理删除都写墓碑；`purge`/`empty`
    **不清墓碑**（否则跨库合并会把删掉的项目复活）；`restore` 撤销删除时清墓碑
  - 迁移 v2：建墓碑表，并把 `recycled_projects` 里的历史删除回填成墓碑
  - 新增 4 个测试：删除写墓碑（回收站开/关两条路径）、purge 后墓碑仍在、
    restore 清墓碑、从 golden v1 库升到 v2 且墓碑回填
  - 333 测试通过 / 2 skipped，mypy 全绿

- **v5.3.0**（2026-12-03，阶段二第 2 步：数据库版本迁移引擎）
  - 新增 `db_migrate.py`（纯引擎，不 import db）：版本存 `PRAGMA
    user_version`，`CURRENT_VERSION = 1`，阶梯迁移每步一个函数
  - 迁移前自动备份（WAL 先 `checkpoint(TRUNCATE)` 再 copy2，校验大小）；
    整段包在一个事务里，任一步失败 rollback + stderr 留痕（带版本号与
    备份路径）+ 抛 `MigrationError`；库版本比程序新直接拒绝启动
  - 第一个迁移步骤：**整数主键 -> uuid**。旧表改名 -> 按新 schema 建表
    -> 逐行复制换 id -> 修正 `current_id` 与收藏夹索引 -> 删旧表；回收站
    三表一并搬；快照 id 按新项目 id 重算内容哈希
  - `Database.__init__` 顺序改为「迁移 -> 建表 -> 盖章 -> 补列 -> 收藏夹/
    回收站表」，旧库打开即就地升级（取代 v5.2.0 的"只读打开"过渡）
  - 启动路径兜底：`workbench_ui` 转 `BenchError`；GUI 弹窗后 `SystemExit(1)`；
    五个 `db_*` 命令行入口捕获 `MigrationError` 后打中文原因、退出码 1
  - 新增 `tests/test_db_migrate.py` 3 个端到端用例：真开库 + 跑软件读数据
    （`workbench_ui list`、`db_analysis pie`）、迁移后 2 项目 3 快照一条不丢、
    id 全 uuid、`current_id` 重指向、留备份且二次打开不重复备份；注入失败
    步骤验证回滚（数据与 `user_version` 都回到迁移前）
  - 325 测试通过 / 2 skipped，mypy 全绿

- **v5.2.0**（2026-12-03，阶段二第 1 步：主键改 UUID）
  - 项目 ID = 随机 `uuid4().hex`；快照 ID = 内容寻址
    `sha256(project_id + snapshot_at(微秒) + 按字段名排序的 name=typed_repr)[:32]`，
    `project_id` 拌进哈希让 id 保持全局唯一（方案 B，主键形状不变）
  - `_typed_repr` 带类型标签，空串 / 零值 / None 三者不混（v3.13.0 红线落到哈希上）
  - 写入时算出同 ID 即报"这条跟进与已有快照完全相同"，不静默写第二条
  - 三组表 id 改 TEXT；列表排序改 `created_at DESC, title`（id 不再有序）
  - 回收站恢复按方案 a：原 id 被占则重编新 uuid，调用方打印"由 X 改为 Y"
  - 新增可用性：GUI 只显示 id 前 8 位；CLI 支持用前 8 位定位项目/快照
    （`resolve_project_id`，命中多个列候选不猜）
  - 顺带修：`main._selected_id` 对 uuid 做 int()（点列表即崩）、
    `cmd_show --hist` 用 %d 格式化 uuid（TypeError）、
    `db_recycled --restore` 在主表里找回收项目、`snapshot_fingerprint`
    分隔符被转义吃掉 + project_id 未转 str
  - 321 测试通过 / 2 skipped，mypy 全绿

- **v5.1.2**（2026-12-03，阶段一 3.6：timeline 命名口径统一）
  - 仓库里已没有甘特图代码（timeline 就是本项目自己的模块），残留的只是
    三处"不叫甘特图"的否定式说明。按"模块就叫 timeline"统一成正面的
    模块定义，同时保留原来的语义边界：画离散时间点 + 类别，不画持续
    时间条 / 完成百分比 / 依赖关系，不做进度评估
  - `db_analysis/algo_timeline.py` 文件头、`db_analysis/README.md` 的
    timeline 一节、`db_analysis/__main__.py` 的 `--help` 文案三处改写
  - 验收：`grep -rniI "gantt\|甘特"`（排除 CHANGELOG 历史条目）零命中
  - 312 测试通过 / 2 skipped，mypy 全绿（代码零逻辑改动）

- **v5.1.1**（2026-12-03，阶段一 3.4：README 双远程描述对齐实际）
  - README 原来把 Gitee 与 GitHub 写成并列关系（"Gitee 或 GitHub"），实际是
    **主库 + 镜像**：Gitee 收 PR/issue，GitHub 只同步 `main` 与 tag
  - 改法：安装提示里标明"主库 Gitee / GitHub 镜像"；仓库地址块拆成主库与
    镜像两行并写明义务；文末"Gitee/GitHub 双远程仓库同步"改成一句话事实
  - 纯文档改动，代码与测试零变化

- **v5.1.0**（2026-12-03，阶段一 3.3：导入导出类型与值检查加固）
  - **值域校验**：`db.validate_field_input` 现在校验 choice / status 取值
    （此前"始终合法"，脏值直接写库）。越界时报错并列出合法取值；空值仍
    表示"未填"，一律放行
  - **数值越界**：int/float 支持 fields.json 可选 `min` / `max`，越界报
    "不能小于/大于 N"。不配就不设边界——不凭空发明业务范围
  - **导入坏行不中断整批**：`importer.import_file` 逐行走
    `validate_snapshot_fields`，有问题就记下"行号 + 原因"并跳过，其余行
    照常入库；返回值增加第四个元素 `bad_rows`。CLI 打印逐行原因、GUI 在
    完成提示里列出前 10 行
  - **解析失败不再静默变空**：`_cell_to_field` 对认不出的数字/日期保留
    原值，交给校验层出"必须是整数 / 必须是有效日期"，不再悄悄写成空
  - **补默认值改显式判空**：`if fields.get(f) in (None, "")` 取代
    `if f_val and not fields.get(f)`——0 值与默认值 0 都不再被吞
  - 新增 6 个回归用例：值域（choice/status）、数值 min/max、多字段错误
    一次列全、脏数据三行全跳过且行号正确、0 值不被默认值覆盖、状态越界
    跳过
  - 312 测试通过 / 2 skipped，mypy 全绿

- **v5.0.1**（2026-12-03，阶段一 3.2：exporter 导出语义对齐零值红线）
  - `exporter._fill` 去 truthiness：`CFG.field_defaults.get(field) or None`
    会把默认值 0 / 0.0 一起吞成空（金额、概率、数量为 0 都是合法数据）。
    改成显式判空串与 None，默认值原样返回（`field_defaults` 构造时已剔除
    空值，不需要再兜一层）
  - 补 4 个回归用例：`_fill` 对 0 / "0" / 空串 / 无默认 / 默认值为 0 的
    行为；端到端 xlsx 里 amount=0、qty=0 必须落 0；周报格子同样不吃 0
  - 审计其余落格路径：`_weekly_cell` / `_weekly_plan_cell` /
    `export_weekly_csv` 用的都是 `not in (None, "")` 或 `is None`，
    本来就正确，未改
  - 306 测试通过 / 2 skipped，mypy 全绿

- **v5.0.0**（2026-12-03，弃用 Sphinx 与函数 docstring，注释改三层）
  - 工程结构变更（按规则动第一位）：删除 Sphinx 文档子系统——
    `docs/*.rst`（20 页）、`docs/conf.py`、`scripts/build_docs.ps1`、
    `scripts/check_docs.py`、`pyproject.toml` 的 `docs` 依赖组；
    `docs/build/` 从 `.gitignore` 移除。`docs/` 只保留 `docs/tasks/`
    （任务文档不是 API 文档）
  - 注释约定改为三层：**文件级**（职责 / 对外入口 / 上下游依赖 /
    约束）、**class 级**（用途 / 构造 / 方法分组概览 / 典型用法）、
    函数级**不写 docstring**，只在有坑、有用户决策、有历史 BUG 时写
    行内 `#`；`scripts/` 与 `tests/` 例外，docstring 保留（人机接口、
    用例意图）
  - 门禁只保留 `uv run python -m pytest tests/ -q`（`check_docs` 随
    Sphinx 一起退役）
  - 版本同步从三处减到两处：`README.md` 标题 + `pyproject.toml` 的
    `version`（`uv.lock` 由 `uv lock` 同步）
  - 本版先落地文档子系统删除与约定改写；源文件函数 docstring 清理、
    文件级与 class 级注释补齐在紧随其后的提交里完成
  - 302 测试通过 / 2 skipped

- **v4.0.1**（2026-12-03，timeline 测试去掉日期炸弹 + 测试沙箱不再拷 .venv）
  - 5 个 timeline 用例把 rolling 窗口月份、日差符号、四章归属写死在
    2026-11：跑到 12 月就全红（`26-05` 已滑出窗口、"下一个跟进"过期
    使日差变负、"待跟进"掉进"逾期"）。改成相对今天构造数据 + 从
    `window_months` 取列标签；另修 3 个同类隐患（`line_partial` 的
    `26-11`、year 模式写死的 `26-01` / `26-12`）。任意日期运行均绿
  - `tests/test_workbench_ui.copy_pkg` 排除 `.git` / `.venv` / `.tmp` /
    `.pytest_cache`：uv 迁移后 `.venv` 就在仓库根，逐个用例整目录拷贝
    把门禁拖到分钟级并在 teardown 卡死。修正后 timeline 全组从 7 分钟+
    降到 41 秒
  - 302 测试通过 / 2 skipped（原 297/2 + 5 个修复用例），check_docs 全绿

- **v4.0.0**（2026-12-03，包管理/环境管理迁移到 uv）
  - 工程结构变更（按版本规则动第一位）：新增 `pyproject.toml` +
    `uv.lock`，依赖声明、依赖分组（`dev` / `docs` / `exe`）、可选
    extra（`plot`）集中到一处；`uv sync` 建仓库根 `.venv`，
    `uv run python ...` 跑一切入口
  - 删除 `requirements.txt` / `requirements-docs.txt`；README、AGENTS、
    tests/README、docs/conf.py、scripts/build_docs.ps1、build_exe.ps1
    与各子包 README 的安装/运行说明同步改写
  - `[tool.uv] package = false`：项目仍不是可安装包，平铺模块的
    `from config import CFG` import 语义不变
  - 依赖补 Python 版本/platform marker：`windows-toasts` 仅在
    win32 且 Python>=3.9 安装、`matplotlib`（plot extra）仅在
    Python>=3.9 安装——`uv lock` 做全版本区间解析，3.8 分支必须可解
  - 新增 `.python-version`（钉 3.14），避免 uv 抓到 README 明确不
    支持的 3.15
  - `build_docs.ps1` 不再单独建 `.docs-venv`，改用 `.venv` +
    `uv sync --group docs`；`build_exe.ps1` 改用
    `uv run --group exe pyinstaller`
  - 顺手补 `.gitignore` 漏掉的 `db_analysis/chi2/`（v3.17.0 起的
    卡方输出目录）与 `.venv/`
  - 新增 `AGENTS.md`：AI 编码代理的最小约束集，只放六类内容
    （① 每轮准则 / ② 危险动作 / ③ 项目框架 / ④ 任务索引 /
    ⑤ 环境与部署 / ⑥ 本文件维护）；其余细节全部下沉 `docs/tasks/`
    （`task_data_model` / `task_fields_config` / `task_cli` /
    `task_testing` / `task_docs` / `task_release` / `task_pitfalls`）
  - 明确产品定位：**交付目标是客户能独立使用的桌面软件**，挂到
    agent 或 AI 对话里是可选添头——改动不得只对 agent 友好而让
    没有 AI 的客户装不上、排不了障
  - 新增两条红线：①-11 **只读写仓库目录内的文件**（临时文件 / 日志 /
    草稿一律放仓库根 `.tmp/`，已 gitignore）；②**提交 >1 MiB 的文件前
    必须停下交用户审核**，不得直接 commit、更不得 push
  - 配套 `scripts/check_big_files.py`：默认查暂存区、`--all` 查已跟踪
    文件、`--limit` 改阈值，超限退出码 1（让红线可核对而不是靠记性）
  - 297 测试通过 / 2 skipped（与迁移前同一基线），check_docs 全绿

- **v3.17.2**（2026-11-23，校验顺序修正）
  - 日期区间校验顺序修正（v3.17.1 用户指正）：先查 --date-field
    类型 → 再各自日期合法性 → 最后才比区间方向。此前「晚于」
    比较放在最前，`--date-field` 配了非 date 字段、或日期本身
    不存在（如 2026-13-01，normalize_date 只做正则不查日历）
    都会被误报成「--from 晚于 --to」
  - `_norm_date` 补上日历合法性检查（按 normalize_date 的既有
    约定用 date.fromisoformat 兜底）：假日期不再混进 SQL 变成
    静默空结果，统一报「不是有效日期」
  - 方向比较移出 _window（pie / chi2 共用小函数
    _check_window_order，仅在两端都过合法性校验后调用）；
    303 测试通过，check_docs 全绿

- **v3.17.1**（2026-11-23，chi2 输入检查与报错加固）
  - `--row` 与 `--col` 同字段直接拒绝：对角列联表必然呈现假「完全
    相关」（卡方 = N、Cramér's V = 1），此前照出结果，严重误导
  - `chi2.fields` 白名单里的数值型字段（int/float）永不纳入——
    连续数值做卡方无意义（每个 distinct 值成一列的稀疏表）；报错
    文案同步说明「数值型字段不参与」
  - `--from` 晚于 `--to` 直接报「区间起点晚于终点」（_window 共用
    层修复，pie 同洞一并补上），不再静默落到误导性的「没有匹配的
    项目」
  - 退出码约定不变；304 测试通过（新增 3 个回归用例），check_docs
    全绿

- **v3.17.0**（2026-11-17，db_analysis 卡方列联表）
  - 新增 `python -m pm_workbench.tools.db_analysis chi2 --row 字段 --col 字段`：两个
    分类变量的列联表独立性检验——观测频数表 + 期望频数表 +
    Pearson 卡方统计量 + 自由度 + p 值 + Cramér's V 效应量；
    2×2 且最小期望频数 <5 时附 Fisher 精确检验（双侧），输出
    注明本次用了什么检验；期望频数 <5 格子占比告警（异常可见）。
    给证据不给结论：不输出"相关/无关"判定
  - 默认输出 HTML 整页（仿 timeline：缩放 fit、标准化残差 |r|≥2
    格子染色），自动命名 chi2_<行>-<列>_<筛选>_<时间戳>.html，
    默认目录 db_analysis/chi2/；--dump 导出检验用到的观测数据
    csv（宽表 + 边际合计，utf-8-sig + 纯 LF）
  - 默认不合并长尾；--top N 才把行/列取值压到 N、超出并入「其他」
    （合并改变检验口径，故默认关闭）
  - 可用字段由 fields.json 的 chi2.fields 配置（可选段），缺省 =
    全部 choice/status 字段；date 类型与 multiline（跟进简介类
    长文本）永不纳入；analysis_core 抽出 _where_sql 供
    collect_rows / 新增 collect_pairs 共用
  - scipy 升为必需依赖（卡方/Fisher 的 p 值）；requirements.txt
    同步；退出码约定不变（0 成功 / 1 业务错误 / 2 参数错误）；
    check_docs 全绿，301 测试通过（新增 9 个 chi2 用例）

- **v3.16.1**（2026-11-17，README 版面微调）
  - 「让 AI 帮你部署和安装」整节移到「安装与启动」之后（新读者
    装不上时立刻看到 AI 部署入口），后续章节序号顺延；内容不变
  - figure/ 新增三张真实运行截图（editor_xiaoshou / editor_qiuzhi /
    editor_shiyan）：销售 / 求职 / 实验三个现成形态的新建表单并排
    展示在「换 JSON 即换软件」小节

- **v3.16.0**（2026-11-16，README 重做 + scripts/README）
  - 根 README 重做：只保留零基础向基本使用；新增 figure/ 文件夹
    （main_window / project_detail / pie / timeline 四张真实运行
    截图，实验形态演示数据，不含真实人名与厂家名）；品牌图标与
    命令行启动选项移入 workbench_ui/README.md；新增"让 AI 帮你部
    署和安装"段落（Agent 部署提示词 + Gitee/GitHub 仓库地址 +
    免责声明 + 敏感信息勿上传警告）；设计哲学简写；文档索引表
    扩充 scripts/README 入口；版本头更新至 v3.16.0
  - 新增 scripts/README.md：check_docs / build_docs / runmyanalysis /
    myanalysis / show_icon 全家桶说明（面向开发者）
- **v3.15.3**（2026-11-16，GUI 高清化第三批·窗口尺寸配置化）
  - gui_fonts.py 新增 apply_window()：按 ui.<程序名>.window 段设置
    初始/最小窗口尺寸（width/height，db_recycled 另有
    min_width/min_height），缺省回落各程序出厂默认，零硬编码尺寸
  - 六个工具包 geometry()/minsize() 硬编码行全部删除，改由配置驱动；
    三份 JSON 的六个 ui.<程序名> 段各加 window 子段（初值 = 出厂
    尺寸），_工具字体说明 更名 _工具UI说明 并补 window 键说明
- **v3.15.2**（2026-11-16，GUI 高清化第二批·初值落地）
  - gui_fonts.py 的 font 段新增 weight 键（normal/bold，缺省 normal）
  - fields.json 与 example 双模板同步：主窗口 ui.font 调到 13/40/14；
    新增 ui.<程序名>.font 六个段（default 14 / heading_size 15 /
    tree_rowheight 44 / weight bold）+ _工具字体说明 键
  - 六个工具包初始窗口放大约 20%：追加器 1020x740、赋值器 900x780、
    复制器 1520x780、回收站 960x600(min 800x500)、分拆器 780x560、
    清洗器 1340x840
- **v3.15.1**（2026-11-16，GUI 高清化第一批·独立配置版）
  - 新增根级 gui_fonts.py：各工具包读 fields.json 各自独立的
    ui.<程序名>.font 段（ui.db_append / ui.db_assign / ui.db_copy /
    ui.db_recycled / ui.db_split / ui.weekreport_clean），三个键
    default / heading_size / tree_rowheight 均可缺省（12/13/38），
    段缺失不报错、非法值自动回落缺省；主窗口 ui 段原样不动
  - db_append / db_assign / db_copy / db_recycled / db_split /
    weekreport_clean 六个工具包 GUI 接入，各程序字号完全独立可调
- **v3.15.0**（2026-11-16，GUI 高清化第一批，共享配置过渡版）
  - 新增根级 gui_fonts.py（初版共享 ui.font 段），六工具包 GUI 接入，
    主窗口 main.py 不动；v3.15.1 起改为各程序独立 ui 段，本版存档
- **v3.14.9**（2026-11-16，文档卫生小补丁）
  - check_docs 全绿修复：db_split/split_core 4 处 :return: 标注补齐，
    scripts/check_docs.py 自身 4 个函数 + scripts/myanalysis 11 个函数
    补齐 Sphinx reST 中文 docstring，零逻辑改动
- **v3.14.8**
  - db_append / db_assign / db_copy / db_recycled / db_split / weekreport_clean 六个工具包全部模块 + scripts/runmyanalysis.py 补齐 Sphinx reST 中文 docstring（CLI/内核 45 处 + GUI 89 处），顺手补齐历史遗留的 :return: 标注缺口（clean_core 7 处、recycled_core 2 处、split 1 处、_build_cols 1 处），纯文档改动零逻辑变更
  - docs 新增六个工具包页面（core + gui + __main__），index.rst 全部收录
- **v3.14.7**
  - db_analysis 包全部模块（analysis_core 6、algo_pie 4、algo_timeline 24、__main__ 9 共 43 个函数 + 2 个排序闭包）补齐 Sphinx reST 中文 docstring，纯文档改动零逻辑变更；check_docs.py 解除 db_analysis 跳过
  - docs 新增 db_analysis.rst，index.rst 收录 db_analysis 包
- **v3.14.6**
  - workbench_ui 包全部模块（bench_core 38 函数 + BenchError、__main__ 17 函数 + 内层闭包 take、gui.run_gui）补齐 Sphinx reST 中文 docstring，纯文档改动零逻辑变更
  - docs 新增 workbench_ui.rst，index.rst 收录 workbench_ui 包
- **v3.14.5** 第三批模块 reST 文档化（用户定，2026-11-16，文档批）：
  importer.py / exporter.py / show_icon.py 共 34 个 def 全覆盖，
  AST 剥离比对零逻辑改动；docs/ 目录加入三个 automodule 页，
  check_docs 全绿。
- **v3.14.4** 第二批模块 reST 文档化（用户定，2026-11-16，文档批）：
  config.py / editor.py / reader.py / calendar_gui.py / notifier.py
  共 43 个 def 全覆盖（含嵌套闭包 _guard_popdown/_bind），重写/新增
  中文 reST docstring 并补齐 return/rtype 字段；AST 剥离比对零逻辑
  改动；docs/ 目录同步加入五个 automodule 页，check_docs 全绿。

- **v3.14.3** 文档工具链修复（用户定，2026-11-16，小补丁）：
  ① venv 依赖安装走 tuna 镜像并改为每次幂等执行——已存在的
  .docs-venv 也能补装新增依赖（openpyxl，autodoc 导入
  workbench_ui→exporter 链需要）；② 修复 FavoritesDialog 类
  docstring 列表缩进不符合 reST 导致的 autodoc ERROR，重建零告警。

- **v3.14.2** 文档工具链部署（用户定，2026-11-16，文档批）：
  Sphinx + sphinx-rtd-theme 原生 reST 构建链落地——
  requirements-docs.txt、docs/（conf.py + index + db/main 两个
  automodule 页）、scripts/build_docs.ps1（PS7，建 .docs-venv、
  先跑 docstring 检查再出 HTML 并自动打开）、scripts/check_docs.py
  （AST 级检查：缺 docstring / doc 声称有返回但函数无返回 /
  有返回但 doc 未写 return，非零退出）；.gitignore 补
  .docs-venv/ 与 docs/build/。db.py、main.py 两个已文档化
  模块全绿，其余模块待后续批次文档化后逐步加入目录。
  不随版本打包 HTML 产物，本地构建。

- **v3.14.1** main.py 全函数 reST 文档化（用户定，2026-11-16，
  文档批第二批）：100 个 def 全覆盖——重写/新增 reST 中文
  docstring（摘要 + 详细说明 + param/type/return/rtype 字段），
  含 _header_menu/_filtered_rows 内 5 个嵌套闭包；既有合格
  docstring 保留原样并补齐 return/rtype 字段。AST 递归剥离
  docstring 比对确认零逻辑改动；docstring 覆盖率 100%。

- **v3.14.0** db.py 全函数 reST 文档化（用户定，2026-11-16，
  文档批标杆批）：44 个函数 + Database 类 + 模块头全部改写为
  Sphinx 原生 reST 风格 docstring——一行中文摘要 + 中文详细说明 +
  :param:/:type:/:return:/:rtype: 字段段（有返回值必写 return 与
  rtype，无返回值省略）；内容全部对照源码撰写。AST 递归剥离
  docstring 比对确认零逻辑改动；docstring 覆盖率 100%；
  292 passed。后续七批照此样板执行。

- **v3.13.1** 测试卫生修复（用户定，2026-11-16，小补丁）：
  ① `copy_pkg` 排除清单对齐 .gitignore——顶层补 bin/ exports/
  build/ dist/，copytree 忽略 db_analysis 的 pie/ timeline/ 输出
  子目录：本地真实分析输出不再被拷进测试沙箱，timeline 四例
  "凭空多一个 html" 失败由此根治；② 修复两个日期敏感用例时间
  炸弹：「开始-最近跟进」线段端点 = 最新快照日，测试按文件内
  既有模式 SQL 回写 snapshot_at 钉死为 2026-11-10，预期不再随
  运行日漂移。292 passed。

- **v3.13.0** 零值数据语义修复（用户定，2026-11-16，P1）：
  ① 修 `_insert_snapshot()` 写入——新增 `_db_value()` 规范化，
  只有 None 和空字符串转 NULL，0 / 0.0 原样入库（原
  `fields.get(f) or None` 的 truthiness 判断把数值零折叠成
  NULL，"明确输入 0"与"没填写"无法区分）；
  ② 修 `diff_summary()` 比较——新增 `_cmp_value()` 归一化，
  None 与空字符串等价（都视为"未填写"），数字零保留语义，
  `0→30` / `30→0` / `None→0` / `0→None` 均正确生成摘要；
  ③ 补 11 项回归测试：整数零/浮点零/空串/None 覆盖
  create_project + add_snapshot 两条写入路径，差异摘要
  四方向 + 零等于零 + 空等价空。三路径核对：导入走
  create_project、CLI/GUI 走 add_snapshot，均汇聚
  `_insert_snapshot` 同一套规范化。290 passed + 2 failed
  （timeline 两例为 main 上已存在的日期敏感用例，与本修复
  无关，另案处理）。

- **v3.12.4** example 配置全面体检修正（用户定，2026-11-13，小补丁）：
  按最新根模板逐段核对 example 两个 JSON：① qiuzhi/shiyan 的
  ui.calendar 补 max_per_day_view=4（对齐 v3.12.3）；② qiuzhi 的
  display_mainsheet 补 application、milestone 两列（v3.12.2 从根
  模板复制时根模板恰好无这两字段，两列此前只能靠自动补末尾）；
  ③ backup/split 的 _说明 文本对齐根模板最新措辞（identifier
  「求职备份/实验备份」等示例个性取值保留）；④ 段间一致性全量
  体检零错误零提示：字段引用（name_fields/search/weekly_sheet/
  date_check/calendar_dates/timeline 基准列/display_mainsheet/
  模板列与 defaults）、法定四类齐全、status_closed 与 choices
  对齐、ui.io 键值合法。三个 JSON Config 校验全过。281 passed。

- **v3.12.3** 根 fields.json ui.calendar.max_per_day_view 5→4
  （用户自提交，2026-11-13）。

- **v3.12.2** example 配置补齐新功能 + 根模板 io 修正（用户定，
  2026-11-13，小补丁）：① example/qiuzhi_fields.json、
  example/shiyan_fields.json 补齐 v3.7.1 以来的新配置段——timeline
  段（时间线基准列，两示例的法定三类日期与根模板一致，直接移植）、
  ui.io 三键、ui.show_icon（示例里置 true，新功能全启动；收藏夹/
  回收站/日期检查器两示例本已开启）、qiuzhi 补 display_mainsheet
  与 split 段、缺失的各 _说明文档段全部补齐；② 修正根 fields.json
  的 ui.io 残留给 dev 测试值（export_format=csv 单键）——归位为
  三键全 excel 设计缺省。三个 JSON 均通过 Config 校验。281 passed。

- **v3.12.0** 本地一键分析脚本入包（用户定，2026-11-12）：
  `scripts/runmyanalysis.py` + `scripts/myanalysis/`（common /
  export_all / weekly / pie / timeline）——四张任务清单（导出 /
  周报 / 饼图 / 时间线），每行一个任务、行首 on 开关，CLI 接口
  （模板、--where、--closed、--sort/--desc、日期窗、--top、
  --split、追加列）全开放到行上；全部经 `python -m ...` 子进程调
  CLI，不 import 项目内部；where 日期值支持 @today/@today-30d/
  @today-1m 令牌（日历月钳制）；子进程统一 PYTHONIOENCODING=utf-8；
  周报清洗"无历史变动"退出码 1 视为数据状态不中止流水线；
  matplotlib 缺失时饼图自动降级只出计数 CSV；预置行用通用占位
  （厂家A），无业务信息。281 passed。

- **v3.11.0** 编辑器滚轮体验（用户定，2026-11-12）：① 多行文本框
  （跟进记录等）上滚轮只滚框内，外层表单画布不再跟着滚——框与
  其专属滚动条都吞掉 `<MouseWheel>`（此前 `canvas.bind_all` 全局
  绑死，框内滚动会带动整个表单）；② 编辑器内所有下拉框
  （Combobox）禁用滚轮换条目：本体绑 break，弹出的下拉列表
  （ttk 内部窗口，Tcl 侧绑定）同样吞掉。281 passed。

- **v3.10.0** 备份含 fields.json（用户定，2026-11-12，小补丁）：
  `backup_database` 同一备份事件内追加复制 fields.json 到
  backups 目录，与库备份同前缀同时戳（
  `<时间戳>-<识别符>-fields.json`，肉眼可配对）；fields.json
  缺失时库备份照常完成、stderr 提示，不报错。CLI/GUI 备份
  提示同步显示两份路径。277 passed。

- **v3.9.1** GUI 导入导出交互修订（用户定，2026-11-12）：废除
  v3.9.0 的"格式下拉 + 回写 fields.json"设计——GUI 格式**只按**
  `ui.io` 三键配置来（要改格式改 fields.json，等 db_config
  配置器提供工具化入口），**不再回写**（`save_ui_io` 与
  `IoFormatDialog` 整体删除）；GUI 导出/周报的交互简化为
  **只选输出文件夹**（原生目录对话框，默认 exports/），导入
  按 `import_format` 过滤文件框。CLI 行为不变。276 passed。

- **v3.9.0** 导入导出统一（用户定，2026-11-12）：workbench_ui
  的 export / weekly / import 接口仿照 db_analysis——输出只接受
  目录（缺省 `exports/`，显式目录自动创建，带扩展名的路径按
  "想指定文件名"拒绝），文件名自动命名
  `export_<模板>_<筛选摘要>_<排序段>_<时间戳>` /
  `weekly_<跟进段>_<计划段>_<时间戳>`，同一批筛选/排序的产出
  文件名可溯。默认导出 Excel，`--csv` 出 CSV（utf-8-sig + 纯 LF；
  weekly 的 CSV = 单文件两段：本周跟进 / 下周计划）；导入默认按
  Excel(xlsx) 解析，`--csv` 按 CSV 解析，格式与扩展名不符明确
  报错。v3.4.0 的"按输出文件扩展名定格式"机制随之废除。
  GUI 的导入/导出/周报三个对话框增加格式下拉（Excel/CSV），
  默认值取自 fields.json 新增 `ui.io` 段三键
  （import_format / export_format / weekly_format，均可缺省 =
  excel，校验器拦截非法值），用户切换后回写该段；CLI 不走此
  配置。新增 exporter.export_weekly_csv、config.save_ui_io。
  276 passed。

- **v3.8.15** 图标测试跨平台修复（2026-11-12，Windows Python 3.14
  实测发现）：test_tty_icon_script_path 原假设 bash+ANSI，Windows
  实际走 show_icon.ps1（[Console] 颜色），ANSI 断言限定非 Windows；
  test_check_config_tty_icon_under_pty 依赖 pty/termios，Windows
  importorskip 跳过。功能代码无改动。261 passed。

- **v3.8.14** db_analysis --where 区间校验对齐 workbench_ui（修复，
  2026-11-12 实测发现）：此前 pie/timeline 侧非日期字段误用 `~`
  被静默当单值过滤、非法日期（abc~def）与反向区间（起晚于止）均
  不校验，全部落到误导性的「没有匹配的项目」空结果；现三者均
  明确报错（不是日期字段 / 不是有效日期 / 起点晚于终点）。
  合法区间行为不变。261 passed。

- **v3.8.13** timeline 删除 markdown 模式，HTML 成为唯一输出
  （用户定，2026-11-12）。删除原因：markdown 表格宽度不可控，
  无法整体缩放适配窗口宽度，月格多列必然横向滚动，浏览体验不可
  接受；HTML 整页打开即按窗口宽度自动适配（fit），右上角
  +/-/fit 按钮按需再放大，同一份数据阅读体验远好于 md。
  `--html` 参数随之移除（不再需要开关）。260 passed。

- **v3.8.12** timeline HTML 输出（用户定，2026-11-11）：markdown
  表格宽度不可控、浏览体验差；新增 `--html` 写出 .html 整页，
  打开后按窗口宽度自动适配（fit），右上角 +/-/fit 按钮可再
  缩放，表结构与 md 版一致。260 passed。

- **v3.8.11** timeline 列名与行序（用户定，2026-11-11）：
  1. 头/尾两列更名 **更早 / 更晚**；
  2. 基准线段行顺序改为：开始-最近跟进 / 开始-今日 /
     开始-下一个跟进 / 开始-关闭（add-on 列仍在最后）。
  259 passed。

- **v3.8.10** timeline 头/尾列改标记（用户贴图定，2026-11-11）：头/尾
  列不再填「<26-05」「>27-04」文字标注，延伸出窗口时直接画满 4 个
  标记字符（line 填 #，spot 填 $），与月格同色。259 passed。

- **v3.8.9** timeline 月格填充（用户定，2026-11-11）：连线模式被
  线段触到的月格内，范围外一律用 `-` 填充（如 `###-`），保证各
  月格长度一致、线看起来连续；点（spot）模式用 `$` 标记替代 #。
  csv 导出同步。259 passed。

- **v3.8.8** timeline 窗外画法（用户贴图定，2026-11-11）：
  1. 线段延伸出标准 12 个月窗口时，边缘月格一律填满 4 个 #，
     不再按夹边界后的周数画残格（用户：原来画得像中间断开）；
  2. 头/尾标注列文字改为「<26-05」「>27-04」（带具体年月）。
  258 passed。

- **v3.8.7** timeline 渲染修复（用户贴图反馈，2026-11-11）：
  1. 线段行多出一个空单元格（尾与状态之间），导致状态/备注列
     错位、备注被挤掉——删除该空列，备注恢复为每行日期注释；
  2. 表外项目名标题与表格之间补空行，避免部分渲染器无法识别
     表格。csv 导出同步对齐列数。258 passed。

- **v3.8.6** timeline 项目名移出表格（用户定，2026-11-11）：项目名
  不再作为表内第一行，改为每个表格上方单独一行标题（加粗放大
  字体、不带数据）；表内仍是 4 行线段行，3 日期值/日差/状态在
  第一行线段行。258 passed。

- **v3.8.5** --where 同字段多次取并集（修复，用户提出需求，同日）：
  此前 `--where milestone=Lead --where milestone=Qualified Lead` 后者
  覆盖前者，多值过滤无法表达。改为同字段重复取值自动并入集合，
  区间条件仍覆盖。导出四分报表（pipeline_report 模板 + 多值
  milestone 过滤）依赖此修复。新增测试
  test_parse_where_same_field_union，258 passed。

- **v3.8.4** timeline 配置化 + CLI 改版（用户定 6 点，同日）：
  1. 项目名单独一行（加粗放大字体、不带数据），不再有项目列；
  2. 前导列名固定：开始 / 下一个跟进 / 关闭；
  3. 日差 < 0 数字标红；
  4. 头/尾标注列文字 = 「早于26-05」「晚于27-04」（早于第一个月 /
     晚于第 12 个月）；
  5. 基准四列（开始/下一个跟进/关闭/最近跟进）的字段、画法
     （line 连线 / spot 画点）、配色全部进 fields.json 的 timeline
     段（派生最近跟进列命名 last_snapshot）；--cols / --colors 删除；
  6. CLI 增量：--add-col（额外列 + 图行）、--add-plot line|spot、
     --add-colors（只给额外列）。
  测试重写，257 passed。

- **v3.8.3** timeline 重排为用户贴图定版（用户定，同日），含 5 点
  返修：
  1. `--cols` 收为 3 个必填 date 字段（开始/下个跟进/关闭）；
     「最近跟进」是快照派生量（MAX(snapshot_at)），不再要求指定；
  2. 每项目一张表、表内 4 行线段（开始-今日/最近跟进/下个跟进/
     关闭），行线 4 色；两端任缺 → 不画线但保留行位置；
  3. 首行带项目名/日差/3 日期值/状态，其余行仅 # 线 + 备注；
  4. 月格 = 12 个月列 × 每格 4 字符（不再 48 个编号列）；窗外月份
     写进头/尾两个标注列，窗外日期夹边界画线；
  5. 无单独小标题；默认四色改绿/蓝/橙/紫（原橙红太近）；文件名
     用 `split`；--split 时文首给章导航超链接。
  测试同步重写，255 passed。

- **v3.8.2** 输出路径收拢（用户定，同日）：
  ① pie 默认落点从 `pie/plots/`、`pie/dump/` 子目录收拢到
  `db_analysis/pie/`（PNG 与 csv 同目录，靠扩展名区分）；
  timeline 默认维持 `db_analysis/timeline/`；
  ② `_resolve_out`（v3.5.2 规矩的温和化）：显式目录**不存在则
  自动创建**（makedirs）；带扩展名的路径仍按"想指定文件名"拒绝；
  ③ timeline 文件名 stem 从中文 label 改为**英文字段名**
  （`timeline_start_date-next_followup-..._<模式>_<筛选>_<时间戳>.md`，
  短且路径安全）；④ 模块 docstring / help / README / 测试同步
  （默认目录 globs 收拢 + 自动建目录用例 + 文件名嵌字段名断言），
  全量 254 passed
- **v3.8.1** db_analysis timeline 布局重排（用户返修 6 点，同日）：
  ① **非 dump 模式终端不再打印 md 本体**，只打印筛选条件 + 口径
  统计 + 写出路径（md 恒写出为文件，--path 缺省
  db_analysis/timeline/）；--dump 不写出文件、csv 打终端；两者
  互斥；
  ② **每项目一张独立表**（表头分开，不再拼大表）；4 个日期值 +
  **状态列**（快照 status 字段原值，修掉了 p.status/s.status 列名
  撞车导致只显示 open 的 bug）在同一行，状态列在最后；
  ③ 月网格 12 个月 × **4 周列**；从**开始日期**逐周画 `#` 连成线
  （终点：已关闭 → 关闭日期；进行中 → 下个跟进；无下个跟进 →
  拖到窗口尾；29–31 日夹入第 4 周）；
  ④ 窗外日期标注在**头/尾列**，窗外区域与月块**两侧各断开 4 个
  空列**；
  ⑤ `--cols` 改为 **required 强制指定**，删除自动推导；--dump
  与 --path 互斥组。测试重写 16 用例（单行布局/连线条数/窗外
  头尾列/断列/状态列/摘要式终端输出/--cols 缺省报退出码 2），
  全量 254 passed
- **v3.8.0** db_analysis timeline：项目分类时间点可视化（用户定，
  需求文档「项目时间点可视化-日历表格聚合」）：
  ① **命名定案：不叫甘特图**——甘特图 = 持续时间条 + 完成百分比 +
  依赖关系；本软件只有离散时间点 + 类别，不做进度评估（给证据
  不给结论）；
  ② **markdown 表格输出**：每项目 4 行（对应 4 个日期，默认从
  calendar_dates 推导：开始/最后跟进（最新快照，特殊值 `last`）/
  下个跟进/关闭，--cols 可指定），12 个月窗口每月一列，在日期
  所属月份格画着色 `<font color>` `#`；窗口 = year（当年）或
  rolling（当月-6 至 当月+5，默认）；窗口外时间点不丢弃，「窗外」
  列标注实际月份；4 行默认绿/蓝/橙/红，--colors 可指定；
  ③ **输出形式（用户定）**：终端始终打印 md，`--path` 只接受
  目录、另存 `timeline_<模式>_<筛选>_<排序>_<时间戳>.md`
  （_resolve_out 泛化出 prefix 参数）；`--dump` 把表格数据以 csv
  文本打印到终端（纯 # 不着色）；
  ④ **--sort** 任意库字段或 diff（日差 = --cols 第三列 − 今天）
  升降序，缺省 diff 升序、无日差垫底；**--split** 四章（用户定）：
  逾期未跟进 → 待跟进 → 未排跟进 → 已关闭（归档从 status_closed
  读，projects.status 布尔化口径，归档章只画开始/关闭两格）；
  **--where** 复用 analysis_core 解析；取数当前行口径、open +
  closed 全取；
  ⑤ 新增 `db_analysis/algo_timeline.py`（取数/分章/排序/渲染/
  dump 分层，`today` 可注入保测试确定性）；db_analysis README
  增 timeline 章节。测试 +12（md 网格/窗口两模式/四章顺序/窗外
  标注/where+sort/path 只接受目录/dump/--cols/--colors 校验/
  rolling 窗口单元/空章剔除），全量 251 passed
- **v3.7.2** CLI 全命令图标开关（用户定）：
  ① **workbench_ui 全部子命令接入**（list/show/new/follow/import/
  export/weekly/backup/notify/cal/fav 及其二级动作），--show-icon /
  --no-show-icon 注入每个子解析器，统一裁决于 fields.json 的
  ui.show_icon；补齐 v3.7.1 植入时遗漏的最后一个 CLI 入口；
  ② **main.py CLI 路径**（--check-config）接入 tty_if_wanted；
  ③ 语义统一：CLI 下图标行流先播、**不停顿**，播完立即执行原命令
  （GUI 闪屏 3 秒保持不变）；文档串/README 同步更新（顺带修正
  "半块字符堆叠"过时描述为 #$& ASCII 字符画）。测试 +2（子命令
  help 暴露开关含 fav 二级、check-config 在 pty 下图标先于校验
  输出），全量 236 passed。
  **卡顿修复（同日用户实测：--show-icon 明显卡顿）**：脚本写盘
  虽有缓存，但 v3.7.2 初版每次运行仍先 `render_ascii()` 纯 Python
  解码 1MB PNG（实测 760ms）。改为**惰性采样**：`_existing_script`
  只查脚本存在与否，存在则跳过 PNG 解码与写盘直接加载执行；重复
  运行开销只剩子进程启动（Linux 实测 3ms，Windows 另加
  powershell 启动，为脚本方案的固有成本）。测试 +1（缓存命中
  打桩 render_ascii 抛错仍渲染成功），全量 237 passed。
  **定稿（同日用户定）：默认只跑 scripts/ 里的脚本，重采样手动**：
  运行时不再校验脚本内容是否过期（存在即执行，零 stat 头读、
  零 PNG 解码）；仅脚本缺失时兜底生成一次。更换图标后的重新采样
  为手动动作——新增命令行入口 `python show_icon.py [--icon 路径]
  [--cols N]`（regen_scripts 函数），幂等重写 ps1 + sh 两脚本，
  README 增「图标脚本手动重采样」一节。测试 +2（regen 双脚本
  写出且 ps1 纯 ASCII、`python show_icon.py` 入口冒烟），
  全量 239 passed。
  **ANSI 兜底移除（同日用户定：兜不住且多占代码）**：tty_icon 脚
  本加载失败静默放弃，不再退回 ANSI 渲染（render_tty 约 20 行
  整体删除，os.system("") 开 VT 一并移除）；图标缺失仍抛
  FileNotFoundError，workbench_ui 独立 --show-icon 入口的
  stderr + 退出码 1 语义不变。测试 ±0（删 ANSI 兜底用例、加无
  兜底行为锁），全量 239 passed
- **v3.7.1** 品牌闪屏三项收尾（用户定，5 条要求）：
  ① **`ui.show_icon` 入 JSON**（可缺省 = false），命令行
  `--show-icon` / `--no-show-icon` 覆盖之（裁决优先级
  CLI > JSON > false；config 校验必须是 bool）；
  ② **GUI 闪屏 512px**（≈500px，Tk subsample 无 PIL），**透明底**
  ——窗口底色品红 + Windows `-transparentcolor` 键控穿透（图标
  不含品红，安全）；
  ③ **CLI `--show-icon` 终端图标**：自写最小 PNG 解码器（标准库
  zlib，8-bit RGBA/RGB 非隔行子集）+ ANSI 24-bit 颜色 + "▀/▄"
  半块字符按 alpha 上下堆叠，44 格宽，Windows 自动开 VT；
  闪屏实现抽为独立模块 `show_icon.py`（gui_splash / render_tty /
  decode_png_rgba / resolve_show_icon）。顺手修复 2 处 README
  断行（跨行行内代码、weekly 用法 Synopsis 断行）。样例
  fields.json 加 `ui.show_icon`。测试 +5（裁决优先级、PNG 解码、
  ANSI 输出、缺图标报错、开关缺省），全量 223 passed。
  **返修（同日用户实测）**：经典 Windows 控制台忽略 24-bit 颜色
  序列 → 图标全白。终端渲染加**颜色降级链**：truecolor → 256 色
  → 16 色（`PMWB_ICON_COLORS` 环境变量可强制；按 COLORTERM /
  WT_SESSION / TERM_PROGRAM 自动检测；Windows 经典控制台按
  256 色，其余保守 16 色）。16 色档 RGB 最近邻映射标准调色板，
  品牌三色 + 白依然可辨。调研 term-image（Windows 有限支持、
  依赖 Pillow）与 chafa（外部 exe）后**不引入依赖**，自写渲染器
  保底（用户造轮子哲学）。测试 +3（检测/覆盖、三档量化、三档
  渲染冒烟），全量 226 passed。
  **子模块全植入（同日追加，用户定）**：品牌图标接入全部 7 个
  子模块（db_copy/db_append/db_split/db_assign/db_recycled/
  weekreport_clean/db_analysis）的 GUI 与 CLI——GUI 入口闪屏
  （gui 拦截路径在 argparse 前解析双开关），CLI 入口打印终端
  图标（仅 stdout 为交互终端时，管道/重定向静默跳过，不污染
  pie 计数表等机器可读输出）；db_recycled gui 顺带支持开关与库
  路径任意顺序。共享助手集中在 show_icon.py（add_icon_flags /
  want_icon / splash_if_wanted / tty_if_wanted / gui_icon_flags），
  各模块零逻辑复制。测试 +4（7 模块 help 暴露开关、管道防污染、
  拦截解析、覆盖裁决），全量 230 passed。
  **返修2（同日用户实测 Git Bash / PowerShell 5.1）**：上述静态
  环境变量启发式在经典 conhost 上不可靠——转义序列被消费（VT
  已开）但 24-bit 与 256 色 SGR 均被静默忽略，图标仍全白。改为
  **运行时探测**：向终端发 OSC 4 调色板查询（`\x1b]4;1;?`），
  xterm/mintty/kitty 系应答 `rgb:` 即判 256 色安全，0.3s 超时
  无应答（经典 conhost 不认 OSC）→ 落到 **16 色基础 SGR**（最老
  终端也认），扁平色图标 16 色下视觉近乎无损。检测顺序：环境
  变量强制 → truecolor 环境提示 → OSC 4 探测 → 16 地板。测试
  +1（探测注入 256/16 两分支），全量 231 passed。
  **返修3（同日用户实测 PowerShell 5.1 经典控制台仍全灰）**：根
  因是该类控制台对 24-bit/256 色 SGR 静默忽略（用户强制的
  truecolor 恰是最差档）。不再纯 ANSI 死磕：Windows 真控制台改走
  **Win32 控制台 API 直写**（`WriteConsoleOutputAttribute` /
  `WriteConsoleOutputCharacterW`），逐格设 16 色属性（最近邻映射
  Windows 默认调色板）——这是 PowerShell 自身上色的原生机制，
  不经 VT/转义序列，Win7 以来所有 Windows 控制台均支持；mintty/
  Git Bash 等非控制台句柄自动退回 ANSI 路径。采样逻辑抽为
  render_cells，与 ANSI 渲染共用。测试 +3（采样矩阵、Win16 量化、
  ANSI 与矩阵结构一致），全量 234 passed。
  **返修4（同日用户裁定）**：不深入系统 API（坐标直写受窗口大小/
  位置影响，且名字压进图标、越画越少）；改为 **scripts/ 薄脚本方案**
  （用户定，兼顾可读性、维护性、速率）：Python 完成 PNG 采样与量化，
  生成 RLE 数据 + 通用渲染循环的薄脚本存根目录 `scripts/`，再加载
  执行——`show_icon.ps1` 用 `[Console]` 颜色（PowerShell 原生机制，
  经典控制台无需 ANSI/VT；纯 ASCII，产品名经 -Name 参数传入，遵守
  PS 脚本不含中文的规矩）；`show_icon.sh` 走 ANSI（mintty 等真终
  端，printf 逐行）。脚本头带图标 mtime/size 标记，图标未变跳过重
  生成；两份脚本随包预生成；找不到 powershell/bash 或执行失败退回
  ANSI 降级链兜底。Win32 ctypes 直写代码整段移除。测试 +5（RLE 段
  化、ps1 纯 ASCII 与数据合法性、sh 端到端 bash 执行、ANSI 兜底、
  脚本路径），全量 239 passed。
  **返修5（同日用户实测 + 用户定稿，符号方案重做）**：PowerShell
  实测暴露两 bug——①半块字符 ▀/▄ 经 [Console]::Write 按 GBK
  控制台输出编码写出，U+2580/2584 不可编码全部退化成 `?`；②
  WriteLine 换行时控制台以当前背景色填充行尾，拖出彩色长条。
  用户裁定**弃用花哨符号**：终端图标改用 `#$&` 三符号 + 空格，
  绿区 #、蓝区 &、红区 $、白细节白色 #（Ubuntu/Debian version 横幅
  ASCII logo 风格），按字符 2:1 纵横比采样、格内平均色归类 4 基准
  色。纯 ASCII + 16 色 bright SGR，根上免疫编码/字体/VT 问题；
  truecolor/256 探测降级链（OSC4 查询、调色板量化）随精细渲染
  一并移除，代码显著瘦身。Git Bash 归并 ps1 路径（powershell
  子进程经 winpty 翻译控制台颜色），sh 仅留 POSIX。换行填色 bug
  修复（换行前重置为终端原色）。测试重写 -7 +8（字符画合法性、
  类别符号映射、RLE、ps1/sh 生成与 bash 端到端、后端判别、双路径
  渲染），全量 234 passed
- **v3.7.0** exe 图标支持 + 品牌图标入库（用户定，插队）：
  根目录新建 `icon/` 文件夹，存用户处理好的品牌图标两文件——
  `pm_workbench_icon.png`（1024 透明底，README 顶部相对路径
  引用）与 `pm_workbench_icon.ico`（16~256 多尺寸，
  `build_exe.ps1` 探测 `icon\pm_workbench_icon.ico`，存在则全部
  6 个 exe 套 --icon，**绝对路径**传入规避 PyInstaller 按 spec
  目录解析相对路径的坑；不存在则跳过不阻断构建）。README 图标
  引用 width=300。新增 **`--show-icon` 品牌闪屏**（同日追加）：
  `main.py --show-icon` 或 `python -m pm_workbench.ui gui
  --show-icon`，启动主界面前屏幕中央显示
  icon/pm_workbench_icon.png 3 秒（256px 无边框，Tk subsample
  缩放、无 PIL 依赖）；图标锚定 fields.json 同目录，缺失/读取
  失败静默跳过。顺手修复 build_exe.ps1 `$Root` 未定义空值 bug
  （顶部 `$PSScriptRoot` 赋值 + Get-Location 兜底）。217 passed
  （+4 新用例：参数解析×3、闪屏生命周期×1——后者抓到
  PhotoImage 先于 Tk() 创建的平台差异，已修）。顺手勘误：
  CHANGELOG 历史条目重复粘贴一整段，本版清除
- **v3.6.3** db_analysis 字段口径文档澄清（用户定，补丁）：pie 的
`--field` / `--where` / `--date-field` 一律匹配 fields.json 的
**英文 name**，不用 GUI 显示 label——纯文档与 help 修正，行为
不变（本就只认 name，报错列可用字段名）；后续 db_analysis 新
配置遵循同一口径。模块 README 参数节加「字段口径（重要）」提示，
--field help 同步注明
- **v3.6.2** 子模块 GUI 入口统一为 gui 子命令（用户定）：db_copy /
db_append / db_split / db_assign / db_recycled 五模块废弃
`--gui` 参数，统一 `python -m db_xxx gui`，与 workbench_ui /
weekreport_clean 启动风格一致（`--gui` 现报参数错误 exit 2）；
db_recycled 的 gui 子命令带库路径（`gui <xxx.db>`，必给）。
5 份模块 README / FIELDS-CONFIG 回收站命令示例 / 各 *_gui.py 运行
提示同步更新。新增 6 条回归用例（5 模块 --gui 拒收参数化 +
db_recycled gui 缺库路径），全套 213 passed
- **v3.6.1** weekreport_clean CLI 化（用户定）：GUI / CLI 双入口，
启动接口与 workbench_ui 统一——`python -m pm_workbench.tools.weekreport_clean gui`
进图形界面，新增 `preview`（终端逐行打印 [保留]/[丢弃] + 汇总，
只读不写文件）与 `clean [-o 输出]`（生成清洗结果 xlsx，不带 -o
默认 `<原名>_cleaned.xlsx` 同目录，已存在覆盖，显式 -o 父目录
自动创建）两子命令，功能与 GUI 一一对应（结果为空拒绝写出等
行为两入口一致）。补齐四件套包结构：`__main__.py` 命令行入口、
`__init__.py` 导出核心、clean_core 新增 `weekly_note_label()`
（跟进记录列定位逻辑 GUI/CLI 同源，GUI 同步改用）；退出码沿用
0/1/2 约定。`setup.ps1` / `setup.sh` shim 清单补入本模块。新增 8
条 subprocess 全链路用例，全套 207 passed
- **v3.6.0** README 文档重构（用户定，裁定 7+1 条）：根 README 收敛为
定位 / 设计哲学 / 安装与启动 / 宽版基本使用（GUI 起步，面向零基础
= 核心设计，CLI 标「进阶」指向 workbench_ui/README.md）/ 文档导航，
目标 200~250 行；更新日志整体搬出至 CHANGELOG.md（历史条目原文
保留，今后发版在顶部追加）；fields.json 逐条详解 + SQL 速查（附录）
至 FIELDS-CONFIG.md；三个产品形态至 example/README.md；8 个子模块
各获参考式 README（定位 + 命令表 + 示例，40~80 行），全部根目录
及各模块目录平铺，不建 docs/。README 标题保留版本号（用户定）。
fossil 表述改 git（用户定，W1-A）：开头"基于自托管 Fossil 仓库开发"
→"基于 git 做版本控制开发"；设计思想末"开发历史由自托管 Fossil
仓库管理，Gitee/GitHub 为只读镜像"→"开发历史由 git 管理，Gitee/
GitHub 双远程仓库同步"；「更新和维护计划」删两句（"本地Fossil仓库
做版本控制和开发""新功能和代码贡献请联系我讨论。"）。勘误：工具
清单"分析（占位）"自 v3.5.0 起已转正、回收站漏列，本版改正为七
件套。新增 9 份文档。纯文档版，无代码改动，196 passed 原样回归
- **v3.5.2** 输出路径裁定（用户定）：`--dump-data` 改名 **`--dump`**；
  **`--png` / `--dump` 只接受目录**（一次可能产出多个文件，指定单
  文件名无法理解，显式文件名直接报错）；裸参数默认输出目录定为
  `db_analysis/pie/plots/` 与 `db_analysis/pie/dump/`（相对
  fields.json 同目录，自动创建，建议加入 .gitignore）。测试显式
  文件名用例全部改目录形态，错误参数化对齐「只支持目录」，新增
  3 用例（dump 默认目录 / dump 显式目录 / png 默认目录），全套
  196 passed（PNG 3 条在无 matplotlib 环境跳过）
- **v3.5.1** 多变量饼图共享筛选（用户定）：`--field` 可多次，一次
  命令画多个字段，共享同一组 `--where` / 日期区间 / `--closed`。
  逐字段出计数表 + PNG 每字段一个文件（拒绝多子图单文件，用户定）；
  个别字段无匹配打印提示跳过，全部无匹配才报业务错误。输出文件名
  自动嵌筛选摘要（用户定）：`pie_<字段>_<筛选摘要>_<时间戳>`，
  `--png` / `--dump-data` 不带值或给目录即自动命名。date 类型字段
  解禁为饼图变量（原值归段，空值归「（空）」）。多字段 csv 加
  「字段」列，单字段保持 v3.5.0 两列。新增 5 用例（多字段共享
  where / date 变量解禁 / 自动文件名嵌筛选 / 多列 csv / 多 PNG
  每字段一文件，其中 2 条 PNG 用例在无 matplotlib 环境跳过），
  错误参数化对齐新行为（date 拒绝用例退役、csv 扩展名断言对齐新
  裁定文案、补全空报错 1 条），全套 194 passed（PNG 2 条跳过）。
  顺手勘误：模块表 db_analysis 行自 v3.5.0 起残留"预留占位"描述，
  本版改正
- **v3.5.0** db_analysis 只读分析统一入口（占位模块转正，首个算法
  饼图）：`python -m pm_workbench.tools.db_analysis pie --field 字段`，铁律绝不写库
  （专项测试：跑完库文件哈希不变）。口径：默认 open 项目当前行，
  `--closed` 把已归档也纳入（客户自由选择）；给 `--from/--to` 或
  `--last 1m|6m|1y` 日期区间时，每个项目取窗口内"当时最新"的快照
  统计（用户定口径），`--date-field` 可指定快照里的 date 列（缺省
  跟进日 snapshot_at）。`--where 字段=值` 可选可多次（与 workbench_ui
  语法对齐：同字段并集、异字段交集）。空值归「（空）」段，取值超
  `--top`（默认 9）长尾合并「其他」。输出终端计数表（必有）；
  `--png` 显式才画饼图（matplotlib 可选依赖，中文按
  Microsoft YaHei→SimHei→Noto 探测防豆腐块）；`--dump-data` 导出
  画饼数据 csv（utf-8-sig + 纯 LF，与导出端编码纪律一致）。库锚定
  fields.json 同目录，无 --db 参数（软件设计准则）。算法表注册结构
  = GUI 预留数据源。新增 14 用例（计数/closed/where/日期三口径/
  top 合并/csv 导出/只读哈希/错误参数化 5/PNG），占位断言退役 1 条，
  全套 190 passed（PNG 1 条在无 matplotlib 环境跳过）
- **v3.4.2** 补丁合并版（用户裁定 v3.4.1 并入，编号取消）：
  ① 按钮文案修正：「导入Excel / 导出Excel」改名「导入 / 导出」——
  v3.4.0 落地 csv 导出后按钮已不限于 Excel，旧文案作废。GUI 现行文档
  （§六导入导出、§10.14 收藏夹语义）同步更新；v3.3.5 changelog 历史
  条目保持原文（描述当时事实）；
  ② 日历每日条数分视图可配置：`ui.calendar.max_per_day_view`（纯日历
  视图缺省 5，可配 1~5）与既有 `max_per_day`（聚合/周报，维持 1）分开。
  勘误修复：`max_per_day` 自引入起存而未用（渲染硬编码每格 1 条），
  本版接通渲染——每格循环画前 N 条，溢出折叠"还有N条"。视图在
  MainApp 构造时按 `--view` 一次性选定，无需运行时切换；check-config
  摘要改为同时显示两值并校验 1~5。周报模式沿用聚合的 1 条。
  新增用例 13 条（按钮文案 1、校验 8：合法 1/缺键兼容 1/越界与类型
  参数化 6、GUI 渲染 4：聚合回归 1/纯日历 5 条 1/封顶 1/可配置 1），
  删除 1 条过时用例（旧版"export 拒绝 csv"断言，v3.4.0 已反转），
  全套 177 passed
- **v3.4.0** CSV 导出（导入导出对称补齐）：
  ① CLI `export` 按扩展名分派：`.xlsx` 走原模板引擎；`.csv` 新增
  `exporter.export_csv`（列结构/取值规则与 xlsx 完全一致：模板列清单、
  const 列原样、空值补 default），`utf-8-sig` 编码 + 纯 LF——Excel
  双击打开中文不乱码，与导入端 `utf-8-sig` 读取天然对称；其余扩展名
  报"导出只支持 .xlsx / .csv"。原 help 文案"xlsx / csv，按扩展名"
  自本版起成为事实；
  ② GUI 跟进表导出文件对话框改为"Excel 或 CSV"（与导入对话框同一
  风格），按最终文件名后缀分派生成路径；收藏夹/周报模式置灰不受影响；
  ③ `weekly` 保持 xlsx-only 不动（双 sheet 带格式，csv 无意义）；
  ④ 按钮文案跟进：「导入Excel / 导出Excel」改名「导入 / 导出」——
  csv 落地后按钮已不限于 Excel，旧文案是 v3.4.0 之前的事实陈述，故
  记于本版而非历史条目；README 现行文档同步更新。
  新增 4 条用例（CLI csv 编码 1、csv 往返对称 1、非法扩展名 1、GUI
  后缀分派 1），删除 1 条过时用例（旧版"export 拒绝 csv"断言，行为已
  反转），另加按钮文案回归 1 条，全套 165 passed
- **v3.3.5** 接口补丁三连（收藏夹语义定稿）：
  ① 收藏夹面板新增"打开"按钮：与双击夹名同一入口（选中夹 → 进入
  筛选），照顾无法双击的场景（手指受伤等无障碍需求），双击保留；
  ② `workbench_ui list` 新增 `--fav 收藏夹名`：只看该夹内项目，输出
  追加「收藏夹」归属列（该项目所属全部收藏夹，顿号连接）；夹名不
  存在按业务错误退出码 1；纯索引的视图层过滤，与导入导出的全库
  语义无关；
  ③ 收藏夹模式下「导入Excel / 导出Excel」置灰：收藏夹是纯索引
  （软链接）视图，在视图里导入导出语义错误；置灰与周报模式同一
  手法，退出后按当前模式恢复（周报叠加时保持置灰）。CLI 无模式
  状态，import/export 恒为全库操作、不接受收藏夹参数——两种入口
  语义一致声明。
  新增 4 条回归用例（GUI 面板按钮 1、CLI 子进程 1、模式置灰 2），
  全套 161 passed
- **v3.3.2** 修复 `add_snapshot` 部分字段跟进的联动误判：项目名被
  "项目N"兜底覆盖、已完结项目被误标回 open。联动判定改为"未传字段从
  项目当前行继承"（GUI/CLI 全字段跟进本就不受影响，走数据库 API 的
  部分字段调用才会踩到；从上一快照继承会断链——上一快照也可能是
  部分的）；新增 2 条回归用例
- **v3.3.1** 测试适配：`test_setup_shims` 在 Windows
  跳过——它验证的是 setup.sh 的 bash shim + `~/.local/bin` 软链，
  属 Linux/macOS 机制（Windows 无软链权限必失败，且触发 GBK 解码
  警告）；Windows 的 shim 由 setup.ps1 生成，不在 pytest 覆盖范围。
  Windows 上全套测试现为 131 passed + 1 skipped（Python 3.14 实测）
- **v3.3.0** 命令行工作台 `workbench_ui`：主窗口全部 GUI 功能
  命令行化（list / show / new / follow / import / export / weekly /
  backup / notify / cal / fav，`gui` 子命令进入图形界面 = main.py）。
  纯逻辑内核 `bench_core` 与 GUI 共用：备份一份实现、`new`/`follow`
  的值校验同源（validate_* / check_date_bounds 自 editor.py 下沉
  db.py，GUI/CLI 两处一份）；库路径锚定 fields.json 同目录，无
  `--db`。`--where 字段=值` 可多次、日期支持区间；`notify` 只打印
  终端不走系统通知；`cal` 只读打印不接编辑。退出码 0/1/2
- **v3.2.0** 三视图模式 + 主程序命令行接口。启动视图三选一：
  **聚合**（日历+表格，现状不变）/ **仅日历**（表格与按钮行整体移除，
  日历吃满窗口；底部保留一行"新建项目"，点条目查看跟进、点日期看
  当天明细；日历恒显示全部时间节点）/ **仅表格**（隐藏日历，
  其余原样）。视图启动时定、运行中不切换、不回写配置。命令行：
  `--view calendar|table|aggregate`（优先级：命令行 > fields.json
  的 `ui.default_view` > 聚合）；`--check-config` 只校验
  fields.json（复用启动同款校验器），逐项列出错误、退出码
  0=通过 1=有错误，不建库不启动 GUI，无显示环境可跑，校验通过
  打印生效配置摘要。双击即用与库路径锚定规则完全不变
- **v3.1.1** 子模块命令行化 + 快捷命令：db_split / db_copy / db_append /
  db_assign / db_recycled / db_analysis 统一为四件套包结构
  （`__init__.py` 导出 + `*_core.py` 纯逻辑 + `*_gui.py` 的 `run_gui()`
  + `__main__.py` 命令行），全部支持 `python -m db_xxx` 与
  `python -m db_xxx --gui` 双入口；新增 `setup.ps`（Windows，纯英文）
  / `setup.sh`（Linux）一键生成 `db_split` 等单字命令。修复
  db_copy/db_append 列清单硬编码 milestone 导致真实配置下打不开的问题
  （列改按 fields.json 动态生成）。
- **v3.1.0** 回收站（`recycle_bin` 段开关，可缺省 = 关闭，默认与
  v2.7.3 等价）：开启后删除 = 项目/快照/收藏夹索引整体移入独立回收
  表，主程序全部视图天然排除；查看/恢复/彻底删除由独立模块
  `db_recycled/` 子模块负责（命令行 + GUI 双入口，永久删除 = 红色按钮 +
  二次确认）。恢复时原 id 空闲则原位放回（快照 id 重新分配、当前
  指针修正、收藏夹索引带回）。为将来的跨库合并打底：删除永不静默
  传播，永远有人工裁决口
- **v3.0.0** 测试基建（开发者侧能力，用户无感知）：新增 `tests/`
  自动化测试套件——L1 纯逻辑单测（查询引擎全组合、导入导出往返
  一致性、配置校验器全部错误分支）、L2 布局防回归（两次 pack
  顺序 BUG 变成永久用例）、L3 发布前冒烟脚本；`python -m pytest
  tests/ -q` 全绿成为每次发布的强制检查项。软件功能与 v2.7.3
  完全一致。
- **v2.7.3** 布局修复：① 收藏夹模式横幅与"共 N 条/翻页"合并为同一行，
  并保证该行锚定底部（表格下方）、窗口纵向紧张时不被吞掉——小窗口下
  "移出/退出收藏夹"始终可见（此前非最大化窗口底部被裁掉）；
  ② 项目详情里查看历史版本时，"正在查看历史版本"横幅停靠内容区
  最上方、只占一行（此前从滚动面板里弹出，被画布挤得占掉半页）
- **v2.7.2** 收藏夹交互修正：点主窗口任意处收藏夹面板自动抬回
  主窗口之上（不再沉到后面）；面板按钮更名为 新建/重命名/删除/
  加入；模式横幅在退出按钮左侧新增"移出"（把主表格选中项目从
  当前夹剔除索引，只删索引不动项目数据，夹空自动退出模式）；
  周报模式下"加入/移出"禁用置灰（收藏夹其余功能周报下照常可用；
  修复周报下打开收藏夹面板空窗口的问题）
- **v2.7.1** 收藏夹交互定稿：模式指示加强（窗口标题栏追加夹名 +
  按钮行下方模式横幅）；收藏夹面板新增"重命名此夹"；快捷键
  Ctrl+1~9 直达前 9 个收藏夹、Ctrl+0 退出模式；面板内不再显示
  夹内项目清单（选择的结果直接体现在日历与表格）；修复周报模式下
  搜索词不匹配项目名列导致切换视图空表的问题；README 全面修订
  （配置总览补齐 calendar_dates / date_check / favorites 等键、
  章节编号去重、过期内容更新）
- **v2.7.0** 收藏夹（favorites 段开关）：db 里新增
  collections/collection_items 两张纯索引表（存项目 id 引用，
  项目数据只有一份）；按钮行"收藏夹"按钮 → 建夹/删夹/重命名/把
  表格选中项目加入夹；进入收藏夹模式后主表格与日历同步只显示夹内
  项目（沿用现有筛选接口传 id 集合）；表头筛选的取值列表跟随视野；
  进入模式自动清除已有列筛选；收藏夹面板为非模态——不锁主窗口、
  可最小化、双击夹名即进入筛选、右上角叉关闭，面板打开期间主表格
  临时支持 Ctrl/Shift 多选用于批量加入收藏夹；周报模式全面联动
  （周报表格、周报日历、周报导出只含夹内项目）；跟进表导出不受
  模式影响；重启自动退出模式；enabled=false 时按钮不出现、db 不建表
- **v2.6.0** 配置校验器（启动即全量核对 fields.json，错误逐条列出：
  法定三日期字段、status、status_closed 必须在；周报法定四类
  start/followup/close/append 锁定，仅 label/颜色/日历显隐可配）；
  calendar_dates 每项新增 show_calendar（该类日期在日历显示与否；表格
  显隐与顺序仍由 display_mainsheet 管）；
  编辑器字段类型校验（日期/整数/实数逐字段弹错）；
  保存跟进时日期范围检查器（date_check 段：被检日期须在
  开始~关闭之间，开关与检查字段 JSON 可配）
- **v2.5.1** 更新README，作者联系方式，维护承诺等
- **v2.5.0** 更名"日历表格聚合项目跟进工作台"；日历日期类别全
  配置化（calendar_dates：开始/跟进/关闭/追加的显示名与颜色可配，
  可无限追加自定义日期字段——一个项目多个日历日期的特色由硬编码
  变为配置能力）；README 按设计评估重写定位与设计哲学
- **v2.4.1** 开源版精简：根目录仅提供全选模板 xlsx（周报模板保留在
  JSON、不发 xlsx 文件）；内置周报默认列兜底
- **v2.4.0** 开源版：新增 example/ 形态模板（求职、实验记录本）；
  根目录 fields.json 精简为必要模板；README 重写开头与联系方式
  （zifeng.xu@foxmail.com，欢迎捐赠/模板定制/咨询）
- **v2.3.0** db_split 输出文件名配方 JSON 化（split.components 四成分
  可排序 + prefix 前缀）；build_exe.ps1 全面重制（六件套全收录）
- **v2.2.0** 更名"日期表格聚合项目管理框架"（日历与表格聚合界面）；
  还有N条弹窗返回自动刷新；新增 db_split 按键分拆器（团队轮转分发
  环节）；db_analysis 占位；客户模板中性化命名；README 全面重构 +
  JSON 逐条详解
- v2.1.x 数据层 SQL 化（翻页式，30万启动约5秒）；列宽只增不减；
  默认排序 JSON 化（有误兜底 id 倒序）；日历弹窗统一数据入口
- v1.6.x 日期区间筛选；日历跟随筛选；批量赋值器 db_assign
- v1.5.x 周报模式；周报清洗器；PyInstaller；发布检查制度
- v1.4.x 周报只读视图化；标准/全选模板
- v1.3.x 单包发布；子模块化；LICENSE（MIT, Ken）
- v1.2.x 显示列可配（display_mainsheet）
- v1.1.x 历史穿越；db_copy/db_append
- v1.0.x 快照追溯、日历、搜索红点、筛选排序、模板、默认值、
  备份、通知
