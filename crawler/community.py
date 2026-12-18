# -*- coding: utf-8 -*-
"""小区二手房挂牌抓取。

链路（来自 HAR 抓包 上海房产小区挂牌抓取.har）：
  1. old_house.html  -> getVerify.action(验证码图) + getRegion.action(板块)
  2. 填验证码 -> checkVerify.action 校验(TRUE/FALSE)
  3. selectOldHouse.action  -> 挂牌列表 htmlView(HTML表格) + 分页
  4. 每条房源 -> selectNewOldHouse.action(oldhouseid,currentPage) -> 房源基本信息 + 挂牌机构 htmlView
  5. 每个挂牌 -> selectOldHouseInfo2.action(applyinspectid) -> 挂牌详情

验证码用 ddddocr 本地识别（4位字母数字，识别稳定）。
所有请求在 Playwright 页面上下文内发出（带上瑞数 token + JSESSIONID）。
"""
import re
import html
import json
import logging
from datetime import datetime

import ddddocr
from playwright.sync_api import sync_playwright

from . import config

log = logging.getLogger("fangdi.community")

_ocr = None


def _get_ocr():
    global _ocr
    if _ocr is None:
        _ocr = ddddocr.DdddOcr(show_ad=False)
    return _ocr


def _clean_cell(s):
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).replace("\u3000", " ").strip()


def parse_list_html(html_view):
    """解析 selectOldHouse.action 的 htmlView 表格 -> 房源列表。"""
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html_view, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 7:
            continue
        # 跳过表头行（每页都有）
        cell0 = _clean_cell(tds[0])
        if cell0 in ("所在区域", "") or "详情" in _clean_cell(tds[-1]):
            continue
        # 详情链接中的 id: old_house_list_detail.html?id=xxx
        m = re.search(r"id=([0-9a-f]+)", tds[-1])
        rows.append({
            "detail_id": m.group(1) if m else None,
            "district": _clean_cell(tds[0]),
            "location": _clean_cell(tds[1]),      # 房屋坐落
            "house_type": _clean_cell(tds[2]),    # 房型
            "orientation": _clean_cell(tds[3]),   # 朝向
            "total_floor": _clean_cell(tds[4]),   # 总楼层
            "area": _clean_cell(tds[5]),          # 面积(㎡)
        })
    # 分页信息
    pc = re.search(r"page_total_counts[^>]*>.*?<i>(\d+)</i>", html_view, re.S)
    pt = re.search(r"page_total[^>]*>.*?共<i>(\d+)</i>页", html_view, re.S)
    return rows, {
        "record_count": int(pc.group(1)) if pc else len(rows),
        "page_count": int(pt.group(1)) if pt else 1,
    }


def parse_agency_html(html_view):
    """解析挂牌机构表格 -> [(核验编号, 机构名, 电话, applyinspectid)]"""
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html_view, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 4:
            continue
        m = re.search(r"id=(\d+)", tds[-1])
        out.append({
            "verify_no": _clean_cell(tds[0]),
            "agency": _clean_cell(tds[1]),
            "phone": _clean_cell(tds[2]),
            "applyinspectid": m.group(1) if m else None,
        })
    return out


def fetch_community(district, region, block_name, max_pages=30):
    """抓一个小区的全部挂牌。district/region 为官网编码，block_name 为小区名关键词。

    返回 (listings, meta)。listings 每条形如：
      {detail_id, location, house_type, area, price, ..., agencies:[{...}]}
    """
    proxy_cfg = {"server": config.PROXY_URL} if config.PROXY_URL else None
    ocr = _get_ocr()
    listings = []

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
            viewport={"width": 1440, "height": 900},
        )
        page = ctx.new_page()

        # 监听响应
        store = {}
        def on_resp(r):
            u = r.url
            if "getVerify.action" in u:
                try: store["verify_img"] = r.body()
                except Exception: pass
            elif "checkVerify.action" in u:
                try: store["check"] = r.text().strip()
                except Exception: pass
            elif "selectOldHouse.action" in u:
                try: store["list"] = r.json()
                except Exception: pass
            elif "selectNewOldHouse.action" in u:
                try:
                    store["house"] = json.loads(r.text())
                    log.info("  [捕获house] %d字段", len(store["house"]))
                except Exception as ex:
                    log.warning("解析house失败:%s", ex)
            elif "selectOldHouseInfo2.action" in u:
                try: store["agency_detail"] = r.json()
                except Exception: pass
        page.on("response", on_resp)

        def _do_query():
            """选区->填小区名->OCR当前验证码->点查询。返回 check 文本。"""
            img = store.get("verify_img")
            if not img:
                return ""
            code = ocr.classification(img).upper()
            log.info("验证码识别: %s", code)
            page.fill("#check_input", code)
            page.fill('input[name="blockName"]', block_name)
            # layui 隐藏了原生 select，用 JS 设值并派发 change（layui 监听后同步）
            page.evaluate(
                """(v) => {
                    const s = document.getElementById('district');
                    if (s) { s.value = v; s.dispatchEvent(new Event('change',{bubbles:true})); }
                }""",
                district,
            )
            page.wait_for_timeout(600)
            page.locator("button.red_btn").first.click()
            page.wait_for_timeout(2500)
            return str(store.get("check", ""))

        # 进入筛选页（触发验证码）
        page.goto(config.SITE_OLDHOUSE, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(1500)
        if not store.get("verify_img"):
            log.error("未拿到验证码图片")
            browser.close()
            return [], {"error": "no_verify_image"}

        check = _do_query()
        if "TRUE" not in check.upper():
            # 验证码错/板块异步刷新导致图变化 -> 刷新重来，最多重试3次
            for attempt in range(3):
                log.warning("验证码校验失败(%s)，第%d次刷新重试", check, attempt + 1)
                page.reload(wait_until="networkidle")
                page.wait_for_timeout(1200)
                check = _do_query()
                if "TRUE" in check.upper():
                    break

        data = store.get("list", {})
        html_view = data.get("htmlView", "") if isinstance(data, dict) else ""
        if not html_view:
            log.error("未拿到挂牌列表 htmlView")
            browser.close()
            return [], {"error": "no_list", "check": check}

        rows, meta = parse_list_html(html_view)
        log.info("小区 %s 挂牌 %s 条 / %s 页", block_name, meta["record_count"], meta["page_count"])

        # 翻页抓取（第1页已在 store['list']）
        pages_to_fetch = min(meta["page_count"], max_pages)
        all_rows = list(rows)
        for pn in range(2, pages_to_fetch + 1):
            # 点下一页按钮
            page.locator(".page_next").first.click()
            page.wait_for_timeout(1200)
            d = store.get("list", {})
            hv = d.get("htmlView", "") if isinstance(d, dict) else ""
            r, _ = parse_list_html(hv)
            if not r:
                break
            all_rows.extend(r)

        # 列表即为挂牌情况（坐落/房型/朝向/楼层/面积）。
        # 价格与经纪机构在详情页，瑞数对连续导航敏感、稳定性差，
        # 这里保留列表数据；如后续需要价格再单独补详情服务。
        for row in all_rows:
            row["community"] = block_name
            row["district_code"] = district
            listings.append(row)

        browser.close()
    return listings, meta
