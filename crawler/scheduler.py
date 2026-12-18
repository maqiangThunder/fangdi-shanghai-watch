# -*- coding: utf-8 -*-
"""常驻抓取服务：一个进程内调度两类任务。
  - 市场数据（三块）：每小时整点抓一次
  - 小区挂牌：每天 22:00 抓一次

以 systemd 服务常驻（fangdi-crawler.service），不用 supervisor、不用 cron。
"""
import os
import time
import logging
import logging.handlers
from datetime import datetime

from . import config
from .fetch import fetch_all
from .parse import normalize
from .store import save, save_listings, save_community_stat, ensure_indexes
from .community import fetch_community


def setup_log():
    os.makedirs(config.LOG_DIR, exist_ok=True)
    log = logging.getLogger("fangdi")
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.handlers.RotatingFileHandler(
        os.path.join(config.LOG_DIR, "crawler.log"),
        maxBytes=1024 * 1024, backupCount=5, encoding="utf-8",
    )
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    log.handlers = [fh, sh]
    return log


log = None


def run_market():
    """抓三块市场数据。"""
    log.info("=== 市场数据抓取开始 ===")
    try:
        raw = fetch_all()
        if "getIndexMessage.action" not in raw:
            log.error("未拿到 getIndexMessage，跳过")
            return
        snap, districts, projects = normalize(raw)
        if snap["stats"]["firsthand_sets"] <= 0:
            log.error("一手房套数为0，疑似异常，跳过")
            return
        ensure_indexes()
        hour = save(snap, districts, projects)
        log.info("市场数据完成 %s | 一手房=%s 签约=%s",
                 hour, snap["stats"]["firsthand_sets"], snap["stats"]["today_sign_sets"])
    except Exception as e:
        log.exception("市场数据抓取异常: %s", e)


def run_community():
    """抓所有关注小区的挂牌。"""
    log.info("=== 小区挂牌抓取开始 ===")
    for district, region, name in config.COMMUNITIES:
        try:
            rows, meta = fetch_community(district, region, name)
            n = save_listings(rows, name)
            save_community_stat(meta, name)
            log.info("小区[%s] 完成: 列表%s条 入库%s条 均价%s万 (官网共%s条/%s页)",
                     name, len(rows), n, meta.get("avg_price_wan"),
                     meta.get("record_count"), meta.get("page_count"))
        except Exception as e:
            log.exception("小区[%s] 抓取异常: %s", name, e)
        time.sleep(5)  # 小区之间间隔，降低风控


def main():
    global log
    log = setup_log()
    log.info("抓取服务启动 (proxy模式=%s)", config.PROXY_MODE)
    log.info("频率: 市场数据每小时整点; 小区挂牌每天22:00")
    last_market_hour = ""
    last_community_day = ""
    # 启动时先跑一次市场数据（有数据好看）
    run_market()
    last_market_hour = datetime.now().strftime("%Y-%m-%d %H")

    while True:
        now = datetime.now()
        cur_hour = now.strftime("%Y-%m-%d %H")
        # 市场数据：进入新的一小时就抓（不苛求整点分秒，避免漏抓）
        if cur_hour != last_market_hour:
            last_market_hour = cur_hour
            run_market()
        # 小区挂牌：每天 22:00 后抓一次
        if now.hour >= 22 and now.date().isoformat() != last_community_day:
            last_community_day = now.date().isoformat()
            run_community()
        time.sleep(30)


if __name__ == "__main__":
    main()
