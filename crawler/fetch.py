# -*- coding: utf-8 -*-
"""用 Playwright 绕过瑞数动态反爬，抓取 fangdi.com.cn 的三个数据接口。

接口（均由浏览器 JS 触发，URL 带一次性 token，故必须走浏览器）：
  - getIndexMessage.action  -> 可售住宅(全市+各区) + 今日签约
  - getHosueBargain.action  -> 各区一手房今日成交明细 (备用)
  - getHouseReview.action   -> 昨日二手房成交(交易统计页)
"""
import json
from playwright.sync_api import sync_playwright
from . import config


def _capture(page, name, store):
    """注册响应监听：把匹配 name 的接口响应 JSON 存入 store。"""
    def on_response(resp):
        if name in resp.url:
            try:
                store[name] = resp.json()
            except Exception:
                pass
    page.on("response", on_response)


def fetch_all(proxy=None):
    """打开首页与交易统计页，返回抓到的原始 JSON dict。"""
    from . import proxy as proxymod
    if proxy is not None:
        proxy_cfg = {"server": proxy} if proxy else None
    elif config.PROXY_MODE == "qg":
        proxy_cfg = proxymod.proxy_config()   # 青果新会话=新IP
    elif config.PROXY_MODE == "squid":
        proxy_cfg = {"server": config.PROXY_URL} if config.PROXY_URL else None
    else:
        proxy_cfg = None
    result = {}
    with sync_playwright() as p:
        kw = dict(
            headless=config.HEADLESS,
            executable_path=config.CHROME_PATH,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        if proxy_cfg:
            kw["proxy"] = proxy_cfg
        browser = p.chromium.launch(**kw)
        ctx = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080},
        )
        page = ctx.new_page()

        # --- 首页：可售住宅 + 今日签约 + 各区一手房成交 ---
        _capture(page, "getIndexMessage.action", result)
        _capture(page, "getHosueBargain.action", result)
        page.goto(config.SITE_HOME, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2500)

        # --- 二手房页：昨日全市二手房成交(658套/53874㎡) ---
        _capture(page, "getSHYesterdaySell.action", result)
        page.goto(config.SITE_OLDHOUSE, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2000)

        # --- 交易统计页：一手房成交统计(趋势用) ---
        _capture(page, "getHouseReview.action", result)
        _capture(page, "getFirstTransactionStat.action", result)
        page.goto(config.SITE_TRADE, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2500)

        browser.close()
    return result
