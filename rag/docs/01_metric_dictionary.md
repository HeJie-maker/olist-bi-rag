# Olist 电商履约监控指标口径与数据字典

> 本文档用于统一 SQL Server 数仓、Power BI 看板与 RAG 归因助手的指标定义，防止“同名不同义”或“口算与看板不一致”。

## 1. 数据分层与宽表说明

- **原始层（`raw_*`）**：由 Kaggle *Brazilian E-Commerce Public Dataset by Olist* 原始 9 张 CSV 直接导入 SQL Server 数据库 `olist_bi`，共 1,550,921 条记录，字段保留 `nvarchar(255)` 防止邮编丢前导零与字符截断。
- **分析宽表层（`mart_*`）**：
  - `dbo.mart_orders`：订单粒度宽表（1 行 = 1 笔唯一 `order_id`，共 **99,441** 行），关联客户地理信息并预聚合支付明细。
  - `dbo.mart_order_items`：商品明细事实表（1 行 = 1 笔订单内的 1 件商品），关联英文类目翻译 `category_en`（缺失时回退葡文类目名或 `unknown`）。
  - `dbo.mart_reviews`：订单最新评价表（1 行 = 1 笔唯一 `order_id`），当同一订单存在多条评价时，按 `review_creation_date DESC, review_id DESC` 去重仅保留最新一条。

## 2. 核心业务指标口径

### 2.1 总订单数（Total Orders）
- **定义**：去重后的订单数量。
- **计算公式**：`DISTINCTCOUNT(mart_orders[order_id])`
- **常用筛选口径**：
  - 全量订单（不限 `order_status`）：99,441 单。
  - 有效履约看板默认口径（`order_status = 'delivered'`）：约 96,478 单（Power BI 卡片显示约 96 千）。

### 2.2 总营收 / GMV（Total Payment Value）
- **定义**：订单级实付总金额（巴西雷亚尔 BRL）。
- **防膨胀规则**：由于单笔订单可能拆分多种支付方式（如信用卡 + 代金券），在建 `dbo.mart_orders` 前必须先对 `raw_order_payments` 按 `order_id` 预聚合 `SUM(payment_value)`，严禁直接用 `raw_orders` JOIN `raw_order_payments` 后再汇总。
- **计算公式**：`SUM(mart_orders[total_payment_value])`
- **基准核对值**：全量约 15.99 百万；`delivered` 口径约 15.41 百万。

### 2.3 独立买家数（Unique Buyers）
- **定义**：去重后的自然人买家数。
- **易错口径提醒**：Olist 数据中每笔订单都会生成一个新的 `customer_id`，统计独立买家或复购率时**必须使用 `customer_unique_id`**，不能使用 `customer_id`。
- **基准核对值**：`delivered` 口径下为 **93,358** 人。

### 2.4 履约延迟天数（`delay_days`）与延迟标记（`is_delayed`）
- **适用范围**：仅对 `order_status = 'delivered'` 且实际送达时间与预计送达时间均非空的订单计算；其余订单 `delay_days` 为 `NULL`，`is_delayed` 为 `0`。
- **延迟天数公式**：`DATEDIFF(DAY, estimated_ts, delivered_ts)`。
  - `delay_days > 0`：超过预计送达日期的天数（延迟）。
  - `delay_days <= 0`：准时或提前送达（负数代表提前天数）。
- **延迟标记公式**：当 `order_status = 'delivered'` 且 `delivered_ts > estimated_ts` 时 `is_delayed = 1`，否则为 `0`。

### 2.5 整体延迟率（Delay Rate）
- **定义**：已送达订单中，实际送达时间晚于预计送达时间的订单占比。
- **计算公式**：`已送达且 is_delayed = 1 的订单数 / 已送达总订单数`。
- **基准核对值**：**8.11%**。

### 2.6 平均评分（Average Review Score）与差评定义
- **平均评分**：`AVERAGE(mart_reviews[review_score])`（1 至 5 分）。全量约 4.09 分，`delivered` 口径约 4.16 分。
- **差评定义**：`review_score IN (1, 2)`。RAG 差评归因语料库进一步限定为 **1–2 分且评论标题或正文非空** 的真实订单记录。

## 3. 常见数据陷阱与排查原则
1. **禁止多表直接 Join 算金额**：商品明细（一对多）和支付明细（一对多）不可同时与订单表 Join 后求和，否则必然产生笛卡尔积膨胀。
2. **禁止大模型自行算总账**：大盘 GMV、延迟率、各州订单数等精确聚合数值一律以 SQL Server / Power BI 为准；RAG 仅负责检索口径说明与具体差评证据。
