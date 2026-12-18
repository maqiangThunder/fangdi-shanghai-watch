# -*- coding: utf-8 -*-
"""把原始接口 JSON 归一化为结构化快照。
面积统一存平方米(㎡)，展示层再换算万㎡。
"""
from datetime import datetime


def _num(v):
    try:
        return float(v) if v not in (None, "", "null") else 0.0
    except (TypeError, ValueError):
        return 0.0


def normalize(raw):
    """返回 (snapshot_doc, district_docs, project_docs)。"""
    idx = raw.get("getIndexMessage.action", {}) or {}
    ysell = raw.get("getSHYesterdaySell.action", {}) or {}
    review = raw.get("getHouseReview.action", {}) or {}
    bargain = raw.get("getHosueBargain.action", {}) or {}

    # getSHYesterdaySell 可能直接是对象，也可能包在 list 里
    if isinstance(ysell, list):
        ysell = ysell[0] if ysell else {}
    if "sellcount" not in ysell:
        for k in ("data", "result", "yesterdaySell"):
            if isinstance(ysell.get(k), dict) and "sellcount" in ysell[k]:
                ysell = ysell[k]
                break

    now = datetime.now()
    supply = idx.get("housingSupply", []) or []
    city = next((z for z in supply if z.get("zonename") == "全市"), {})

    districts = []
    projects = []
    for z in supply:
        name = z.get("zonename")
        if not name or name == "全市":
            continue
        districts.append({
            "zoneid": z.get("zoneid"),
            "zonename": name,
            "firsthand_sets": _num(z.get("z_leaving_num")),
            "firsthand_area": _num(z.get("z_leaving_area")),
            "ordinary_sets": _num(z.get("z_leaving_num_p")),
            "ordinary_area": _num(z.get("z_leaving_area_p")),
            "secondhand_listings": _num(z.get("z_listedcount")),
            "secondhand_area": _num(z.get("z_listedarea")),
        })
        for pr in (z.get("listProject") or [])[:3]:
            projects.append({
                "zoneid": z.get("zoneid"),
                "zonename": name,
                "project_id": pr.get("project_id"),
                "projectname": pr.get("projectname"),
                "projectadr": pr.get("projectadr"),
                "leaving_sets": _num(pr.get("z_leaving_num")),
                "leaving_area": _num(pr.get("z_leaving_area")),
            })

    # 昨日二手房成交：来自 getSHYesterdaySell.action（权威口径，截图658套）
    yesterday = {
        "yesterday_secondhand_sets": _num(ysell.get("sellcount")),
        "yesterday_secondhand_area": _num(ysell.get("sellsumarea")),
        "yesterday_secondhand_amount": _num(ysell.get("sellsumprice")),
    }
    # 兜底：交易页口径（口径不同，仅应急）
    if not yesterday["yesterday_secondhand_sets"]:
        for item in (review.get("listHouseReview6") or []):
            yesterday = {
                "yesterday_secondhand_sets": _num(item.get("ecount")),
                "yesterday_secondhand_area": _num(item.get("earea")),
                "yesterday_secondhand_amount": 0.0,
            }
            break

    # 今日一手房成交：getHosueBargain 各区汇总（供趋势图）
    today_deal_sets = 0.0
    today_deal_area = 0.0
    bargain_rows = []
    for r in (bargain.get("listHosueBargain") or []):
        all_sets = _num(r.get("sign_num"))
        all_area = _num(r.get("sign_area"))
        today_deal_sets += all_sets
        today_deal_area += all_area
        bargain_rows.append({
            "zonename": r.get("zonename"), "zoneid": r.get("zoneid"),
            "ordinary_sign_sets": _num(r.get("z_sign_num")),
            "ordinary_sign_area": _num(r.get("z_sign_area")),
            "all_sign_sets": all_sets, "all_sign_area": all_area,
        })

    snap = {
        "captured_at": now,
        "capture_date": now.strftime("%Y-%m-%d"),
        "source": "fangdi.com.cn",
        "stats": {
            "firsthand_sets": _num(city.get("z_leaving_num")),
            "firsthand_area": _num(city.get("z_leaving_area")),
            "ordinary_sets": _num(city.get("z_leaving_num_p")),
            "ordinary_area": _num(city.get("z_leaving_area_p")),
            "secondhand_listings": _num(city.get("z_listedcount")),
            "secondhand_area": _num(city.get("z_listedarea")),
            "today_sign_sets": _num(idx.get("todaySign_ts")),
            "today_sign_area": _num(idx.get("todaySign_area")),
            # 一手房成交用官网"今日签约"全市口径(todaySign_ts)，
            # 不再用 getHosueBargain 各区表格汇总(仅6区,口径不一致)
            "today_deal_sets": _num(idx.get("todaySign_ts")),
            "today_deal_area": _num(idx.get("todaySign_area")),
        },
        "yesterday": yesterday,
        "bargain_by_district": bargain_rows,
        "district_count": len(districts),
        "raw_ok": {
            "index": bool(idx), "yesterday": bool(ysell), "bargain": bool(bargain),
        },
    }
    return snap, districts, projects
