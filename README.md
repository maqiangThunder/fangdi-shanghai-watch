# 上海楼市数据观察 (fangdi-shanghai-watch)

定时抓取 [上海网上房地产 fangdi.com.cn](https://www.fangdi.com.cn/index.html) 的公开交易数据，存入 MongoDB，并提供可视化页面。

## 数据来源与字段

网站有**瑞数动态反爬**（首页返回 412 + 动态 JS 质询），普通 requests 无法抓取，必须用 Playwright 无头浏览器执行 JS 后拦截接口响应。所有接口 URL 带一次性 token，无法直接复用。

| 数据块 | 接口 | 字段 |
|---|---|---|
| 可售住宅（全市+各区） | `getIndexMessage.action` | `housingSupply[]`：一手房套数/面积、普通住宅套数/面积、二手房挂牌笔数/面积 |
| 今日签约 | `getIndexMessage.action` | `todaySign_ts`(套)、`todaySign_area`(㎡) |
| 昨日二手房成交 | `getHouseReview.action`（交易统计页） | `listHouseReview6[0]`: `ecount`(套)、`earea`(㎡) |
| 各区今日成交 | `getHosueBargain.action` | 普通住宅/住宅成交套数面积 |

> 注：官网首页曾有一张「昨日成交量」卡片（截图样式），当前版本已下架；等价数据取自交易统计页 `getHouseReview` 接口。

## 架构

```
cron (每小时) -> crawler (Playwright+代理) -> MongoDB
                                              |
Flask API (只读) -----------------------------+
   |
nginx  sh-fang.whynotmq.com -> 127.0.0.1:8907
```

- **抓取**：`crawler/`，经公司 squid 代理 `116.62.142.232:10086` 出网，降低被封风险
- **存储**：MongoDB `fangdi_watch` 库，`snapshots`(每小时快照，按小时幂等) / `districts` / `projects`
- **接口**：`/api/latest` `/api/history?days=30` `/api/districts` `/api/projects` `/api/status`
- **前端**：原生 HTML + Chart.js，展示三块核心数据 + 区级明细 + 历史趋势

## 部署（AI-02 / 123.206.117.37）

前置条件已就绪：MongoDB 7、Python3.10 venv(`/opt/ai02/venv`)、Chromium(`/opt/ai02/chrome`)、nginx 泛域名证书。

```bash
# 本地推送代码
rsync -avz --exclude '.git' --exclude '.scratch' ./ ai-02:/opt/ai02/fangdi-watch/

# 服务器安装
ssh ai-02 'cd /opt/ai02/fangdi-watch && bash deploy/install.sh'
```

安装脚本会自动：装依赖 → 注册 systemd `fangdi-web` → 装 `/etc/cron.d/fangdi-watch`（每小时）→ 配 nginx → 立即抓一次。

## 配置

全部走环境变量（见 `crawler/config.py`）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `FANGDI_PROXY` | `http://116.62.142.232:10086` | 代理，设为空则直连 |
| `FANGDI_MONGO_URI` | `mongodb://127.0.0.1:27017` | MongoDB 连接串 |
| `FANGDI_MONGO_DB` | `fangdi_watch` | 库名 |
| `FANGDI_CHROME_PATH` | `/opt/ai02/chrome/chrome-linux64/chrome` | Chromium 路径 |
| `FANGDI_LOG_DIR` | `/opt/ai02/fangdi-watch/log` | 日志目录 |

## 运维

```bash
ssh ai-02
systemctl status fangdi-web          # Web 服务
tail -f /opt/ai02/fangdi-watch/log/crawler.log    # 抓取日志
cat /etc/cron.d/fangdi-watch         # 定时任务
mongosh fangdi_watch --eval 'db.snapshots.find().sort({captured_at:-1}).limit(1)'
curl http://127.0.0.1:8907/api/status
```
