# -*- coding: utf-8 -*-
"""Flask：只读 MongoDB，提供 API + 前端页面。"""
import os
from datetime import datetime, timedelta
from flask import Flask, jsonify, send_from_directory, request
from pymongo import MongoClient, DESCENDING

app = Flask(__name__, static_folder="static", static_url_path="/static")

MONGO_URI = os.environ.get("FANGDI_MONGO_URI", "mongodb://127.0.0.1:27017")
MONGO_DB = os.environ.get("FANGDI_MONGO_DB", "fangdi_watch")
_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
_db = _client[MONGO_DB]
COL_SNAP = "snapshots"
COL_DIST = "districts"
COL_PROJ = "projects"


def _clean(doc):
    """把 ObjectId/DateTime 转成可 JSON 序列化。"""
    if doc is None:
        return None
    doc = dict(doc)
    doc.pop("_id", None)
    for k, v in list(doc.items()):
        if isinstance(v, datetime):
            doc[k] = v.strftime("%Y-%m-%d %H:%M:%S")
    return doc


@app.route("/api/latest")
def api_latest():
    d = _db[COL_SNAP].find_one(sort=[("captured_at", DESCENDING)])
    return jsonify(_clean(d))


@app.route("/api/history")
def api_history():
    """按天取每日最后一次快照，用于趋势图。默认最近30天。"""
    days = min(int(request.args.get("days", 30)), 365)
    since = datetime.now() - timedelta(days=days)
    docs = list(
        _db[COL_SNAP].find(
            {"captured_at": {"$gte": since}}, sort=[("captured_at", 1)]
        )
    )
    # 每天取最后一条
    by_day = {}
    for d in docs:
        by_day[d["capture_date"]] = d
    out = []
    for date in sorted(by_day):
        s = _clean(by_day[date])
        out.append({
            "date": date,
            "captured_at": s.get("captured_at"),
            "stats": s.get("stats", {}),
            "yesterday": s.get("yesterday", {}),
        })
    return jsonify(out)


def _latest_batch(collection, sort_key):
    """取最近一次抓取的批次：先找最新 captured_at，再按精确时间取该批全部记录。"""
    last = _db[collection].find_one(sort=[("captured_at", DESCENDING)])
    if not last or "captured_at" not in last:
        return []
    ts = last["captured_at"]
    return list(_db[collection].find(
        {"captured_at": ts}, sort=[(sort_key, -1)]
    ))


@app.route("/api/districts")
def api_districts():
    """最近一次抓取的区级可售住宅。"""
    return jsonify([_clean(d) for d in _latest_batch(COL_DIST, "firsthand_sets")])


@app.route("/api/projects")
def api_projects():
    return jsonify([_clean(d) for d in _latest_batch(COL_PROJ, "leaving_sets")])


@app.route("/api/status")
def api_status():
    total = _db[COL_SNAP].count_documents({})
    latest = _db[COL_SNAP].find_one(sort=[("captured_at", DESCENDING)])
    return jsonify({
        "ok": True,
        "snapshots": total,
        "last_capture": _clean(latest).get("captured_at") if latest else None,
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8907, threaded=True)
