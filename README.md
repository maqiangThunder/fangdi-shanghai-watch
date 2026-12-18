# 上海楼市数据观察 (fangdi-shanghai-watch)

定时抓取 [上海网上房地产 fangdi.com.cn](https://www.fangdi.com.cn/index.html) 数据，存 MongoDB，提供带登录的可视化页面。

**线上**：https://sh-fang.whynotmq.com （账号 `admin` / 密码 `maqiang520`）

## 数据来源与反爬

网站有**瑞数动态反爬**（首页返回 412 + 动态 JS 质询），普通 requests 拿不到数据，必须用 Playwright 无头浏览器执行 JS 后拦截接口。接口 URL 带一次性 token，无法直接复用。二手房查询还额外有**图形验证码**，用 `ddddocr` 本地识别（校验失败自动刷新重试）。

| 数据块 | 接口 | 频率 |
|---|---|---|
| 可售住宅(全市+各区) + 今日签约 | `getIndexMessage.action` | 每小时 |
| 昨日二手房成交 | `getHouseReview.action`（交易统计页） | 每小时 |
| 各区今日成交 | `getHosueBargain.action` | 每小时 |
| 小区挂牌列表 | `selectOldHouse.action`（需验证码） | 每天 22:00 |

挂牌列表字段：房屋坐落 / 房型 / 朝向 / 总楼层 / 面积(㎡)。挂牌价与经纪机构在详情页，因瑞数对连续导航敏感、稳定性差，暂未纳入（保持列表数据可靠）。

## 架构（两个独立 systemd 服务）

```
fangdi-crawler.service (常驻)
    ├─ 每小时整点：市场三块数据 → MongoDB
    └─ 每天 22:00：关注小区挂牌 → MongoDB
                          │
fangdi-web.service (Flask 127.0.0.1:8907)
    ├─ 登录认证 (admin/maqiang520, session cookie)
    ├─ REST API (只读)
    └─ 前端页面 (浅色 + logo)
                          │
nginx  sh-fang.whynotmq.com → 127.0.0.1:8907 (泛域名证书)
```

- **不用 supervisor**（那是公司的），用独立 systemd unit，可单独重启、职责清晰
- **不用 cron**（已移除旧 `/etc/cron.d/fangdi-watch`），调度收敛到 crawler 服务内
- 代理：公司 squid `116.62.142.232:10086`（出口白名单，降低被封）

## 关注的小区

在 `crawler/config.py` 的 `COMMUNITIES` 配置，格式 `(区域编码, 板块编码, 小区名关键词)`：

```python
COMMUNITIES = [
    ("5391be55e75e5506", "e37369a0789568c2", "玉兰香苑"),  # 浦东新区/张江板块
]
```

要加小区：从抓包或官网下拉里取区域/板块编码，加一行即可。

## 部署（AI-02 / 123.206.117.37）

前置已就绪：MongoDB 7、Python3.10 venv(`/opt/ai02/venv`)、Chromium(`/opt/ai02/chrome`)、nginx 泛域名证书、ddddocr。

```bash
# 本地（/Users/maqiang/code/personal/fangdi-shanghai-watch）推送代码
rsync -az --exclude '.git' --exclude '__pycache__' ./ ai-02:/opt/ai02/fangdi-watch/

# 服务器安装/更新
ssh ai-02 'cd /opt/ai02/fangdi-watch && bash deploy/install.sh'
```

## 运维

```bash
ssh ai-02
systemctl status fangdi-web        # 前端服务
systemctl status fangdi-crawler    # 抓取服务
tail -f /opt/ai02/fangdi-watch/log/scheduler.log   # 抓取日志
tail -f /opt/ai02/fangdi-watch/log/web.log         # Web 日志

# 手动触发市场抓取
cd /opt/ai02/fangdi-watch && /opt/ai02/venv/bin/python -m crawler.main
mongosh fangdi_watch --eval 'db.listings.find().sort({captured_at:-1}).limit(5)'
```

## 配置（环境变量）

| 变量 | 默认值 |
|---|---|
| `FANGDI_PROXY` | `http://116.62.142.232:10086` |
| `FANGDI_MONGO_URI` | `mongodb://127.0.0.1:27017` |
| `FANGDI_MONGO_DB` | `fangdi_watch` |
| `FANGDI_CHROME_PATH` | `/opt/ai02/chrome/chrome-linux64/chrome` |
| `FANGDI_ADMIN_USER` / `FANGDI_ADMIN_PASS` | `admin` / `maqiang520` |
| `FANGDI_SECRET` | flask session 密钥（生产建议改） |
