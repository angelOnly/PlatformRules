# CreatorBrain 创作者知识库

[手册导读](运营手册/导读与更新.md) · [各平台收益门槛](运营手册/平台规范/P08-各平台开通收益门槛.md) · [NAS 部署与更新](docs/NAS部署方案/README.md) · [项目架构](docs/architecture.md)

**本机 Codex 负责思考和编辑。NAS 只查已经入库的资料。** 查询不到时服务返回空结果，查询、编目和整理技能都不会触发生财登录、浏览器或外部模型。需要新资料时由本机 Codex 另行调研，确认要收录后再修订手册。

日常路径为本地编辑 → 校验并检索 → 推送私有 Git → NAS 拉取重建 → 本机 Codex 调 MCP 回读依据。初次部署和端点注册见 [NAS 指南](docs/NAS部署方案/README.md)。后续只要地址和令牌没变，更新知识无需重新注册 MCP。

## Web 管理和在线阅读

同一个 NAS 容器在根路径提供管理员网页，在 `/mcp` 提供给下游的只读接口。先按 [首次登录说明](docs/NAS部署方案/README.md) 获取一次性初始化口令并设置管理员密码。此后在「授权管理」发放、修改、停用和撤销密钥，无需重启或修改 YAML。网页使用独立登录会话，API Key 只用于 MCP。

「知识库」默认显示公共资料。本人记录需要选择对应阅读范围，清空筛选回到公共资料。支持检索、平台和类型筛选、章节定位、字号调整和来源查阅。未登录时服务不返回正文。网页只读知识原稿。

## 代码和资料放在哪里

| 路径 | 用途 |
|---|---|
| [运营手册](运营手册/) | 知识原稿。平台规范为 P，已整理的社区复盘为 E，个人案例为 C。保留原篇号和出处 |
| [rules](rules/) | 逐条核对资料及 sources.json。只按已核实的明文修订 |
| [src/creatorbrain](src/creatorbrain/) | 配置、索引、查询、Web 页面、工具注册与 HTTP 权限。根目录的 server.py 为启动入口 |
| [plugins/creatorbrain](plugins/creatorbrain/) | 本机整理技能、编目脚本、离线页模板。编目脚本从仓库运行 |
| [tests](tests/) 与 [tools](tools/) | 真实 MCP 客户端验证、逐条规则导出和 Git 部署脚本 |
| [历史资料](docs/历史资料/) 与 [通用开发资料](docs/通用Agent开发与Skill验证/) | 旧版手册、验证记录及项目开发参考。均不进入检索索引 |

**仓库须设为私有。** 个人案例原稿随 Git 同步。服务侧权限无法保护已经取得原稿、镜像、数据库或离线页的人。真实令牌、NAS 运行数据、开发环境、生成物和公司开发资料已加入忽略规则。

## 本机安装和迭代

在仓库根目录使用 Python 3.12，需内置 SQLite FTS5。已有项目环境可直接从编目开始。以下命令在 Windows PowerShell 运行。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
```

新增或修改手册前看[成稿格式](plugins/creatorbrain/skills/curate-creator-handbook/references/成稿格式.md)。同步更新导读和受影响的交叉引用，随后运行以下命令。

```powershell
$python = ".venv/Scripts/python.exe"
$compiler = "plugins/creatorbrain/skills/curate-creator-handbook/scripts/handbook.py"
& $python -B -X utf8 $compiler 运营手册 --build
& $python -B -X utf8 $compiler 运营手册
& $python -B -X utf8 tests/verify.py
& $python -B -X utf8 tests/verify_http.py
```

第一步从原稿生成 `运营手册/目录.md`、`运营手册/离线阅读.html` 和位于本机缓存目录的 SQLite 索引。第二步复核版本、章节和目录。后两步通过真实 stdio 和临时 HTTP 服务验证工具、权限、收益检索及更新边界。测试改稿只改临时副本。需要导出逐条核对资料时运行 `.venv/Scripts/python.exe tools/render_rules.py`，结果在 `build/逐条规则.md`。

本机 stdio 在查询前检查原稿和规则内容，变化时只重建索引。校验失败会提示修复原稿。词表和代码变更后重启本机 MCP。NAS 只读取构建时的版本，本地未推送的改动不会出现在 NAS。推送前检查 `git status` 与 `git diff --cached`，尤其注意个人资料和密钥。

### 本机启动 Web

从仓库根目录打开 PowerShell。命令先生成快照再在本机回环地址启动网页版。原稿变化后重新编目并重启服务。本机的 `data/access.sqlite3` 和 NAS 各自管理授权。

```powershell
$compiler = "plugins/creatorbrain/skills/curate-creator-handbook/scripts/handbook.py"
.\.venv\Scripts\python.exe -B -X utf8 $compiler 运营手册 --snapshot build/knowledge.sqlite3
.\.venv\Scripts\python.exe -B -X utf8 server.py --http --port 29794 --snapshot build/knowledge.sqlite3
```

另开终端在根目录运行 `.\.venv\Scripts\python.exe server.py --setup-code`，取得首次登录用的一次性口令。打开 [本机 Web](http://127.0.0.1:29794/)，初始化后用管理员密码登录。后续不用再生成口令。

## 自己查，直接打开离线页

双击「运营手册」下的「离线阅读.html」。按 **/** 定位到搜索框，输入问题或短词，点击完整标题直达相应小节。右下角「返回搜索结果」能保留刚才的条件。输入框内按 **Esc** 清空。也可以只选平台、环节、类型、主题、生财原帖月份。生财月份按原帖发布日计算，不按手册收录日计算。

| 你想查的事 | 输入示例 | 重点看什么 |
|---|---|---|
| 发了五个多小时，播放很少 | 抖音没流量 | 先读[本人作品的推荐和留存](运营手册/个人案例/C02-抖音推荐与开头留存.md)，再比[推荐来源的判断方法](运营手册/生财复盘/E05-推荐流量怎么看.md) |
| 写测评会不会变成推介 | 小红书没放链接也被判推广 | [没有链接时怎样查出推介](运营手册/平台规范/P01-介绍产品和站外引导.md)，对照标题、简介和第一段口播 |
| 发布时需要选哪项 | AI 配音怎么声明 | [各平台的声明条件](运营手册/平台规范/P03-发布时怎样选声明.md)，区分实际使用和只讨论技术 |
| 只看某个时期的做法 | 选「生财复盘」「小红书」「口播」「2026-10」 | [同一教程改了两次仍被判推广](运营手册/生财复盘/E03-小红书改了两次仍被判推广.md)，看作者实际改了什么，哪些原因仍无法证明 |

离线页包含本人脱敏案例，适合本人在本机阅读。页面搜索不需要服务器、外网或向量模型。点击文末的外部原始依据才会离开手册，部分原帖需要登录。检索未覆盖全网最新内容。实际核验日、发布日期和生效日见各篇。

## 本机 Codex 插件与查询入口

源码版插件 1.1.0 只提供整理技能。MCP 单独注册，避免插件硬编码本机绝对路径，同时保留使用 NAS 或本机工作副本的选择。首次添加本地市场后安装技能。已配置市场时只执行第二行，确认升级后重开会话。

```powershell
codex plugin marketplace add "$($PWD.Path)"
codex plugin add creatorbrain@creatorbrain-local
```

旧版 1.0.0 内置本地 MCP。切换前确认旧版不再启用，避免两个同名服务。**日常查 NAS 时按 [NAS 接入步骤](docs/NAS部署方案/README.md) 注册 HTTP。** 只想让 Codex 查本机工作副本时，改为注册下方 stdio 命令。两者选一。维护 NAS 原稿时可直接运行上面的本机测试，无需来回切换。

```powershell
codex mcp add platform-rules -- "$($PWD.Path)/.venv/Scripts/python.exe" -B -X utf8 "$($PWD.Path)/server.py"
codex mcp get platform-rules
```

## 六个只读工具

| 工具 | 用途 | 读取结果时要注意 |
|---|---|---|
| `search_handbook` | 按口语问题、短词、篇号或分类找文章 | 每篇只列一次，给出题名、最佳小节、摘句、匹配词和其余相关小节。空词可配合分类浏览 |
| `read_section` | 传小节定位读正文和依据，传篇号读全篇 | 带回上一步的 `version` 和同一案例组。没有就近标注的段落返回全篇依据，见 `note` |
| `find_similar_cases` | 只查生财复盘和指定组的本人案例 | 相似结果用来提出假设、对照数据和找反例，不能证明违规或平台算法 |
| `get_platform_rules` | 按平台与环节取当前收录的完整检查范围 | `guides` 列规范专题和可回读的小节，`rules` 列逐项资料，`sources` 按来源代号查原始依据 |
| `get_knowledge_overview` | 看当前可查的平台、主题、环节与分类 | `rule_platforms` 列有逐条资料的平台。跨平台文章在多个平台分别计数 |
| `get_knowledge_version` | 核对内容版本、部署提交、索引时间及可见篇数 | NAS 返回 `snapshot`，本机返回 `local`。未传 Git 提交时该字段为空 |

### 例一　从问题找到平台规范

下列为 MCP 的 `tools/call` 参数。先读 `isError`，成功后使用 `structuredContent`，同步返回的文本是相同的 JSON。

```json
{"name":"search_handbook","arguments":{"query":"小红书没放链接也被判推广","stage":"口播","kind":"平台规范"}}
```

本版可定位到「小红书，怎样查出没有链接的推介」。下一次调用使用结果里的 `hits[0].section_id` 和同一响应的 `version`。下面省略可选的版本，展示本版实际定位。

```json
{"name":"read_section","arguments":{"section_id":"P01-4b4cf875af"}}
```

需要核对整篇时传 `P01`。阅读段落会保留对照和例外。注意平台表格的行名，个案通知与官方通用条文要分开引用。引用给读者时写出问题标题和适用条件，篇号放在后面。

### 例二　复盘播放少

```json
{"name":"find_similar_cases","arguments":{"query":"抖音没流量","stage":"发布后复盘","group_id":"本地本人"}}
```

省略 `group_id` 时只查公共篇目。个人案例按组隔离。本人记录归入「本地本人」。指定该组时，查询会同时包含公共篇目和该组的记录。用 `kind="个人案例"` 和组名可单查本人，回读本人记录也要传相同的组名。NAS 按令牌核对案例组，组名本身不能授予访问权限。本地 stdio 供持有原稿的维护者使用。

有实际数据时，先对齐作品版本、时刻、来源和统计窗口，分开说明处置证据、运营假设与下一次验证。未提供后台数据时，案例结果不能代替当前作品的事实。

### 例三　写稿和发布前检查

```json
{"name":"get_platform_rules","arguments":{"platforms":["小红书","抖音"],"stage":"发布前"}}
```

1. 选题、口播和发前审稿先取对应平台与环节的完整清单，再针对具体风险用搜索工具精读或找反例。查声明用 `stage="声明"`。标题、简介和话题可分别查。
2. 对照 `rules[].scope`、`kind`、`check`、`section` 以及对应的 `sources`。国内共用项 `cn` 只对选中的国内平台适用。未到生效日或仍需复核的 `pending_ids` 不参与当前判断。查询日 `as_of` 使用北京时间。
3. 调用方读完整语境，给出平台、原句位置、条件、依据、可替换文字和仍待确认的事实。明文禁止、限制推荐、创收条件、个案提醒与表达建议分开说明。仅有文案时不推断成片是否搬运、是否有合作或素材权利，也不因没有勾选可选原创权益报警。

### 参数与边界

- `platforms` 接受小红书、抖音、视频号、B站、YouTube、X、今日头条、微信公众号、快手、TikTok。前六个有逐条资料，后四个当前只有专题可查。也接受 `xhs`、`douyin`、`shipinhao`、`bilibili`、`youtube`、`twitter` 等别名。显式平台优先，未指定时搜索从问题识别平台。完整规范查询必须明确给出平台。
- `stage` 可选选题、口播、标题、简介、话题、声明、发布前、发布后复盘、申诉、全部。对应英文有 `topic`、`script`、`copy`、`declaration`、`pre_publish`、`review`、`appeal`、`all`。逐项资料把标题、简介、话题归入发布文案。复盘列出处置、推荐限制、创收与申诉依据。独立的账号或画面与声音查询仅在完整规范工具支持，分别传 `account`、`visual`。
- `topics` 使用目录中的完整主题名，例如 `["其他平台推广","站外引导"]`。同一类多个值任一符合即可，不同分类同时生效。`kind` 可选平台规范、生财复盘、个人案例。`month` 使用 `YYYY-MM`，只匹配生财原帖月份。待核、待生效、历史资料请到离线附录复查。
- 六个工具只读当前版本。由调用方拆解问题、判断风险和改稿。本服务不调用模型、不联网检索生财、不连接平台账号，不会自动修改原件、加入定时任务或发布作品。没有命中时放宽筛选或使用更短的词，不能据此判定允许或违规。
