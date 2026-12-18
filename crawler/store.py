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
