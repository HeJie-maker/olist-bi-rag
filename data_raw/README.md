# 原始数据集说明（`data_raw/`）

本目录用于存放 Kaggle 公开数据集 **Brazilian E-Commerce Public Dataset by Olist** 的 9 张原始 CSV 文件（总计约 126 MB，已通过 `.gitignore` 排除，避免仓库体积过大）。

如需从头重跑 `sql/01_build_marts.sql` 或 `rag/prepare_corpus.py`，请前往 Kaggle 下载后解压至本目录：
- 数据集名称：Brazilian E-Commerce Public Dataset by Olist
- 包含 9 张表：`olist_orders_dataset.csv`、`olist_customers_dataset.csv`、`olist_order_items_dataset.csv`、`olist_order_payments_dataset.csv`、`olist_order_reviews_dataset.csv`、`olist_products_dataset.csv`、`olist_sellers_dataset.csv`、`olist_geolocation_dataset.csv`、`product_category_name_translation.csv`。

> 如仅体验 RAG 差评归因与词云页面，项目已内置清洗后的 `data_marts/bad_reviews_corpus.jsonl`，可直接运行 `streamlit run rag/app.py`。
