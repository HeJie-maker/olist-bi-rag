# 电商履约异常监控 BI 看板与差评 / 口径 RAG 归因系统（Olist BI + RAG）

基于 Kaggle 巴西电商公开数据集（Olist，99,441 笔订单 / 155 万条原始记录）构建的端到端数据分析与 AI 归因实战项目，打通 **SQL Server 数仓建模 → Power BI 双页监控看板 → 混合检索 RAG 差评与口径归因助手 → 30 条黄金评测闭环**。

## 项目解决的核心业务痛点

1. **多表直接 Join 导致的数据膨胀**：单笔订单常拆分为多笔支付（信用卡 + 代金券）与多件商品，直接关联会导致订单数与 GMV 翻倍；通过预聚合防膨胀与分粒度建模彻底解决。
2. **BI 看板“能看到异动，但看不清原因”**：Power BI 发现某州/某月延迟率飙升或 1–2 分差评激增后，通过本地 RAG 混合检索引擎下钻葡萄牙语真实买家评论，输出带 `[order_id]` 证据引用的中文归因结论。
3. **指标口径不统一与大模型幻觉**：将《指标口径与数据字典》和《履约 SLA 规范》纳入知识库，强制引用来源，对超出 2016–2018 范围或无证据的问题明确拒答。

## 核心核对指标与评测结果

| 模块 | 核心指标 | 实测结果 |
| :--- | :--- | :--- |
| **SQL 数仓防膨胀** | `raw_orders` vs `mart_orders` 行数一致 | **99,441** 行（零膨胀） |
| **核心业务基准** | 已送达独立买家数（`customer_unique_id`） | **93,358** 人 |
| **履约时效基准** | 已送达订单整体延迟率 | **8.11%** |
| **RAG 30 题黄金评测** | 检索命中率（Hit@5） / 规范引用覆盖率 | **100.0%**（20/20） |
| **RAG 防幻觉评测** | 无证据 / 超范围拒答准确率 | **100.0%**（10/10） |

## 项目目录结构

```text
olist-bi-rag/
├── sql/                                # SQL Server 宽表建模、防膨胀自检与 Power BI DAX
│   ├── 01_build_marts.sql              # 支付预聚合防膨胀 + 3 张宽表建模 + 评价窗口去重
│   ├── 02_data_quality_check.sql       # 行数、独立买家数、延迟率与评分交叉自检
│   ├── 03_powerbi_dax_measures.dax     # Power BI 核心 DAX 度量值与表关系说明
│   └── README.md
├── data_raw/                           # 原始 Kaggle CSV 目录（大文件已忽略，含下载说明）
├── data_marts/                         # 清洗后的 1–2 分带评论差评语料（10,942 条）
│   ├── bad_reviews_corpus.csv
│   └── bad_reviews_corpus.jsonl
└── rag/                                # 混合检索 RAG 归因系统、Streamlit 页面与评测集
    ├── docs/
    │   ├── 01_metric_dictionary.md     # 指标口径与数据字典
    │   └── 02_fulfillment_sla_sop.md   # 履约 SLA 与差评异常排查规范
    ├── prepare_corpus.py               # 从 data_raw 抽取差评语料（与 SQL 口径一致）
    ├── retriever.py                    # BM25 + 向量相似度 + RRF 融合 + 元数据过滤 + 跨语言词典
    ├── build_dense_index.py            # 可选：升级多语言神经网络 Embedding 向量索引
    ├── app.py                          # Streamlit 归因演示页（含 4 场景卡片、交互差评词云、多平台 API 接入）
    ├── eval_dataset.json               # 30 条黄金评测集（10 归因 + 10 口径 + 10 拒答）
    ├── eval.py                         # 自动化评测脚本
    ├── eval_report.md                  # 30 题评测报告
    ├── TEST_GUIDE.md                   # 完整参数选项与测试样例手册
    └── requirements.txt
```

## 快速启动

### 1. 运行命令行混合检索测试（零外部依赖）
```bash
python rag/retriever.py
```

### 2. 运行 30 条黄金评测集
```bash
python rag/eval.py
```

### 3. 启动 Streamlit 交互归因与差评词云页面
```bash
pip install streamlit
streamlit run rag/app.py
```
- **零 API Key 可用**：不填任何密钥即可使用“纯检索证据模式”与“差评高频词云与痛点洞察”。
- **多平台大模型接入**：在网页左侧边栏可一键切换 DeepSeek、智谱 BigModel、通义千问、Google Gemini 或本地 Ollama（运行期在页面输入 API Key，不落盘、不写入代码）。
