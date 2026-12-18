# -*- coding: utf-8 -*-
"""把原始接口 JSON 归一化为结构化快照。

金额/面积单位统一：面积统一存平方米(㎡)，展示层再换算万㎡。
"""
from datetime import datetime


def _num(v):
    try:
        return float(v) if v not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def normalize(raw):
    """返回 (snapshot_doc, district_docs, project_docs)。"""
    idx = raw.get("getIndexMessage.action", {}) or {}
    review = raw.get("getHouseReview.action", {}) or {}
    bargain = raw.get("getHosueBargain.action", {}) or {}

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
            "firsthand_area": _num(z.get("z_leaving_area")),          # 一手房可售面积㎡
            "ordinary_sets": _num(z.get("z_leaving_num_p")),          # 一手房普通住宅套数
            "ordinary_area": _num(z.get("z_leaving_area_p")),         # 一手房普通住宅面积㎡
            "secondhand_listings": _num(z.get("z_listedcount")),      # 二手房挂牌笔数
            "secondhand_area": _num(z.get("z_listedarea")),           # 二手房挂牌面积㎡
        })
        for pr in (z.get("listProject") or [])[:3]:  # 每个区首页只展示前3个楼盘
            projects.append({
                "zoneid": z.get("zoneid"),
                "zonename": name,
                "project_id": pr.get("project_id"),
                "projectname": pr.get("projectname"),
                "projectadr": pr.get("projectadr"),
                "leaving_sets": _num(pr.get("z_leaving_num")),
                "leaving_area": _num(pr.get("z_leaving_area")),
            })

    # 昨日二手房成交：getHouseReview.listHouseReview6 为汇总（ecount/earea）
    yesterday = {}
    for item in (review.get("listHouseReview6") or []):
        yesterday = {
            "yesterday_secondhand_sets": _num(item.get("ecount")),
            "yesterday_secondhand_area": _num(item.get("earea")),
            "yesterday_firsthand_sets": _num(item.get("dcount")),
            "yesterday_firsthand_area": _num(item.get("darea")),
        }
        break
    if not yesterday:
        # 兜底：todayselled* 字段
        yesterday = {
            "yesterday_secondhand_sets": _num(review.get("todayselledcount")),
            "yesterday_secondhand_area": _num(review.get("todayselledarea")),
        }

    # 各区今日一手房成交（首页表格）
    bargain_rows = []
    for r in (bargain.get("listHosueBargain") or []):
        bargain_rows.append({
            "zonename": r.get("zonename"),
            "zoneid": r.get("zoneid"),
            "ordinary_sign_sets": _num(r.get("z_sign_num")),
            "ordinary_sign_area": _num(r.get("z_sign_area")),
            "all_sign_sets": _num(r.get("sign_num")),
            "all_sign_area": _num(r.get("sign_area")),
        })

    snap = {
        "captured_at": now,
        "capture_date": now.strftime("%Y-%m-%d"),
        "source": "fangdi.com.cn",
        "stats": {
            # 可售住宅 - 全市
            "firsthand_sets": _num(city.get("z_leaving_num")),
            "firsthand_area": _num(city.get("z_leaving_area")),
            "ordinary_sets": _num(city.get("z_leaving_num_p")),
            "ordinary_area": _num(city.get("z_leaving_area_p")),
            "secondhand_listings": _num(city.get("z_listedcount")),
            "secondhand_area": _num(city.get("z_listedarea")),
            # 今日签约
            "today_sign_sets": _num(idx.get("todaySign_ts")),
            "today_sign_area": _num(idx.get("todaySign_area")),
        },
        "yesterday": yesterday,
        "bargain_by_district": bargain_rows,
        "district_count": len(districts),
        "raw_ok": {
            "index": bool(idx),
            "review": bool(review),
            "bargain": bool(bargain),
        },
    }
    return snap, districts, projects
