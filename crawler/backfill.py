# -*- coding: utf-8 -*-
"""补抓缺失的价格：对库里无价格的房源，用慢节奏逐个抓详情补齐。

用法: python -m crawler.backfill [community]
"""
import sys
import time
import logging

from playwright.sync_api import sync_playwright
from pymongo import MongoClient

from . import config
from . import proxy as proxymod
from .community import parse_agency_html, UA
from .store import save_listings, save_community_stat, get_db
from . import pricing

log = logging.getLogger("fangdi.backfill")

JS_GRAB = r"""
async (did) => {
  const post = async (url, body) => {
    const r = await fetch(url, {
      method:'POST',
      headers:{'X-Requested-With':'XMLHttpRequest',
               'Content-Type':'application/x-www-form-urlencoded;charset=UTF-8'},
      body: body});
    return await r.text();
  };
  try {
    const info = JSON.parse(await post('/oldhouse/selectOldHouseInfo.action','salebrandid='+did));
    if (!info.oldhouseid) return null;
    const d = JSON.parse(await post('/oldhouse/selectNewOldHouse.action','oldhouseid='+info.oldhouseid+'&currentPage=1'));
    return d;
  } catch(e) { return null; }
}
"""


def backfill(community="玉兰香苑", retries=3):
    db = get_db()
    rows = list(db[config.COL_LISTING].find({"community": community}))
    missing = [r for r in rows if not r.get("price_wan") or r["price_wan"] <= 0]
    log.info("总 %d 套, 缺价格 %d 套, 开始补抓", len(rows), len(missing))
    if not missing:
        return 0

    fixed = 0
    with sync_playwright() as p:
        kw = dict(headless=True, executable_path=config.CHROME_PATH,
                  args=["--no-sandbox", "--disable-blink-features=AutomationControlled"])
        pc = proxymod.proxy_config() if config.PROXY_MODE == "qg" else (
            {"server": config.PROXY_URL} if config.PROXY_MODE == "squid" else None)
        if pc:
            kw["proxy"] = pc
        browser = p.chromium.launch(**kw)
        ctx = browser.new_context(user_agent=UA)
        page = ctx.new_page()
        page.goto(config.SITE_OLDHOUSE, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(1500)

        for i, r in enumerate(missing):
            did = r.get("detail_id")
            if not did:
                continue
            d = None
            for attempt in range(retries):
                try:
                    d = page.evaluate(JS_GRAB, did)
                except Exception:
                    d = None
                if d and d.get("price") is not None:
                    break
                time.sleep(1)
            if d and d.get("price") is not None:
                pw = float(d["price"])
                area = float(d.get("buildingarea") or 0)
                db[config.COL_LISTING].update_one(
                    {"_id": r["_id"]},
                    {"$set": {
                        "price_wan": pw,
                        "unit_price": round(pw * 10000 / area, 2) if area > 0 else None,
                        "building_area": d.get("buildingarea"),
                        "usage": d.get("usage"),
                        "inspect_date": d.get("inspectdate"),
                        "house_number": d.get("housenumber"),
                        "wyyard": d.get("wyyard"),
                        "agencies": parse_agency_html(d.get("htmlView", "")),
                    }},
                )
                fixed += 1
            if (i + 1) % 10 == 0:
                log.info("  补抓进度 %d/%d, 成功 %d", i + 1, len(missing), fixed)
            time.sleep(0.5)  # 慢节奏，降低被拦
        browser.close()

    # 重算三维度均价
    rows = list(db[config.COL_LISTING].find({"community": community}))
    priced = [r for r in rows if r.get("price_wan")]
    s_all = pricing.robust_stats(pricing.by_period(priced, None))
    s_m = pricing.robust_stats(pricing.by_period(priced, 30))
    s_w = pricing.robust_stats(pricing.by_period(priced, 7))
    from datetime import datetime
    day = datetime.now().strftime("%Y-%m-%d")
    db[config.COL_COMMUNITY_STAT].update_one(
        {"community": community, "capture_day": day},
        {"$set": {
            "avg_all": s_all["avg"], "avg_month": s_m["avg"], "avg_week": s_w["avg"],
            "median_all": s_all["median"], "count_all": s_all["count"],
            "count_month": s_m["count"], "count_week": s_w["count"],
            "removed_all": s_all["removed"], "dedup_all": s_all["dedup"],
            "avg_price_per_sqm": s_all["avg"],
            "priced_count": len(priced),
        }}, upsert=True,
    )
    log.info("补抓完成: 成功 %d 套, 现有价格 %d 套, 三维度均价 %s/%s/%s",
             fixed, len(priced), s_all["avg"], s_m["avg"], s_w["avg"])
    return fixed


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    name = sys.argv[1] if len(sys.argv) > 1 else "玉兰香苑"
    backfill(name)
