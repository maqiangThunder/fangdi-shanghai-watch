# -*- coding: utf-8 -*-
"""挂牌均价算法：剔除乱挂 + 去重，算稳健均价。

问题：房东乱挂（远离市场价）、同房源重复挂牌，会严重扭曲简单均价。
方案：
  1. 去重：同一房源只算一次（house_number 或 坐落+面积+总价）
  2. MAD 异常剔除：中位数绝对偏差法，剔除 |x-median| > 3*1.4826*MAD
     （比 IQR 更稳健，IQR 界太宽剔不掉乱挂）
  3. 均价：剔除异常后的均值（主口径），同时给出中位数
"""
import statistics as st


def _key(r):
    """房源去重键。house_number 最准；没有则用 坐落+面积+总价。"""
    n = r.get("house_number")
    if n:
        return str(n)
    return (r.get("location", ""), r.get("building_area"), r.get("price_wan"))


def _unit_price(r):
    """元/㎡。优先用抓取时算好的 unit_price，否则现算。"""
    if r.get("unit_price"):
        return float(r["unit_price"])
    p, a = r.get("price_wan"), r.get("building_area")
    try:
        p, a = float(p), float(a)
        if p > 0 and a > 0:
            return p * 10000 / a
    except (TypeError, ValueError):
        pass
    return None


def robust_stats(rows):
    """输入房源列表，返回稳健统计 dict。"""
    # 1. 去重
    seen = set()
    uniq = []
    for r in rows:
        k = _key(r)
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)

    # 2. 单价
    vals = [(r, _unit_price(r)) for r in uniq]
    vals = [(r, v) for r, v in vals if v is not None]
    if not vals:
        return {"avg": None, "median": None, "count": 0, "removed": 0, "dedup": 0}

    prices = [v for _, v in vals]
    # 3. MAD 异常剔除
    med = st.median(prices)
    mad = st.median([abs(v - med) for v in prices])
    if mad == 0:
        mad = st.pstdev(prices) or 1.0
    lo, hi = med - 3 * 1.4826 * mad, med + 3 * 1.4826 * mad
    kept = [v for v in prices if lo <= v <= hi]
    removed = len(prices) - len(kept)
    if not kept:
        kept = prices

    return {
        "avg": round(sum(kept) / len(kept), 0),  # 主口径：剔除乱挂后均价
        "median": round(st.median(kept), 0),     # 参考：中位数
        "count": len(kept),                      # 有效房源数
        "removed": removed,                      # 剔除的乱挂数
        "dedup": len(rows) - len(uniq),          # 去重数
        "bounds": [round(lo, 0), round(hi, 0)],
    }


def by_period(rows, days=None):
    """按核验时间过滤：days=None 全部，30 近一月，7 近一周。"""
    if days is None:
        return rows
    from datetime import datetime, timedelta
    now = datetime.now()
    cut = now - timedelta(days=days)
    out = []
    for r in rows:
        ds = r.get("inspect_date")
        if not ds:
            continue
        try:
            d = datetime.strptime(str(ds)[:10], "%Y-%m-%d")
            if cut <= d <= now:
                out.append(r)
        except ValueError:
            continue
    return out


if __name__ == "__main__":
    import json
    rows = json.load(open("/tmp/unit_rows.json"))
    for label, days in [("全部", None), ("近一月", 30), ("近一周", 7)]:
        s = robust_stats(by_period(rows, days))
        print(label, s)
