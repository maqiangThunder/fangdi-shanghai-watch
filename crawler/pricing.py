# -*- coding: utf-8 -*-
"""挂牌均价算法：剔除乱挂 + 去重，算稳健均价。

问题：房东乱挂（远离市场价）、同房源重复挂牌，会严重扭曲简单均价。
玉兰香苑实测：简单均价 5.2w+，但主流价位其实在 4.5-4.8w，
顶部 40% 是明显虚高挂价（6w-7w+，还有重复）。

方案（截断均值法）：
  1. 去重：同一房源只算一次（house_number 或 坐落+面积+总价）
  2. 截断虚高：只保留单价 <= P60（剔除顶部40%的乱挂高价）
  3. 均价：保留样本的均值（主口径）；同时给中位数、原始均价作参考

为什么不用 MAD：MAD 界（约3w-7w）太宽，6w-7w 的虚高挂价全在界内，剔不掉。
为什么不用 IQR：上界更宽（约8w），完全无效。
"""
import statistics as st


def _key(r):
    n = r.get("house_number")
    if n:
        return str(n)
    return (r.get("location", ""), r.get("building_area"), r.get("price_wan"))


def _unit_price(r):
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


def robust_stats(rows, keep_ratio=0.6):
    """稳健均价。keep_ratio=保留单价最低的比例（默认0.6，剔顶部40%乱挂）。

    返回 {avg, median, count, removed, dedup, raw_avg, cutoff}
    """
    # 1. 去重
    seen, uniq = set(), []
    for r in rows:
        k = _key(r)
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)

    # 2. 单价
    prices = [v for v in (_unit_price(r) for r in uniq) if v is not None]
    if not prices:
        return {"avg": None, "median": None, "count": 0, "removed": 0,
                "dedup": 0, "raw_avg": None, "cutoff": None}

    prices.sort()
    raw_avg = round(sum(prices) / len(prices), 0)
    # 3. 截断顶部虚高：保留最低 keep_ratio 部分
    cutoff_idx = max(1, int(len(prices) * keep_ratio))
    kept = prices[:cutoff_idx]
    cutoff = kept[-1]
    removed = len(prices) - len(kept)

    return {
        "avg": round(sum(kept) / len(kept), 0),        # 主口径：剔除乱挂后均价
        "median": round(st.median(prices), 0),          # 参考：全样本中位数
        "raw_avg": raw_avg,                             # 参考：原始简单均价
        "count": len(kept),                             # 有效房源数
        "removed": removed,                             # 剔除的虚高数
        "dedup": len(rows) - len(uniq),                 # 去重数
        "cutoff": round(cutoff, 0),                     # 截断阈值(元/㎡)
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
        print(label, robust_stats(by_period(rows, days)))
