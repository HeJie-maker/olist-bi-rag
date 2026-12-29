-- ============================================================================
-- 文件：01_build_marts.sql
-- 数据库：SQL Server (olist_bi)
-- 说明：从原始导入层 (raw_*) 清洗、防膨胀聚合与去重，生成 3 张 BI 分析宽表
--       1. dbo.mart_orders      订单级宽表（含支付预聚合与履约延迟指标）
--       2. dbo.mart_order_items 商品明细事实表（关联英文类目翻译）
--       3. dbo.mart_reviews     去重后的订单最新评价表
-- ============================================================================

USE olist_bi;
GO

-- 1. 建立订单级宽表（先把支付按 order_id 聚合，避免多笔支付导致订单数和金额膨胀）
DROP TABLE IF EXISTS dbo.mart_orders;
SELECT
    o.order_id,
    o.customer_id,
    c.customer_unique_id,
    c.customer_state,
    c.customer_city,
    o.order_status,
    TRY_CAST(o.order_purchase_timestamp AS DATETIME2) AS purchase_ts,
    DATEFROMPARTS(
        YEAR(TRY_CAST(o.order_purchase_timestamp AS DATETIME2)),
        MONTH(TRY_CAST(o.order_purchase_timestamp AS DATETIME2)),
        1
    ) AS purchase_month,
    TRY_CAST(o.order_delivered_customer_date AS DATETIME2) AS delivered_ts,
    TRY_CAST(o.order_estimated_delivery_date AS DATETIME2) AS estimated_ts,
    CASE
        WHEN o.order_status = 'delivered'
         AND TRY_CAST(o.order_delivered_customer_date AS DATETIME2) IS NOT NULL
         AND TRY_CAST(o.order_estimated_delivery_date AS DATETIME2) IS NOT NULL
        THEN DATEDIFF(
            DAY,
            TRY_CAST(o.order_estimated_delivery_date AS DATETIME2),
            TRY_CAST(o.order_delivered_customer_date AS DATETIME2)
        )
    END AS delay_days,
    CASE
        WHEN o.order_status = 'delivered'
         AND TRY_CAST(o.order_delivered_customer_date AS DATETIME2) > TRY_CAST(o.order_estimated_delivery_date AS DATETIME2)
        THEN 1 ELSE 0
    END AS is_delayed,
    COALESCE(p.total_payment_value, 0) AS total_payment_value,
    p.payment_rows,
    p.payment_types
INTO dbo.mart_orders
FROM dbo.raw_orders o
LEFT JOIN dbo.raw_customers c
    ON o.customer_id = c.customer_id
LEFT JOIN (
    SELECT
        order_id,
        SUM(TRY_CAST(payment_value AS DECIMAL(12, 2))) AS total_payment_value,
        COUNT(*) AS payment_rows,
        STRING_AGG(payment_type, ', ') WITHIN GROUP (ORDER BY payment_type) AS payment_types
    FROM (
        SELECT DISTINCT order_id, payment_type, payment_value
        FROM dbo.raw_order_payments
    ) t
    GROUP BY order_id
) p
    ON o.order_id = p.order_id;
GO

-- 2. 建立商品明细事实表（关联英文类目翻译，缺失时回退葡文名或 'unknown'）
DROP TABLE IF EXISTS dbo.mart_order_items;
SELECT
    oi.order_id,
    oi.order_item_id,
    oi.product_id,
    oi.seller_id,
    COALESCE(ct.product_category_name_english, p.product_category_name, 'unknown') AS category_en,
    TRY_CAST(oi.price AS DECIMAL(12, 2)) AS price,
    TRY_CAST(oi.freight_value AS DECIMAL(12, 2)) AS freight_value,
    TRY_CAST(oi.price AS DECIMAL(12, 2)) + TRY_CAST(oi.freight_value AS DECIMAL(12, 2)) AS item_gmv
INTO dbo.mart_order_items
FROM dbo.raw_order_items oi
LEFT JOIN dbo.raw_products p
    ON oi.product_id = p.product_id
LEFT JOIN dbo.raw_category_translation ct
    ON p.product_category_name = ct.product_category_name;
GO

-- 3. 建立去重后的评价表（同一订单存在多条评价时，仅保留最新的一条）
DROP TABLE IF EXISTS dbo.mart_reviews;
WITH ranked_reviews AS (
    SELECT
        order_id,
        TRY_CAST(review_score AS INT) AS review_score,
        review_comment_title,
        review_comment_message,
        TRY_CAST(review_creation_date AS DATETIME2) AS review_created_ts,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY TRY_CAST(review_creation_date AS DATETIME2) DESC, review_id DESC
        ) AS rn
    FROM dbo.raw_order_reviews
)
SELECT
    order_id,
    review_score,
    review_comment_title,
    review_comment_message,
    review_created_ts
INTO dbo.mart_reviews
FROM ranked_reviews
WHERE rn = 1;
GO
