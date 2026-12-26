#!/bin/sh
# 仅在 NAS 私有 Git 工作副本执行。先预检新版本，再替换运行中的容器。
set -eu
cd "$(dirname "$0")/.."
if [ -n "$(git status --porcelain)" ]; then
    echo "部署副本存在未提交内容，请先核对。真实配置和数据应放在仓库外。" >&2
    exit 1
fi
case "${1:-}" in
    --update)
        git pull --ff-only
        exec sh tools/deploy.sh
        ;;
    "") ;;
    *) echo "用法：sh tools/deploy.sh [--update]" >&2; exit 2 ;;
esac

GIT_REVISION=$(git rev-parse --verify HEAD)
export GIT_REVISION
export CREATORBRAIN_IMAGE="creatorbrain:$GIT_REVISION"
docker compose config --quiet
previous=$(docker compose ps -q mcp)
if [ -n "$previous" ]; then
    old_image=$(docker inspect --format '{{.Image}}' "$previous")
    old_revision=$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$previous" | sed -n 's/^GIT_REVISION=//p')
fi

docker compose build mcp
docker compose run --rm --no-deps --pull never mcp python server.py --check

start_service() {
    docker compose up -d --force-recreate --no-build --pull never --wait --wait-timeout 90 mcp
}
if start_service; then
    echo "服务已就绪，Git 提交 $GIT_REVISION"
    exit 0
fi

echo "新版未通过启动检查。请核对 docker compose logs mcp。" >&2
if [ -n "$previous" ]; then
    docker image tag "$old_image" creatorbrain:previous
    export CREATORBRAIN_IMAGE=creatorbrain:previous GIT_REVISION="$old_revision"
    echo "尝试用原镜像和当前挂载恢复服务。" >&2
    if start_service; then
        echo "已恢复旧镜像。本次发布失败，Git 工作副本仍在新提交。" >&2
    else
        echo "恢复失败，请核对当前配置、端口、挂载和 Compose 变更。" >&2
    fi
fi
exit 1
