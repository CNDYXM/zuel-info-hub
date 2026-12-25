#!/bin/bash
set -euo pipefail
echo "=== 晓观潮 一键部署 ==="
if [ -z "${ADMIN_PASS:-}" ]; then
    echo "请先设置管理口令：export ADMIN_PASS='你的强口令'，可选 export SECRET_KEY='随机长字符串'。" >&2
    exit 1
fi

REPO_DIR=/opt/zuel-info-hub
DATA_DIR=/opt/zuel-info-hub-data
REPO_URL=https://github.com/CNDYXM/zuel-info-hub.git

echo "[1/5] Docker..."
if ! command -v docker >/dev/null 2>&1; then
    curl -fsSL https://get.docker.com | sh
fi
if ! docker info >/dev/null 2>&1; then
    echo "Docker 守护进程未运行，请先启动 docker 后重试。" >&2
    exit 1
fi

echo "[2/5] 获取或更新代码..."
if [ -d "$REPO_DIR/.git" ]; then
    git -C "$REPO_DIR" pull --ff-only
else
    mkdir -p "$(dirname "$REPO_DIR")"
    git clone "$REPO_URL" "$REPO_DIR"
fi

echo "[3/5] 准备持久化数据目录..."
mkdir -p "$DATA_DIR"
# 仅在数据目录为空时迁移旧版内置缓存，运行期反馈与缓存不会被重新部署覆盖
if [ ! -f "$DATA_DIR/articles.json" ] && [ -f "$REPO_DIR/data/articles.json" ]; then
    cp "$REPO_DIR/data/articles.json" "$DATA_DIR/articles.json"
fi
if [ ! -f "$DATA_DIR/feedback.json" ] && [ -f "$REPO_DIR/data/feedback.json" ]; then
    cp "$REPO_DIR/data/feedback.json" "$DATA_DIR/feedback.json"
fi

echo "[4/5] 构建镜像..."
docker build -t xgchao "$REPO_DIR"

echo "[5/5] 启动容器..."
docker rm -f xgchao >/dev/null 2>&1 || true
RUN_ARGS=(-d --name xgchao --restart always -p 80:5000
  -v "$DATA_DIR:/app/data"
  -e "ADMIN_PASS=$ADMIN_PASS"
  -e "TZ=Asia/Shanghai")
if [ -n "${SECRET_KEY:-}" ]; then
    RUN_ARGS+=(-e "SECRET_KEY=$SECRET_KEY")
fi
docker run "${RUN_ARGS[@]}" xgchao >/dev/null
IP=$(curl -s --max-time 5 ifconfig.me || true)
echo ""
echo "✅ 已启动：http://${IP:-服务器IP}"
echo "数据持久化目录：$DATA_DIR"
