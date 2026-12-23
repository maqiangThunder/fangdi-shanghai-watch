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


def run_market(retries=5):
    """抓三块市场数据。失败自动重试（代理抖动/瑞数临时拦截兜底）。"""
    for attempt in range(retries + 1):
        log.info("=== 市场数据抓取开始 (第%d次) ===", attempt + 1)
        try:
            raw = fetch_all()
            if "getIndexMessage.action" not in raw:
                raise RuntimeError("未拿到 getIndexMessage")
            snap, districts, projects = normalize(raw)
            if snap["stats"]["firsthand_sets"] <= 0:
                raise RuntimeError("一手房套数为0，疑似异常")
            # 二手房接口偶发返回空，parse 会把 sellcount 当 0 落库；
            # 这里必须拦截并重试，否则会覆盖当天正常的昨日成交快照（12-22 23点踩坑）
            if not snap["raw_ok"]["yesterday"] or snap["yesterday"]["yesterday_secondhand_sets"] <= 0:
                raise RuntimeError("未拿到昨日二手房成交，疑似接口异常")
            ensure_indexes()
            hour = save(snap, districts, projects)
            log.info("市场数据完成 %s | 一手房=%s 签约=%s 昨日二手=%s",
                     hour, snap["stats"]["firsthand_sets"], snap["stats"]["today_sign_sets"],
                     snap["yesterday"]["yesterday_secondhand_sets"])
            return  # 成功即退出
        except Exception as e:
            log.warning("市场数据抓取失败(第%d次): %s", attempt + 1, str(e)[:150])
            if attempt < retries:
                time.sleep(90)  # 等90秒换代理重试（青果新session会换IP）
    log.error("市场数据抓取失败，已重试%d次仍失败（本次跳过，下小时再试）", retries)


def run_community():
    """抓所有关注小区的挂牌。失败重试至5次（代理抖动兜底）。"""
    log.info("=== 小区挂牌抓取开始 ===")
    for district, region, name in config.COMMUNITIES:
        ok = False
        for attempt in range(5):
            try:
                rows, meta = fetch_community(district, region, name)
                if not rows:
                    raise RuntimeError("未拿到挂牌列表")
                n = save_listings(rows, name)
                save_community_stat(meta, name)
                log.info("小区[%s] 完成: 列表%s条 入库%s条 均价%s元/㎡ (有效%s条)",
                         name, len(rows), n, meta.get("avg_month"),
                         meta.get("priced_count"))
                ok = True
                break
            except Exception as e:
                log.warning("小区[%s] 抓取失败(第%d/5次): %s", name, attempt + 1, str(e)[:150])
                if attempt < 4:
                    time.sleep(90)  # 换代理重试
        if not ok:
            log.error("小区[%s] 抓取失败(已重试5次)，本次跳过", name)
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
