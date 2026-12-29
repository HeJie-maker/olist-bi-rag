# Olist 混合检索引擎（`rag/retriever.py`）完整测试手册

> 适用对象：任何需要测试 `rag/retriever.py` 检索效果的测试人员或项目复盘者。  
> 知识库规模：**10,956** 个片段（包含 **10,942** 条 1–2 分真实带文字评论的差评订单 + **14** 个《指标口径》与《SLA 规范》文档切片）。

## 1. 运行前准备

打开 PyCharm 底部 **Terminal（终端）** 或 Windows 命令行，确保已进入 `olist-bi-rag` 目录（注意不要停在上一层文件夹）：

```cmd
cd olist-bi-rag
```

- 如果不带任何参数直接运行 `python rag\retriever.py`，程序会自动执行内置的 **4 个演示场景**。
- 如果要测试自定义问题，按下方参数和模板拼接命令即可。

---

## 2. 全部命令行参数总览

| 参数 | 缩写 | 是否必填 | 默认值 | 匹配规则与说明 |
| :--- | :---: | :---: | :--- | :--- |
| `--query` | `-q` | 可选（自定义测试必填） | 无（不填跑内置 4 场景） | 要问的问题，支持中文、葡语或中英混写，建议用英文双引号 `""` 包住 |
| `--top-k` | `-k` | 可选 | `5` | 返回前 `K` 条最相关结果，填任意正整数（如 `3`、`5`、`10`） |
| `--source` | 无 | 可选 | `all` | 检索范围：仅限 `all` / `review` / `doc` 三选一 |
| `--state` | 无 | 可选 | 不过滤 | 按巴西 27 个州代码精确过滤（不区分大小写，如 `SP` 或 `sp`） |
| `--month` | 无 | 可选 | 不过滤 | 按下单时间**前缀**匹配：可填具体月份 `YYYY-MM`（如 `2018-03`），也可填整年 `YYYY`（如 `2018`） |
| `--category` | 无 | 可选 | 不过滤 | 按英文商品类目**包含（子串）**匹配（不区分大小写）：可填完整类名如 `health_beauty`，也可填关键词如 `furniture` |
| `--only-delayed` | 无 | 可选 | 关闭 | 开关参数（后面**不要跟任何值**）：加上它就只检索“已送达且实际晚于预计送达时间”的延迟差评 |

> **过滤联动说明**：当 `--source all` 且同时传了 `--state` / `--month` / `--category` / `--only-delayed` 时，这些订单维度过滤条件仅对差评（`review`）生效，业务文档（`doc`）仍会保留供参考；如果只想看纯差评，请加上 `--source review`。

---

## 3. 每个参数的全部可选值清单

### 3.1 `--source`（全部 3 个选项）

| 取值 | 含义 | 适用提问类型 |
| :--- | :--- | :--- |
| `all` | 全部知识库（文档 + 差评） | 既想查排查规范/口径，又想看真实差评案例 |
| `review` | 仅检索 1–2 分真实差评（10,942 条） | 查某州/某月/某类目的具体买家吐槽与 `order_id` |
| `doc` | 仅检索业务文档（14 个切片） | 查 GMV/延迟率/独立买家口径、SLA 告警阈值、排查规范 |

### 3.2 `--state`（全部 27 个巴西州，按差评条数降序）

| 州代码 | 州名 | 差评数 | 州代码 | 州名 | 差评数 | 州代码 | 州名 | 差评数 |
| :---: | :--- | :---: | :---: | :--- | :---: | :---: | :--- | :---: |
| `SP` | 圣保罗州 | 3,995 | `CE` | 塞阿拉州 | 203 | `RN` | 北里奥格兰德州 | 56 |
| `RJ` | 里约热内卢州 | 1,950 | `PA` | 帕拉州 | 140 | `SE` | 塞尔希培州 | 51 |
| `MG` | 米纳斯吉拉斯州 | 1,179 | `MA` | 马拉尼昂州 | 117 | `RO` | 朗多尼亚州 | 27 |
| `RS` | 南里奥格兰德州 | 535 | `MT` | 马托格罗索州 | 95 | `TO` | 托坎廷斯州 | 22 |
| `BA` | 巴伊亚州 | 483 | `MS` | 南马托格罗索州 | 83 | `AM` | 亚马孙州 | 18 |
| `PR` | 巴拉那州 | 466 | `PB` | 帕拉伊巴州 | 76 | `AC` | 阿克里州 | 11 |
| `SC` | 圣卡塔琳娜州 | 386 | `AL` | 阿拉戈斯州 | 72 | `RR` | 罗赖马州 | 8 |
| `DF` | 联邦区 | 242 | `PI` | 皮奥伊州 | 62 | `AP` | 阿马帕州 | 4 |
| `PE` | 伯南布哥州 | 232 | `GO` | 戈亚斯州 | 215 | `ES` | 圣埃斯皮里图州 | 214 |

### 3.3 `--month`（全部 24 个有效月份 + 整年筛选）

支持按整年填 `2016`、`2017`、`2018`，或按以下任意具体月份精确测试（注：`2016-11`、`2016-12` 及 `2018-11` 之后在语料中无差评记录，可用于测试“无证据拒答”）：

| 月份 | 差评数 | 月份 | 差评数 | 月份 | 差评数 | 月份 | 差评数 |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `2016-09` | 4 | `2017-05` | 343 | `2017-11`（黑五高峰） | 1,025 | `2018-05` | 644 |
| `2016-10` | 85 | `2017-06` | 304 | `2017-12` | 673 | `2018-06` | 543 |
| `2017-01` | 95 | `2017-07` | 365 | `2018-01` | 850 | `2018-07` | 556 |
| `2017-02` | 208 | `2017-08` | 365 | `2018-02` | 1,035 | `2018-08` | 559 |
| `2017-03` | 289 | `2017-09` | 397 | `2018-03`（峰值月） | 1,194 | `2018-09` | 11 |
| `2017-04` | 249 | `2017-10` | 457 | `2018-04` | 689 | `2018-10` | 2 |

### 3.4 `--category`（全部 72 个有效英文类目，按差评数降序）

> 提示：`--category` 支持**子串模糊匹配**，例如填 `furniture` 会同时匹配所有家具子类目；填 `fashion` 会匹配所有服饰子类目。个别类目名保留了 Olist 官方翻译表原始拼写（如 `home_confort`、`costruction_tools_garden`、`fashio_female_clothing`）。

**高频热门类目（差评 >= 100 条，共 19 个）：**

| 类目值 (`--category`) | 差评数 | 类目值 (`--category`) | 差评数 |
| :--- | :---: | :--- | :---: |
| `bed_bath_table`（床品卫浴餐桌） | 1,155 | `auto`（汽车用品） | 433 |
| `computers_accessories`（电脑配件） | 830 | `toys`（玩具） | 351 |
| `health_beauty`（健康美妆） | 817 | `garden_tools`（园艺工具） | 344 |
| `sports_leisure`（运动休闲） | 750 | `baby`（母婴） | 318 |
| `furniture_decor`（家具装饰） | 741 | `cool_stuff`（创意潮品） | 310 |
| `unknown`（原数据缺失类目） | 663 | `perfumery`（香水） | 289 |
| `watches_gifts`（钟表礼品） | 649 | `electronics`（电子产品） | 267 |
| `housewares`（家居日用） | 574 | `office_furniture`（办公家具） | 224 |
| `telephony`（手机通讯） | 486 | `stationery`（文具） | 180 |
| `pet_shop`（宠物用品） | 152 | `fashion_bags_accessories`（箱包配饰） | 150 |
| `consoles_games`（游戏机） | 113 | | |

**中低频与长尾类目（其余 51 个，按字母顺序）：**
- `agro_industry_and_commerce` (20)、`air_conditioning` (34)、`art` (23)、`arts_and_craftmanship` (2)、`audio` (53)
- `books_general_interest` (28)、`books_imported` (7)、`books_technical` (16)
- `christmas_supplies` (13)、`cine_photo` (7)、`computers` (16)
- `construction_tools_construction` (82)、`construction_tools_lights` (20)、`construction_tools_safety` (25)、`costruction_tools_garden` (20)、`costruction_tools_tools` (6)
- `diapers_and_hygiene` (3)、`drinks` (32)、`dvds_blu_ray` (5)
- `fashio_female_clothing` (8)、`fashion_male_clothing` (25)、`fashion_shoes` (23)、`fashion_sport` (2)、`fashion_underwear_beach` (15)
- `fixed_telephony` (30)、`flowers` (2)、`food` (37)、`food_drink` (8)
- `furniture_bedroom` (10)、`furniture_living_room` (45)、`furniture_mattress_and_upholstery` (5)
- `home_appliances` (78)、`home_appliances_2` (25)、`home_comfort_2` (3)、`home_confort` (57)、`home_construction` (62)
- `industry_commerce_and_business` (18)、`kitchen_dining_laundry_garden_furniture` (26)、`la_cuisine` (2)、`luggage_accessories` (69)
- `market_place` (28)、`music` (1)、`musical_instruments` (56)、`party_supplies` (5)、`pc_gamer` (2)
- `portateis_cozinha_e_preparadores_de_alimentos` (3)、`security_and_services` (1)、`signaling_and_security` (11)
- `small_appliances` (64)、`small_appliances_home_oven_and_coffee` (5)、`tablets_printing_image` (8)

### 3.5 `-q` 内置中文→葡语跨语言触发词（23 个）

写中文问题时，只要包含下面任意词，引擎会自动补充对应的葡萄牙语高频差评词（提升召回率）：
- **物流履约类**：`延迟`、`延误`、`慢`、`没收到`、`未收到`、`未送达`、`物流`、`快递`、`邮政`、`罢工`
- **商品与错漏发类**：`破损`、`坏`、`质量`、`发错`、`货不对板`、`少发`、`漏发`
- **售后与包装运费类**：`退款`、`取消`、`客服`、`售后`、`包装`、`运费`

---

## 4. 万能测试命令模板（填空即用）

把尖括号 `<...>` 替换成上面清单里的任意值即可：

1. **模板 A：查指标口径 / SLA 制度**
   ```cmd
   python rag\retriever.py -q "<你的口径或规则问题>" --source doc -k 3
   ```
2. **模板 B：查全库某个问题（不限州/月/类目）**
   ```cmd
   python rag\retriever.py -q "<你的问题>" --source review -k 5
   ```
3. **模板 C：多维度精准下钻（州 + 月份 + 类目 + 只看延迟单）**
   ```cmd
   python rag\retriever.py -q "<你的问题>" --source review --state <州代码> --month <YYYY-MM> --category <类目> --only-delayed -k 5
   ```
4. **模板 D：规则 + 差评联合排查**
   ```cmd
   python rag\retriever.py -q "<你的问题>" --source all --state <州代码> -k 5
   ```
5. **模板 E：测试无证据边界（应返回“未检索到满足条件的证据”）**
   ```cmd
   python rag\retriever.py -q "<超范围问题>" --source review --month <不存在的月份如 2025-01> -k 3
   ```

---

## 5. 10 个开箱即用的典型测试样例

```cmd
:: 1. 查防膨胀与 GMV 口径
python rag\retriever.py -q "GMV总营收怎么算？为什么不能直接JOIN支付表？" --source doc -k 3

:: 2. 查 SLA 告警红黄绿阈值
python rag\retriever.py -q "延迟率超过多少会触发红色预警？" --source doc -k 3

:: 3. 查 2017 年 11 月黑五大促延迟差评
python rag\retriever.py -q "物流延误 没收到货 快递太慢" --source review --month 2017-11 --only-delayed -k 5

:: 4. 查 2018 年 3 月峰值月 RJ 州邮政罢工/延迟投诉
python rag\retriever.py -q "邮政 罢工 延迟 未送达" --source review --state RJ --month 2018-03 --only-delayed -k 5

:: 5. 查 SP 州床品卫浴类目的发错货与少发问题
python rag\retriever.py -q "发错 少发 漏发 货不对板" --source review --state SP --category bed_bath_table -k 5

:: 6. 查所有家具子类目（子串匹配）的破损与包装差评
python rag\retriever.py -q "破损 包装 质量 坏" --source review --category furniture -k 5

:: 7. 查美妆类目退款与客服无响应差评
python rag\retriever.py -q "退款 取消 客服 售后" --source review --category health_beauty -k 5

:: 8. 查偏远东北州（BA 巴伊亚州）2018 全年延迟差评
python rag\retriever.py -q "物流 延迟 未收到" --source review --state BA --month 2018 --only-delayed -k 5

:: 9. 直接用葡萄牙语关键词检索（验证原生词法检索）
python rag\retriever.py -q "correios greve atraso" --source review --state RJ -k 5

:: 10. 无证据拒答测试（超出数据集 2016-2018 时间范围）
python rag\retriever.py -q "2025年双十一退货率是多少？" --source review --month 2025-11 -k 3
```

---

## 6. 结果字段解读与常见报错

- **`citation`**：证据编号，如 `[order_id: 4780df...]` 或 `[口径文档 | 2.3 独立买家数]`，后续接入大模型时强制要求引用该编号。
- **`RRF=0.03227 (BM25=#3, tfidf_vec=#1)`**：倒数排名融合得分，越高越靠前；括号里显示该条证据在 BM25 和向量检索中的各自排名。
- **常见报错 `No such file or directory`**：当前终端不在 `olist-bi-rag` 目录内，先执行 `cd olist-bi-rag` 即可。
- **常见报错 `unrecognized arguments`**：检查 `--only-delayed` 后面是不是多敲了数字，或者 `-q` 的中文内容里有空格但忘了加双引号 `""`。
