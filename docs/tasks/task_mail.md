# 任务：mail 模块（发信 / 收信 / 流水账 / 日报改版）

> 最后核对：2026-12-07（v6.20.0 基线）
> 验证方式：`uv run python -m pytest tests/test_runlog_mailer.py tests/test_mail_log.py -q`
> 用途：动邮件相关的东西先读这里；口径与"哪些能做、哪些只留接口"都在本文。
> 相关红线：AGENTS ①-11（不读仓库外配置）、②（危险动作）、⑨（可变框架）
> 安全与边界评审（结论 + 待拍板）：[../mail-review.md](../mail-review.md)

## 1. 定位

mail 是**独立工具模块**（`pm_workbench/tools/mail`），一句话：
**把待跟进摘要发到邮箱，并（可选）从邮箱读回指令改库**。

产品承诺不变：不联网监听端口、不上传数据、无遥测。邮件是唯一进出口。

## 1.1 适用 / 不适用

- **适用**：改发信/收信逻辑、改日报内容与区块、加减远程命令、改 mail.json 配置键、
  动邮件流水账。
- **不适用**：改 `fields.json` 结构与校验 → [task_fields_config.md](task_fields_config.md)；
  改配置体系与 `quick_config` → [task_config.md](task_config.md)；
  改库结构 → [task_db_migrations.md](task_db_migrations.md)。

## 2. 现状（v6.20.0）

| 能力 | 实现 | 备注 |
|---|---|---|
| 发信 | `mail_core.send()` | SMTP + TLS（ssl/starttls），`tls=none` 有明文护栏（非本机拒绝） |
| 预览 | `mail preview` / `mail send --dry-run` | 只打印，不发 |
| 体检 | `mail check [--connect]` | 连一次不发信 |
| 常驻 / 计划任务 | `mail serve` / `mail schedule install` | 只在工作日发（`weekdays_only`） |
| 流水账 | `mail_log.record()` + `mail log` | 一行一条纯文本，只追加，`grep` 可读（见 §6） |
| **收信** | **没有** | 全仓无 `imaplib` / `poplib` |

配置在 `<BASE_DIR>/mail.json`（已 gitignore：含第三方授权码）。`fields.json` 管业务形态，两者不混。

## 3. 每日/每周报告邮件（**改版口径**）

### 3.1 安全口径（硬性）

**正文里不得出现任何项目级信息**：不出现项目标题、客户名、产品名、项目 id、跟进正文片段。
只允许出现**类型与数量**：分档名、阶段名、月份、计数、百分比、天数阈值。

理由：邮件正文对服务商与邮箱长期可见；日报是"每天的例行推送"，不值得带业务明细。

> 现状与差距：`build_digest()` 现在会列「逾期：<项目标题>（N 天）」最多 10 条，
> **改版时要删掉这段**，换成计数。

### 3.2 内容区块（全部可配置开关）

`mail.json` 新增：

```json
"digest": {
  "sections": ["due", "health", "stats", "funnel", "trend"],
  "max_lines_per_section": 8,
  "trend_months": 3
}
```

| 区块 | 内容（只出数字） | 数据来源（复用 compute 层，别解析 CLI 文本） |
|---|---|---|
| `due` | 逾期 / 今天 / 本周 / 未排期四个计数 | `db.due_projects()` |
| `health` | 距上次跟进天数分档计数 + "停滞"条数 | `db_analysis/algo_health.compute()`；分档来自 `fields.json` 的 `analysis.health.buckets`、`stale_days` |
| `stats` | 本周 vs 上周：新增 / 跟进 / 关闭三个计数与增减 | `db_analysis/algo_stats.compute()` |
| `funnel` | 各阶段项目数与相邻阶段转化率（阶段名来自 `status` 的 choices） | `db_analysis/algo_funnel.stages()` |
| `trend` | 近 N 个月：每月新增 / 跟进 / 关闭计数（+ 环比） | `db_analysis/algo_trend.months()` 与 `delta()` |

渲染规则：纯文本窄表，数字右对齐；某区块无数据就写一句"（无）"，不要空段落；
区块顺序按 `sections` 数组；`max_lines_per_section` 限制漏斗/趋势的展示行数。

### 3.3 主题与落款

- 主题：`<subject_prefix> 待跟进 逾期3/今天2/本周5`（仍是计数，不带项目）
- 落款固定一句："—— 由 pm_workbench 自动发送；回复不进系统（要改数据请用 §4 的两个命令）。"

## 4. 远程命令（**只开两个**）

已注册专用邮箱（收信只用它）。**本期只实现两个命令**，其余一律只留函数接口。

### 4.1 启用的命令

| 命令 | 用途 | 回信 |
|---|---|---|
| `模板`（别名 `template`） | 要一份"新建填写模板" | 回一份照着填就能用的模板（字段来自 `fields.json`：`label`、是否多行、choices） |
| `新建`（别名 `new`） + 正文 | 建一个新项目 | 回"已新建 + 项目 id 前 8 位 + 状态 / 下次跟进" |

`新建` 的必填字段（v6.23.3，配置驱动、不写死字段名）：字段项里写
`"required": true` 的即为必填；一个都没写时回落到 `calendar_dates` 里 `start`
类别绑定的日期字段（通常就是"开始日期"）。缺必填字段 → **整封拒收、不写库**，
回信点名缺哪个。

`模板` 的样子（由配置生成，不写死字段名）：

```text
主题：pm_workbench NEW <你的口令> [标识]
正文：每行一个 键=值（键用中文列名就行）

客户=
产品=
开始日期=
```

回填后回信即可；字段键认 `fields.json` 的 `name` / 中文 `label` / 导入别名表；
值走 `validate_snapshot_fields()`，报错回信指到字段。

### 4.2 只留接口、不响应

以下命令**留函数签名与配置位**，`enabled=false` 时收到对应指令只回一句
「这条命令没启用（mail.json 的 remote.commands）」，**不执行、不写库**：

| 命令 | 现状 |
|---|---|
| `跟进`（FOLLOW） | 代码与测试保留，**当前不开放**：`COMMANDS` 标 `implemented=false`，配置里写 true 直接报错 |
| `查` | 有解析函数与查询函数，默认关闭 |
| `报表` | 不是邮件动词，只有 CLI 的 `mail reports`；老配置里的 `reports` 键静默忽略 |

### 4.3 启用哪些命令也由 mail.json 决定

```json
"remote": {
  "enabled": true,
  "mode": "dry-run",
  "mailbox": "you@your-mail.com",
  "allowed_senders": ["you@qq.com"],
  "token": "<16 位，mail remote gentoken 生成>",
  "commands": {"template": true, "new": true,
               "follow": false, "list": false},
  "folder": "INBOX",
  "processed_folder": "pm_workbench",
  "poll_minutes": 30,
  "max_per_run": 20
}
```

规则：`remote.enabled=false` → 完全不收信；某命令 `false` → 不执行只回"未启用"；
`mode=dry-run` → 全部只回"将会做什么"，一个字节不写库。

### 4.4 身份校验（三道关，缺一不可）

| 关 | 做法 | 失败时 |
|---|---|---|
| 白名单 | `allowed_senders` 精确地址（大小写不敏感），不做域名通配 | **丢弃、不回信**（避免被探测邮箱活性） |
| 口令 | 写在**主题**里（`pm_workbench 动作 口令 [标识]`），**固定 16 位**（v6.24.0）；`hmac.compare_digest` 比较 | 回信"口令不对"，不执行；长度不对也拒（回信带"重新生成"） |
| 认证头 | 服务商写的 `Authentication-Results`：`spf`/`dkim` 明确 fail → 丢；头不存在 → 记日志放行 | 同上 |

另外**一律拒绝**：`Auto-Submitted` / `Precedence: bulk|auto_reply`、带 `List-Id`、
**转发信**（`Resent-From` 或正文出现转发分隔线）。收件人校验：`To`/`Cc` 必须含
`remote.mailbox`；纯 Bcc 投递拒绝。

### 4.5 威胁模型（v6.24.0 定稿）

**信什么、不信什么**

| 威胁 | 现状 | 是不是设计取舍 |
|---|---|---|
| 邮件在服务商处被读 | 传输 TLS，内容明文；**口令在主题里**，永久留在账号的"已发送" | 是（换通道才能根治） |
| 邮箱账号被攻破 | 攻击者拿到口令与全部历史指令 = 完全控制 | 是；恢复 = 换口令 + 删本机凭据 + 改邮箱密码 |
| 同一封重投 | `Message-ID` 去重（先落标记再写库） | 已解决 |
| 改过 Message-ID 的旧信重投 | `remote.max_age_hours`（**默认 72 小时**，0 = 不检查） | 已缓解，粗粒度 |
| 白名单地址被伪造 | `Authentication-Results` 里 spf/dkim/dmarc 任一 fail 就丢；头不存在则记日志放行 | 依赖服务商写这个头 |
| 口径被穷举 | 口令固定 16 位（64 bit），错口令每小时只回一封 | 已解决 |
| 日志泄漏内容 | `DENY_KEYS` 拦正文/主题/字段值/口令；地址打码；Message-ID 存哈希 | 已解决 |

**明确不做**（要动之前先改这里）

- 端到端加密（S/MIME / PGP）：收发双方都要配证书，与"手机随手发一封"冲突。
- 指令签名（HMAC）、时间戳 + nonce：工程量 2~3 天，还要手机端每次手打随机串，
  收益是把"被截获指令的可用期"从∞缩到几分钟——单人场景不划算。结论见
  `docs/mail-review.md` §8.1。
- 换个通道（App / 网页）来替代邮件验证：本期不讨论。

**别拆的那一层**：这个邮箱里有厂家来信，正文是外人写的。程序靠
「白名单 + 主题标记 + 口令」把外人挡在外面；如果今后把未过滤的邮件正文喂给会执行
指令的 AI/agent，那层防护就形同不存在。做 agent 集成时必须自己再过一遍 `admit()`。

### 4.5 调度与积压

电脑不常开：开着时 `mail remote watch --interval 30` 每 30 分钟一轮；也可以
`mail remote [get] [--limit N] [--dry-run]` 手动补一轮。
CLI 形状（v6.26.0）：`remote` 是一组动作——不写子命令 = `get`（取一轮），另有
`watch`（常驻）/ `gentoken`（换口令）/ `status`（不联网看开关、口令、锁、上一轮）。
旧写法 `mail watch` → `remote watch`、`remote token` → `gentoken`、`remote run` → `get`，
都在 `main()` 里做 argv 映射（不挂别名子命令，否则 help 里会漏出 SUPPRESS 噪音）。

- **写不写库**：`--dry-run` > `--apply` > `remote.mode`（v6.26.1 起默认听配置；
  以前恒 dry-run，`mode=apply` 等于白写）；
- **配置升级**：`mail.json` 不进 git，版本加的键要靠 `mail config upgrade` 补
  （只补缺、不动已有值；身份/地址类绝不代填；先备份、原子写）。给 mail.json 加新键时
  必须同时确认它能被 upgrade 补上，并在 `check` 里给出可升级提示（v6.27.0）；
- **回执不能丢**（v6.27.1）：写库成功后回信失败 → 回执进 `logs/mail-outbox.jsonl`，
  下一轮先补发；试满 5 次 / 超 48 小时丢弃并记 `reply_drop`。**不要改回"失败就算"**
  ——那等于库改了、邮件已读、用户毫不知情；
- **并发**：同一时刻只跑一轮（`mail-remote.lock`）；**只允许一个 watch**
  （`mail-watch.pid` + 心跳，第二个直接拒绝启动），`get` 可以在 watch 睡着的间隙跑；
- 按收信时间**正序**处理；每轮最多 `max_per_run` 封；
- **先落 `Message-ID` 日志、再回信**：回信失败也不能重复执行；
- 每轮结束记一笔「本次 N 封 / 还有 M 封指令待处理」；**M 只数主题带标记的未读**（厂家来信是未读但永不执行，数进去会误导）。

### 4.6 收信服务器的兼容性退让（v6.25.2）

不同 IMAP 服务商对命令写法容忍度差很多，**不能假设 RFC 写了就都认**：

| 现象 | 原因 | 现在的做法 |
|---|---|---|
| `UID command error: BAD [b'invalid command or parameters']` | QQ/163 一类不认 `(UNSEEN SUBJECT "x")` 的括号分组；imaplib 对 BAD 是**抛异常**，对 NO 才是返回元组 | SEARCH 依次退：`UNSEEN SUBJECT "x"` → `(UNSEEN SUBJECT "x")` → `UNSEEN`（本地再按标记过滤） |
| 单封取不到 | 服务器不认 `BODY.PEEK[HEADER] BODY.PEEK[TEXT]` 的分段取 | 只跳这一封，记 `remote_skip reason=fetch_error` |
| 整轮报错 | 网络抖动 / 邮箱被别的客户端占着 | `mail watch` **不退出**：终端打一行、流水账记 `ERROR`，下一轮重试 |

两条硬规矩：① 所有 `conn.uid(...)` 都要能被 `imaplib` 的异常包住（`_search()` /
`_fetch_one()` 就是这个包），否则一个 BAD 就把常驻打死；② 任何失败都要落
`mail_log`（`remote_err` / `remote_round`），**只打终端等于没记**。

## 5. 报表邮件归档（可选，最后做）

`mail reports [--since 30d]`：把主题带 `subject_prefix` 的**自己发出的**报表邮件取回，
正文落 `exports/mail-reports/YYYY-MM-DD.txt`，周报 xlsx 附件一并落盘。默认关闭
（`remote.commands.reports=false` 与 `mail reports` 都按需开）。

## 6. 流水账（已实现，v6.20.0）

- 文件：`logs/mail-YYYYMMDD.log`，**一行一条纯文本**，只追加不覆盖，保留 30 天
- 格式：`时间 级别 事件 k=v ... pid=N`
- 事件名约定：`send` / `preview` / `digest` / `check` / `serve_start` / `skip` /
  `schedule` / `remote_reject` / `remote_ok` / `remote_err`
- 查询：`mail log [--days N] [--event E] [--level L] [--limit N] [--stats] [--prune]`，
  也可以直接 `grep ERROR logs/mail-*.log`
  > 期望：退出码 0、打印到 stdout；`grep ERROR` 能命中同一条失败；
  > 日志里不出现任何项目标题 / 客户名 / 口令（见下面的隐私段）
- **隐私红线（代码强制）**：`DENY_KEYS` 丢弃正文/主题/字段值/口令/附件名；
  邮箱打码成 `a***@example.com`；Message-ID 只存 12 位哈希；单值超 120 字截断

## 7. 安全红线（实现必须守）

1. 只读 `remote.folder`；不下载附件（§5 的归档除外，且只从**自己发出的**邮件取）；不解析 HTML。
2. 发件人三道关 + 收件人校验 + 拒绝转发/自动回复/列表邮件（§4.4）。
3. 邮件内容一律不可信：字段名必须来自 `fields.json`；值走 `validate_snapshot_fields()`；
   SQL 全参数化；绝不拼 shell / 路径。
4. 写库只走 `Database` 公开方法（快照父指针、FTS、回收站语义自动正确）。
5. 限流：每封 ≤1 条指令、每轮 ≤20 封、每小时 ≤20 次写操作、每天 ≤50。
6. **专用邮箱**：IMAP 授权码通常能读整箱邮件，禁止用常用邮箱；文档与配置示例都要写这句。
7. 日志不记内容（§6）；回信回显字段值截断 200 字。

## 7.1 变量（执行前替换）

| 记号 | 含义 | 从哪儿来 |
|---|---|---|
| 〔邮箱地址〕 | 专用收信邮箱 | 已注册；填 `remote.mailbox` |
| 〔IMAP 主机〕 | 服务商收信服务器 | 待你提供（QQ/163/自建） |
| 〔token〕 | 16 位随机串（`mail remote gentoken` 生成；64 bit） | mail.json 的 `remote.token` |
| 〔N〕 | 展示行数 / 月数等阈值 | `digest.max_lines_per_section`、`digest.trend_months` |

## 8. 分步实施

| 步 | 内容 | 验收 | 估时 |
|---|---|---|---|
| **P1** | `inbox_core`（IMAP 取未读/标记/移动）+ 三道校验 + `模板` 命令 + `mail remote --dry-run` | 发一封 `模板`，收到模板；白名单外/口令错/转发信都没反应或明确拒绝；库不动 | 1 天 |
| **P2** | `跟进` 命令：项目定位（8 位 id → 标题 → 关键词）+ 歧义回信 + `apply` 写入 | 手机发一封，桌面端能看到新快照（带父指针、进 FTS） | 1 天 |
| **P3** | **日报改版**（§3）：去掉项目标题，只出计数；五个区块可配置 | `mail preview` 正文里不出现任何项目标题/客户名；关掉某区块后该段消失 | 0.5 天 |
| **P4** | `mail watch --interval 30` + `mail schedule` 接入 + 积压调优 | 攒 20 封按序处理、不重复；回信带积压数 | 0.5 天 |
| **P5** | `mail reports` 报表归档（可选） | 近 7 天报表落到 `exports/mail-reports/` | 0.5 天 |

合计约 **3.5 天**。P1 不通（收信/校验）后面都不用做；P3 可以独立先做（不依赖邮箱）。

## 8.1 失败与例外

| 现象 | 处置 |
|---|---|
| 收信登录失败（授权码过期） | 不发回信；日志 `remote_reject reason=auth`；提示重新生成授权码（专用邮箱） |
| IMAP 不允许建 `processed_folder` | 退化为只标记已读，日志里 `moved=false` |
| 服务商不给 `Authentication-Results` 头 | 记 `auth_headers=none` 后放行（白名单 + 口令仍在） |
| 同一封邮件被重复投递 | 按 `Message-ID` 哈希跳过，日志 `duplicate=true`，不再回信 |
| 指令解析失败 / 字段不认识 | 回信列出可用键与示例，**不写库** |
| 写库失败（库被占用等） | 回信说明原因；`Message-ID` 不落日志 → 下次还会重试 |

## 9. 验收清单

- [ ] 日报正文零项目信息：`grep` 不到任何项目标题、客户名、项目 id
- [ ] `digest.sections` 增删区块后，`mail preview` 的输出跟着变
- [ ] 白名单外发信 → 无回信、无写库、日志只有 `remote_reject` 一条
- [ ] 口令错 → 回信"口令不对"，库不变
- [ ] `模板` 回信里的字段与 `fields.json` 一致（改配置后模板跟着变）
- [ ] `新建` 缺必填字段（默认开始日期）→ 整封拒收、回信点名、库不变
- [ ] 同一封邮件重跑一次 → 不重复写（`Message-ID` 日志生效）
- [ ] `remote.commands.new=false` 时发 `新建` → 回"未启用"，库不变
- [ ] 日志无正文、地址打码、超长截断

## 10. 待补信息

1. 专用邮箱地址与 IMAP 服务商（QQ / 163 / 自建？）——配 `remote.mailbox/host` 用
2. ~~`remote.token` 的生成方式~~ → 已定：`mail remote gentoken` 生成 16 位
3. 日报的发送频率：仍按 `weekdays_only`（工作日每天一封）？
4. `跟进` 成功后回信的摘要粒度：只回"已记录 + 快照 id"，还是回该项目的字段摘要？
5. 报表归档要不要连周报 xlsx 附件一起落盘

## 11. 变更记录

- 2026-12-09：v6.25.2 收信兼容性（SEARCH 三级退让、单封 FETCH 失败跳过、
  `mail watch` 一轮失败不退出）+ 收信错误进流水账（`remote_err` / `remote_round`）；
  新增 §4.6。
- 2026-12-08：v6.24.0 口令固定 16 位（旧 8~15 位配置报错并提示重新生成）；
  `max_age_hours` 默认值 0 → 72；`mail config --check` 对明文授权码给迁移提示；
  新增 §4.5 威胁模型（含"明确不做"清单与 agent 集成的防线要求）。
- 2026-12-07：建文件。汇总此前讨论：只开两个远程命令（模板 / 跟进）、其余留接口；
  日报改版为零项目信息、五区块可配置；流水账已落地（v6.20.0）；收信仍是空白。
