#!/bin/bash
# 在 AI-02 上安装部署：由本地 rsync 推送后，在服务器上执行本脚本
# 用法: bash deploy/install.sh
set -e

APP_DIR=/opt/ai02/fangdi-watch
VENV=/opt/ai02/venv
PY=$VENV/bin/python
PIP=$VENV/bin/pip

echo "=== 1. 安装 Python 依赖 ==="
$PIP install -q pymongo flask playwright ddddocr 2>/dev/null || $PIP install pymongo flask playwright ddddocr

echo "=== 2. 确认 Chromium ==="
if [ ! -x /opt/ai02/chrome/chrome-linux64/chrome ]; then
  echo "缺少 /opt/ai02/chrome/chrome-linux64/chrome，请先安装 chromium"
  exit 1
fi

echo "=== 3. 建日志目录 ==="
mkdir -p $APP_DIR/log
chmod 700 $APP_DIR

echo "=== 4. 移除旧的 cron（改用常驻服务） ==="
sudo rm -f /etc/cron.d/fangdi-watch

echo "=== 5. 安装两个 systemd 服务 ==="
sudo cp $APP_DIR/deploy/fangdi-web.service /etc/systemd/system/fangdi-web.service
sudo cp $APP_DIR/deploy/fangdi-crawler.service /etc/systemd/system/fangdi-crawler.service
sudo systemctl daemon-reload
sudo systemctl enable fangdi-web fangdi-crawler
sudo systemctl restart fangdi-web
sudo systemctl restart fangdi-crawler
sleep 3
echo "--- web ---";      systemctl is-active fangdi-web
echo "--- crawler ---";  systemctl is-active fangdi-crawler

echo "=== 6. nginx 配置 ==="
sudo cp $APP_DIR/deploy/nginx-fangdi.conf /etc/nginx/sites-available/fangdi.conf
sudo ln -sf /etc/nginx/sites-available/fangdi.conf /etc/nginx/sites-enabled/fangdi.conf
sudo nginx -t && sudo nginx -s reload

echo "=== 7. 登录验证 ==="
curl -s -o /dev/null -w "未登录访问: %{http_code} (应302到/login)\n" http://127.0.0.1:8907/api/status
curl -s -o /dev/null -w "登录页: %{http_code}\n" http://127.0.0.1:8907/login

echo "=== 完成 ==="
tail -15 $APP_DIR/log/scheduler.log
