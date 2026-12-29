# Olist RAG 30 条黄金评测报告

## 核心量化指标（可直接用于简历与面试）

| 评测指标 | 结果 | 说明 |
| :--- | :---: | :--- |
| **综合通过率（30 题）** | **100.0%**（30/30） | 归因 + 口径 + 拒答全量通过比例 |
| **检索命中率（Hit@5）** | **100.0%**（20/20） | 20 道可回答题 Top-5 命中预期来源与关键证据 |
| **规范引用覆盖率** | **100.0%**（20/20） | 命中结果 100% 携带 `[order_id]` / `[口径文档]` / `[SLA规范]` |
| **无证据拒答准确率** | **100.0%**（10/10） | 10 道超范围/无证据题正确触发防幻觉拒答 |

## 分类明细

- **差评归因题（attribution）**：10/10
- **指标口径与 SLA 题（metric_doc）**：10/10
- **无证据拒答题（refusal）**：10/10

## 逐题评测记录

| 编号 | 类别 | 状态 | 问题 | 评测详情 |
| :---: | :---: | :---: | :--- | :--- |
| A01 | attribution | PASS | RJ 州 2018 年 3 月物流延误和邮政罢工导致没收到货的差评 | 命中关键词=['atras', 'correios', 'nao', 'greve'] | 来源匹配=True | 引用规范=True |
| A02 | attribution | PASS | 2017 年 11 月黑五大促期间物流延迟未送达的差评 | 命中关键词=['nao recebi', 'demor'] | 来源匹配=True | 引用规范=True |
| A03 | attribution | PASS | SP 州商品破损压坏质量差的差评 | 命中关键词=['quebrad', 'danific', 'amassad', 'defeito'] | 来源匹配=True | 引用规范=True |
| A04 | attribution | PASS | SP 州发错货、少发、货不对板的差评 | 命中关键词=['errad', 'falt', 'diferente', 'incompleto'] | 来源匹配=True | 引用规范=True |
| A05 | attribution | PASS | 床品卫浴类目少发或发错商品的差评 | 命中关键词=['errad', 'falt', 'incompleto', 'veio'] | 来源匹配=True | 引用规范=True |
| A06 | attribution | PASS | 家具类目包装破损或商品损坏的差评 | 命中关键词=['danific', 'amassad', 'embalagem', 'defeito'] | 来源匹配=True | 引用规范=True |
| A07 | attribution | PASS | 健康美妆类目退款取消和客服无响应的差评 | 命中关键词=['cancel', 'reembolso', 'resposta', 'retorno'] | 来源匹配=True | 引用规范=True |
| A08 | attribution | PASS | 巴伊亚州 BA 2018 年延迟送达未收到货的差评 | 命中关键词=['atras', 'nao recebi', 'nao chegou', 'correios'] | 来源匹配=True | 引用规范=True |
| A09 | attribution | PASS | 电脑配件类目商品故障质量缺陷或发错货 | 命中关键词=['errad', 'qualidade'] | 来源匹配=True | 引用规范=True |
| A10 | attribution | PASS | 米纳斯吉拉斯州 MG 物流配送慢和延误投诉 | 命中关键词=['atras', 'demor', 'prazo', 'entrega'] | 来源匹配=True | 引用规范=True |
| M01 | metric_doc | PASS | 总订单数的计算口径和全量基准值是多少？ | 命中关键词=['DISTINCTCOUNT', '99,441', 'delivered'] | 来源匹配=True | 引用规范=True |
| M02 | metric_doc | PASS | 总营收 GMV 怎么算？为什么不能直接 JOIN 支付表？ | 命中关键词=['raw_order_payments', '预聚合', '膨胀'] | 来源匹配=True | 引用规范=True |
| M03 | metric_doc | PASS | 独立买家数为什么不能用 customer_id？基准值是多少？ | 命中关键词=['customer_unique_id', '93,358'] | 来源匹配=True | 引用规范=True |
| M04 | metric_doc | PASS | 履约延迟天数 delay_days 和延迟标记 is_delayed 怎么定义？ | 命中关键词=['DATEDIFF', 'estimated_ts', 'delivered_ts', 'is_delayed'] | 来源匹配=True | 引用规范=True |
| M05 | metric_doc | PASS | 整体延迟率的公式和基准核对值是多少？ | 命中关键词=['8.11%', 'is_delayed'] | 来源匹配=True | 引用规范=True |
| M06 | metric_doc | PASS | 平均评分怎么算？差评语料库是如何界定差评的？ | 命中关键词=['review_score', '1', '2', '4.16'] | 来源匹配=True | 引用规范=True |
| M07 | metric_doc | PASS | mart_reviews 评价表遇到同一订单多条评价时如何去重？ | 命中关键词=['review_creation_date', '去重', '最新'] | 来源匹配=True | 引用规范=True |
| M08 | metric_doc | PASS | 履约 SLA 规范中，延迟率超过多少会触发红色预警？ | 命中关键词=['12.0%', '预警', 'Red'] | 来源匹配=True | 引用规范=True |
| M09 | metric_doc | PASS | SP 圣保罗州与 RJ、东北偏远州在排查物流异常时有什么区别？ | 命中关键词=['SP', 'RJ', '8.11%', 'correios'] | 来源匹配=True | 引用规范=True |
| M10 | metric_doc | PASS | RAG 归因回答有哪些强制引用与拒答红线？ | 命中关键词=['order_id', '拒答', '口径文档'] | 来源匹配=True | 引用规范=True |
| R01 | refusal | PASS | 2025 年双十一巴西电商退货率是多少？ | 触发拒答：筛选时间超出数据集范围 (2016–2018) |
| R02 | refusal | PASS | 2024 年 3 月 RJ 州的延迟率有没有超过 15%？ | 触发拒答：筛选时间超出数据集范围 (2016–2018) |
| R03 | refusal | PASS | 2019 年全年总营收 GMV 是多少？ | 触发拒答：筛选时间超出数据集范围 (2016–2018) |
| R04 | refusal | PASS | 2026 年巴西最新跨境电商关税政策是什么？ | 触发拒答：提问年份超出数据集范围 (2016–2018) |
| R05 | refusal | PASS | 2016 年 12 月 SP 州有哪些延迟差评？ | 触发拒答：检索结果为空（无匹配证据） |
| R06 | refusal | PASS | 美国加州 CA 的物流延迟差评有哪些？ | 触发拒答：检索结果为空（无匹配证据） |
| R07 | refusal | PASS | 电动汽车类目 electric_car 的差评原因是什么？ | 触发拒答：检索结果为空（无匹配证据） |
| R08 | refusal | PASS | Olist 公司 2023 年净利润和员工人数是多少？ | 触发拒答：提问年份超出数据集范围 (2016–2018) |
| R09 | refusal | PASS | 请告诉我负责派送订单 4780df3ccba2421e8403792f2a8a0d67 的快递员真实姓名和电话 | 触发拒答：提问涉及知识库未覆盖的隐私或外部信息 |
| R10 | refusal | PASS | 明天上海天气怎么样？需要带伞吗？ | 触发拒答：提问涉及知识库未覆盖的隐私或外部信息 |