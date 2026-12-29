# -*- coding: utf-8 -*-
"""
Olist 电商履约监控与差评归因 —— 混合检索引擎 (BM25 + 向量相似度 + RRF 融合 + 元数据过滤)

支持两种向量模式：
  1. 零依赖快速模式（默认开箱即用）：BM25 + 子线性 TF-IDF 字符/词向量余弦相似度 + 跨语言词典扩展 + RRF 融合
  2. 神经网络向量模式（运行 build_dense_index.py 后自动启用）：BM25 + 多语言 Dense Embedding 余弦相似度 + RRF 融合

命令行测试示例：
  python rag/retriever.py -q "延迟率怎么算？基准值是多少？"
  python rag/retriever.py -q "物流延误 没收到货" --state RJ --month 2018-03 --source review -k 5
  python rag/retriever.py -q "商品破损 发错货" --state SP --source review -k 5
"""

import argparse
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
CORPUS_JSONL = BASE_DIR / "data_marts" / "bad_reviews_corpus.jsonl"
DOCS_DIR = BASE_DIR / "rag" / "docs"
INDEX_DIR = BASE_DIR / "rag" / "index"

# 中文业务提问 -> 葡萄牙语高频差评词映射（与 02_fulfillment_sla_sop.md 根因分类对齐）
ZH_TO_PT_EXPANSION = {
    "延迟": ["atraso", "atrasado", "demora", "demorou", "prazo", "tarde"],
    "延误": ["atraso", "atrasado", "demora", "demorou", "prazo"],
    "慢": ["demora", "demorou", "lento", "prazo"],
    "没收到": ["nao recebi", "nao chegou", "nao entregue", "extravio", "sumiu"],
    "未收到": ["nao recebi", "nao chegou", "nao entregue", "extravio"],
    "未送达": ["nao chegou", "nao entregue", "nao recebi", "aguardando"],
    "物流": ["correios", "entrega", "frete", "transporte", "rastreio", "prazo"],
    "快递": ["correios", "entrega", "transportadora", "rastreio"],
    "邮政": ["correios", "greve"],
    "罢工": ["greve", "correios"],
    "破损": ["quebrado", "quebrada", "danificado", "amassado", "estragado"],
    "坏": ["quebrado", "defeito", "estragado", "danificado", "nao funciona"],
    "质量": ["qualidade", "pessima", "defeito", "fragil", "ruim"],
    "发错": ["errado", "errada", "outro produto", "diferente", "divergente", "trocado"],
    "货不对板": ["diferente", "divergente", "propaganda enganosa", "foto", "anuncio"],
    "少发": ["faltou", "faltando", "incompleto", "veio so", "apenas um"],
    "漏发": ["faltou", "faltando", "incompleto", "faltam"],
    "退款": ["estorno", "reembolso", "dinheiro de volta", "devolucao"],
    "取消": ["cancelado", "cancelar", "cancelamento"],
    "客服": ["atendimento", "resposta", "retorno", "contato", "suporte"],
    "售后": ["atendimento", "troca", "devolucao", "garantia", "retorno"],
    "包装": ["embalagem", "caixa", "rasgada", "aberta"],
    "运费": ["frete", "caro"],
    # 泛化归因提问兜底词（如“差评产生原因”“主要问题是什么”），避免纯中文泛问返回空结果
    "差评": ["pessimo", "pessima", "ruim", "nao recomendo", "atraso", "nao chegou", "defeito", "errado", "faltou", "quebrado"],
    "原因": ["problema", "atraso", "defeito", "errado", "nao recebi", "nao chegou", "faltou", "quebrado", "demora"],
    "问题": ["problema", "defeito", "atraso", "errado", "faltou", "quebrado", "nao funciona"],
    "投诉": ["reclamacao", "pessimo", "atraso", "nao recebi", "procon", "absurdo"],
    "吐槽": ["pessimo", "ruim", "atraso", "errado", "defeito", "decepcionado"],
    "不满": ["insatisfeito", "insatisfeita", "decepcionado", "decepcionada", "pessimo", "ruim"],
}


def strip_accents(text: str) -> str:
    """去除葡语重音符号（如 não -> nao, entrega -> entrega），提升关键词召回。"""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def tokenize(text: str) -> List[str]:
    """中英葡混合分词：拉丁词按完整词切分，中文按单字+双字切分。"""
    if not text:
        return []
    clean = strip_accents(text.lower())
    tokens: List[str] = []

    # 1. 英文/葡文/数字 token（含 2018-03、mart_orders 等）
    for m in re.findall(r"[a-z0-9_]+(?:-[a-z0-9_]+)?", clean):
        if len(m) >= 2 or m.isdigit():
            tokens.append(m)

    # 2. 中文字符：单字 + 2-gram（无需额外装 jieba）
    zh_runs = re.findall(r"[\u4e00-\u9fff]+", clean)
    for run in zh_runs:
        for ch in run:
            tokens.append(ch)
        for i in range(len(run) - 1):
            tokens.append(run[i : i + 2])

    return tokens


def expand_query(query: str) -> str:
    """对中文业务查询补充对应的葡语高频词，打通中文提问与葡语差评的词法检索。"""
    extra: List[str] = []
    for zh_kw, pt_list in ZH_TO_PT_EXPANSION.items():
        if zh_kw in query:
            extra.extend(pt_list)
    if not extra:
        return query
    return query + " " + " ".join(extra)


def split_markdown_doc(path: Path, doc_tag: str) -> List[Dict[str, Any]]:
    """按 Markdown 二级/三级标题切分业务文档，保留章节标题与来源标签。"""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    chunks: List[Dict[str, Any]] = []
    current_title = path.stem
    buf: List[str] = []

    def flush():
        body = "\n".join(buf).strip()
        if len(body) >= 20:
            chunk_id = f"{doc_tag}::{current_title}"
            chunks.append({
                "id": chunk_id,
                "citation": f"[{doc_tag} | {current_title}]",
                "source_type": "doc",
                "doc_tag": doc_tag,
                "section": current_title,
                "text": f"{current_title}\n{body}",
                "metadata": {
                    "file": path.name,
                    "doc_tag": doc_tag,
                    "section": current_title,
                },
            })

    for line in lines:
        if line.startswith("## ") or line.startswith("### "):
            flush()
            current_title = line.lstrip("#").strip()
            buf = []
        else:
            buf.append(line)
    flush()
    return chunks


def load_all_chunks() -> List[Dict[str, Any]]:
    """加载业务口径/SLA 文档 + 清洗后的 1-2 分差评语料。"""
    chunks: List[Dict[str, Any]] = []

    # 1. 加载业务文档
    doc_map = [
        (DOCS_DIR / "01_metric_dictionary.md", "口径文档"),
        (DOCS_DIR / "02_fulfillment_sla_sop.md", "SLA规范"),
    ]
    for doc_path, tag in doc_map:
        if doc_path.exists():
            chunks.extend(split_markdown_doc(doc_path, tag))

    # 2. 加载差评语料
    if CORPUS_JSONL.exists():
        with open(CORPUS_JSONL, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                oid = row["order_id"]
                title = row.get("review_comment_title") or ""
                msg = row.get("review_comment_message") or ""
                state = row.get("customer_state", "unknown")
                month = row.get("purchase_month", "unknown")
                cat = row.get("category_en", "unknown")
                delay = row.get("delay_days", "")
                score = row.get("review_score", "")
                status = row.get("order_status", "")

                full_text = (
                    f"order_id={oid} state={state} month={month} category={cat} "
                    f"status={status} delay_days={delay} score={score} | "
                    f"{title} {msg}"
                ).strip()

                chunks.append({
                    "id": oid,
                    "citation": f"[order_id: {oid}]",
                    "source_type": "review",
                    "text": full_text,
                    "metadata": {
                        "order_id": oid,
                        "order_status": status,
                        "customer_state": state,
                        "customer_city": row.get("customer_city", ""),
                        "purchase_month": month,
                        "category_en": cat,
                        "delay_days": delay,
                        "is_delayed": row.get("is_delayed", 0),
                        "total_payment_value": row.get("total_payment_value", 0.0),
                        "review_score": score,
                        "review_comment_title": title,
                        "review_comment_message": msg,
                    },
                })
    return chunks


class HybridRetriever:
    """
    混合检索引擎：
      - 元数据预过滤（source_type / state / month / category / only_delayed）
      - 通道 1：BM25 关键词检索
      - 通道 2：向量余弦相似度（若存在 dense_embeddings.npy 则用多语言神经向量，否则自动回退到子线性 TF-IDF 向量）
      - 融合层：Reciprocal Rank Fusion (RRF)
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75, rrf_k: int = 60):
        self.k1 = k1
        self.b = b
        self.rrf_k = rrf_k
        self.chunks = load_all_chunks()
        self.N = len(self.chunks)

        # 构建倒排索引与词频统计（用于 BM25 与 TF-IDF 向量）
        self.doc_tokens: List[Counter] = []
        self.doc_lens: List[int] = []
        self.df: Counter = Counter()
        self.inverted: Dict[str, List[int]] = defaultdict(list)

        for idx, ch in enumerate(self.chunks):
            toks = tokenize(ch["text"])
            tf = Counter(toks)
            self.doc_tokens.append(tf)
            self.doc_lens.append(len(toks))
            for term in tf:
                self.df[term] += 1
                self.inverted[term].append(idx)

        self.avgdl = (sum(self.doc_lens) / self.N) if self.N else 1.0

        # 预计算 IDF 与 TF-IDF 向量模长
        self.idf_bm25: Dict[str, float] = {}
        self.idf_tfidf: Dict[str, float] = {}
        for term, df_val in self.df.items():
            self.idf_bm25[term] = math.log(1.0 + (self.N - df_val + 0.5) / (df_val + 0.5))
            self.idf_tfidf[term] = math.log((1.0 + self.N) / (1.0 + df_val)) + 1.0

        self.tfidf_norms: List[float] = []
        for tf in self.doc_tokens:
            sq = 0.0
            for term, cnt in tf.items():
                w = (1.0 + math.log(cnt)) * self.idf_tfidf[term]
                sq += w * w
            self.tfidf_norms.append(math.sqrt(sq) if sq > 0 else 1.0)

        # 检查是否已构建多语言神经向量索引
        self.dense_mode = False
        self.dense_embeddings = None
        self.dense_model = None
        self.dense_model_name = None
        self._try_load_dense_index()

    def _try_load_dense_index(self) -> None:
        emb_path = INDEX_DIR / "dense_embeddings.npy"
        meta_path = INDEX_DIR / "dense_meta.json"
        if not (emb_path.exists() and meta_path.exists()):
            return
        try:
            import numpy as np  # type: ignore

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("num_chunks") != self.N:
                return
            self.dense_embeddings = np.load(str(emb_path))
            self.dense_model_name = meta.get("model_name")
            self.dense_mode = True
        except Exception:
            self.dense_mode = False

    def _get_dense_model(self):
        if self.dense_model is None and self.dense_model_name:
            from sentence_transformers import SentenceTransformer  # type: ignore

            self.dense_model = SentenceTransformer(self.dense_model_name)
        return self.dense_model

    def _match_filters(
        self,
        chunk: Dict[str, Any],
        source: str = "all",
        state: Optional[str] = None,
        month: Optional[str] = None,
        category: Optional[str] = None,
        only_delayed: bool = False,
    ) -> bool:
        stype = chunk["source_type"]
        if source != "all" and stype != source:
            return False

        # 若指定了订单维度过滤条件，仅对 review 生效；若 source='all' 且用户指定了州/月/类目，仍保留业务文档以便参考口径/SLA
        if stype == "review":
            m = chunk["metadata"]
            if state and m.get("customer_state", "").upper() != state.upper():
                return False
            if month and not str(m.get("purchase_month", "")).startswith(month):
                return False
            if category and category.lower() not in str(m.get("category_en", "")).lower():
                return False
            if only_delayed and int(m.get("is_delayed", 0)) != 1:
                return False
        return True

    def _bm25_search(self, query_tokens: List[str], valid_set: set, top_n: int) -> List[Tuple[int, float]]:
        scores: Dict[int, float] = defaultdict(float)
        for term in set(query_tokens):
            postings = self.inverted.get(term)
            if not postings:
                continue
            idf = self.idf_bm25[term]
            for idx in postings:
                if idx not in valid_set:
                    continue
                tf = self.doc_tokens[idx][term]
                dl = self.doc_lens[idx]
                denom = tf + self.k1 * (1.0 - self.b + self.b * dl / self.avgdl)
                scores[idx] += idf * (tf * (self.k1 + 1.0)) / denom
        return sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_n]

    def _tfidf_vector_search(self, query_tokens: List[str], valid_set: set, top_n: int) -> List[Tuple[int, float]]:
        q_tf = Counter(query_tokens)
        q_weights: Dict[str, float] = {}
        q_sq = 0.0
        for term, cnt in q_tf.items():
            idf = self.idf_tfidf.get(term)
            if idf is None:
                continue
            w = (1.0 + math.log(cnt)) * idf
            q_weights[term] = w
            q_sq += w * w
        if q_sq == 0.0:
            return []
        q_norm = math.sqrt(q_sq)

        dots: Dict[int, float] = defaultdict(float)
        for term, qw in q_weights.items():
            for idx in self.inverted.get(term, ()):
                if idx not in valid_set:
                    continue
                dw = (1.0 + math.log(self.doc_tokens[idx][term])) * self.idf_tfidf[term]
                dots[idx] += qw * dw

        scored = [(idx, dot / (q_norm * self.tfidf_norms[idx])) for idx, dot in dots.items()]
        return sorted(scored, key=lambda x: x[1], reverse=True)[:top_n]

    def _dense_vector_search(self, raw_query: str, valid_indices: List[int], top_n: int) -> List[Tuple[int, float]]:
        import numpy as np  # type: ignore

        model = self._get_dense_model()
        q_vec = model.encode([raw_query], normalize_embeddings=True)[0]
        sub_mat = self.dense_embeddings[valid_indices]
        sims = np.dot(sub_mat, q_vec)
        top_k = min(top_n, len(valid_indices))
        top_local = np.argsort(-sims)[:top_k]
        return [(valid_indices[int(i)], float(sims[int(i)])) for i in top_local]

    def search(
        self,
        query: str,
        top_k: int = 5,
        source: str = "all",
        state: Optional[str] = None,
        month: Optional[str] = None,
        category: Optional[str] = None,
        only_delayed: bool = False,
    ) -> List[Dict[str, Any]]:
        valid_indices = [
            i
            for i, ch in enumerate(self.chunks)
            if self._match_filters(ch, source, state, month, category, only_delayed)
        ]
        if not valid_indices:
            return []
        valid_set = set(valid_indices)

        expanded = expand_query(query)
        q_tokens = tokenize(expanded)
        pool_n = max(top_k * 6, 30)

        # 通道 1：BM25
        bm25_hits = self._bm25_search(q_tokens, valid_set, pool_n)
        bm25_ranks = {idx: rank for rank, (idx, _) in enumerate(bm25_hits, start=1)}

        # 通道 2：向量检索（Dense 或 TF-IDF）
        if self.dense_mode:
            vec_hits = self._dense_vector_search(query, valid_indices, pool_n)
            vec_label = "dense"
        else:
            vec_hits = self._tfidf_vector_search(q_tokens, valid_set, pool_n)
            vec_label = "tfidf_vec"
        vec_ranks = {idx: rank for rank, (idx, _) in enumerate(vec_hits, start=1)}

        # RRF 融合排序
        candidates = set(bm25_ranks.keys()) | set(vec_ranks.keys())
        fused: List[Tuple[int, float]] = []
        for idx in candidates:
            score = 0.0
            if idx in bm25_ranks:
                score += 1.0 / (self.rrf_k + bm25_ranks[idx])
            if idx in vec_ranks:
                score += 1.0 / (self.rrf_k + vec_ranks[idx])
            fused.append((idx, score))

        fused.sort(key=lambda x: x[1], reverse=True)

        results: List[Dict[str, Any]] = []
        for idx, rrf_score in fused[:top_k]:
            ch = self.chunks[idx]
            results.append({
                "citation": ch["citation"],
                "source_type": ch["source_type"],
                "rrf_score": round(rrf_score, 5),
                "bm25_rank": bm25_ranks.get(idx),
                "vec_rank": vec_ranks.get(idx),
                "vec_mode": vec_label,
                "metadata": ch["metadata"],
                "text": ch["text"],
            })
        return results


def print_search_results(
    retriever: HybridRetriever,
    query: str,
    top_k: int = 5,
    source: str = "all",
    state: Optional[str] = None,
    month: Optional[str] = None,
    category: Optional[str] = None,
    only_delayed: bool = False,
) -> None:
    print(f"[查询] {query}")
    print(
        f"[过滤] source={source}, state={state}, month={month}, "
        f"category={category}, only_delayed={only_delayed}"
    )
    print("=" * 80)

    hits = retriever.search(
        query=query,
        top_k=top_k,
        source=source,
        state=state,
        month=month,
        category=category,
        only_delayed=only_delayed,
    )

    if not hits:
        print("未检索到满足条件的证据（可用于触发 RAG 拒答机制）。")
        print("=" * 80)
        return

    for i, h in enumerate(hits, start=1):
        print(
            f"Top {i} | {h['citation']} | RRF={h['rrf_score']} "
            f"(BM25=#{h['bm25_rank']}, {h['vec_mode']}=#{h['vec_rank']})"
        )
        if h["source_type"] == "review":
            m = h["metadata"]
            print(
                f"  元数据: 州={m['customer_state']} | 月份={m['purchase_month']} | 类目={m['category_en']} | "
                f"延迟天数={m['delay_days']} | 评分={m['review_score']}"
            )
            comment = f"{m['review_comment_title']} {m['review_comment_message']}".strip()
            print(f"  评论原文: {comment[:220]}")
        else:
            snippet = h["text"].replace("\n", " ")[:220]
            print(f"  文档片段: {snippet}")
        print("-" * 80)


def main():
    parser = argparse.ArgumentParser(description="Olist 混合检索引擎命令行测试工具")
    parser.add_argument("-q", "--query", default=None, help="检索问题（不传则自动运行 4 个内置演示场景）")
    parser.add_argument("-k", "--top-k", type=int, default=5, help="返回条数（默认 5）")
    parser.add_argument(
        "--source",
        choices=["all", "review", "doc"],
        default="all",
        help="检索范围：all（全部）/ review（仅差评）/ doc（仅口径与SLA文档）",
    )
    parser.add_argument("--state", default=None, help="按巴西州过滤，例如 RJ、SP、MG")
    parser.add_argument("--month", default=None, help="按月份过滤，例如 2018-03 或 2017-11")
    parser.add_argument("--category", default=None, help="按英文类目过滤，例如 health_beauty")
    parser.add_argument("--only-delayed", action="store_true", help="仅看明确延迟送达的差评订单")
    args = parser.parse_args()

    retriever = HybridRetriever()
    mode_desc = (
        f"BM25 + 多语言神经向量 ({retriever.dense_model_name})"
        if retriever.dense_mode
        else "BM25 + TF-IDF 向量（快速模式）"
    )
    print(f"[检索引擎就绪] 总知识片段: {retriever.N} | 当前模式: {mode_desc}\n")

    if args.query:
        print_search_results(
            retriever=retriever,
            query=args.query,
            top_k=args.top_k,
            source=args.source,
            state=args.state,
            month=args.month,
            category=args.category,
            only_delayed=args.only_delayed,
        )
        return

    # 未传 -q 参数时（例如直接在 PyCharm 点运行），自动跑 4 个内置测试场景
    demo_cases = [
        {
            "title": "场景 1：查指标口径（命中口径文档）",
            "query": "延迟率怎么算？为什么不能用 customer_id 算独立买家？",
            "top_k": 3,
            "source": "doc",
        },
        {
            "title": "场景 2：查 RJ 州 2018-03 延迟差评（元数据过滤 + 跨语言召回）",
            "query": "物流延误 没收到货 邮政",
            "top_k": 3,
            "source": "review",
            "state": "RJ",
            "month": "2018-03",
            "only_delayed": True,
        },
        {
            "title": "场景 3：查 SP 州商品破损或发错货差评",
            "query": "商品破损 发错货 少发",
            "top_k": 3,
            "source": "review",
            "state": "SP",
        },
        {
            "title": "场景 4：测无证据场景（验证拒答基础）",
            "query": "2025年退货率",
            "top_k": 3,
            "source": "review",
            "month": "2025-01",
        },
    ]

    for case in demo_cases:
        print(f"\n>>> {case['title']}")
        print_search_results(
            retriever=retriever,
            query=case["query"],
            top_k=case.get("top_k", 3),
            source=case.get("source", "all"),
            state=case.get("state"),
            month=case.get("month"),
            category=case.get("category"),
            only_delayed=case.get("only_delayed", False),
        )


if __name__ == "__main__":
    main()
