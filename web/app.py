# -*- coding: utf-8 -*-
"""Flask：只读 MongoDB，提供 API + 前端页面。带登录认证（暴露公网必需）。"""
import os
import hmac
import functools
from datetime import datetime, timedelta
from flask import (
    Flask, jsonify, send_from_directory, request,
    session, redirect, render_template_string,
)
from pymongo import MongoClient, DESCENDING

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.secret_key = os.environ.get("FANGDI_SECRET", "fangdi-watch-change-me-2026")

# 登录凭据：默认 admin/maqiang520，可用环境变量覆盖
ADMIN_USER = os.environ.get("FANGDI_ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("FANGDI_ADMIN_PASS", "maqiang520")

MONGO_URI = os.environ.get("FANGDI_MONGO_URI", "mongodb://127.0.0.1:27017")
MONGO_DB = os.environ.get("FANGDI_MONGO_DB", "fangdi_watch")
_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
_db = _client[MONGO_DB]
COL_SNAP = "snapshots"
COL_DIST = "districts"
COL_PROJ = "projects"
COL_LISTING = "listings"
COL_COMMUNITY_STAT = "community_stats"


# ---------- 登录认证 ----------
LOGIN_HTML = r"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>登录 · 上海楼市数据观察</title>
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
 background:linear-gradient(135deg,#eaf1fb,#d9e6f7);font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.box{width:360px;background:#fff;border-radius:16px;padding:36px 32px;box-shadow:0 12px 40px rgba(30,80,160,.14)}
.logo{width:64px;height:64px;display:block;margin:0 auto 14px}
h1{font-size:19px;text-align:center;margin:0 0 6px;color:#17365d;font-weight:700}
.sub{text-align:center;color:#8aa0bb;font-size:13px;margin:0 0 26px}
label{display:block;font-size:13px;color:#5a6b80;margin:14px 0 6px}
input{width:100%;height:42px;border:1px solid #d5dfeb;border-radius:8px;padding:0 12px;font-size:14px;outline:none;transition:.2s}
input:focus{border-color:#1e6fd9;box-shadow:0 0 0 3px rgba(30,111,217,.12)}
button{width:100%;height:44px;margin-top:24px;border:0;border-radius:8px;background:linear-gradient(90deg,#1e6fd9,#0d47a1);
 color:#fff;font-size:15px;font-weight:600;cursor:pointer;transition:.2s}
button:hover{filter:brightness(1.08)}
.err{color:#e53935;font-size:13px;text-align:center;min-height:18px;margin-top:10px}
</style></head><body>
<div class="box">
  <img class="logo" src="/static/logo.svg" alt="logo">
  <h1>上海楼市数据观察</h1>
  <p class="sub">请输入账号密码访问</p>
  <form method="post" action="/login">
    <label>账号</label><input name="username" autocomplete="username" autofocus>
    <label>密码</label><input name="password" type="password" autocomplete="current-password">
    <button type="submit">登 录</button>
    <div class="err">{{ err }}</div>
  </form>
</div></body></html>"""


def login_required(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect("/login")
        return fn(*args, **kwargs)
    return wrapper


@app.route("/login", methods=["GET", "POST"])
def login():
    err = ""
    if request.method == "POST":
        u = request.form.get("username", "")
        p = request.form.get("password", "")
        if hmac.compare_digest(u, ADMIN_USER) and hmac.compare_digest(p, ADMIN_PASS):
            session["logged_in"] = True
            return redirect("/")
        err = "账号或密码错误"
    return render_template_string(LOGIN_HTML, err=err)


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# ---------- 数据工具 ----------
def _clean(doc):
    if doc is None:
        return None
    doc = dict(doc)
    doc.pop("_id", None)
    for k, v in list(doc.items()):
        if isinstance(v, datetime):
            doc[k] = v.strftime("%Y-%m-%d %H:%M:%S")
    return doc


# ---------- API（全部需登录） ----------
@app.route("/api/latest")
@login_required
def api_latest():
    d = _db[COL_SNAP].find_one(sort=[("captured_at", DESCENDING)])
    return jsonify(_clean(d))


@app.route("/api/history")
@login_required
def api_history():
    """成交趋势数据。granularity=day(按天,每日最后一条) / hour(按小时,每条快照)。"""
    days = min(int(request.args.get("days", 30)), 365)
    gran = request.args.get("granularity", "day")
    since = datetime.now() - timedelta(days=days)
    docs = list(_db[COL_SNAP].find(
        {"captured_at": {"$gte": since}}, sort=[("captured_at", 1)]))

    def pack(d):
        s = _clean(d)
        # 二手房曲线取的是"抓到的昨日成交"，按真实成交日期(抓拍日-1天)展示
        cap = d.get("captured_at")
        if isinstance(cap, datetime):
            deal_dt = cap - timedelta(days=1)
            deal_date = deal_dt.strftime("%Y-%m-%d")
            deal_at = deal_dt.strftime("%Y-%m-%d %H:%M:%S")
        else:
            deal_date = deal_at = ""
        return {
            "date": d.get("capture_date"),
            "captured_at": s.get("captured_at"),
            "deal_date": deal_date,
            "deal_at": deal_at,
            "stats": s.get("stats", {}),
            "yesterday": s.get("yesterday", {}),
        }

    if gran == "hour":
        return jsonify([pack(d) for d in docs])

    # 按天：每天取最后一条；若该条二手房成交抓取失败(0)，回退当天最近一次有效值
    by_day = {}
    last_good_y = {}
    for d in docs:
        day = d["capture_date"]
        y = d.get("yesterday") or {}
        good_y = (d.get("raw_ok", {}).get("yesterday") is not False
                  and y.get("yesterday_secondhand_sets"))
        if good_y:
            last_good_y[day] = y
        d = dict(d)
        if not good_y and last_good_y.get(day):
            d["yesterday"] = last_good_y[day]
        by_day[day] = d
    return jsonify([pack(by_day[k]) for k in sorted(by_day)])


def _latest_batch(collection, sort_key):
    last = _db[collection].find_one(sort=[("captured_at", DESCENDING)])
    if not last or "captured_at" not in last:
        return []
    ts = last["captured_at"]
    return list(_db[collection].find(
        {"captured_at": ts}, sort=[(sort_key, -1)]))


@app.route("/api/districts")
@login_required
def api_districts():
    return jsonify([_clean(d) for d in _latest_batch(COL_DIST, "firsthand_sets")])


@app.route("/api/projects")
@login_required
def api_projects():
    return jsonify([_clean(d) for d in _latest_batch(COL_PROJ, "leaving_sets")])


@app.route("/api/listings")
@login_required
def api_listings():
    """小区挂牌：默认最新一次；支持 community + date(YYYY-MM-DD) 过滤。"""
    community = request.args.get("community", "")
    date = request.args.get("date", "")
    q = {}
    if community:
        q["community"] = community
    if date:
        q["capture_day"] = date
    else:
        last = _db[COL_LISTING].find_one(sort=[("captured_at", DESCENDING)])
        if not last:
            return jsonify([])
        q["captured_at"] = last["captured_at"]
    docs = list(_db[COL_LISTING].find(q, sort=[("price_wan", -1)]))
    return jsonify([_clean(d) for d in docs])


@app.route("/api/listing-dates")
@login_required
def api_listing_dates():
    """某小区有哪些抓取日期（供日期下拉）。"""
    community = request.args.get("community", "")
    q = {"community": community} if community else {}
    days = _db[COL_LISTING].distinct("capture_day", q)
    return jsonify(sorted([d for d in days if d], reverse=True))


@app.route("/api/communities")
@login_required
def api_communities():
    """已抓小区列表 + 各自最新条数。"""
    pipeline = [
        {"$sort": {"captured_at": -1}},
        {"$group": {
            "_id": "$community",
            "count": {"$sum": 1},
            "captured_at": {"$first": "$captured_at"},
        }},
        {"$project": {"_id": 0, "community": "$_id", "count": 1, "captured_at": 1}},
    ]
    out = []
    for r in _db[COL_LISTING].aggregate(pipeline):
        d = _clean(r)
        out.append(d)
    return jsonify(out)


@app.route("/api/community-trend")
@login_required
def api_community_trend():
    """小区挂牌均价历史（趋势图）。支持 ?community= 过滤，默认全部按小区分组。"""
    community = request.args.get("community", "")
    q = {}
    if community:
        q["community"] = community
    docs = list(_db[COL_COMMUNITY_STAT].find(q, sort=[("capture_day", 1)]))
    if community:
        return jsonify([{
            "day": d["capture_day"],
            "avg_all": d.get("avg_all"), "avg_month": d.get("avg_month"),
            "avg_week": d.get("avg_week"),
            "count_all": d.get("count_all", 0), "count_month": d.get("count_month", 0),
            "count_week": d.get("count_week", 0),
            "median_all": d.get("median_all"),
            "removed_all": d.get("removed_all", 0), "dedup_all": d.get("dedup_all", 0),
            "avg_price_per_sqm": d.get("avg_price_per_sqm"),
            "priced_count": d.get("priced_count", 0),
        } for d in docs])
    # 全部：按小区分组
    out = {}
    for d in docs:
        out.setdefault(d["community"], []).append({
            "day": d["capture_day"],
            "avg_all": d.get("avg_all"), "avg_month": d.get("avg_month"),
            "avg_week": d.get("avg_week"),
            "avg_price_per_sqm": d.get("avg_price_per_sqm"),
        })
    return jsonify(out)


@app.route("/api/status")
@login_required
def api_status():
    total = _db[COL_SNAP].count_documents({})
    latest = _db[COL_SNAP].find_one(sort=[("captured_at", DESCENDING)])
    return jsonify({
        "ok": True, "snapshots": total,
        "last_capture": _clean(latest).get("captured_at") if latest else None,
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.route("/")
@login_required
def index():
    return send_from_directory("static", "index.html")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8907, threaded=True)
