# -*- coding: utf-8 -*-
"""公司代理池：青果(qg, 会话内IP稳定) / 多贝云(dobel, 每请求换IP)。

代理分配接口: http://116.62.142.232:3105/basicopenapi/proxy/getProxy?code=<CODE>
  - spider_9C_alone -> 青果 qg（隧道，每个新 Session 换 IP，会话内稳定）✅ 推荐
  - spider_9C        -> 多贝云 dobel（每次请求换 IP，不适合多请求会话）

用法：每次抓取前 get_proxy() 取一个新代理；青果每新 Session 出口不同，
配合瑞数被封时可换 IP 重试。
"""
import os
import requests

API = "http://116.62.142.232:3105/basicopenapi/proxy/getProxy?code=%s"

# 默认青果（会话IP稳定）；可用 FANGDI_PROXY_CODE 覆盖，如 spider_9C 多贝云
DEFAULT_CODE = "spider_9C_alone"


def _url_of(args):
    host, port = args.get("host"), args.get("port")
    user = args.get("username") or args.get("user")
    pwd = args.get("password") or args.get("pass")
    if not host or not port:
        return None
    if user and pwd:
        return f"http://{user}:{pwd}@{host}:{port}"
    return f"http://{host}:{port}"


def get_proxy(code=None):
    """从公司接口取代理 URL。取不到返回 None（调用方降级直连）。"""
    code = code or os.environ.get("FANGDI_PROXY_CODE", DEFAULT_CODE)
    try:
        r = requests.get(API % code, timeout=15, proxies={"http": None, "https": None})
        j = r.json()
        if j.get("success") and j.get("data"):
            return _url_of(j["data"].get("proxyArgs") or {})
    except Exception:
        pass
    return None


def proxy_config(code=None):
    """返回 Playwright proxy dict（认证信息分离）；取不到返回 None。

    Playwright 不支持 server 里内嵌 user:pass@，必须拆成 username/password 字段。
    """
    url = get_proxy(code)
    if not url:
        return None
    from urllib.parse import urlparse
    p = urlparse(url)
    cfg = {"server": f"{p.scheme}://{p.hostname}:{p.port}"}
    if p.username:
        cfg["username"] = p.username
    if p.password:
        cfg["password"] = p.password
    return cfg


if __name__ == "__main__":
    for c in ("spider_9C_alone", "spider_9C", "spider_MU"):
        print(c, "=>", get_proxy(c))
