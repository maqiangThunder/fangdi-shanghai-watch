# -*- coding: utf-8 -*-
"""配置：环境变量优先，命令行/默认值兜底。所有敏感项走环境变量。"""
import os

# 目标站
SITE_HOME = "https://www.fangdi.com.cn/index.html"
SITE_TRADE = "https://www.fangdi.com.cn/trade/trade.html"

# 公司代理（ngbxud2 squid，白名单出口）；留空则直连
PROXY_URL = os.environ.get("FANGDI_PROXY", "http://116.62.142.232:10086").strip()

# MongoDB
MONGO_URI = os.environ.get("FANGDI_MONGO_URI", "mongodb://127.0.0.1:27017")
MONGO_DB = os.environ.get("FANGDI_MONGO_DB", "fangdi_watch")
COL_SNAPSHOT = "snapshots"      # 每次抓取的完整快照
COL_DISTRICT = "districts"      # 区级可售住宅（历史）
COL_PROJECT = "projects"        # 可售楼盘明细（历史）

# 浏览器
CHROME_PATH = os.environ.get(
    "FANGDI_CHROME_PATH",
    "/opt/ai02/chrome/chrome-linux64/chrome",
)
HEADLESS = True

# 抓取定时任务由 /etc/cron.d/fangdi-watch 每小时触发
LOG_DIR = os.environ.get("FANGDI_LOG_DIR", "/opt/ai02/fangdi-watch/log")
