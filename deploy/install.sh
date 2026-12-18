#!/bin/bash
# 在 AI-02 上安装部署：由本地 rsync 推送后，在服务器上执行本脚本
# 用法: bash deploy/install.sh
set -e

APP_DIR=/opt/ai02/fangdi-watch
VENV=/opt/ai02/venv
PY=$VENV/bin/python
PIP=$VENV/bin/pip

echo "=== 1. 安装 Python 依赖 ==="
$PIP install -q pymongo flask playwright 2>/dev/null || $PIP install pymongo flask playwright

echo "=== 2. 确认 Chromium ==="
if [ ! -x /opt/ai02/chrome/chrome-linux64/chrome ]; then
  echo "缺少 /opt/ai02/chrome/chrome-linux64/chrome，请先安装 chromium"
  exit 1
fi

echo "=== 3. 建日志目录 ==="
mkdir -p $APP_DIR/log
chmod 700 $APP_DIR

echo "=== 4. 安装 systemd 服务 ==="
sudo cp $APP_DIR/deploy/fangdi-web.service /etc/systemd/system/fangdi-web.service
sudo systemctl daemon-reload
sudo systemctl enable fangdi-web
sudo systemctl restart fangdi-web
sleep 2
sudo systemctl status fangdi-web --no-pager | head -12

echo "=== 5. 安装 cron (每小时抓取) ==="
sudo cp $APP_DIR/deploy/cron-fangdi /etc/cron.d/fangdi-watch
sudo chmod 600 /etc/cron.d/fangdi-watch
sudo chown root:root /etc/cron.d/fangdi-watch

echo "=== 6. nginx 配置 ==="
sudo cp $APP_DIR/deploy/nginx-fangdi.conf /etc/nginx/sites-available/fangdi.conf
sudo ln -sf /etc/nginx/sites-available/fangdi.conf /etc/nginx/sites-enabled/fangdi.conf
sudo nginx -t && sudo nginx -s reload

echo "=== 7. 立即跑一次抓取 ==="
cd $APP_DIR
FANGDI_CHROME_PATH=/opt/ai02/chrome/chrome-linux64/chrome \
  $PY -m crawler.main

echo "=== 完成 ==="
curl -s http://127.0.0.1:8907/api/status
