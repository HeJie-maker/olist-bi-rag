# -*- coding: utf-8 -*-
"""
Olist 电商履约异常监控与差评/口径 RAG 归因助手 (Streamlit 演示页)

运行方式（先进入 olist-bi-rag 目录）：
  pip install streamlit openai
  streamlit run rag/app.py

特性：
  - 零 Key 可用：不填 API Key 时自动以“纯检索证据汇总模式”运行，直接展示带引用编号的证据与统计
  - 兼容主流大模型：支持 DeepSeek、通义千问（百炼）、智谱、Gemini（OpenAI 兼容）、本地 Ollama 等
  - 严格防幻觉：检索无证据或超出 2016-2018 范围时明确拒答
"""

import html
import os
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st

from retriever import HybridRetriever, strip_accents

# 常见 OpenAI 兼容平台预设
PROVIDER_PRESETS = {
    "仅纯检索（无需 API Key）": ("", ""),
    "DeepSeek": ("https://api.deepseek.com", "deepseek-chat"),
    "通义千问（阿里云百炼）": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "智谱 BigModel": ("https://open.bigmodel.cn/api/paas/v4/", "glm-4-flash"),
    "Google Gemini（OpenAI 兼容）": (
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "gemini-2.0-flash",
    ),
    "本地 Ollama": ("http://localhost:11434/v1", "qwen2.5:7b"),
    "自定义 OpenAI 兼容接口": ("", ""),
}

# 超出 Olist 2016-2018 数据时间范围或知识库未覆盖的隐私/外部信息检测
OUT_OF_RANGE_YEAR_RE = re.compile(r"(2019|202\d|203\d)")
PRIVACY_OR_UNAVAILABLE_RE = re.compile(
    r"(快递员.*(姓名|电话)|真实姓名|手机号|净利润|员工人数|天气|带伞|股价|关税政策)"
)

SYSTEM_PROMPT = """你是电商履约数据分析与差评归因专家。请严格基于下面提供的【检索证据】用简体中文回答用户问题。
必须遵守以下红线规则：
1. 强制引用：每条归因结论或指标口径都必须在句末附上原文证据编号，如 [order_id: xxx]、[口径文档 | xxx] 或 [SLA规范 | xxx]。
2. 葡语评论处理：检索到的差评为葡萄牙语，请归纳翻译成清晰的中文业务原因，并保留对应的 [order_id: xxx] 引用。
3. 严禁编造与自算总账：只能引用证据中明确给出的数字和事实，不得凭空推测大盘总数或未出现的年份/地区数据。
4. 证据不足必须拒答：如果提供的检索证据无法回答用户问题，请直接回答“现有知识库与差评语料中未找到足够证据，无法回答该问题。”，不要硬编。
"""


@st.cache_resource(show_spinner="正在加载混合检索引擎（10,956 个知识片段）...")
def get_retriever() -> HybridRetriever:
    return HybridRetriever()


@st.cache_data
def get_filter_options() -> Tuple[List[str], List[str], List[str]]:
    retriever = get_retriever()
    states = sorted(
        {c["metadata"]["customer_state"] for c in retriever.chunks if c["source_type"] == "review"}
    )
    months = sorted(
        {c["metadata"]["purchase_month"] for c in retriever.chunks if c["source_type"] == "review"}
    )
    cats = sorted(
        {c["metadata"]["category_en"] for c in retriever.chunks if c["source_type"] == "review"}
    )
    return states, months, cats


def check_should_refuse(query: str, hits: List[Dict[str, Any]], month_filter: Optional[str]) -> Optional[str]:
    """前置拒答检查：防止超出时间范围、隐私/外部信息或无有效命中时强行编造。"""
    if month_filter and OUT_OF_RANGE_YEAR_RE.search(month_filter):
        return f"筛选月份 `{month_filter}` 超出 Olist 数据集覆盖范围（2016-09 至 2018-10），现有语料中无对应数据，无法回答。"
    if OUT_OF_RANGE_YEAR_RE.search(query):
        return "问题涉及的年份超出 Olist 数据集覆盖范围（2016–2018），现有知识库与差评语料中未找到足够证据，无法回答。"
    if PRIVACY_OR_UNAVAILABLE_RE.search(query):
        return "问题涉及知识库未覆盖的隐私或外部信息，现有资料中未找到足够证据，无法回答。"
    if not hits:
        return "在当前筛选条件下未检索到相关差评或业务文档证据，无法回答该问题。"
    return None


def format_doc_markdown(raw_text: str) -> str:
    """将文档切片首行标题与正文之间补齐空行，确保 Markdown 表格和列表正常渲染。"""
    lines = raw_text.splitlines()
    if not lines:
        return ""
    title = lines[0].strip()
    body = "\n".join(lines[1:]).strip()
    if not body:
        return f"#### {title}"
    return f"#### {title}\n\n{body}"


def render_pure_retrieval_overview(hits: List[Dict[str, Any]]) -> None:
    """无 API Key 时的纯检索结构化概览卡片（替代杂乱的长文本截断）。"""
    doc_hits = [h for h in hits if h["source_type"] == "doc"]
    rev_hits = [h for h in hits if h["source_type"] == "review"]

    delayed_days = [
        int(h["metadata"]["delay_days"])
        for h in rev_hits
        if str(h["metadata"].get("delay_days", "")).lstrip("-").isdigit()
    ]
    delayed_cnt = sum(1 for h in rev_hits if int(h["metadata"].get("is_delayed", 0)) == 1)
    avg_delay_str = f"{sum(delayed_days) / len(delayed_days):.1f} 天" if delayed_days else "—"

    with st.container(border=True):
        st.markdown("##### 本次检索概览（纯检索证据模式）")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("命中业务文档", f"{len(doc_hits)} 条")
        m2.metric("命中 1–2 分差评", f"{len(rev_hits)} 条")
        m3.metric("其中明确延迟单", f"{delayed_cnt} 条")
        m4.metric("命中差评平均延迟", avg_delay_str)

        if rev_hits:
            top_cats = Counter(h["metadata"].get("category_en", "unknown") for h in rev_hits).most_common(4)
            cat_str = "、".join(f"`{c}` ({n}条)" for c, n in top_cats)
            st.caption(f"涉及高频类目：{cat_str}")

        st.info(
            "当前未配置大模型 API Key，下方已按 RRF 综合相关性排好原始口径文档与差评证据。"
            "在左侧边栏选择 DeepSeek / 通义千问 / Gemini 或本地 Ollama 并填入配置，即可自动翻译葡语差评并生成中文归因结论。",
            icon="💡",
        )


def render_hit_card(rank: int, h: Dict[str, Any], expanded: bool = True) -> None:
    """统一渲染单条命中证据卡片（文档或差评）。"""
    badge = "📄 文档" if h["source_type"] == "doc" else "💬 差评"
    bm25_str = f"#{h['bm25_rank']}" if h.get("bm25_rank") else "—"
    vec_str = f"#{h['vec_rank']}" if h.get("vec_rank") else "—"
    header = f"Top {rank} · {badge} · {h['citation']} ｜ RRF={h['rrf_score']:.4f}（BM25 {bm25_str} / 向量 {vec_str}）"

    with st.expander(header, expanded=expanded):
        if h["source_type"] == "review":
            m = h["metadata"]
            c1, c2, c3, c4 = st.columns(4)
            c1.markdown(f"**州 / 月份**\n\n`{m['customer_state']}` · `{m['purchase_month']}`")
            c2.markdown(f"**商品类目**\n\n`{m['category_en']}`")
            delay_val = m.get("delay_days", "")
            delay_disp = f"{delay_val} 天" if str(delay_val) != "" else "—"
            c3.markdown(f"**履约延迟**\n\n`{delay_disp}`")
            c4.markdown(f"**评分 / 状态**\n\n`{m['review_score']} 分` · `{m['order_status']}`")

            title = (m.get("review_comment_title") or "").strip()
            msg = (m.get("review_comment_message") or "").strip()
            comment = f"{title}：{msg}" if (title and msg) else (title or msg)
            st.markdown(f"> **买家评论原文（葡语）**：{comment}")
        else:
            st.markdown(format_doc_markdown(h["text"]))


# 葡语停用词（过滤虚词与无区分度的通用词，突出真实差评痛点）
PT_STOPWORDS = {
    "de", "do", "da", "dos", "das", "que", "com", "para", "pra", "por", "uma", "um",
    "uns", "umas", "nao", "sim", "meu", "minha", "meus", "minhas", "seu", "sua",
    "mais", "muito", "muita", "muitos", "foi", "era", "esta", "estava", "estao",
    "ser", "ter", "tem", "tinha", "tinham", "sao", "como", "mas", "pois", "sem",
    "pelo", "pela", "pelos", "pelas", "nos", "nas", "aos", "num", "numa", "ate",
    "ainda", "ja", "so", "aqui", "ali", "la", "isso", "isto", "esse", "essa", "este",
    "esta", "aquele", "aquela", "tudo", "todo", "toda", "todos", "todas", "nada",
    "ele", "ela", "eles", "elas", "voce", "voces", "eu", "me", "te", "se", "lhe",
    "produto", "produtos", "comprei", "comprar", "compra", "compras", "pedido",
    "pedidos", "loja", "site", "item", "itens", "dia", "dias", "mes", "vez", "agora",
    "hoje", "antes", "depois", "sobre", "onde", "quando", "porque", "pq", "fazer",
    "feito", "feita", "bem", "bom", "boa", "outro", "outra", "outros", "outras",
    "apenas", "somente", "mesmo", "mesma", "nem", "entre", "entao", "desde", "dois",
    "duas", "tres", "um", "veio", "chegou", "recebi", "receber", "entregue", "entregaram",
    "entrega", "entregar", "disse", "falar", "saber", "quero", "queria", "gostaria",
    "estou", "fiquei", "ficou", "fui", "vou", "vai", "foram", "for", "porem", "entretanto",
}

# 高频葡语短语优先提取（避免被拆散后失去否定语义）
PT_PHRASE_PATTERNS = [
    ("nao recebi", "未收到"),
    ("nao chegou", "未送达"),
    ("nao entregue", "未派送"),
    ("nao entregaram", "未发货/未送"),
    ("nao funciona", "不能用/故障"),
    ("nao recomendo", "不推荐"),
    ("fora do prazo", "超出期限"),
    ("outro produto", "发错商品"),
    ("dinheiro de volta", "要求退款"),
    ("sem resposta", "客服无回复"),
    ("pessima qualidade", "质量极差"),
    ("produto errado", "发错货"),
    ("produto quebrado", "商品破损"),
    ("produto diferente", "货不对板"),
]

# 单词级中葡对照与中文业务痛点归类
PT_WORD_ZH = {
    "atraso": "延误",
    "atrasado": "已延迟",
    "atrasada": "已延迟",
    "demora": "耗时久",
    "demorou": "配送太慢",
    "prazo": "预计期限",
    "correios": "巴西邮政",
    "greve": "罢工",
    "extravio": "丢件",
    "rastreio": "物流追踪",
    "frete": "运费",
    "errado": "发错",
    "errada": "发错",
    "diferente": "与描述不符",
    "divergente": "货不对板",
    "faltou": "少发",
    "faltando": "缺件",
    "incompleto": "不完整",
    "quebrado": "破损",
    "quebrada": "破损",
    "danificado": "损坏",
    "danificada": "损坏",
    "amassado": "压坏",
    "amassada": "压坏",
    "defeito": "缺陷",
    "estragado": "坏了",
    "qualidade": "质量",
    "fragil": "易碎/劣质",
    "pessimo": "极差",
    "pessima": "极差",
    "ruim": "体验差",
    "horrivel": "糟糕",
    "cancelado": "被取消",
    "cancelada": "被取消",
    "cancelamento": "取消订单",
    "estorno": "退款",
    "reembolso": "退款",
    "devolucao": "退货",
    "troca": "换货",
    "atendimento": "客服",
    "resposta": "回复",
    "retorno": "反馈",
    "contato": "联系售后",
    "embalagem": "包装",
    "caixa": "外箱",
    "aguardando": "仍在等待",
    "absurdo": "离谱/强烈不满",
    "decepcionado": "失望",
    "decepcionada": "失望",
    "insatisfeito": "不满意",
    "insatisfeita": "不满意",
    "propaganda": "虚假宣传",
    "anuncio": "商品描述",
    "foto": "图文不符",
    "cor": "颜色不对",
    "tamanho": "尺寸不对",
}

PAIN_POINT_GROUPS = {
    "物流延误 / 超期": {"atraso", "atrasado", "atrasada", "demora", "demorou", "prazo", "fora do prazo", "aguardando"},
    "未收到 / 未送达": {"nao recebi", "nao chegou", "nao entregue", "nao entregaram", "extravio"},
    "巴西邮政 / 物流商": {"correios", "greve", "rastreio"},
    "发错货 / 货不对板": {"errado", "errada", "diferente", "divergente", "outro produto", "produto errado", "produto diferente", "cor", "tamanho", "foto", "anuncio", "propaganda"},
    "少发 / 缺件不完整": {"faltou", "faltando", "incompleto"},
    "商品破损 / 损坏": {"quebrado", "quebrada", "danificado", "danificada", "amassado", "amassada", "produto quebrado", "embalagem", "caixa"},
    "质量缺陷 / 不能用": {"defeito", "estragado", "qualidade", "fragil", "nao funciona", "pessima qualidade"},
    "取消订单 / 退换退款": {"cancelado", "cancelada", "cancelamento", "estorno", "reembolso", "devolucao", "troca", "dinheiro de volta"},
    "客服无响应 / 售后差": {"atendimento", "resposta", "retorno", "contato", "sem resposta"},
    "运费争议": {"frete"},
}


def compute_review_wordcloud(
    retriever: HybridRetriever,
    state: Optional[str],
    month: Optional[str],
    category: Optional[str],
    only_delayed: bool,
    max_words: int = 45,
) -> Tuple[int, int, List[Tuple[str, int, str]], List[Tuple[str, int]]]:
    """按当前侧边栏筛选条件统计 1-2 分差评高频词与中文痛点分布。"""
    term_counter: Counter = Counter()
    pain_counter: Counter = Counter()
    matched_reviews = 0
    delayed_reviews = 0

    for ch in retriever.chunks:
        if ch["source_type"] != "review":
            continue
        if not retriever._match_filters(
            ch, source="review", state=state, month=month, category=category, only_delayed=only_delayed
        ):
            continue
        matched_reviews += 1
        m = ch["metadata"]
        if int(m.get("is_delayed", 0)) == 1:
            delayed_reviews += 1

        raw = f"{m.get('review_comment_title', '')} {m.get('review_comment_message', '')}".strip()
        clean = strip_accents(raw.lower())
        if not clean:
            continue

        found_in_doc = set()
        # 1. 先提取高价值否定/业务短语
        for phrase, _ in PT_PHRASE_PATTERNS:
            if phrase in clean:
                term_counter[phrase] += 1
                found_in_doc.add(phrase)

        # 2. 提取单条评论内去重后的高频词（按文档频率计数，避免单条刷屏干扰）
        words = set(re.findall(r"[a-z]{3,}", clean))
        for w in words:
            if w in PT_STOPWORDS:
                continue
            term_counter[w] += 1
            found_in_doc.add(w)

        # 3. 归类到中文业务痛点
        for zh_group, triggers in PAIN_POINT_GROUPS.items():
            if found_in_doc & triggers:
                pain_counter[zh_group] += 1

    phrase_zh_map = dict(PT_PHRASE_PATTERNS)
    top_terms: List[Tuple[str, int, str]] = []
    for term, cnt in term_counter.most_common(max_words):
        zh = phrase_zh_map.get(term) or PT_WORD_ZH.get(term) or ""
        top_terms.append((term, cnt, zh))

    return matched_reviews, delayed_reviews, top_terms, pain_counter.most_common(10)


def render_html_wordcloud(items: List[Tuple[str, int]], title_hint: str = "") -> None:
    """零外部依赖的响应式彩色词云卡片渲染。"""
    if not items:
        st.info("当前筛选条件下暂无足够评论文本生成词云。")
        return

    counts = [c for _, c in items]
    max_c = max(counts)
    min_c = min(counts)
    span = max(max_c - min_c, 1)

    palette = [
        ("#1D4ED8", "#EFF6FF", "#BFDBFE"),
        ("#DC2626", "#FEF2F2", "#FECACA"),
        ("#047857", "#ECFDF5", "#A7F3D0"),
        ("#B45309", "#FFFBEB", "#FDE68A"),
        ("#6D28D9", "#F5F3FF", "#DDD6FE"),
        ("#0F766E", "#F0FDFA", "#99F6E4"),
        ("#BE185D", "#FDF2F8", "#FBCFE8"),
    ]

    # 让高频词穿插分布，视觉上更接近经典词云排布
    ordered = items[::2] + items[1::2][::-1]
    pills: List[str] = []
    for idx, (label, cnt) in enumerate(ordered):
        ratio = (cnt - min_c) / span
        font_px = int(14 + ratio * 24)
        pad_v = int(5 + ratio * 6)
        pad_h = int(10 + ratio * 10)
        fg, bg, bd = palette[idx % len(palette)]
        safe_label = html.escape(label)
        pills.append(
            f"<span title='出现于 {cnt} 条差评' style='display:inline-flex;align-items:center;gap:5px;"
            f"font-size:{font_px}px;font-weight:{700 if ratio > 0.45 else 500};"
            f"color:{fg};background:{bg};border:1px solid {bd};"
            f"padding:{pad_v}px {pad_h}px;border-radius:999px;line-height:1.25;"
            f"box-shadow:0 1px 2px rgba(0,0,0,0.04);'>"
            f"{safe_label}<span style='font-size:11px;opacity:0.72;font-weight:500;'>{cnt}</span></span>"
        )

    cloud_html = (
        "<div style='background:linear-gradient(135deg,#F8FAFC 0%,#FFFFFF 100%);"
        "border:1px solid #E2E8F0;border-radius:14px;padding:22px 18px;"
        "display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:10px 12px;'>"
        + "".join(pills)
        + "</div>"
    )
    if title_hint:
        st.caption(title_hint)
    st.markdown(cloud_html, unsafe_allow_html=True)


def call_llm_attribution(
    query: str,
    hits: List[Dict[str, Any]],
    base_url: str,
    api_key: str,
    model_name: str,
) -> str:
    """调用兼容 OpenAI 格式的大模型生成带引用的中文归因回答（免装 openai 包也能直接调用）。"""
    import json
    import urllib.error
    import urllib.request

    evidence_blocks: List[str] = []
    for i, h in enumerate(hits, start=1):
        if h["source_type"] == "review":
            m = h["metadata"]
            comment = f"{m.get('review_comment_title', '')} {m.get('review_comment_message', '')}".strip()
            evidence_blocks.append(
                f"证据{i} {h['citation']} | 州={m['customer_state']} | 月份={m['purchase_month']} | "
                f"类目={m['category_en']} | 延迟天数={m['delay_days']} | 评分={m['review_score']}\n"
                f"评论原文：{comment}"
            )
        else:
            evidence_blocks.append(f"证据{i} {h['citation']}\n文档内容：{h['text']}")

    user_prompt = f"用户问题：{query}\n\n【检索证据】\n" + "\n\n".join(evidence_blocks)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    # 优先使用 openai SDK；未安装时自动走 Python 内置 urllib 直连，无需额外 pip install
    try:
        from openai import OpenAI  # type: ignore

        client = OpenAI(api_key=api_key or "ollama", base_url=base_url)
        resp = client.chat.completions.create(
            model=model_name,
            temperature=0.2,
            messages=messages,
        )
        return resp.choices[0].message.content or "模型未返回内容。"
    except ImportError:
        endpoint = base_url.rstrip("/")
        if not endpoint.endswith("/chat/completions"):
            endpoint = endpoint + "/chat/completions"
        payload = json.dumps(
            {"model": model_name, "temperature": 0.2, "messages": messages},
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key or 'ollama'}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="ignore")[:300]
            raise RuntimeError(f"HTTP {err.code}: {err_body}") from err
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], dict):
            return (choices[0].get("message") or {}).get("content") or "模型未返回内容。"
        return "模型未返回内容。"


def main() -> None:
    st.set_page_config(
        page_title="Olist 履约监控与差评归因 RAG 助手",
        page_icon="📦",
        layout="wide",
    )

    # 精简顶部空白并隐藏右上角 Deploy 按钮，提升界面清爽度
    st.markdown(
        """
        <style>
        .stDeployButton {display: none;}
        .block-container {padding-top: 2rem; padding-bottom: 2rem;}
        div[data-testid="stMetricValue"] {font-size: 1.55rem;}
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("📦 电商履约异常监控与差评 / 口径 RAG 归因助手")
    st.caption("Olist 真实交易与评论数据 · BM25 + 向量 RRF 混合检索 · 强制引用与防幻觉拒答")

    retriever = get_retriever()
    states, months, cats = get_filter_options()

    # 初始化快捷场景联动状态
    defaults = {
        "query_input": "",
        "auto_run": False,
        "source_label": "全部知识库（文档 + 差评）",
        "state_sel": "全部",
        "month_sel": "全部",
        "cat_sel": "全部",
        "only_delayed": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

    # 侧边栏：元数据过滤 + 大模型配置
    with st.sidebar:
        st.header("1. 检索范围与元数据过滤")
        source_label = st.selectbox(
            "检索范围",
            options=["全部知识库（文档 + 差评）", "仅差评语料（1–2 分）", "仅口径与 SLA 文档"],
            key="source_label",
        )
        source_map = {
            "全部知识库（文档 + 差评）": "all",
            "仅差评语料（1–2 分）": "review",
            "仅口径与 SLA 文档": "doc",
        }
        source = source_map[source_label]

        state_sel = st.selectbox("巴西州（customer_state）", ["全部"] + states, key="state_sel")
        month_sel = st.selectbox("下单月份（purchase_month）", ["全部", "2018", "2017", "2016"] + months, key="month_sel")
        cat_sel = st.selectbox("商品类目（category_en）", ["全部"] + cats, key="cat_sel")
        only_delayed = st.checkbox("仅看延迟送达订单（is_delayed = 1）", key="only_delayed")
        top_k = st.slider("返回证据条数（Top-K）", min_value=3, max_value=15, value=6)

        st.divider()
        st.header("2. 大模型接入（可选）")
        provider = st.selectbox("模型平台", list(PROVIDER_PRESETS.keys()), index=0)
        preset_url, preset_model = PROVIDER_PRESETS[provider]

        use_llm = provider != "仅纯检索（无需 API Key）"
        base_url = ""
        model_name = ""
        api_key = ""
        if use_llm:
            base_url = st.text_input("Base URL", value=preset_url)
            model_name = st.text_input("模型名称", value=preset_model)
            default_key = os.getenv("OPENAI_API_KEY", "") if provider != "本地 Ollama" else "ollama"
            api_key = st.text_input("API Key", value=default_key, type="password")

    # 顶部状态卡片（简洁文字，不截断）
    c1, c2, c3 = st.columns(3)
    with c1.container(border=True):
        st.metric("知识库总片段", f"{retriever.N:,}")
    with c2.container(border=True):
        st.metric("混合检索模式", "神经向量 + BM25" if retriever.dense_mode else "BM25 + 向量 (RRF)")
    with c3.container(border=True):
        llm_ready = bool(use_llm and base_url and model_name and (api_key or provider == "本地 Ollama"))
        st.metric("当前回答模式", f"大模型 ({model_name})" if llm_ready else "纯检索证据模式")

    state_val = None if state_sel == "全部" else state_sel
    month_val = None if month_sel == "全部" else month_sel
    cat_val = None if cat_sel == "全部" else cat_sel

    main_tab_rag, main_tab_cloud = st.tabs(
        ["🔍 RAG 差评与口径归因检索", "☁️ 差评词云与痛点洞察"]
    )

    # ========================== Tab 1: RAG 归因检索 ==========================
    with main_tab_rag:
        st.markdown("#### 本系统可以解决的 4 类核心业务问题")
        scenarios = [
            {
                "title": "🚚 物流履约异常归因",
                "desc": "下钻指定州/月份，定位延迟送达、邮政罢工与超期未收货的真实订单证据。",
                "btn": "试一试：RJ 州 2018-03 延迟差评",
                "query": "RJ 州物流延误、没收到货、邮政罢工的主要差评原因是什么？",
                "source_label": "仅差评语料（1–2 分）",
                "state_sel": "RJ",
                "month_sel": "2018-03",
                "cat_sel": "全部",
                "only_delayed": True,
            },
            {
                "title": "📦 商品质量与错漏发排查",
                "desc": "排查“准时送达却打 1–2 分”的破损、发错货、少配件与货不对板问题。",
                "btn": "试一试：SP 州破损与错漏发",
                "query": "商品破损、发错货、少发配件的典型差评有哪些？",
                "source_label": "仅差评语料（1–2 分）",
                "state_sel": "SP",
                "month_sel": "全部",
                "cat_sel": "全部",
                "only_delayed": False,
            },
            {
                "title": "📐 统一指标口径与 SLA 规范",
                "desc": "核对 GMV 防膨胀、买家去重、延迟率公式与 SLA 异常告警阈值。",
                "btn": "试一试：查延迟率与买家口径",
                "query": "延迟率怎么算？为什么不能用 customer_id 算独立买家？",
                "source_label": "仅口径与 SLA 文档",
                "state_sel": "全部",
                "month_sel": "全部",
                "cat_sel": "全部",
                "only_delayed": False,
            },
            {
                "title": "🛡️ 防幻觉边界与无证据拒答",
                "desc": "遇到超出 2016–2018 范围或未覆盖信息时明确拒答，绝不凭空编造数据。",
                "btn": "试一试：测 2025 超范围拒答",
                "query": "2025 年双十一退货率是多少？",
                "source_label": "全部知识库（文档 + 差评）",
                "state_sel": "全部",
                "month_sel": "全部",
                "cat_sel": "全部",
                "only_delayed": False,
            },
        ]

        def apply_scenario(sc: Dict[str, Any]) -> None:
            st.session_state["query_input"] = sc["query"]
            st.session_state["source_label"] = sc["source_label"]
            st.session_state["state_sel"] = sc["state_sel"]
            st.session_state["month_sel"] = sc["month_sel"]
            st.session_state["cat_sel"] = sc["cat_sel"]
            st.session_state["only_delayed"] = sc["only_delayed"]
            st.session_state["auto_run"] = True

        sc_cols = st.columns(4)
        for idx, (col, sc) in enumerate(zip(sc_cols, scenarios)):
            with col.container(border=True):
                st.markdown(f"**{sc['title']}**")
                st.caption(sc["desc"])
                st.button(
                    sc["btn"],
                    key=f"sc_btn_{idx}",
                    use_container_width=True,
                    on_click=apply_scenario,
                    args=(sc,),
                )

        # 输入框与按钮同一行对齐
        in_col, btn_col = st.columns([5, 1], vertical_alignment="bottom")
        with in_col:
            query = st.text_input(
                "输入你的业务归因或指标口径问题：",
                key="query_input",
                placeholder="例如：差评产生原因 / 2017-11 黑五物流延迟 / GMV 为什么不能直接 JOIN 支付表？",
            )
        with btn_col:
            run_clicked = st.button("开始归因检索", type="primary", use_container_width=True)

        with st.expander("📖 提问小贴士：支持哪些问题与高频关键词？", expanded=False):
            st.markdown(
                "- **查差评原因**（可配合左侧选州、月份、类目、仅看延迟单）：直接问 `差评产生原因`、`物流延误 没收到货`、`商品破损 质量差`、`发错货 少发 货不对板`、`退款 取消 客服无响应`。\n"
                "- **查指标口径与 SLA**（建议左侧选“仅口径与 SLA 文档”或“全部”）：问 `GMV 怎么算`、`为什么不能用 customer_id`、`延迟率基准值`、`红色预警阈值是多少`、`评价表怎么去重`。\n"
                "- **数据覆盖边界**：本系统覆盖 Olist **2016-09 至 2018-10** 的 **27 个巴西州**、**72 个商品类目**（10,942 条 1–2 分带评论差评 + 14 个口径/SLA 文档切片）；超出范围会自动拒答。"
            )

        should_run = run_clicked or st.session_state.get("auto_run", False)
        if should_run:
            st.session_state["auto_run"] = False

        if should_run and query.strip():
            hits = retriever.search(
                query=query.strip(),
                top_k=top_k,
                source=source,
                state=state_val,
                month=month_val,
                category=cat_val,
                only_delayed=only_delayed,
            )

            refuse_msg = check_should_refuse(query.strip(), hits, month_val)
            if refuse_msg:
                st.warning(f"**触发防幻觉拒答**：{refuse_msg}", icon="🛡️")
            else:
                # 1. 顶部归因结论 / 概览区
                if llm_ready:
                    with st.container(border=True):
                        st.markdown("##### 大模型归因结论")
                        with st.spinner(f"正在调用 {model_name} 生成带引用的中文归因结论..."):
                            try:
                                answer = call_llm_attribution(query.strip(), hits, base_url, api_key, model_name)
                                st.markdown(answer)
                            except Exception as exc:
                                st.error(f"调用大模型接口失败（{exc}），已自动降级为纯检索证据模式。")
                                render_pure_retrieval_overview(hits)
                else:
                    render_pure_retrieval_overview(hits)

                # 2. 分标签页展示原始证据（清爽不重叠）
                doc_hits = [h for h in hits if h["source_type"] == "doc"]
                rev_hits = [h for h in hits if h["source_type"] == "review"]

                tab_all, tab_doc, tab_rev = st.tabs(
                    [
                        f"全部命中证据（{len(hits)}）",
                        f"📄 口径与 SLA 文档（{len(doc_hits)}）",
                        f"💬 差评订单明细表（{len(rev_hits)}）",
                    ]
                )

                with tab_all:
                    for i, h in enumerate(hits, start=1):
                        render_hit_card(i, h, expanded=(i <= 2))

                with tab_doc:
                    if not doc_hits:
                        st.caption("本次检索未命中业务文档片段。")
                    else:
                        for i, h in enumerate(doc_hits, start=1):
                            render_hit_card(i, h, expanded=True)

                with tab_rev:
                    if not rev_hits:
                        st.caption("本次检索未命中差评订单记录。")
                    else:
                        table_rows = []
                        for h in rev_hits:
                            m = h["metadata"]
                            comment = f"{m.get('review_comment_title', '')} {m.get('review_comment_message', '')}".strip()
                            table_rows.append({
                                "order_id": m["order_id"],
                                "州": m["customer_state"],
                                "月份": m["purchase_month"],
                                "类目": m["category_en"],
                                "延迟天数": m["delay_days"],
                                "评分": m["review_score"],
                                "RRF分数": round(h["rrf_score"], 4),
                                "评论原文": comment,
                            })
                        st.dataframe(table_rows, use_container_width=True, hide_index=True)

    # ========================== Tab 2: 差评词云与痛点洞察 ==========================
    with main_tab_cloud:
        filter_desc = (
            f"州=`{state_sel}` ｜ 月份=`{month_sel}` ｜ 类目=`{cat_sel}` ｜ "
            f"仅延迟单=`{'是' if only_delayed else '否'}`"
        )
        st.markdown("#### ☁️ 差评高频词云与业务痛点分布")
        st.caption(f"实时联动左侧筛选条件（{filter_desc}），自动过滤葡语虚词并保留关键否定短语（如未收到、未送达、不能用）。")

        wc_col1, wc_col2 = st.columns([3, 1])
        with wc_col1:
            cloud_mode = st.radio(
                "词云展示模式",
                options=["中葡双语词云（推荐）", "纯中文业务痛点词云", "葡语原词词云"],
                horizontal=True,
            )
        with wc_col2:
            max_words = st.slider("展示词数", min_value=15, max_value=60, value=35, step=5)

        total_rev, delayed_rev, top_terms, pain_stats = compute_review_wordcloud(
            retriever=retriever,
            state=state_val,
            month=month_val,
            category=cat_val,
            only_delayed=only_delayed,
            max_words=max_words,
        )

        s1, s2, s3 = st.columns(3)
        with s1.container(border=True):
            st.metric("当前筛选差评总数", f"{total_rev:,} 条")
        with s2.container(border=True):
            delay_ratio = f"{(delayed_rev / total_rev * 100):.1f}%" if total_rev else "0.0%"
            st.metric("其中明确延迟送达", f"{delayed_rev:,} 条（{delay_ratio}）")
        with s3.container(border=True):
            top_pain = pain_stats[0][0] if pain_stats else "暂无"
            st.metric("头号业务痛点", top_pain)

        if cloud_mode == "纯中文业务痛点词云":
            render_html_wordcloud(
                pain_stats,
                title_hint="字号越大代表提及该类业务痛点的 1–2 分差评订单越多（悬停可看精确订单数）：",
            )
        elif cloud_mode == "中葡双语词云（推荐）":
            bilingual_items = [
                (f"{term} ({zh})" if zh else term, cnt) for term, cnt, zh in top_terms
            ]
            render_html_wordcloud(
                bilingual_items,
                title_hint="自动为高频葡语词标注中文释义，字号越大代表出现频率越高（悬停可看精确条数）：",
            )
        else:
            pt_items = [(term, cnt) for term, cnt, _ in top_terms]
            render_html_wordcloud(
                pt_items,
                title_hint="展示去重停用词后的原始高频葡语词与短语（悬停可看精确条数）：",
            )

        st.markdown("##### 核心业务痛点分布 & Top 15 高频词排行")
        chart_col, tbl_col = st.columns([3, 2])
        with chart_col:
            if pain_stats:
                chart_data = {k: v for k, v in pain_stats}
                st.bar_chart(chart_data, horizontal=True)
            else:
                st.caption("暂无足够数据绘制痛点柱状图。")
        with tbl_col:
            if top_terms:
                wc_rows = [
                    {"高频词/短语": t, "中文释义": z or "—", "提及差评数": c}
                    for t, c, z in top_terms[:15]
                ]
                st.dataframe(wc_rows, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
