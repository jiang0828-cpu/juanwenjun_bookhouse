#!/usr/bin/env bash
# 文隽书屋 · 自有服务器部署脚本（在服务器上以 root 运行）
# 作用：克隆公开仓库 -> 新增一个 nginx 站点指向 dist -> 每 10 分钟自动拉取更新 -> （可选）申请 HTTPS 证书
# 只新增文件，不修改现有站点；已有同名配置会先备份；nginx -t 失败会自动回滚。
# 用法：bash setup_book_site.sh [域名]    默认 book.trialmatch.xin
set -euo pipefail

DOMAIN="${1:-book.trialmatch.xin}"
REPO="https://github.com/jiang0828-cpu/juanwenjun_bookhouse.git"
APP_DIR="/var/www/wenjun_bookhouse"
SYNC="/usr/local/bin/wenjun_book_sync.sh"
CRON="/etc/cron.d/wenjun_book_sync"

say() { printf '\n[书屋部署] %s\n' "$*"; }
[ "$(id -u)" = 0 ] || { echo "请用 root 运行（sudo bash $0）"; exit 1; }
for c in git nginx; do command -v "$c" >/dev/null || { echo "缺少 $c，请先安装"; exit 1; }; done

# 1. 拉取代码（GitHub 在国内偶尔慢，带超时与重试）
say "拉取仓库到 $APP_DIR"
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" fetch --depth 1 origin main && git -C "$APP_DIR" reset --hard origin/main
else
  for i in 1 2 3; do timeout 180 git clone --depth 1 "$REPO" "$APP_DIR" && break; rm -rf "$APP_DIR"; sleep 5; done
  [ -d "$APP_DIR/.git" ] || { echo "克隆失败：服务器访问 GitHub 不通，见说明中的备选方案"; exit 1; }
fi
[ -f "$APP_DIR/dist/index.html" ] || { echo "dist/index.html 不存在"; exit 1; }

# 2. 找 nginx 站点配置目录（兼容 conf.d / sites-enabled / 宝塔）
if [ -d /www/server/panel/vhost/nginx ]; then CONF_DIR=/www/server/panel/vhost/nginx
elif [ -d /etc/nginx/conf.d ]; then CONF_DIR=/etc/nginx/conf.d
elif [ -d /etc/nginx/sites-enabled ]; then CONF_DIR=/etc/nginx/sites-enabled
else echo "找不到 nginx 站点配置目录"; exit 1; fi
CONF="$CONF_DIR/$DOMAIN.conf"
say "写入 nginx 配置 $CONF"
BACKUP=""
if [ -f "$CONF" ]; then BACKUP="$CONF.bak.$(date +%Y%m%d%H%M%S)"; cp "$CONF" "$BACKUP"; fi
cat > "$CONF" <<EOF
server {
    listen 80;
    server_name $DOMAIN;
    root $APP_DIR/dist;
    index index.html;
    location ~ /\. { deny all; }
    location / { try_files \$uri \$uri/ /index.html; }
    location = /index.html { add_header Cache-Control "no-cache"; }
    location /api/ { return 404; }
    gzip on; gzip_types application/json;  # text/html 默认已压缩
}
EOF
if ! nginx -t; then
  say "nginx 配置检查失败，回滚"
  if [ -n "$BACKUP" ]; then mv "$BACKUP" "$CONF"; else rm -f "$CONF"; fi
  exit 1
fi
nginx -s reload

# 3. 每 10 分钟自动同步
say "配置自动同步（每 10 分钟）"
cat > "$SYNC" <<EOF
#!/usr/bin/env bash
cd $APP_DIR && timeout 120 git fetch -q --depth 1 origin main && git reset -q --hard origin/main
EOF
chmod +x "$SYNC"
echo "*/10 * * * * root $SYNC >> /var/log/wenjun_book_sync.log 2>&1" > "$CRON"
chmod 644 "$CRON"

# 4. HTTPS（需 DNS 已生效；有 certbot 才自动申请）
if command -v certbot >/dev/null; then
  say "申请 HTTPS 证书"
  certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos --register-unsafely-without-email --redirect \
    || say "证书申请失败（多半是 DNS 还没生效），稍后重跑：certbot --nginx -d $DOMAIN"
else
  say "未安装 certbot：HTTP 已可访问；HTTPS 可在阿里云申请免费证书或宝塔面板里一键申请"
fi

say "完成：http://$DOMAIN  （回滚：删除 $CONF、$CRON、$SYNC 后 nginx -s reload）"
