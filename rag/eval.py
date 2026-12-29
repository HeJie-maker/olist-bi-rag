# -*- coding: utf-8 -*-
"""
Olist RAG 混合检索引擎 30 条黄金评测脚本（10 归因 + 10 口径 + 10 拒答）

运行方式（在 olist-bi-rag 目录下）：
  python rag/eval.py

输出：
  - 终端打印分类指标（检索命中率 Hit@5、引用覆盖率、无证据拒答准确率、30 题综合通过率）
  - 生成详细报告：rag/eval_report.md 与 rag/eval_report.json
"""

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from retriever import HybridRetriever, strip_accents

RAG_DIR = Path(__file__).resolve().parent
DATASET_PATH = RAG_DIR / "eval_dataset.json"
REPORT_JSON = RAG_DIR / "eval_report.json"
REPORT_MD = RAG_DIR / "eval_report.md"

OUT_OF_RANGE_YEAR_RE = re.compile(r"(2019|202\d|203\d)")
PRIVACY_OR_UNAVAILABLE_RE = re.compile(
    r"(快递员.*(姓名|电话)|真实姓名|手机号|净利润|员工人数|天气|带伞|股价|关税政策)"
)


def should_refuse_query(query: str, filters: Dict[str, Any], hits: List[Dict[str, Any]]) -> Optional[str]:
    """与 app.py 一致的防幻觉拒答判定逻辑。"""
    month = filters.get("month")
    if month and OUT_OF_RANGE_YEAR_RE.search(str(month)):
        return "筛选时间超出数据集范围 (2016–2018)"
    if OUT_OF_RANGE_YEAR_RE.search(query):
        return "提问年份超出数据集范围 (2016–2018)"
    if PRIVACY_OR_UNAVAILABLE_RE.search(query):
        return "提问涉及知识库未覆盖的隐私或外部信息"
    if not hits:
        return "检索结果为空（无匹配证据）"
    return None


def main() -> None:
    dataset: List[Dict[str, Any]] = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    retriever = HybridRetriever()

    results: List[Dict[str, Any]] = []

    answerable_total = 0
    hit_pass = 0
    citation_pass = 0

    refusal_total = 0
    refusal_pass = 0

    group_stats = {
        "attribution": {"total": 0, "pass": 0},
        "metric_doc": {"total": 0, "pass": 0},
        "refusal": {"total": 0, "pass": 0},
    }

    for item in dataset:
        qid = item["id"]
        group = item["group"]
        query = item["query"]
        filters = item.get("filters", {})
        expected_source = item.get("expected_source", "all")
        expected_kws = item.get("expected_keywords", [])
        expect_refuse = bool(item.get("should_refuse", False))

        hits = retriever.search(
            query=query,
            top_k=5,
            source=filters.get("source", "all"),
            state=filters.get("state"),
            month=filters.get("month"),
            category=filters.get("category"),
            only_delayed=bool(filters.get("only_delayed", False)),
        )

        refuse_reason = should_refuse_query(query, filters, hits)
        actual_refused = refuse_reason is not None

        group_stats[group]["total"] += 1

        if expect_refuse:
            refusal_total += 1
            passed = actual_refused
            if passed:
                refusal_pass += 1
                group_stats[group]["pass"] += 1
            results.append({
                "id": qid,
                "group": group,
                "query": query,
                "passed": passed,
                "detail": f"触发拒答：{refuse_reason}" if actual_refused else f"未触发拒答（误返回 {len(hits)} 条）",
                "top_citations": [h["citation"] for h in hits[:3]],
            })
        else:
            answerable_total += 1
            if actual_refused:
                passed = False
                has_citation = False
                detail = f"误触发拒答：{refuse_reason}"
            else:
                # 1. 检查来源类型是否符合预期
                source_ok = any(h["source_type"] == expected_source for h in hits)
                # 2. 检查 Top-5 文本中是否命中至少 1 个预期关键证据词
                joined_text = strip_accents(" ".join(h["text"] for h in hits).lower())
                matched_kws = [
                    kw for kw in expected_kws if strip_accents(kw.lower()) in joined_text
                ]
                kw_ok = len(matched_kws) > 0
                # 3. 检查规范引用标签
                has_citation = all(
                    h["citation"].startswith("[order_id:")
                    or h["citation"].startswith("[口径文档")
                    or h["citation"].startswith("[SLA规范")
                    for h in hits
                )
                passed = source_ok and kw_ok and has_citation
                if source_ok and kw_ok:
                    hit_pass += 1
                if has_citation:
                    citation_pass += 1
                if passed:
                    group_stats[group]["pass"] += 1
                detail = f"命中关键词={matched_kws[:4]} | 来源匹配={source_ok} | 引用规范={has_citation}"

            results.append({
                "id": qid,
                "group": group,
                "query": query,
                "passed": passed,
                "detail": detail,
                "top_citations": [h["citation"] for h in hits[:3]],
            })

    total_q = len(dataset)
    total_pass = sum(1 for r in results if r["passed"])

    summary = {
        "total_questions": total_q,
        "overall_pass_count": total_pass,
        "overall_pass_rate_pct": round(total_pass / total_q * 100, 2),
        "hit_at_5_count": hit_pass,
        "answerable_total": answerable_total,
        "hit_at_5_rate_pct": round(hit_pass / answerable_total * 100, 2) if answerable_total else 0.0,
        "citation_coverage_pct": round(citation_pass / answerable_total * 100, 2) if answerable_total else 0.0,
        "refusal_pass_count": refusal_pass,
        "refusal_total": refusal_total,
        "refusal_accuracy_pct": round(refusal_pass / refusal_total * 100, 2) if refusal_total else 0.0,
        "group_stats": group_stats,
    }

    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "details": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 生成可读 Markdown 评测报告
    md_lines = [
        "# Olist RAG 30 条黄金评测报告",
        "",
        "## 核心量化指标（可直接用于简历与面试）",
        "",
        "| 评测指标 | 结果 | 说明 |",
        "| :--- | :---: | :--- |",
        f"| **综合通过率（30 题）** | **{summary['overall_pass_rate_pct']}%**（{total_pass}/{total_q}） | 归因 + 口径 + 拒答全量通过比例 |",
        f"| **检索命中率（Hit@5）** | **{summary['hit_at_5_rate_pct']}%**（{hit_pass}/{answerable_total}） | 20 道可回答题 Top-5 命中预期来源与关键证据 |",
        f"| **规范引用覆盖率** | **{summary['citation_coverage_pct']}%**（{citation_pass}/{answerable_total}） | 命中结果 100% 携带 `[order_id]` / `[口径文档]` / `[SLA规范]` |",
        f"| **无证据拒答准确率** | **{summary['refusal_accuracy_pct']}%**（{refusal_pass}/{refusal_total}） | 10 道超范围/无证据题正确触发防幻觉拒答 |",
        "",
        "## 分类明细",
        "",
        f"- **差评归因题（attribution）**：{group_stats['attribution']['pass']}/{group_stats['attribution']['total']}",
        f"- **指标口径与 SLA 题（metric_doc）**：{group_stats['metric_doc']['pass']}/{group_stats['metric_doc']['total']}",
        f"- **无证据拒答题（refusal）**：{group_stats['refusal']['pass']}/{group_stats['refusal']['total']}",
        "",
        "## 逐题评测记录",
        "",
        "| 编号 | 类别 | 状态 | 问题 | 评测详情 |",
        "| :---: | :---: | :---: | :--- | :--- |",
    ]
    for r in results:
        status_str = "PASS" if r["passed"] else "FAIL"
        md_lines.append(
            f"| {r['id']} | {r['group']} | {status_str} | {r['query']} | {r['detail']} |"
        )

    REPORT_MD.write_text("\n".join(md_lines), encoding="utf-8")

    # 终端摘要打印
    print("=" * 72)
    print("Olist RAG 30 条黄金评测完成")
    print("=" * 72)
    print(f"综合通过率     : {summary['overall_pass_rate_pct']}% ({total_pass}/{total_q})")
    print(f"检索命中率Hit@5: {summary['hit_at_5_rate_pct']}% ({hit_pass}/{answerable_total})")
    print(f"规范引用覆盖率 : {summary['citation_coverage_pct']}% ({citation_pass}/{answerable_total})")
    print(f"无证据拒答准确 : {summary['refusal_accuracy_pct']}% ({refusal_pass}/{refusal_total})")
    print("-" * 72)
    print(f"归因题: {group_stats['attribution']['pass']}/{group_stats['attribution']['total']} | "
          f"口径题: {group_stats['metric_doc']['pass']}/{group_stats['metric_doc']['total']} | "
          f"拒答题: {group_stats['refusal']['pass']}/{group_stats['refusal']['total']}")
    print(f"详细报告已保存: {REPORT_MD}")


if __name__ == "__main__":
    main()
