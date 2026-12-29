# -*- coding: utf-8 -*-
"""
从 data_raw/ 原始 CSV 抽取清洗后的 1-2 分带评论差评语料，输出到 data_marts/。
口径与 sql/01_build_marts.sql 完全对齐：
  - 支付按 (order_id, payment_type, payment_value) 去重后汇总，避免膨胀
  - 评价按 order_id 保留最新一条 (review_creation_date DESC, review_id DESC)
  - 仅保留 1-2 分且标题或正文非空的差评记录，附带州/月份/类目/延迟天数元数据
"""

import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data_raw"
MART_DIR = BASE_DIR / "data_marts"
MART_DIR.mkdir(parents=True, exist_ok=True)


def parse_dt(val):
    if not val:
        return None
    val = val.strip()
    if not val:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(val, fmt)
        except ValueError:
            continue
    return None


def main():
    # 1. 英文类目翻译
    cat_trans = {}
    with open(RAW_DIR / "product_category_name_translation.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            pt = (row.get("product_category_name") or "").strip()
            en = (row.get("product_category_name_english") or "").strip()
            if pt:
                cat_trans[pt] = en or pt

    # 2. 商品 -> 英文类目
    prod_cat = {}
    with open(RAW_DIR / "olist_products_dataset.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            pid = row["product_id"].strip()
            pt = (row.get("product_category_name") or "").strip()
            prod_cat[pid] = cat_trans.get(pt, pt if pt else "unknown")

    # 3. 订单 -> 主类目（按商品金额最高项确定，同时保留全部类目）
    order_cats = defaultdict(list)
    with open(RAW_DIR / "olist_order_items_dataset.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            oid = row["order_id"].strip()
            pid = row["product_id"].strip()
            try:
                price = float(row.get("price") or 0)
            except ValueError:
                price = 0.0
            order_cats[oid].append((price, prod_cat.get(pid, "unknown")))

    order_primary_cat = {}
    for oid, items in order_cats.items():
        items.sort(key=lambda x: x[0], reverse=True)
        order_primary_cat[oid] = items[0][1]

    # 4. 客户地理信息
    customers = {}
    with open(RAW_DIR / "olist_customers_dataset.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            customers[row["customer_id"].strip()] = (
                row["customer_unique_id"].strip(),
                row["customer_state"].strip(),
                row["customer_city"].strip(),
            )

    # 5. 支付防膨胀汇总
    pay_seen = set()
    pay_sum = defaultdict(float)
    with open(RAW_DIR / "olist_order_payments_dataset.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            oid = row["order_id"].strip()
            ptype = (row.get("payment_type") or "").strip()
            pval_str = (row.get("payment_value") or "0").strip()
            key = (oid, ptype, pval_str)
            if key in pay_seen:
                continue
            pay_seen.add(key)
            try:
                pay_sum[oid] += float(pval_str)
            except ValueError:
                pass

    # 6. 评价去重（每笔订单保留最新一条）
    latest_reviews = {}
    with open(RAW_DIR / "olist_order_reviews_dataset.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            oid = row["order_id"].strip()
            rid = row["review_id"].strip()
            created_str = (row.get("review_creation_date") or "").strip()
            rank_key = (created_str, rid)
            prev = latest_reviews.get(oid)
            if prev is None or rank_key > prev[0]:
                latest_reviews[oid] = (rank_key, row)

    # 7. 关联订单并抽取 1-2 分带文字评论的差评语料
    total_orders = 0
    delivered_orders = 0
    delayed_delivered = 0
    bad_reviews = []

    with open(RAW_DIR / "olist_orders_dataset.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            total_orders += 1
            oid = row["order_id"].strip()
            status = row["order_status"].strip()
            cid = row["customer_id"].strip()
            _, state, city = customers.get(cid, ("", "unknown", "unknown"))

            purchase_dt = parse_dt(row.get("order_purchase_timestamp"))
            delivered_dt = parse_dt(row.get("order_delivered_customer_date"))
            estimated_dt = parse_dt(row.get("order_estimated_delivery_date"))

            purchase_month = purchase_dt.strftime("%Y-%m") if purchase_dt else "unknown"
            delay_days = ""
            is_delayed = 0
            if status == "delivered":
                delivered_orders += 1
                if delivered_dt and estimated_dt:
                    delay_days = (delivered_dt.date() - estimated_dt.date()).days
                    if delivered_dt > estimated_dt:
                        is_delayed = 1
                        delayed_delivered += 1

            rev_entry = latest_reviews.get(oid)
            if not rev_entry:
                continue
            rev = rev_entry[1]
            try:
                score = int(rev.get("review_score") or 0)
            except ValueError:
                continue

            if score not in (1, 2):
                continue

            title = " ".join((rev.get("review_comment_title") or "").split())
            msg = " ".join((rev.get("review_comment_message") or "").split())
            if not title and not msg:
                continue

            bad_reviews.append({
                "order_id": oid,
                "order_status": status,
                "customer_state": state,
                "customer_city": city,
                "purchase_month": purchase_month,
                "category_en": order_primary_cat.get(oid, "unknown"),
                "delay_days": delay_days,
                "is_delayed": is_delayed,
                "total_payment_value": round(pay_sum.get(oid, 0.0), 2),
                "review_score": score,
                "review_comment_title": title,
                "review_comment_message": msg,
            })

    # 写出 CSV 与 JSONL
    fieldnames = [
        "order_id",
        "order_status",
        "customer_state",
        "customer_city",
        "purchase_month",
        "category_en",
        "delay_days",
        "is_delayed",
        "total_payment_value",
        "review_score",
        "review_comment_title",
        "review_comment_message",
    ]
    csv_path = MART_DIR / "bad_reviews_corpus.csv"
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(bad_reviews)

    jsonl_path = MART_DIR / "bad_reviews_corpus.jsonl"
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for item in bad_reviews:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    delay_rate = (delayed_delivered / delivered_orders * 100) if delivered_orders else 0.0
    delivered_bad = sum(1 for r in bad_reviews if r["order_status"] == "delivered")
    delayed_bad = sum(1 for r in bad_reviews if r["order_status"] == "delivered" and r["is_delayed"] == 1)

    print(f"总订单数: {total_orders}")
    print(f"已送达订单数: {delivered_orders}，延迟率: {delay_rate:.2f}%")
    print(f"已抽取 1-2 分带文字评论差评总条数: {len(bad_reviews)}")
    print(f"其中已送达差评: {delivered_bad} 条（含明确延迟送达: {delayed_bad} 条）")
    print(f"输出文件: {csv_path}")
    print(f"输出文件: {jsonl_path}")


if __name__ == "__main__":
    main()
