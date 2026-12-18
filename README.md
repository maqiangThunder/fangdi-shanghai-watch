# 上海楼市数据观察 (fangdi-shanghai-watch)

定时抓取 [上海网上房地产 fangdi.com.cn](https://www.fangdi.com.cn/index.html) 数据，存 MongoDB，提供带登录的可视化页面。

**线上**：https://sh-fang.whynotmq.com （账号 `admin` / 密码 `maqiang520`）

## 数据来源与反爬

网站有**瑞数动态反爬**（首页返回 412 + 动态 JS 质询），普通 requests 拿不到数据。**破解方法**：瑞数 hook 了 `fetch`/`XMLHttpRequest`，页面内 JS 发请求会自动带上 token。所以只需打开**一个页面**过瑞数，之后在页面上下文里用 `page.evaluate(() => fetch(...))` 直接调接口即可——这就是"接口直调"，147 条详情从 15 分钟降到 30 秒。二手房查询额外有**图形验证码**，用 `ddddocr` 本地 OCR（校验失败自动刷新重试）。

> ⚠️ 风控：短时间频繁请求会触发瑞数临时封禁（页面返回 400）。**代理用公司代理池**（`crawler/proxy.py`）：默认青果 `spider_9C_alone`（隧道代理，每个新 Session 换一个干净住宅 IP，会话内稳定），每次抓取取新 IP，大幅降低被封。也可 `FANGDI_PROXY_MODE=squid` 切回 ngbxud2 squid，或 `none` 直连。青果代理下 147 条价格覆盖率从 18 条提升到 75 条。已内置批间限速（每批20个、批间1s、单条150ms+失败重试）。

| 数据块 | 接口 | 频率 |
|---|---|---|
| 可售住宅(全市+各区) + 今日签约 | `getIndexMessage.action` | 每小时 |
| 昨日二手房成交（658套口径） | `getSHYesterdaySell.action`（二手房页） | 每小时 |
| 各区今日一手房成交 | `getHosueBargain.action` | 每小时 |
| 小区挂牌列表 | `selectOldHouse.action`（需验证码） | 每天 22:00 |
| 房源挂牌价 | `selectNewOldHouse.action`（详情页） | 每天 22:00 |

> 昨日成交必须用 `getSHYesterdaySell`（sellcount/sellsumarea），`getHouseReview` 是另一口径（曾误用导致 1651 的错误）。

挂牌列表字段：房屋坐落 / 房型 / 朝向 / 总楼层 / 面积(㎡) + **挂牌价(万元)/单价(元/㎡)/经纪机构**。价格链路：`selectOldHouseInfo(salebrandid)`→`oldhouseid`→`selectNewOldHouse(oldhouseid)`→price，均在页面内 fetch 直调。

**均价三维度**（元/㎡，按核验时间）：全部核验 / 最近一月 / 最近一周，前端默认"近一月"（只看全量太不准）。每天三个维度均价都存入 `community_stats`，前端画均价趋势图并可切换维度。

**均价算法**（`crawler/pricing.py`，截断均值法）：①去重（house_number 或 坐落+面积+总价）②截断顶部40%虚高挂价（只保留单价最低60%，因房东乱挂 6w-7w+ 严重扭曲均价）③取保留样本均值。MAD/IQR 法实测剔不掉虚高（界太宽），已弃用。玉兰香苑实测：原始简单均价 5.3w，新算法 4.7w（全部）/4.6w（近一月）/4.5w（近一周），符合真实市场价。`raw_avg`/`median`/`cutoff` 等参考值也入库可追溯。

**多挂牌机构**：一套房可能被多家公司挂牌，`selectNewOldHouse` 的 htmlView 表格含多行，全部解析存 `agencies[]`（核验编号/机构名/电话），前端每家一行展示。（已过滤表头脏数据）

明细支持按日期查询（`/api/listings?community=&date=`），前端日期下拉可选任意一天。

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
| `FANGDI_PROXY_MODE` | `qg`（青果代理池）/ `squid` / `none` |
| `FANGDI_PROXY_CODE` | `spider_9C_alone`（青果）/ `spider_9C`（多贝云） |
| `FANGDI_PROXY` | `http://116.62.142.232:10086`（squid 模式兜底） |
| `FANGDI_MONGO_URI` | `mongodb://127.0.0.1:27017` |
| `FANGDI_MONGO_DB` | `fangdi_watch` |
| `FANGDI_CHROME_PATH` | `/opt/ai02/chrome/chrome-linux64/chrome` |
| `FANGDI_ADMIN_USER` / `FANGDI_ADMIN_PASS` | `admin` / `maqiang520` |
| `FANGDI_SECRET` | flask session 密钥（生产建议改） |
