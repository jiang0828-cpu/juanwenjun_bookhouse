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
if [ -f "$CONF" ] && grep -q "ssl_certificate" "$CONF"; then
  say "检测到已有 HTTPS 配置，原地升级 /api/ 反代（保留 SSL 证书）"
  python3 - "$CONF" <<'PYEOF'
import pathlib, re, sys
p = pathlib.Path(sys.argv[1])
txt = p.read_text(encoding="utf-8")
proxy_block = """location /api/ {
        proxy_pass http://127.0.0.1:8781;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }"""
if "proxy_pass http://127.0.0.1:8781" not in txt:
    if re.search(r"location\s+/api/\s*\{[^}]*\}", txt):
        txt = re.sub(r"location\s+/api/\s*\{[^}]*\}", proxy_block, txt, count=1)
    else:
        txt = txt.replace('location = /index.html { add_header Cache-Control "no-cache"; }',
                          'location = /index.html { add_header Cache-Control "no-cache"; }\n    ' + proxy_block, 1)
    p.write_text(txt, encoding="utf-8")
PYEOF
  SKIP_CERTBOT=1
else
  SKIP_CERTBOT=0
  cat > "$CONF" <<EOF
server {
    listen 80;
    server_name $DOMAIN;
    root $APP_DIR/dist;
    index index.html;
    location ~ /\. { deny all; }
    location / { try_files \$uri \$uri/ /index.html; }
    location = /index.html { add_header Cache-Control "no-cache"; }
    location /api/ {
        proxy_pass http://127.0.0.1:8781;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    }
    gzip on; gzip_types application/json;  # text/html 默认已压缩
}
EOF
fi
if ! nginx -t; then
  say "nginx 配置检查失败，回滚"
  if [ -n "$BACKUP" ]; then mv "$BACKUP" "$CONF"; else rm -f "$CONF"; fi
  exit 1
fi
nginx -s reload

# 2.5 配置公网读者反馈入库服务（SQLite 数据独立于代码目录，不会被 git reset 覆盖）
say "配置读者反馈收集服务 (127.0.0.1:8781)"
mkdir -p /var/lib/wenjun_bookhouse
if [ ! -f /etc/default/wenjun-feedback ]; then
  TOKEN=$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32)
  cat > /etc/default/wenjun-feedback <<ENVEOF
WENJUN_FEEDBACK_DB=/var/lib/wenjun_bookhouse/feedback.db
FEEDBACK_ADMIN_TOKEN=$TOKEN
ENVEOF
  chmod 600 /etc/default/wenjun-feedback
fi
cat > /etc/systemd/system/wenjun-feedback.service <<SVCEOF
[Unit]
Description=Wenjun Bookhouse Public Feedback Collector
After=network.target

[Service]
Type=simple
EnvironmentFile=/etc/default/wenjun-feedback
ExecStart=/usr/bin/python3 $APP_DIR/deploy/feedback_server.py --host 127.0.0.1 --port 8781
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
SVCEOF
systemctl daemon-reload && systemctl enable --now wenjun-feedback.service || true

# 3. 每 10 分钟自动同步 + 早晚定时更新看门狗双保险（周二至周日 05:52 / 19:52 检查若 GitHub 定时丢单则自动补触发，周一休刊）
say "配置自动同步（每 10 分钟）与早晚续写看门狗（周二至周日 05:52 / 19:52）"
if ! grep -q "GITHUB_TRIGGER_TOKEN" /etc/default/wenjun-feedback 2>/dev/null; then
  echo "# 可选：填入仅具备 Actions: Read and write 权限的 GitHub Fine-grained PAT，用于早晚看门狗自动补触发" >> /etc/default/wenjun-feedback
  echo "GITHUB_TRIGGER_TOKEN=" >> /etc/default/wenjun-feedback
fi
cat > "$SYNC" <<EOF
#!/usr/bin/env bash
cd $APP_DIR || exit 1
OLD_SVC_SHA=\$(git rev-parse HEAD:deploy/feedback_server.py 2>/dev/null || echo "")
timeout 120 git fetch -q --depth 1 origin main && git reset -q --hard origin/main
NEW_SVC_SHA=\$(git rev-parse HEAD:deploy/feedback_server.py 2>/dev/null || echo "")
if [ -n "\$NEW_SVC_SHA" ] && [ "\$OLD_SVC_SHA" != "\$NEW_SVC_SHA" ]; then
  systemctl try-restart wenjun-feedback.service || true
fi
EOF
chmod +x "$SYNC"
cat > "$CRON" <<CRONEOF
CRON_TZ=Asia/Shanghai
*/10 * * * * root $SYNC >> /var/log/wenjun_book_sync.log 2>&1
52 5,19 * * 0,2-6 root /usr/bin/python3 $APP_DIR/deploy/trigger_auto_publish.py >> /var/log/wenjun_book_sync.log 2>&1
CRONEOF
chmod 644 "$CRON"

# 4. HTTPS（需 DNS 已生效；已有证书则跳过，有 certbot 才自动申请）
if [ "${SKIP_CERTBOT:-0}" = "1" ]; then
  say "保留现有 HTTPS 证书配置"
elif command -v certbot >/dev/null; then
  say "申请 HTTPS 证书"
  certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos --register-unsafely-without-email --redirect \
    || say "证书申请失败（多半是 DNS 还没生效），稍后重跑：certbot --nginx -d $DOMAIN"
else
  say "未安装 certbot：HTTP 已可访问；HTTPS 可在阿里云申请免费证书或宝塔面板里一键申请"
fi

say "完成：https://$DOMAIN （公网反馈配置位于 /etc/default/wenjun-feedback）"
