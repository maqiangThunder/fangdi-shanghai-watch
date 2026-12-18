# -*- coding: utf-8 -*-
"""入口：抓一次 -> 解析 -> 存 MongoDB。由 cron 每小时调用。"""
import os
import sys
import logging

from . import config
from .fetch import fetch_all
from .parse import normalize
from .store import save, ensure_indexes


def setup_log():
    os.makedirs(config.LOG_DIR, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(
                os.path.join(config.LOG_DIR, "crawler.log"), encoding="utf-8"
            ),
            logging.StreamHandler(),
        ],
    )


def main():
    setup_log()
    log = logging.getLogger("fangdi")
    log.info("开始抓取 (proxy=%s)", config.PROXY_URL or "直连")
    raw = fetch_all()

    if "getIndexMessage.action" not in raw:
        log.error("未拿到 getIndexMessage 数据，本次放弃写库")
        return 1

    snap, districts, projects = normalize(raw)
    # 简单校验：全市一手房套数必须 > 0，防止反爬返回脏数据
    if snap["stats"]["firsthand_sets"] <= 0:
        log.error("全市一手房套数为0，疑似抓取异常，放弃写库")
        return 1

    ensure_indexes()
    hour = save(snap, districts, projects)
    log.info(
        "写入完成 %s | 一手房=%s套 今日签约=%s套 昨日二手成交=%s套 | 区=%d 楼盘=%d",
        hour,
        snap["stats"]["firsthand_sets"],
        snap["stats"]["today_sign_sets"],
        snap["yesterday"].get("yesterday_secondhand_sets"),
        len(districts),
        len(projects),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
