# CreatorBrain 部署到 NAS

部署入口是仓库根目录的 [Dockerfile](../../Dockerfile)、[docker-compose.yml](../../docker-compose.yml) 和 [tools/deploy.sh](../../tools/deploy.sh)。这里使用 Docker Compose v2 的独立主机，实测环境为 Linux amd64、Compose v2.40.3。首次构建需要拉取基础镜像和 Python 依赖。一个容器同时提供管理员网页、只读 MCP 和健康检查。运行时只读取发布的知识快照，授权信息持久化到 NAS 的 data/ 目录。

**建议使用私有 Git 仓库。** 原稿含个人案例。历史提交、构建缓存、镜像、离线页和索引同样需要保护。不要向公共镜像仓库推送。不要在 Git、Dockerfile、Compose 环境变量或聊天中填写真实授权令牌。

## 一、首次准备

在电脑上维护原稿，按[本机开发说明](../../README.md)编目、测试，然后同步到自己的私有 Git。仓库需包含 `运营手册/`、`rules/`、`src/`、`plugins/`、`docs/architecture.md` 与根目录部署文件。无需上传本地数据库或生成的 HTML。

在 NAS 建立固定目录。以下命令中的仓库 URL 需换成自己的。Git 凭据可用对单仓库只读的部署密钥。

```sh
cd /home/jzb/docker
mkdir -p CreatorBrain/data
cd CreatorBrain
git clone --branch main '私有仓库URL' repo
cd repo
```

保留 `/home/jzb/docker/CreatorBrain/data` 目录。授权库 `access.sqlite3` 与知识快照均位于这个目录。首次部署无需准备 YAML 密钥名单。保留默认的回环绑定即可通过隧道访问。

## 二、选择连接方式和部署入口

默认端口只监听 NAS 的 `127.0.0.1:18086`，适合在 NAS 主机配置 HTTPS 反向代理，或从本机建立 SSH 隧道。反向代理需将整个站点转发到服务根路径，保留客户端的 Host（包含非标准端口）、/api/、/static/、/mcp 路径、Authorization 和 Accept 头，允许 POST、GET、PATCH、DELETE。MCP 路径拒绝带 Origin 的浏览器请求，网页使用同源会话。不要把无加密的 Bearer 端点开放到公网。

也可以在 NAS 的 `repo/.env` 或 Portainer Stack 环境里设置 `CREATORBRAIN_BIND` 为 NAS 实际的 VPN 接口地址，`CREATORBRAIN_PORT` 为可用端口。使用局域网地址时请配合 HTTPS 和访问控制。改项目根路径可设置 `CREATORBRAIN_HOME`。这些设置均不放令牌。

### 选好首次设置密码的入口

首次设置只开放给本机或指定设备，防止其他人抢先设置密码。已有管理员的服务直接用原密码登录，跳过这一步。

- **默认绑定**。部署后从 NAS 本机打开 [管理员网页](http://127.0.0.1:18086/)。在自己电脑上访问时，可先建立下方的 SSH 隧道并保持连接，把 `NAS地址` 换成实际地址，再打开同一链接。
- **通过个人 VPN 直连**。在 Portainer Stack 或 `repo/.env` 中把 `CREATORBRAIN_SETUP_IP` 设为管理电脑独享的 VPN 地址，用这台电脑直接访问 NAS 的 VPN 地址。该设置仅用于首次设置密码，不能填写共享网关或代理地址。
- **使用 HTTPS 反向代理**。先通过上面任一入口设置密码，再开放反向代理供日常登录。若看到「等待首次设置」，完成设置后回到此页点「刷新」。

```powershell
ssh -N -L 127.0.0.1:18086:127.0.0.1:18086 jzb@NAS地址
```

### 方式 A　Git 工作副本和部署脚本

在 NAS 的 `repo/` 执行。无需先停止旧容器。

```sh
sh tools/deploy.sh
docker compose ps
curl -fsS http://127.0.0.1:18086/health
```

上方检查命令对应默认监听地址。`/health` 只给出就绪状态。脚本从当前干净的 Git 提交构建镜像，先用真实挂载预检授权库、页面和索引，再替换容器并等待健康检查。脚本打印的 `document_count` 是公共在用篇数。

以后本机提交并推送到私有 Git 后，在 NAS 的 `repo/` 执行一条命令即可。脚本只接受快进拉取，不合并本地改动。

```sh
sh tools/deploy.sh --update
```

### 方式 B　Portainer Git Stack

适合希望推送后自动更新的情况。在支持从 Git 构建镜像的 Docker Standalone 环境中，选择 Stacks → Add stack → Repository，名称用 `creatorbrain`，填写私有仓库、`refs/heads/main` 和 `docker-compose.yml`。使用相同的 NAS 配置和数据目录。在 Stack 中填需要的绑定地址并部署。可选择 GitOps 的定时拉取或由自己的 CI 触发更新。构建策略为 `pull_policy: build`，检查 Portainer 日志确认每次按新源码重建。若版本不支持构建，选方式 A。

这一方式由 Portainer 管理工作副本，初始化时只需要建立 `data/` 目录。不要再用方式 A 管理同一个服务。Portainer 不运行部署脚本，不提供脚本的预检与旧镜像恢复。未传 `GIT_REVISION` 时以知识版本核对，避免手工固定一个会过期的提交号。

## 三、首次登录及发放密钥

1. 从选好的入口打开网页，输入两遍自选的管理员密码，点「设置密码并登录」。当前浏览器保持登录 30 天，主动退出立即生效。到期后输入一次原密码即可，无需换密码，也不会影响已发放的 API Key。
2. 在「授权管理」点「新建授权」，填终端名称。默认仅公共资料，需要查询本人记录时勾选「本地本人」。保存后立即复制完整 API Key，关闭后只能查看尾号。遗失时新建替代密钥，更新客户端再撤销旧密钥。
3. 「编辑」调整名称与案例组。「停用」可以恢复。「撤销」须确认并永久失效。服务对下一次 MCP 请求使用最新授权，不需要重启。只有网页登录的管理员能管理密钥。MCP 客户端继续使用 Bearer Key，个人案例仍须显式传入组名。
4. 「知识库」可直接查询标题、正文或篇号，也可以选平台、类型、案例组。点文章进入命中的章节，使用「本篇目录」和「看出处」复核。点击外部来源链接才会访问相应网站。Web 只读知识，修改原稿仍走电脑上的 Git 工作流。

### 仅从旧版升级时导入

先备份旧配置和已有授权库。需要保留历史客户端时，使用新版镜像显式执行一次导入。在 NAS 的 repo 目录、默认项目路径下运行以下命令。若更改过根路径，替换挂载来源。新容器不再自动挂载或读取旧文件。

```sh
docker compose run --rm --no-deps --pull never \
  -v /home/jzb/docker/CreatorBrain/config/config.yml:/tmp/legacy.yml:ro \
  mcp python server.py --import-keys /tmp/legacy.yml
```

如果通过部署脚本运行，镜像以提交号标记，请使用当前运行镜像执行，避免再次构建。

```sh
CREATORBRAIN_IMAGE="$(docker inspect --format '{{.Config.Image}}' "$(docker compose ps -q mcp)")" \
docker compose run --rm --no-deps --pull never \
  -v /home/jzb/docker/CreatorBrain/config/config.yml:/tmp/legacy.yml:ro \
  mcp python server.py --import-keys /tmp/legacy.yml
```

两条命令选一。导入按原顺序命名，保留原密钥与案例组。可以在网页上重命名。校验失败整批不写入，成功后同一授权库拒绝二次导入。旧配置含明文，确认导入后妥善保管，避免提交到 Git。未经导入的旧密钥不能连接新版。

## 四、本机 Codex 接入

本机保留整理技能。按[插件说明](../../README.md)升级至 1.1.0，旧版插件内置本机 stdio。若此前通过 `codex mcp add` 独立注册了同名服务，先核对 `codex mcp get platform-rules`，切换时用 `codex mcp remove platform-rules` 移除该项。只启用一个同名入口。

在 Windows 里设置用户环境变量 `CREATORBRAIN_TOKEN` 为网页生成的本人 API Key，或由密钥管理器注入 Codex 进程。环境变量以明文提供给进程，避免在共享机器上持久保存。完全退出再打开 Codex，确保它能读到新变量。注册命令只保存环境变量名。

```powershell
codex mcp add platform-rules --url http://127.0.0.1:18086/mcp --bearer-token-env-var CREATORBRAIN_TOKEN
codex mcp get platform-rules
```

## 五、验收和排错

1. 新开 Codex 会话，要求调用 `get_knowledge_version`。确认 `mode=snapshot`。使用脚本时 `git_revision` 应等于 NAS 的 `git rev-parse HEAD`。`version` 应等于本机相同内容编目的版本。`indexed_at` 记录本机或 NAS 写入该索引文件的时间。
2. 让 Codex 查“抖音要一万粉吗”，带返回的 `section_id` 和 `version` 回读 P08。检查有适用条件、核验日期与出处。用“完全没有收录的临时字串甲乙”确认空结果不触发登录。
3. 省略组名读取 C03 应失败。本人凭据显式指定组名时可回读，公共凭据填相同组名仍应失败。两种授权均需 Bearer 令牌。
4. 若连不上，依次检查地址、隧道、`docker compose ps`、`docker compose logs --tail 80 mcp`、`/health`、令牌环境变量和 `groups`。401 表示凭据缺失或错误。工具返回案例组未授权时，在网页上检查该客户端是否有对应案例组权限。版本不符先重新检索。
5. 网页能打开但提交请求返回 403 时，检查反代是否保留原始 Host 和端口，网页应和 API 同源。若网页要求重新设置管理员，请先核对挂载，防止误用空数据目录。没有授权库备份时不能恢复旧密钥。
6. 索引存放在 `data/<知识版本>.sqlite3`，按版本保留。更新失败先检查编目、挂载、剩余磁盘及授权库读写权限。不要清空 data 或覆盖在用版本。

## 六、失败与恢复

方式 A 的构建或预检失败会在切换之前退出。切换可能短暂中断，若新容器未通过启动检查，脚本会用上个运行镜像和当前挂载尝试恢复，仍会返回非零状态。此操作不回退 Git 文件、Compose 配置或令牌，无法保证解决宿主机、配置或挂载故障。查看实际版本确认恢复结果。若没有旧容器，先修复后重试。

需要回到旧内容时，在本机对有问题的提交执行 `git revert` 并推送，再按所选方式更新。旧索引和镜像会占用空间，确认没有容器或回退计划依赖旧版本后再清理。务必备份私有 Git 和 `data/access.sqlite3`。在 NAS 上用 SQLite 在线备份或停服后一致复制，避免直接复制正在写入的数据库。恢复过期备份可能恢复旧权限和会话，需重新核对密钥状态。回退到仅支持 YAML 的旧版需要旧版 Compose 配置并重新核对权限。通用资料见[通用说明](通用说明.md)。
