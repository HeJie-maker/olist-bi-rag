-- ============================================================================
-- 文件：02_data_quality_check.sql
-- 数据库：SQL Server (olist_bi)
-- 说明：宽表防膨胀自检与核心指标口径核对脚本
-- 已验证基准值：
--   raw_orders_cnt  = 99,441
--   mart_orders_cnt = 99,441（与 raw_orders 一致，无 Join 膨胀）
--   unique_buyers   = 93,358（已送达独立买家数）
--   delay_rate_pct  = 8.11%（已送达订单整体延迟率）
-- ============================================================================

USE olist_bi;
GO

-- 1. 核心防膨胀与大盘延迟率核对
SELECT
    (SELECT COUNT(*) FROM dbo.raw_orders) AS raw_orders_cnt,
    (SELECT COUNT(*) FROM dbo.mart_orders) AS mart_orders_cnt,
    (SELECT COUNT(DISTINCT customer_unique_id)
       FROM dbo.mart_orders
      WHERE order_status = 'delivered') AS unique_buyers,
    CAST(
        AVG(CASE WHEN order_status = 'delivered' THEN CAST(is_delayed AS FLOAT) END) * 100
        AS DECIMAL(5, 2)
    ) AS delay_rate_pct
FROM dbo.mart_orders;
GO

-- 2. 评价表去重校验（确认每个 order_id 在 mart_reviews 中唯一）
SELECT
    COUNT(*) AS mart_reviews_rows,
    COUNT(DISTINCT order_id) AS distinct_review_orders
FROM dbo.mart_reviews;
GO

-- 3. 准时 vs 延迟订单平均评分核对（与 Power BI 第 2 页交叉验证）
SELECT
    o.is_delayed,
    COUNT(*) AS delivered_orders,
    CAST(AVG(CAST(r.review_score AS FLOAT)) AS DECIMAL(4, 2)) AS avg_review_score
FROM dbo.mart_orders o
LEFT JOIN dbo.mart_reviews r
    ON o.order_id = r.order_id
WHERE o.order_status = 'delivered'
GROUP BY o.is_delayed
ORDER BY o.is_delayed;
GO
