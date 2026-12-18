# -*- coding: utf-8 -*-
"""MongoDB 存储：幂等写入 + 索引。"""
from pymongo import MongoClient, ASCENDING, DESCENDING
from . import config


_client = None


def get_db():
    global _client
    if _client is None:
        _client = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=5000)
    return _client[config.MONGO_DB]


def ensure_indexes():
    db = get_db()
    db[config.COL_SNAPSHOT].create_index([("captured_at", DESCENDING)])
    db[config.COL_SNAPSHOT].create_index([("capture_hour", 1)], unique=True)
    db[config.COL_DISTRICT].create_index(
        [("captured_at", DESCENDING), ("zonename", 1)])
    db[config.COL_PROJECT].create_index(
        [("captured_at", DESCENDING), ("project_id", 1)])
    db[config.COL_LISTING].create_index([("captured_at", DESCENDING)])
    db[config.COL_LISTING].create_index(
        [("community", 1), ("capture_day", 1)])
    db[config.COL_COMMUNITY_STAT].create_index(
        [("community", 1), ("capture_day", 1)], unique=True)


def save(snap, districts, projects):
    db = get_db()
    ensure_indexes()

    # 同一小时内只保留一条快照（幂等：重跑覆盖）
    snap = dict(snap)
    snap["capture_hour"] = snap["captured_at"].strftime("%Y-%m-%d %H")
    db[config.COL_SNAPSHOT].update_one(
        {"capture_hour": snap["capture_hour"]},
        {"$set": snap},
        upsert=True,
    )

    ts = snap["captured_at"]
    if districts:
        docs = []
        for d in districts:
            row = dict(d)
            row["captured_at"] = ts
            docs.append(row)
        db[config.COL_DISTRICT].insert_many(docs)
    if projects:
        docs = []
        for p in projects:
            row = dict(p)
            row["captured_at"] = ts
            docs.append(row)
        db[config.COL_PROJECT].insert_many(docs)
    return snap["capture_hour"]


def save_listings(rows, community):
    """保存一个小区的挂牌快照：每天一次，按 (小区,日期) 幂等替换。"""
    from datetime import datetime
    db = get_db()
    ensure_indexes()
    if not rows:
        return 0
    ts = datetime.now()
    day = ts.strftime("%Y-%m-%d")
    docs = []
    for r in rows:
        row = dict(r)
        row["captured_at"] = ts
        row["capture_day"] = day
        docs.append(row)
    # 先删该小区当天旧数据，再插入（重跑不重复）
    db[config.COL_LISTING].delete_many({"community": community, "capture_day": day})
    db[config.COL_LISTING].insert_many(docs)
    return len(docs)


def save_community_stat(meta, community):
    """保存小区当日均价快照（按 小区+日期 幂等），供均价趋势图。"""
    from datetime import datetime
    avg = meta.get("avg_price_wan")
    if not meta.get("avg_price_per_sqm") and not avg:
        return False
    db = get_db()
    ensure_indexes()
    day = datetime.now().strftime("%Y-%m-%d")
    doc = {
        "community": community,
        "capture_day": day,
        "captured_at": datetime.now(),
        "avg_all": meta.get("avg_all"),        # 全部核验时间 元/㎡
        "avg_month": meta.get("avg_month"),    # 最近一个月核验 元/㎡
        "avg_week": meta.get("avg_week"),      # 最近一周核验 元/㎡
        "median_all": meta.get("median_all"),
        "count_all": meta.get("count_all", 0),
        "count_month": meta.get("count_month", 0),
        "count_week": meta.get("count_week", 0),
        "removed_all": meta.get("removed_all", 0),   # 剔除乱挂数
        "dedup_all": meta.get("dedup_all", 0),       # 去重数
        "avg_price_per_sqm": meta.get("avg_price_per_sqm"),   # 兼容旧字段
        "avg_price_wan": avg,
        "listing_count": meta.get("record_count", 0),
        "priced_count": meta.get("priced_count", 0),
    }
    db[config.COL_COMMUNITY_STAT].update_one(
        {"community": community, "capture_day": day},
        {"$set": doc}, upsert=True,
    )
    return True
