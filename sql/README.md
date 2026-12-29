# `sql/` 目录文件说明

本目录存放 Olist 电商履约异常监控项目的 **SQL Server 建模脚本、数据质量自检脚本与 Power BI DAX 度量值**，按执行顺序编号为 `01` 到 `03`。

---

## 文件一览

| 编号与文件名 | 一句话功能 | 在哪里运行 | 什么时候用 |
| :--- | :--- | :--- | :--- |
| **`01_build_marts.sql`** | **清洗原始表并建 3 张分析宽表** | Navicat / SSMS（`olist_bi` 库） | 原始 CSV 导入 `raw_*` 后运行一次，生成 BI 底层表 |
| **`02_data_quality_check.sql`** | **检查数据有没有算多/算错（自检）** | Navicat / SSMS（`olist_bi` 库） | 跑完 `01` 后立即运行，核对行数、买家数、延迟率与评分 |
| **`03_powerbi_dax_measures.dax`** | **Power BI 核心指标公式备份** | Power BI Desktop（报表视图 → 新建度量值） | 搭建或复用 Power BI 看板时参考/复制公式 |

---

## 各文件详细说明

### 1. `01_build_marts.sql` —— 清洗、防膨胀与宽表建模
- **输入**：9 张原始 `raw_*` 表（由 `data_raw/` 中的 CSV 导入）。
- **输出**：在 `olist_bi` 中生成 3 张可直接给 Power BI 连用的宽表：
  1. `dbo.mart_orders`（订单级宽表）：先把 `raw_order_payments` 按 `order_id` 预聚合再关联，防止多笔支付导致订单数和 GMV 膨胀；同时用 `TRY_CAST` 安全转换日期，算出 `purchase_month`、`delay_days`（延迟天数）和 `is_delayed`（是否延迟）。
  2. `dbo.mart_order_items`（商品明细事实表）：关联商品与英文类目翻译表，算出单件商品含运费金额 `item_gmv`。
  3. `dbo.mart_reviews`（订单最新评价表）：用 `ROW_NUMBER()` 窗口函数按 `order_id` 分组去重，同一订单有多条评价时只保留最新一条。

### 2. `02_data_quality_check.sql` —— 防膨胀与口径自检（纯查询，不改数据）
包含 3 段 `SELECT` 核对查询：
1. **防膨胀与大盘指标核对**（原对话跑通版）：验证 `raw_orders` 与 `mart_orders` 行数一致（**99,441**）、已送达独立买家数（**93,358**）、已送达整体延迟率（**8.11%**）。
2. **评价去重校验**：验证 `mart_reviews` 总行数等于去重 `order_id` 数，确保和 `mart_orders` 是严格 1:1 关系。
3. **准时 vs 延迟评分核对**：按 `is_delayed`（0/1）分组算平均评分，用来和 Power BI 第 2 页柱状图交叉对数。

### 3. `03_powerbi_dax_measures.dax` —— Power BI 核心指标公式存档
备份了 Power BI 看板中使用的 **4 个核心 DAX 度量值**（已统一简体命名）以及表关系说明：
- `总订单数`：`DISTINCTCOUNT(mart_orders[order_id])`
- `总营收_GMV`：`SUM(mart_orders[total_payment_value])`
- `延迟率`：已送达且 `is_delayed = 1` 的订单数 ÷ 已送达总订单数（格式设为百分比，2 位小数）
- `平均评分`：`AVERAGE(mart_reviews[review_score])`
