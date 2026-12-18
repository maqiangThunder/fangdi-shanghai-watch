# -*- coding: utf-8 -*-
"""配置：环境变量优先，命令行/默认值兜底。所有敏感项走环境变量。"""
import os

# 目标站
SITE_HOME = "https://www.fangdi.com.cn/index.html"
SITE_TRADE = "https://www.fangdi.com.cn/trade/trade.html"
SITE_OLDHOUSE = "https://www.fangdi.com.cn/old_house/old_house.html"

# 代理模式：qg=公司代理池青果(会话IP稳定,推荐) / squid=ngbxud2 squid / none=直连
PROXY_MODE = os.environ.get("FANGDI_PROXY_MODE", "qg").strip().lower()
# squid 兜底（ngbxud2 出口白名单）
PROXY_URL = os.environ.get("FANGDI_PROXY", "http://116.62.142.232:10086").strip()

# MongoDB
MONGO_URI = os.environ.get("FANGDI_MONGO_URI", "mongodb://127.0.0.1:27017")
MONGO_DB = os.environ.get("FANGDI_MONGO_DB", "fangdi_watch")
COL_SNAPSHOT = "snapshots"      # 每次抓取的完整快照
COL_DISTRICT = "districts"      # 区级可售住宅（历史）
COL_PROJECT = "projects"        # 可售楼盘明细（历史）
COL_LISTING = "listings"        # 小区挂牌(每天一次, 按小区+挂牌编号去重)
COL_COMMUNITY_STAT = "community_stats"  # 小区每日均价(趋势图)

# 关注的小区: (区域编码, 板块编码, 小区名关键词)
# 浦东新区=5391be55e75e5506, 张江板块=e37369a0789568c2 (来自HAR)
COMMUNITIES = [
    ("5391be55e75e5506", "e37369a0789568c2", "玉兰香苑"),
]

# 浏览器
CHROME_PATH = os.environ.get(
    "FANGDI_CHROME_PATH",
    "/opt/ai02/chrome/chrome-linux64/chrome",
)
HEADLESS = True

# 抓取定时任务由 /etc/cron.d/fangdi-watch 每小时触发
LOG_DIR = os.environ.get("FANGDI_LOG_DIR", "/opt/ai02/fangdi-watch/log")
