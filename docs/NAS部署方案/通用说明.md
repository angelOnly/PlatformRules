# NAS 部署方案

**「部署到 NAS」的交付范围是项目的 Docker 部署文件。Agent 编写并检查文件后交付，用户自行在服务器部署。** Agent 的工作在本地项目目录完成，检查通过即可交付。登录 NAS、填写真实配置、在 Portainer 创建 Stack、启动或更新容器均由用户执行。

先读本页和目标项目的启动说明，再从[部署模板](部署模板/)准备 `docker-compose.yml`、`Dockerfile`、Python 或 Web 构建所需的依赖清单、`.gitignore`、`.dockerignore` 及必要的配置示例。新项目使用这套资料时，把本目录连同模板复制到项目的 `docs/NAS部署方案/`，并保留通用 `AGENTS.md` 中的触发约定。

## 1. 生成项目部署文件

先查明项目名、NAS 可用端口、应用实际启动命令和健康检查地址、Python 依赖、前端构建方式，以及配置和数据的真实读写路径。已有部署文件时，在原文件上合入本方案的目录与隔离约定。示例以 `my-app` 为项目名、`18000` 为 NAS 对外端口、`8000` 为容器内端口。

| 模板 | 放到项目里以后怎么改 |
| --- | --- |
| [docker-compose.yml](部署模板/docker-compose.yml) | 放在仓库根目录。替换项目名、NAS 路径和对外端口。按实际接口设置健康检查，按实际需要增加后台服务。 |
| [Dockerfile](部署模板/Dockerfile) | 放在仓库根目录。默认用 `python:3.12-slim`，先安装 `requirements.txt`，再复制源码，以 Uvicorn 监听 `0.0.0.0:8000`。将 `app.web:app` 换成真实的 ASGI 模块和对象。若应用使用其他入口，替换 `CMD`。 |
| [requirements.txt](部署模板/requirements.txt) | 放在仓库根目录，固定已验证的 Python 运行依赖版本。模板只有 FastAPI 和 Uvicorn，按项目补齐配置解析、数据库驱动等实际依赖。SQLite 使用 Python 内置的 `sqlite3` 时无需额外依赖。已有 `pyproject.toml` 和锁文件的项目沿用现有安装方式，同步调整 Dockerfile 的安装步骤。 |
| [Dockerfile.web](部署模板/Dockerfile.web) | 前端需用 npm 构建且由 Python 提供页面时使用。复制为项目的 `Dockerfile`，按项目修改 Node 版本、锁文件位置、构建命令和输出目录。 |
| [config.example.yml](部署模板/config.example.yml) | 只填写项目支持的字段和可公开的占位值。首次部署时从示例生成 NAS 上的 `config.yml`，再填写实际配置。 |
| [.gitignore](部署模板/.gitignore) 和 [.dockerignore](部署模板/.dockerignore) | 放在仓库根目录并合入已有规则。按实际路径补齐配置、虚拟环境、生成物、数据库及运行目录。复制时包括这两个点文件。 |

Python 代码位于 `backend/` 时，按实际目录修改 `COPY` 和 `WORKDIR`，保证启动模块可以导入，并让代码继续使用 Compose 指定的容器内绝对路径。依赖 FFmpeg、浏览器或其他系统软件时，在 Dockerfile 中安装该项目实际需要的组件，并核对 NAS 的 CPU 架构有可用镜像和依赖包。`EXPOSE`、启动端口、Compose 映射右侧端口和健康检查端口保持一致。

默认健康检查在容器内访问 `GET /health`，应用就绪后应返回 HTTP 200。项目已有健康接口时替换路径。如果是纯后台服务，改用项目自己的启动和就绪检查，移除 Web 端口配置。多个容器属于同一项目时，确需访问同一份 SQLite 的容器挂载同一个 `/app/data`，同时沿用应用已有的 SQLite 并发写入约定。依赖 Web 完成初始化的后台服务可用 `depends_on` 的 `condition: service_healthy` 等待就绪。

## 2. Web 构建和运行环境

- Python 已提供 HTML、模板或静态页面时，使用基础 `Dockerfile`。确认 `COPY` 包含运行时需要的模板和静态文件。
- 有独立前端源码且输出静态文件时，使用 `Dockerfile.web`。模板按 `frontend/package.json` 和 `frontend/package-lock.json` 执行 `npm ci`，再运行 `npm run build`。把实际产物复制到 `/app/web-dist`，由 Python 提供该目录的页面和资源。使用 pnpm、Yarn 或工作区时，按仓库已提交的锁文件、工作区配置和构建命令调整。浏览器请求同一站点的 `/api/…`。单页应用需要历史路由回退时，将其放在 API 和健康检查路由之后。
- 前端必须运行 Node 服务时，给 Web 前端使用独立的 Node 构建和运行镜像。构建阶段按锁文件安装依赖并产出发布文件，运行阶段复制框架要求的产物和生产依赖，按实际启动命令监听 `0.0.0.0`。Compose 中只映射对外入口所需端口。前端服务端或反向代理可用 Compose 服务名访问 Python 后端，浏览器侧使用公共地址或同源 API 路径。

前端构建变量会进入浏览器可见的文件，只存放允许公开的配置。后端私有配置通过 NAS 文件或部署环境变量在容器启动时注入。

## 3. NAS 目录、持久数据和配置

每个独立部署的项目在 `/home/jzb/docker/` 下建立自己的目录，用稳定的项目名。例如项目名是 `creator-hub` 时，数据映射为 `/home/jzb/docker/creator-hub/data:/app/data`。下面是模板项目的布局。

```text
/home/jzb/docker/my-app/
├── config.yml      NAS 运行配置，挂载到 /app/config.yml
├── data/           挂载到 /app/data，存放 SQLite、下载、上传及其他持久文件
└── repo/           仅 SSH 方式使用，保存项目的 Git 工作副本
```

- SQLite 文件放在 `/app/data` 下，连同 WAL、SHM 等数据库伴随文件保存在同一个可写目录。下载和上传等大文件可放在 `/app/data/downloads/` 或 `/app/data/uploads/`。NAS 上的 SQLite 使用本机文件系统。现有项目若已有正式数据库，先核对原数据目录与文件名，沿用该路径和库文件后再升级。
- 宿主机提前创建 `data/` 和真实 `config.yml`，确认容器运行用户可读配置、可写数据目录。配置按只读绑定挂载，`create_host_path: false` 会让缺失的配置在启动时明确报错。应用只用环境变量配置时，可删除文件挂载并在部署端填写所需变量。应用会保存的设置放到 `/app/data`，或按项目要求挂载专用的可写路径。
- `.gitignore` 排除真实配置、数据库和运行数据，示例配置、数据库迁移代码和依赖锁文件随 Git 更新。补充规则前可用 `git ls-files -- <路径>` 检查真实文件是否已被跟踪。已被跟踪的路径要在保留实际文件副本后用 `git rm --cached -- <路径>` 取消跟踪，目录加 `-r`，再提交规则和索引变化。如果旧版直接从 NAS 工作副本读取这些文件，先把实际文件移入仓库外的固定 NAS 路径，再应用移除文件的提交。
- `.dockerignore` 独立控制镜像构建上下文。保留 `docs/`，让 Dockerfile 能把 `docs/architecture.md` 等项目文档复制到镜像。核对 `.env`、实际配置、SQLite、下载、上传、日志及本地 `dist/` 仍被排除。NAS 挂载路径始终放在 Git 工作副本和构建上下文之外。

## 4. 交付前检查

Agent 在本地用 `docker compose config --quiet` 校验 Compose，并核对构建上下文、Dockerfile 启动命令、端口、健康检查和挂载路径。用 `git check-ignore` 检查实际配置和数据路径，用 `git ls-files` 检查它们是否已被跟踪。交付时列出文件、检查结果，以及需要用户填写的端口、路径或配置项。

## 5. 用户自行部署时参考

首次在 NAS 建立目录。示例端口应先确认可用，`config.yml` 按项目示例生成并填好实际值。以下命令从项目的部署文件所在目录执行，Portainer 方式也可从安全的本地副本将配置文件复制到 NAS 对应路径。

```sh
nas_dir=/home/jzb/docker/my-app
mkdir -p "$nas_dir/data"
if [ ! -e "$nas_dir/config.yml" ]; then
    cp config.example.yml "$nas_dir/config.yml"
fi
```

### Portainer 从 Git 部署

1. 在已选中的 NAS Docker 环境创建 Git Stack，填写项目仓库、部署分支和 Compose 文件路径。仓库私有时在 Portainer 填访问凭据。Stack 名沿用项目名。
2. 部署并读取容器状态、日志和页面。确认当前 Compose 实现支持模板的 `pull_policy: build`，使 Git 更新后的源码重新构建镜像。
3. 用户需要自动更新时，可在支持 GitOps 的 Portainer 中对部署分支开启轮询，或自行设置由 CI 触发 Stack 的部署 webhook。先用一次普通代码改动验证镜像会重建且 NAS 数据可读。

### SSH 与 Docker Compose

将 Git 仓库检出到 `/home/jzb/docker/my-app/repo/`，进入部署分支。首次部署执行 `docker compose config --quiet` 和 `docker compose up -d --build --wait --wait-timeout 120`。配置、数据库和下载目录在 `repo/` 外面。

用户后续可在 NAS 上执行以下更新命令。让同一项目使用一条部署入口，避免多次更新同时操作同一个工作副本或 Stack。

```sh
cd /home/jzb/docker/my-app/repo || exit 1
git pull --ff-only &&
    docker compose config --quiet &&
    docker compose up -d --build --wait --wait-timeout 120
```

两条路径的顺序一致。Git 确定部署版本，Compose 用该版本重建镜像，容器挂载 NAS 配置和数据，再通过健康检查和项目实际入口确认服务就绪。

## 6. 用户在服务器上验收和恢复

1. **检查服务与数据。** 用 `docker compose ps`、`docker compose logs --tail=100 web` 和 `curl -fsS http://127.0.0.1:18000/health` 检查 NAS 本机服务，再从浏览器走一次项目实际入口。在隔离环境写入一条测试记录，重建容器后核对同一条记录仍可读，并核对 SQLite 文件出现在预期的 NAS 目录。正式部署时记录实际提交版本和访问地址。
2. **区分失败阶段。** Git 更新失败时先查分支、凭据和工作副本。构建失败时查 Docker 构建日志、依赖与 CPU 架构。启动或健康检查失败时查容器日志、端口、配置文件是否存在、挂载目录权限，以及健康地址和启动命令。修复后重新执行同一部署流程。需要回滚时用上一已知可用版本的源码或镜像和同一组挂载，先确认它能读取当前 SQLite 结构。
3. **单独处理数据库结构变化。** 发布会变更表结构的版本时，先使用项目的迁移入口和正式库副本预检。备份使用 SQLite 一致性备份，或停掉所有使用该库的服务后备份数据库及其伴随文件。按项目步骤迁移并确认成功后再启动新版。涉及不兼容迁移时暂停自动更新并安排停写窗口，按迁移前备份和对应版本恢复。普通 Git 更新流程不写入、替换或清空 NAS 上的数据库和真实配置。
