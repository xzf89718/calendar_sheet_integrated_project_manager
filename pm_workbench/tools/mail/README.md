# mail —— 待跟进摘要邮件

把"逾期 / 今天 / 本周"三档待跟进发到邮箱。配置是**独立一份 `mail.json`**
（与 `fields.json` 同目录，已 gitignore，含凭据不外传）。

```bash
mail init                  # 生成 mail.json 模板
mail config --protocol imap --host imap.qq.com \
     --user me@qq.com --password "第三方授权码" --to me@qq.com
mail check [--connect]     # 体检配置；--connect 顺带试连一次（不发信）
mail test                  # 先发一封测试邮件，确认配置与网络通
mail preview               # 只打印要发的正文（`mail send --dry-run` 等价）
mail send                  # 发一次
mail serve --at 09:00      # 常驻：每天 09:00 发一次（Ctrl+C 退出）
mail schedule install --at 09:00   # 挂进系统计划任务（Windows schtasks）
mail schedule status                # 看状态（未注册会告诉你怎么装）
mail config --any-day              # 周末也发（默认为只在工作日）
mail schedule pause / resume        # 暂停 / 恢复（只想跳过今天：今天 pause、明天 resume）
mail schedule uninstall             # 卸掉
```

**不带子命令只打印用法**（退出码 2）——v6.19.3 起这样，此前默认当 `send`，
setup 完顺手敲一个 `mail` 就会真发一封。要发信请显式写 `mail send`。

- `protocol` 支持 `imap`（默认 993）/ `pop3`（995）/ `smtp`（465），发信一律走 SMTP；
  `smtp_host` 不填就把 `host` 里的 `imap.`/`pop.` 换成 `smtp.`
- `password` 填**邮箱第三方授权码**（QQ/163 在网页端"设置-账户"生成），不是登录密码
- 每次发送都记一笔到 `logs/run-YYYYMMDD.log`；失败转成「问题 + 怎么办」，
  并写 `logs/error-*-expected.log`

## 事后怎么改

```bash
mail config --subject-prefix "[周跟进]"   # 只改某一项，其余保持
mail init --force                        # 推倒重来（会覆盖凭据）
mail check --connect                     # 改完先体检，再等下一次定时发送
```

## 只在工作日推送（默认）

`mail.json` 里 `"weekdays_only": true`（模板默认开）：周六周日 `mail send` / `mail serve`
直接跳过并记一笔 `run-*.log`；`mail schedule install` 注册的是
**每周一~周五**的任务（schtasks `WEEKLY /D MON..FRI`，cron `* * 1-5`），周末根本不会启动。

想周末也发：`mail config --any-day`（会改成 DAILY / `* * *`）。手工 `mail send` 不受限制。

## 计划任务

`mail schedule install --at 09:00` 在 Windows 上注册名为 `pm_workbench_mail` 的每日任务，
跑的是 `"<当前解释器>" -m pm_workbench.tools.mail send`（不依赖 PATH 上的短命令）。
macOS/Linux 不擅自改 crontab，`mail schedule status` 会把该加的那行打出来，自己 `crontab -e` 粘进去。

事后调整：改时间就重跑一次 `install --at 18:30`（同名覆盖）；临时不想发用 `pause`，
第二天 `resume`；彻底不要用 `uninstall`。

## 日报内容：只出计数（v6.21.0）

每日/每周摘要邮件**不含任何项目信息**——没有项目标题、客户名、产品名、项目 id。
邮件正文对邮箱服务商和收件箱长期可见，日报不值得带业务明细；要看具体项目请开电脑。

五个区块，`mail.json` 的 `digest.sections` 里增删哪项，正文就少哪段：

```json
"digest": {
  "sections": ["due", "health", "stats", "funnel", "trend"],
  "max_lines_per_section": 8,
  "trend_months": 3
}
```

| 区块 | 内容 | 数据来源 |
|---|---|---|
| `due` | 逾期 / 今天 / 本周 / 未排期 四个计数 | `db.due_projects()` |
| `health` | 距上次跟进天数分档计数 + 停滞条数 | `algo_health.compute()`，分档取自 `fields.json` 的 `analysis.health.buckets` |
| `stats` | 本周 vs 上周：新增 / 跟进 / 关闭 及增减 | `algo_stats.compute()` |
| `funnel` | 各阶段数量与转化率（阶段名是配置里的类型） | `algo_funnel.stages()` |
| `trend` | 近 N 个月新增 / 跟进 / 关闭 | `algo_trend.compute()` |

```bash
mail preview     # 先看渲染结果（不需要凭据填全）
```

> 期望：输出里 grep 不到任何项目标题 / 客户名 / 项目 id；`digest.sections` 改完再 preview，
> 对应段落消失或出现。

## 图形界面：`mail gui`（v6.22.6）

一个独立窗口，两个页签——**不用记命令行**：

```bash
mail gui            # 配置编辑器 + 流水账查看器
mail gui --path D:/别处/mail.json
```

**配置页**能改：收信/发信服务器与端口、加密方式、主题前缀、三个开关
（只在工作日发 / 允许明文 SMTP / 允许环境变量供密码）、远程收信的
邮箱地址/文件夹/模式、日报区块勾选。

凭据区有两个按钮：
- **设置授权码…**：弹窗输入（`*` 掩码），直接存进系统凭据管理器，文件里的
  `password` 字段清空
- **明文迁移到凭据管理器**：等价于 `mail config --migrate`

底部三个按钮：
- **保存配置**：先过 `validate()`，有问题不保存并指出来；保存前自动备份
  `mail.json.<时间戳>.bak`
- **预览日报**：用当前勾选的区块渲染一份正文（不联网、不发信）
- **测试连接**：等价于 `mail check --connect`，验证端口/TLS/授权码

**流水账页**按「最近 N 天 + 级别」过滤 `logs/mail-*.log`，顶部显示总数与异常数。

> 期望：`mail gui` 打开后改主题前缀 → 保存 → 窗口提示「已保存」且目录里多一个
> `mail.json.<时间戳>.bak`；把级别选成 ERROR 后只剩失败记录。

## 流水账：`mail log`（v6.20.0）

每次发信、预览、体检、常驻启动、跳过周末都会往 `logs/mail-YYYYMMDD.log` **追加一行纯文本**
（保留 30 天）。格式和 `logs/run-*.log` 一样，`grep` 直接看：

```text
2026-12-07 15:06:09 INFO  send  host=smtp.qq.com tls=ssl to_count=2 elapsed_ms=88 pid=36164
2026-12-07 15:06:09 ERROR send  reason=auth host=smtp.qq.com pid=36164
2026-12-07 15:06:10 INFO  skip  reason=weekend pid=36164
```

一行里能看出：**什么时间、哪个动作、成功还是失败（级别）、影响多少条、花了多久、哪个进程**。
`grep ERROR`、`grep remote`、`grep 2026-12-07` 都能直接用。

```bash
mail log                        # 今天的明细（新的在前）
mail log --days 7               # 最近 7 天
mail log --event send           # 只看某个事件：send / digest / preview / check /
                                #   serve_start / skip / schedule /
                                #   remote_ok / remote_err / remote_reject /
                                #   remote_skip / remote_round / reply_failed
mail log --level ERROR          # 只看失败的
mail log --stats --days 7       # 按天汇总：总条数 / 正常 / 异常 / 各事件计数
mail log --prune                # 顺手删掉 30 天前的流水账
```

有异常时，明细前面会先给一句汇总：`最近 1 天：37 条，其中异常 2 条（只看异常：
mail log --level ERROR）`——不至于被一堆 INFO 淹掉。

**收信这条链路也记**：连不上服务器、服务器回 BAD、单封取信失败、整轮异常，
都会落一条 `ERROR`（事件 `remote_err` / `remote_round`），常驻下一轮会自己重试。
以前这些只往终端抛，`mail log` 里一条都没有（v6.25.2 修）。

**回信也记**（v6.28.6）：成功一条 `reply_ok`，失败一条 `reply_failed`，入队 `reply_queued`、
补发 `reply_retry` / `reply_retry_ok` / `reply_drop`。只记 Message-ID 哈希——
主题里带口令、正文是回执，两者都不进流水账。

**只追加不覆盖**：按天分文件，永远往后写，不会回头改旧行；同一事件发生两次就是两行。

**隐私红线（写死在代码里）**：邮件正文、主题、字段值、附件名、口令 **一律不写**；
邮箱地址只留首字母 + 域名（`a***@example.com`）；Message-ID 只存 12 位哈希；
值里带空格或等号会自动加引号，单条超过 120 字截断。所以这份日志可以放心留在机器上、
也可以直接贴给作者排障。

写盘失败一律静默——日志坏了不能连累发信。

## 安全边界（传什么、谁看得见）

**传输是加密的，内容是明文**——这是 SMTP 邮件的常态，不是本工具的疏漏。

- **传输层**：`tls` 决定这一段怎么走。程序用 `ssl.create_default_context()`
  （系统证书库校验、校验主机名、最低 TLS 1.2），具体算法由 OpenSSL 与服务器协商，
  不自己指定。它保护的是"你 → 邮件服务器"以及"服务器 → 对方服务器"这两段。
- **正文**：不加密、不签名，就是 `text/plain`。落到你服务商的存储、再落到对方邮箱里，
  都是明文。想要端到端加密得用 S/MIME 或 PGP，本工具**没做**（个人自用场景，
  收发双方都得配证书/密钥，成本不划算）。
- **结论**：摘要里有客户名、产品、跟进要点。**邮件服务商看得见这些内容**，
  对方邮箱也一样。需要保密的材料别指望这封邮件。
- **凭据**：v6.22.0 起授权码存**系统凭据管理器**（`mail config --ask-password`），
  `mail.json` 里不再有明文；旧配置用 `mail config --migrate` 搬过去。
  环境变量 `PW_MAIL_PASSWORD` 默认关闭，要用得显式 `allow_env_password: true`。
  还留在 `mail.json` 明文里的（`password_source: file`）会被 `mail config --check`
  提示一句——提示不阻止使用，是给老配置的迁移提醒。

**远程指令通道的威胁模型**（v6.24.0 写清，别指望它更多）

- **口令在主题里，服务商永远看得见**，而且它会长久留在你账号的"已发送"里。
  keyring 保护的是本机这一份，**保护不了邮箱服务端那一份**。想少暴露就定期
  `mail remote gentoken` 换一个（换完旧口令立刻失效）。
- **邮箱账号被攻破 = 全丢**：攻击者能读到你过去所有指令（也就拿到了口令），还能
  直接发指令。这跟邮件这个通道绑死，本工具不解决。发现异常就三步：换口令
  （`mail remote gentoken`）、删本机凭据（`mail config --forget-password`）、
  改邮箱密码并踢掉所有登录设备。
- **重放**：同一封重投按 `Message-ID` 挡；改过 `Message-ID` 的旧信靠
  `remote.max_age_hours`（默认 72 小时）挡。它是粗粒度防线，不是防伪造。
- **不做**：端到端加密（S/MIME、PGP）、指令签名（HMAC）、时间戳 + nonce。
  这几样都要手机端配合，和"手机随手发一封邮件"的核心诉求冲突，结论见
  `docs/mail-review.md` §8.1。
- **别把整个收件箱喂给 AI/agent**：这个邮箱里有厂家来信，正文是别人写的。
  程序这边只认「白名单发件人 + 主题标记 + 口令」，天然免疫；但你要是把未过滤的
  邮件正文塞进一个会执行指令的助手，那些正文就变成了输入——这层别自己拆掉。

## 凭据怎么存（v6.22.0，keyring 必装）

授权码存进操作系统的凭据管理器（Windows 凭据管理器 / macOS Keychain /
Linux Secret Service），`mail.json` 只留 `password_source` 说明从哪儿取。

```bash
mail config                                   # 打印生效配置（口令打码，密码只报来源）
mail config --explain remote.token            # 这个键干什么、能填什么
mail config --check                           # 只校验 JSON 与规则，不连接
mail config --user me@qq.com --ask-password   # 交互输入：不回显、输两次比对，直接进凭据管理器
mail config --migrate                         # 旧明文一键搬进凭据管理器并清空文件字段
mail config --forget-password [--yes]         # 删掉凭据管理器里的授权码（会先问 y/N）
mail config upgrade                           # 补齐新版本加的配置键（= --upgrade，先备份）
mail config upgrade --dry-run                 # 只列出要补哪些键，不写盘
mail check                                    # 连一次试试（--connect），会打印「授权码来源」
```

### `mail config upgrade`：mail.json 不进 git，怎么跟上新版本（v6.27.0）

`mail.json` 是**本机文件、不进仓库**，所以版本更新给它加的键（`remote.max_age_hours`、
`digest.trend_months`、`remote.commands.*` …）不会自己出现在你的旧文件里。升级规则：

- **只补缺的键，一个已有值都不动**；每个键用的都是代码里的真默认值，补完行为不变
- **身份与地址类绝不替你填**（`host` / `port` / `user` / `password` / `smtp_host` /
  `smtp_port` / `to` / `from`）——补一个 `me@qq.com` 的占位地址比缺着更糟
- 先备份成 `mail.json.bak_时间戳`（已 gitignore），原子写，写完再跑一遍校验；
  校验还有问题会列出来，并说明"不是升级造成的"
- 第二次跑就是「已经是最新，没有要补的键」（幂等）
- `mail config --check` 通过后会提示一句「有 N 个新版本加的键没配（不影响使用），
  跑 `mail config upgrade` 可补齐」——不报错、不挡人

> 期望：`mail config upgrade` 之后 `mail config --check` 不再出现那条提示；
> 再跑一次 upgrade 输出「已经是最新」。

`mail config` 的定位和 `quick_config` 对 `fields.json` 一样：**配置出问题时给人话，
而不是让人去翻 JSON**。没填全也能看——排障时正是这个状态。

解析顺序：**keyring → 环境变量（默认关）→ `mail.json` 明文兜底**。
取不到密码会报「取不到邮箱授权码」并列出三条路。

> 期望：`--migrate` 之后 `mail.json` 里 `password` 为空、`password_source` 是 `keyring`。

## 远程收信：只开两个命令（v6.22.1）

程序可以读你自己的邮箱，执行**两个**指令：`template` 与 `new`。

动词和 `workbench_ui` 的子命令**同名**，好记：

| 动词 | 对应 workbench_ui | 本期 |
|---|---|---|
| `NEW` | `workbench_ui new` | ✅ 开 |
| `FOLLOW` | `workbench_ui follow` | ⛔ 关（留接口） |
| `LIST` | `workbench_ui list` | ⛔ 关（留接口） |
| `TEMPLATE` | ——（邮件专属：要一份填写模板） | ✅ 开 |

中文（新建 / 跟进 / 查 / 模板）仍可当别名用，但文档一律用英文。

```json
"remote": {
  "enabled": true,
  "mode": "dry-run",
  "mailbox": "pm-x7k2@your-mail.com",
  "allowed_senders": ["you@qq.com"],
  "token": "<mail remote gentoken 生成>",
  "subject_tag": "pm_workbench",
  "commands": {"template": true, "new": true,
               "follow": false, "list": false, "reports": false},
  "folder": "INBOX", "processed_folder": "pm_workbench",
  "poll_minutes": 30, "max_per_run": 20
}
```

**处理完的信去哪**（v6.28.7/6.28.8）：**先标已读、再挪**进 `remote.processed_folder`
（默认 `pm_workbench`）——顺序不能反，`COPY` 会连旗标一起复制，不先标的话归档副本
还是未读、看着像没处理。挪不了就只标已读；被忽略的（厂家来信等）原封不动。**发出去的回信也 APPEND 一份**到同一个夹，
所以那一夹里"问"和"答"是成对的，翻历史不用两边找。

**去重**：处理前先落 Message-ID 标记。v6.28.7 修了一个真 BUG——以前写成
`hash(hash(id))` 而查询比的是 `hash(id)`，去重实际没生效（只因为处理完就归档、
下一轮检索看不到它）；同一封重投或归档失败时就会重复执行。现在同轮重复投递也会当场认出。

**回信挂在原邮件下面**（v6.28.2）：`In-Reply-To` = 原信 `Message-ID`，
`References` = 原信自己的引用链 + 原信，主题加 `Re: ` 前缀（并保留标记）。
所以在 Outlook / QQ / 163 里看到的是一来一回的会话，不是一封孤零零的新邮件。
原信没有 `Message-ID` 时没法串会话，这时才退化成普通新信。

**主题必须带标记**（`remote.subject_tag`，默认 `pm_workbench`）。这个专用邮箱里还会有
大量**厂家来信**，所以：

- 程序检索时就带条件：`UID SEARCH UNSEEN SUBJECT "pm_workbench"`——厂家信连正文都不拉
- 没标记的信**静默忽略**：不回信、不写库（给厂家回「主题格式不对」等于骚扰）
- 邮箱里也可以自己配一条过滤器「主题包含 pm_workbench → 移到某文件夹」，两边都筛

标记支持三种写法：`pm_workbench NEW …`、`[pm_workbench] NEW …`、`【pm_workbench】NEW …`。

**主题格式：`pm_workbench <动作> <口令> [标识]`**——口令**固定 16 位**（`mail remote gentoken`
生成）；标识是**不带空格**的一段文字（项目 8 位 id 或标题关键词），方便在邮箱列表里一眼
认出是哪条。正文不再写口令。旧配置里 8~15 位的口令已不再接受，重新生成一次即可。

```text
主题：pm_workbench TEMPLATE K7p2Xq9v
正文：（空着就行）
```

```text
主题：pm_workbench NEW K7p2Xq9v 甲方报价单
正文：
客户=甲方集团
产品=报价单
开始日期=2026-12-08
```

`TEMPLATE` 的回信长这样（v6.28.9）：**解释与可选值全在开头，字段区只留"列名="**；
有 `fields.json` 默认值的才填在等号后面，其余一律空着，照着填就行。

```text
主题：pm_workbench NEW <你的口令> [标识]
（标识可选：不带空格的一段文字，方便在邮箱里认）

正文：每行一个 键=值（键用中文列名就行）；等号后面可以留空。
日期写成 2026-10-25（也认 2026/10/25）；整数、数字照常写。
必填：开始日期
可选值：
  状态：跟进中 / 成单 / 关闭
（FOLLOW 与 LIST 暂不开放；远程只做「新建项目」）

—— 下面每行填在等号后面；有默认值的已经填好：
开始日期=
终端客户=
城市=
状态=跟进中
成单概率(%)=30
```

示例用的标记就是你配的 `remote.subject_tag`（以前这里写死成 `pm_workbench`）。

**正文与会签名的边界**（v6.28.8）：正文里非 `键=值` 的部分会兜底进「跟进记录」，
**但只要你显式写了 `跟进记录=`（哪怕空），就以它为准**——签名不会再顶进去。
签名里的 `手机：138…`、`地址: …` 这类冒号行会当作正文，不会触发「不认识的字段」；
只有 `字段=值` 的未知键才报错（防字段名写错）。

`NEW` 的值会**按 `fields.json` 校验**（v6.28.3）：类型（整数/数字）、选项（choice/status）、
日期是否真实存在、以及 `date_check` 的日期范围。有任何一处不对就**整封拒收、不写库**，
回信一次列全所有问题（`这封邮件有 3 处要改 / 1) …；2) …；3) …`），改好重发即可。

`NEW` 有**必填字段**（v6.23.3）：默认是日历 `start` 类别绑定的日期字段（通常叫
"开始日期"），也可以在 `fields.json` 的字段项里用 `"required": true` 自己指定一个或多个。
少写必填字段 → 整封拒收，回信点名缺哪个，不写库。

```text
主题：pm_workbench FOLLOW K7p2Xq9v 3f9a12cd
正文：
上周已发报价，等回复。
```

主题不带标记 → **直接拒绝**（回信告诉你正确写法）。动词也可以写在正文第一行，
但主题里的标记不能省。回信主题同样带 `pm_workbench`，在邮箱里是一串。

```bash
mail remote status                # 看现状（不联网）：开关 / 口令 / 锁 / 常驻 / 上一轮
mail remote gentoken              # 生成 16 位口令并写进 mail.json（旧名 token 仍可用）
mail remote                       # 取一轮未读：**按 mail.json 的 remote.mode 来**
mail remote get --dry-run         # 这一轮只看不写（覆盖配置）
mail remote get --apply           # 这一轮真写库（覆盖配置）
mail remote watch --interval 30   # 常驻：每 30 分钟一轮（旧写法 mail watch 仍可用）
```

**写不写库的顺序**：`--dry-run` > `--apply` > `mail.json 的 remote.mode`。
以前默认恒为 dry-run，配置里写 `mode: apply` 也得每次加 `--apply`——等于配置白写
（v6.26.1 修）。

`remote` 是一组动作：**不写子命令 = `get`（取一轮）**，另有 `watch`（常驻）、
`gentoken`（换口令）、`status`（排障看现状）。

**同一时间只能有一个 `watch`**：第二个会直接拒绝启动并告诉你占位进程的 pid
（两个一起跑会互相抢锁，每轮一半被"busy"挡掉，两边都像没动静）。而 `mail remote` /
`get` 在 watch 睡着的间隙随时能跑，它只跟"正在处理的那一轮"互斥——撞上了会明说
「另一轮正在跑」，不会假装跑完了。`mail watch`、`mail remote token`、
`mail remote run` 这些旧写法都会在入口自动映射到新名字，脚本与备忘录不用改。

电脑不常开也不要紧：开着的时候 `mail remote watch` 每 30 分钟处理一轮，或者手动
`mail remote` 补一轮。每轮结束会报「本次处理 N 封 / 还有 M 封指令待处理」（**只数主题带标记的未读**，厂家来信不算）——按收信时间
**正序**处理，每轮最多 `remote.max_per_run` 封。

> 期望：`mail remote watch` 启动后打印「常驻中：每 30 分钟收一轮」，每轮一行
> 「HH:MM:SS  本次处理 N 封 / 还有 M 封指令待处理」；某一轮失败会打
> 「这一轮没跑成：…（下一轮自动重试）」并继续。

### 把报表收回本地（v6.22.4）

```bash
mail reports                 # 最近 30 天的日报/周报正文 → exports/mail-reports/
mail reports --since 7d --out D:/备份/邮件
```

按主题前缀（`subject_prefix`）检索自己发出的邮件，**只存正文、不下载附件**；
文件名用邮件日期，方便按时间翻。

**三道身份关**：白名单（外人丢弃、不回信）→ 口令（`hmac.compare_digest`，错就回信说明）
→ 服务商 `Authentication-Results` 里 **spf / dkim / dmarc 任一明确 fail 就丢**。
另外一律拒绝自动回复、邮件列表、**转发信**；`To`/`Cc` 必须含 `remote.mailbox`（纯 Bcc 拒绝）。

> 这三项依赖**收信服务商**在邮件头里写 `Authentication-Results`（QQ/163/Gmail 都写；
> 自建 Postfix 要另装 OpenDKIM/OpenDMARC）。不写就记一条 `auth_headers=none` 放行——
> 真正把关的是白名单 + 口令。SPF 只覆盖信封发件人、DKIM 只覆盖签名域，
> **DMARC 才把 `From` 域名与两者对齐**，所以三项一起挡。

**签名会被剥掉**（v6.22.5）：解析前先切掉邮件签名与引用块（`-- ` / `——` /
`发自我的…` / `Sent from my…` / `在 2026年… 写道：` / `>` 引用行），
只从第一个标记处截断，正文中间的短横线不受影响。

**收信只走 TLS**：`tls: none` 直接拒绝（明文登录等于交授权码），证书用
`create_default_context()` 校验。

**`new` 写库**：`remote.mode=apply` 且 `commands.new` 为 true 时才真写。

**FOLLOW 只写跟进类字段**（`remote.follow_fields`，不写则默认「跟进记录 + 下一个跟进日期」）：
邮件里写客户、金额、阶段这类主数据会被**整封拒绝**并回信列出允许的字段——主数据回工作台改。

**回执带操作 id**：`操作：ab12cd34`（同一封的去重键前 8 位），可在 `logs/mail-*.log` 里定位。

**太旧的邮件不执行**：`remote.max_age_hours`（**默认 72 小时**；写 0 = 不检查）只看 `Date` 头，
是粗粒度防线（可伪造），主要防"翻出几天前的旧指令再发一遍"。

### 回执发不出去怎么办（v6.27.1：本地回执队列）

写库成功、回信失败时，**库已经改了、邮件也已经标记已读**——如果就把这条确认丢了，
你会很久以后才发现"我明明发过，怎么没进库 / 怎么没回信"。

现在：回信失败会把这条回执存进 `logs/mail-outbox.jsonl`（含收件人、主题、正文、
原信 Message-ID），**下一轮开头先补发**。规则：

- 发出去就删；发不出去累加 `attempts`，下一轮再试
- 试满 5 次或超过 48 小时 → 丢弃并记 `reply_drop`（ERROR，带原因）
- 同一条（收件人 + 主题 + 原信 Message-ID）只留一份，不会越堆越多
- 授权码没取到时**不算"试过失败"**，不会把重试次数烧光
- `mail remote status` 会显示「回执队列：N 条待发」；查原因：
  `mail log --level ERROR` 或 `mail log --event reply_retry`

队列文件在 `logs/` 下（已 gitignore），内容是回执正文——**库里有什么它就可能有什么**
（项目 id 前 8 位、状态、下次跟进），不要随手贴出去。

### 收到 `UID command error: BAD [b'invalid command or parameters']`（v6.25.2）

这是**收信服务器不认 SEARCH 的写法**，不是你的配置错。国内邮箱（QQ / 163 一类）常见：
它们不接受 `(UNSEEN SUBJECT "pm_workbench")` 这种括号分组。

程序现在按兼容性往下退，任何一步被拒就换下一种：

1. `UNSEEN SUBJECT "pm_workbench"`（不带括号，最通用）
2. `(UNSEEN SUBJECT "pm_workbench")`（RFC 写法）
3. `UNSEEN`（只筛未读，再在本地按主题标记过滤——结果一样，只是多取几封）

单封 `FETCH` 被服务器拒绝时也只跳过那一封，不连累整轮。常驻 `mail watch` 遇到整轮
失败**不会退出**：终端打一行「这一轮没跑成：…（下一轮自动重试）」，流水账里记
`ERROR`，下一轮照常再收。想复盘就 `mail log --level ERROR`。
项目定位三级——8 位 id 前缀 → 标题全等 → 关键词模糊；**多命中不猜**，回信列出候选 id。
写入时**先继承当前快照的全部字段**，再覆盖邮件里给的：只写一句话不会把客户名、金额
这些列抹成空。回信只给三项：`快照：xxxxxxxx` / `状态：…` / `下次跟进：…`。

**并发**：同一时刻只允许一轮处理（`logs/mail-remote.lock`，拿不到就退出并提示；
超过 10 分钟的残留锁自动接管）——手动 `mail remote` 与常驻 `mail watch` 不会撞车。

**幂等与节流（v6.22.14）**：指令合法时**先落 `Message-ID` 再写库**，回信失败也不会重复
执行；没有 `Message-ID` 时按「主题+正文前 512 字+Date+发件人」兜底去重；`logs/mail-remote-seen.txt` 超过 5000 行只留最近一半。写库有频率上限
（`max_writes_per_hour` 20 / `max_writes_per_day` 50），错口令回信同一发件人每小时一次。

**取信边界**：只取 `HEADER + TEXT`，**不拉附件**；服务器不支持分段取时**直接跳过**
（不回退整封，记 `remote_skip no_partial`）；单封超过 `max_mail_kb`（默认 256KB）跳过。`folder` / `processed_folder` / `subject_tag` 里不许有引号、反斜与换行。

**备份**：`mail config --purge-backups` 清掉 `mail.json.*.bak`——历史备份里可能留着
迁移前的明文授权码。

**幂等**：`Message-ID` 短哈希记在 `logs/mail-remote-seen.txt`，重放不再执行；
先记日志再回信，回信失败也不会重复写库。处理完挪进 `processed_folder`（挪不了就标已读）。

> 期望：发一封 `模板` → 回信字段清单来自 `fields.json`；口令错 → 回「口令不对」且库不变；
> 外人发信 → 没有回信，`logs/mail-*.log` 只有一条 `remote_reject reason=not_allowed`。

### `tls` 三个值怎么选

| 值 | 做什么 | 该配的端口 | 说明 |
|---|---|---|---|
| `ssl`（默认） | 连上就是 TLS（`SMTP_SSL`），全程加密 | 465 | 首选。QQ/163/企业邮箱都用这个 |
| `starttls` | 先明文连，`STARTTLS` 升级成 TLS，**升级后**才登录 | 587 | 服务商明确要求 587 时用；登录发生在加密之后，密码不会裸奔 |
| `none` | 不加密 | 25 | 只允许**对本机**（`localhost` / `127.0.0.1`）的服务器使用。公网上等于把授权码明文交出去 |

`none` 有硬护栏（v6.19.4 起）：发信服务器不是本机时**直接拒绝发送**，报「拒绝用明文发信」
并说明怎么改。确实在机房内网自建服务器上要明文，得显式打开 `allow_plaintext`：

```bash
mail config --allow-plaintext      # 落进 mail.json，可审计；默认是关
mail config --no-allow-plaintext   # 收回许可
```

`mail check` 会核对端口与 `tls` 是否匹配（465 配 `ssl`、587 配 `starttls`），
`tls=none` 连公网会被当成配置错误直接报出来。

## 风险与边界（装之前先看一眼）

- **只在登录时跑**：默认是"当前用户登录才执行"，没人登录的那天不会发。
  要无人值守得用 `/RU` + `/RP` 存密码，本工具没做（存密码风险更高，等你需要再说）
- **任务跟着这台机器**：项目文件夹挪位置或换 Python 环境后，任务里的解释器路径就失效，
  不会报错、只是不再发信。换环境后重跑一次 `mail schedule install` 即可
- **失败是静默的**：计划任务不会弹窗。查 `logs/run-*.log`（有没有那天的"发邮件"）
  和 `logs/error-*-expected.log`
- **`install` 会覆盖同名任务**（schtasks `/F`）：只有 `pm_workbench_mail` 这一个名字，
  不会动别人的任务；`uninstall` 同理只删它
- **别同时开 `mail serve` 和计划任务**：两个都在跑就会一天发两封
- **凭据在 `mail.json`**：任务以你的身份运行，能读到它；`mail.json` 已 gitignore，
  POSIX 下 chmod 600，Windows 上靠用户目录权限
