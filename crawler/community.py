# -*- coding: utf-8 -*-
"""小区二手房挂牌抓取（接口直调版，破解瑞数）。

核心：瑞数 hook 了 XMLHttpRequest/fetch，页面内 JS 发请求会自动带 token。
所以只需打开**一个页面**过瑞数，之后在页面上下文里用 fetch 直接调接口，
无需逐条导航（原来147条要15分钟，现在秒级）。

链路（来自 HAR 抓包）：
  1. old_house.html -> getVerify.action(验证码) -> ddddocr OCR -> checkVerify
  2. selectOldHouse.action -> 挂牌列表 htmlView(表格) + 分页
  3. 每条 detail_id -> selectOldHouseInfo.action -> oldhouseid
  4. oldhouseid -> selectNewOldHouse.action -> 挂牌价 price(万元)/面积/机构
"""
import re
import html
import json
import time
import logging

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
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html_view, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 7:
            continue
        cell0 = _clean_cell(tds[0])
        if cell0 in ("所在区域", "") or "详情" in _clean_cell(tds[-1]):
            continue
        m = re.search(r"id=([0-9a-f]+)", tds[-1])
        rows.append({
            "detail_id": m.group(1) if m else None,
            "district": cell0,
            "location": _clean_cell(tds[1]),
            "house_type": _clean_cell(tds[2]),
            "orientation": _clean_cell(tds[3]),
            "total_floor": _clean_cell(tds[4]),
            "area": _clean_cell(tds[5]),
        })
    pc = re.search(r"page_total_counts[^>]*>.*?<i>(\d+)</i>", html_view, re.S)
    pt = re.search(r"page_total[^>]*>.*?共<i>(\d+)</i>页", html_view, re.S)
    return rows, {
        "record_count": int(pc.group(1)) if pc else len(rows),
        "page_count": int(pt.group(1)) if pt else 1,
    }


def parse_agency_html(html_view):
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html_view or "", re.S):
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


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# 页面内 JS：批量调详情接口（瑞数自动签名）
JS_FETCH_DETAILS = r"""
async (ids) => {
  const out = {};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const post = async (url, body) => {
    const r = await fetch(url, {
      method:'POST',
      headers:{'X-Requested-With':'XMLHttpRequest',
               'Content-Type':'application/x-www-form-urlencoded;charset=UTF-8'},
      body: body
    });
    return await r.text();
  };
  const grab = async (did) => {
    try {
      const infoTxt = await post('/oldhouse/selectOldHouseInfo.action', 'salebrandid='+did);
      const info = JSON.parse(infoTxt);
      const ohid = info.oldhouseid;
      if (!ohid) return null;
      await sleep(120);
      const detailTxt = await post('/oldhouse/selectNewOldHouse.action',
                                   'oldhouseid='+ohid+'&currentPage=1');
      return JSON.parse(detailTxt);
    } catch(e) { return null; }
  };
  for (const did of ids) {
    let d = await grab(did);
    if (!d) { await sleep(300); d = await grab(did); }  // 失败重试一次
    out[did] = d;
    await sleep(150);  // 限速，降低被拦
  }
  return out;
}
"""


def fetch_community(district, region, block_name, max_pages=30, with_price=True):
    """抓一个小区的全部挂牌（含价格）。返回 (listings, meta)。"""
    proxy_cfg = {"server": config.PROXY_URL} if config.PROXY_URL else None
    ocr = _get_ocr()

    with sync_playwright() as p:
        kw = dict(
            headless=config.HEADLESS, executable_path=config.CHROME_PATH,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        if proxy_cfg:
            kw["proxy"] = proxy_cfg
        browser = p.chromium.launch(**kw)
        ctx = browser.new_context(user_agent=UA, viewport={"width": 1440, "height": 900})
        page = ctx.new_page()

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
                try: store["list"] = json.loads(r.text())
                except Exception: pass
        page.on("response", on_resp)

        def _do_query():
            img = store.get("verify_img")
            if not img:
                return ""
            code = ocr.classification(img).upper()
            log.info("验证码识别: %s", code)
            page.fill("#check_input", code)
            page.fill('input[name="blockName"]', block_name)
            page.evaluate(
                """(v) => { const s=document.getElementById('district');
                    if(s){s.value=v;s.dispatchEvent(new Event('change',{bubbles:true}));} }""", district)
            page.wait_for_timeout(600)
            page.locator("button.red_btn").first.click()
            page.wait_for_timeout(2500)
            return str(store.get("check", ""))

        page.goto(config.SITE_OLDHOUSE, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(1500)
        if not store.get("verify_img"):
            browser.close()
            return [], {"error": "no_verify_image"}
        check = _do_query()
        if "TRUE" not in check.upper():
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
            browser.close()
            return [], {"error": "no_list", "check": check}

        rows, meta = parse_list_html(html_view)
        log.info("小区 %s 挂牌 %s 条 / %s 页", block_name, meta["record_count"], meta["page_count"])
        all_rows = list(rows)
        for pn in range(2, min(meta["page_count"], max_pages) + 1):
            page.locator(".page_next").first.click()
            page.wait_for_timeout(1000)
            hv = (store.get("list", {}) or {}).get("htmlView", "")
            r, _ = parse_list_html(hv)
            if not r:
                break
            all_rows.extend(r)

        # 接口直调批量抓详情价格（在同一页面上下文，瑞数自动签名）
        prices = []       # 总价(万元)，兼容旧字段
        unit_prices = []  # 单价(元/㎡)，马工要的均价口径
        if with_price:
            ids = [r["detail_id"] for r in all_rows if r.get("detail_id")]
            # 分批，每批30个，避免单次 evaluate 太久
            details = {}
            batch_size = 20
            for i in range(0, len(ids), batch_size):
                batch = ids[i:i + batch_size]
                try:
                    details.update(page.evaluate(JS_FETCH_DETAILS, batch))
                except Exception as ex:
                    log.warning("详情批次 %d 失败: %s", i // batch_size, str(ex)[:100])
                time.sleep(1)  # 批间缓冲，降低风控
            for row in all_rows:
                d = details.get(row.get("detail_id"))
                if d and d.get("price") is not None:
                    pw = float(d.get("price") or 0)
                    area = float(d.get("buildingarea") or 0)
                    unit = round(pw * 10000 / area, 2) if area > 0 else None
                    row.update({
                        "price_wan": pw,
                        "unit_price": unit,          # 元/㎡
                        "building_area": d.get("buildingarea"),
                        "usage": d.get("usage"),
                        "decoration": d.get("decorate"),
                        "finish_date": d.get("finishdate"),
                        "inspect_date": d.get("inspectdate"),
                        "house_number": d.get("housenumber"),
                        "wyyard": d.get("wyyard"),
                        "district_name": d.get("district"),
                        "agencies": parse_agency_html(d.get("htmlView", "")),
                    })
                    prices.append(pw)
                    if unit is not None:
                        unit_prices.append(unit)
        browser.close()

    for row in all_rows:
        row["community"] = block_name
        row["district_code"] = district
    # 均价口径：每㎡单价(元/㎡)的平均，而不是总价平均
    avg_unit = round(sum(unit_prices) / len(unit_prices), 0) if unit_prices else None
    meta["avg_price_per_sqm"] = avg_unit       # 主口径：元/㎡
    meta["avg_price_wan"] = round(sum(prices) / len(prices), 2) if prices else None  # 兼容旧字段
    meta["priced_count"] = len(prices)
    log.info("小区 %s 均价 %s 元/㎡ (有效价格 %d 条)", block_name, avg_unit, len(prices))
    return all_rows, meta
