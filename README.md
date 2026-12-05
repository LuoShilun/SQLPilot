# SQLPilot

SQLPilot 将中文或英文问题转换成可查询的 SQL。业务工作台连接 Ubuntu 上的保险 PostgreSQL 库，BIRD Mini-Dev 评测使用从同一服务器复制到本机的 SQLite 数据。工作台可查看每步状态、结构化意图、命中的业务知识、生成 SQL、修复记录和查询结果。

## 在 Windows 上运行

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\run.ps1
```

打开 [本地工作台](http://127.0.0.1:8765/)。也可以用 `python -m uvicorn sqlpilot.app:app --host 127.0.0.1 --port 8765` 启动，OpenAPI 页面位于 `/docs`。

克隆后，在工作台的「设置」中配置模型和数据源，或复制 `.env.example` 为 `.env` 后按下表配置本地环境。保险查询需要可访问的 PostgreSQL 数据库。使用 BIRD 时，从官方数据卡获取 Mini-Dev 并解压到本地目录。

| 项目 | 位置 |
|---|---|
| 模型密钥 | 系统环境变量 `DASHSCOPE_API_KEY`，也可通过忽略提交的 `.env` 配置 |
| 保险连接 | `.data/insurance.json`，包含 PostgreSQL 只读账号和证书参数 |
| TLS 证书 | `.data/insurance-pg.crt` |
| BIRD Mini-Dev | `.data/bird-mini-dev/`，包含 500 道题与 11 个 SQLite 数据库 |

`.env.example` 提供配置模板。生成模型默认 `qwen-plus`，意图模型默认 `qwen-flash`。通过 `SQLPILOT_MODEL`、`SQLPILOT_INTENT_MODEL` 和 `SQLPILOT_BASE_URL` 可连接兼容的模型服务。数据库配置和数据集目录可分别用 `SQLPILOT_INSURANCE_CONFIG` 与 `SQLPILOT_BIRD_DIR` 指定。保险 PostgreSQL 公网连接使用证书校验与只读用户。换机时通过可信方式配置凭据，工作台的前端与评测输出均无需数据库密码。

工作台左侧的「设置 → 模型」可查看、新增、编辑和测试多套命名配置，并选定一套默认配置。每套保存独立的接口地址、协议、API 密钥、SQL 生成模型与意图提取模型。查询工作台与 BIRD 评测可选择本次使用的配置。原有单套配置以「现有配置」显示。接口协议可选 Chat Completions 或 Responses，使用 Responses 时请求会带上 `store: false`。网页配置存于本机的 `.data/workspace.json`，设置接口仅接受本机同源访问。编辑同一配置并保持接口地址时，可留空密钥以沿用原值。CLI 评测单独读取环境变量，可用 `SQLPILOT_WIRE_API=responses` 选择协议。

新增配置时可以沿用旧接口。确认「沿用已保存的服务」显示所需配置后，接口地址保持不变即可复用其密钥。换接口地址时需要填写对应密钥。意图模型留空则使用同一 SQL 生成模型。

「设置 → RAG 文档」支持上传 UTF-8 的 Markdown、TXT、CSV、JSON，也可以直接粘贴业务词典。文档范围可选保险、BIRD 或全部。启用的文档切成有重叠的文本片段，BM25 在对应的数据源下召回相关片段，并把来源及命中内容显示在「查询上下文」。命中内容会随 SQL 生成请求发送给配置的模型服务。文档与连接凭据都存放在被 Git 忽略的本机数据目录。

## 保险数据源

`insurance` 保留七张原始表的全部记录和非编号字段。缺失的五组 ID 关系按演示规则重建，原始代码与分配后的 ID 保存在仅管理员可读的 `insurance_relink` schema。七张表均有主键，保单引用客户、代理人和产品，理赔引用保单和受益人。迁移前的完整数据库备份路径记录在 `insurance_relink.migration`。迁移脚本位于 `sql/insurance_relink.sql`。

### 保险演示库

`insurance_demo` 是与 `insurance` 分开的 PostgreSQL 数据库，七张表均为合成数据。演示库可从工作台的数据库下拉菜单选择。两个库共用已配置的 PostgreSQL 地址、TLS 和只读账号。可在「设置 → 数据源」里填写演示数据库名称并测试连接。

演示库包含 7 个主键与 9 个外键约束。保单引用客户、产品、代理人和受益人。理赔引用保单、受益人及经办员工，并用组合外键保证理赔受益人与该保单一致。员工的 `supervisorid` 自关联至员工表。保单的 `premium_due` 和 `premium_paid` 分别表示应缴和实缴保费。

建库脚本位于 `sql/insurance_demo.sql`。有建库和授权权限的 PostgreSQL 管理员先创建空的 `insurance_demo` 数据库，再以 `psql -X --single-transaction -v ON_ERROR_STOP=1 -v demo_reader=sqlpilot_reader -d insurance_demo -f sql/insurance_demo.sql` 加载。脚本绑定数据库名，建表与数据加载在同一事务中完成。

## Text-to-SQL 工作流

意图模型先返回结构化信息，包括改写后的问题、对象、指标、筛选、分组和排序。原始问题始终保留在 SQL 生成请求中。意图模型明确识别为修改数据时，流程直接结束。需要补充条件时，页面返回澄清问题。意图服务不可用时，流程沿用原问题并记录回退事件。

1. **Schema Linking。** 按中英词项、字段名和业务别名用 BM25 召回候选表。SQLite 由声明的外键建立无向图，候选表之间按最短路径补齐桥接表。保险库从业务知识中检索术语和指标口径，检索条目提供给模型并显示在页面。
2. **查询分类与分解。** 根据请求识别筛选、聚合或比较类型，给出对应的结构化查询计划。指标、筛选和分组等摘录帮助模型确定粒度。
3. **SQL 生成。** 生成模型按 PostgreSQL 或 SQLite 方言输出结构化的操作摘要和一条 SQL。全量 Schema 基线共用同一个生成模型和执行权限。
4. **执行检查与自纠。** SQL 通过 AST 校验后进入只读执行器。语法、列名或执行错误可触发最多两轮修复。SQLite 的完整 Agent 可在预算内依据执行计划重试一次超时查询，并用完整 Schema 和筛选字段的采样结果复核成功执行的 SQL。修订后的 SQL 通过相同的只读校验和执行后才替换原结果。离线 EX 使用参考 SQL 比较最终结果。

完整 Agent 遇到候选范围下没有可执行 SQL 或只能回答部分指标时，会复核完整的可用 Schema。仍缺少数据时，在结果里说明缺失的字段或关联，保留能独立回答的部分，或询问用户可补充的具体条件。BIRD 的 EX 只给完整且执行结果一致的答案计分。

浏览器通过 `POST /api/query/stream` 逐行读取 NDJSON 事件。事件包含真实阶段、结果或失败原因、累计耗时、生成 SQL 和可公开的简短计划。普通 JSON 客户端可用 `POST /api/query`。

意图提取、SQL 生成、全量 Schema 复核和 SQL 修复使用中文提示词。模型按原始问题的语言改写问题、说明查询计划和原因，并保留原始 SQL 标识符和约定的 JSON 字段名。

## SQL 安全边界

- 只执行单条 SELECT 或只读集合查询。使用 AST 检查型态、数据库对象和允许的函数，并阻止写入、锁定、任意 schema 及外部对象。
- PostgreSQL 使用只读角色、只读事务、固定搜索路径、语句超时与锁超时。应用 Schema 和字段校验过滤姓名、电话、健康记录等受限字段，工作台要求显式选择字段并允许 `COUNT(*)`。
- SQLite 使用只读连接、`query_only`、SQLite authorizer、执行进度超时和资源上限。仅从已识别的 `db_id` 选择数据库。工作台显示至多 100 行，BIRD 在独立的资源上限内比较完整结果。
- 真实模型只收到用户问题、开放字段的 Schema、检索知识及必要的错误摘要。保险库结果行保留在本机应用。业务示例优先选产品、保单和理赔的聚合题。

保险库的目录读取 PostgreSQL 已验证的外键。查询校验器会拒绝使用标记为待验证的等值关系。`insurance` 的保单表保留原始保费字段口径，有缴费状态但缺少应缴和实缴金额。`productinfo.premium` 用于产品标价统计。

## 在工作台运行 BIRD Mini-Dev

1. 打开「设置 → 模型」，保存模型服务的接口地址、密钥和模型名称，点击「测试连接」。如果新模型与现有模型使用同一个接口和密钥，可以直接在本次评测表单中改 SQL 生成模型或意图提取模型。
2. 在「设置 → RAG 文档」上传或粘贴字段说明、表关系与业务术语，范围设为「BIRD」或「全部」。保持文档启用。把评测题的参考 SQL 和答案留在评分数据中，避免答案泄漏。
3. 打开「BIRD 评测」，选择「完整 Agent」并勾选本次使用的文档。可以从默认 20 题开始，也可以运行全量 500 题。官方 `evidence` 可独立开关。选择重复计时后会同时计算 VES 和 R-VES。
4. 点击「开始评测」，在「评测记录」查看进度、配置和 EX，结束后下载逐题 JSONL。每次运行保存在 `reports/bird-runs/<运行 ID>/`。

对比文档效果时，两次运行使用相同模型、题数、种子、Agent 配置和 `evidence`，只改变文档勾选。对比生成模型时固定意图模型及其他参数。全量 Schema 基线可用来对比完整 Agent 的整体效果。

查询工作台选择「完整 Agent」时，可单独勾选「文档 RAG」。关闭文档 RAG 后，保留意图提取、Schema Linking、内置业务口径和 SQL 自纠。查询 API 支持 `use_rag: false`。

数据库字典位于 `docs/rag/`，可用 `python -m sqlpilot.rag_catalog` 根据当前只读数据库目录重新生成。导入 BIRD 字典时可通过文档接口指定 `scope=bird` 和 `bird_db_id`，以便只对对应数据库召回。BIRD 评测两次均选择「完整 Agent」。第一次清空文档，第二次勾选数据库字典，并保持模型、样本、种子、官方 evidence 和计时设置一致。

`docs/rag/insurance-sql-cases.md` 和 `docs/rag/insurance_demo-sql-cases.md` 补充自然语言问题、业务口径与已验证的只读 SQL。两份文档分别限定在对应保险库。用 Markdown 分隔线 `---` 分隔案例，让案例在不超出切片上限时保持问题、说明和 SQL 在同一片段中。

## BIRD Mini-Dev 命令行复现

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m sqlpilot.benchmark --workers 16 --timeout 20 --repeats 5 --output reports/bird-agent-v7-500
.\.venv\Scripts\python.exe -m sqlpilot.benchmark --mode baseline --limit 100 --workers 5 --timeout 20 --repeats 0 --output reports/bird-agent-v7-baseline
.\.venv\Scripts\python.exe -m sqlpilot.compare --full reports/bird-agent-v7-500 --baseline reports/bird-agent-v7-baseline --output reports/bird-agent-v7-paired
```

两种配置使用同一 SQLite 数据、同一生成模型和官方 `evidence`。逐题参考 SQL 只在评分时读取。100 题按数据库和难度分层抽样，默认种子为 `20261123`。全量工作流的前置意图步骤使用独立模型，100 题对照衡量整体工作流的影响。每次基准运行保存版本、样本 ID、每题预测、执行状态、耗时、token、模型和汇总结果，已有 checkpoint 可续跑。使用不同模型或设置时，请指定新的输出目录。

查询工作台和 BIRD 评测均可选择中文或英文提示词，默认中文。评测历史会记录每次使用的语言。命令行用 `--prompt-language en` 可切换为英文。使用相同的 `--limit` 和 `--seed`，并为两种语言分别指定输出目录，可逐题比较。

| 指标 | 本地实现 |
|---|---|
| EX | 同库执行预测与参考 SQL 后比较行集合，汇总通过率。 |
| VES | 正确题按参考时间除以预测时间的平方根计分，其他题为零，汇总乘 100。 |
| R-VES | 正确题按用时比对应到 0.25、0.5、0.75、1.0、1.25 档，再取平方根，其他题为零，汇总乘 100。 |

本地计时对正确题做 5 次交替顺序的成对重复，剔除三倍标准差之外的时间比。学术原版 VES 采用更多重复次数，榜单的环境与本机硬件也不同。本地 VES 与 R-VES 用来描述本次运行。对于未在时限内完成参考 SQL 的样本，日志记录 `reference_error`。

### 项目初始实测结果

| 配置 | 题数 | 正确 | EX | VES | R-VES |
|---|---:|---:|---:|---:|---:|
| 完整 Agent | 500 | 89 | 17.8% | 25.70 | 16.59 |
| 完整 Agent，同题对照 | 100 | 18 | 18.0% | 19.34 | 17.07 |
| 全量 Schema 基线，同题对照 | 100 | 20 | 20.0% | — | — |

完整 Agent 成功执行 481 道题，21 道题进入了重复执行，5 道题修复后通过了 EX。第 48 题首次使用了当前表别名下不存在的字段，修复后与参考 SQL 的结果一致。同题对照中，完整 Agent 独有 5 道正确题，基线独有 7 道。业务规则或取值理解出现偏差时，SQL 仍可能顺利运行。例如，第 1 题生成 SQL 使用了错误的资金来源字段及值，这类语义问题需要加强列和值的检索。以上结果来自项目初始版本。逐题预测和评测日志属于本地生成文件，保存在 `reports/`。

截至 2026-11-23，BIRD 主榜 Test EX 中 AskData 为 83.40%，人工为 92.96%（均带 Oracle Knowledge）。BIRD Mini-Dev 数据卡的 SQLite 500 题固定提示结果列出了 Claude Opus 5.5 90.00%、GPT-6.1 Sol 88.00%、Qwen3.8-Flash-Next 70.20%。这些条目的模型和提示协议与本地项目存在差异。

- 四步方法参考 [DIN-SQL](https://arxiv.org/abs/2304.11015)。
- EX 和 VES 口径来自 [BIRD 论文第 5 节](https://arxiv.org/html/2305.03111#S5)，R-VES 档位来自 [Mini-Dev 官方评测脚本](https://github.com/bird-bench/mini_dev/blob/main/evaluation/evaluation_ves.py)。
- 数据版本和官方分数来自 [BIRD Mini-Dev 数据卡](https://huggingface.co/datasets/birdsql/bird_mini_dev) 及 [BIRD 主榜](https://bird-bench.github.io/)。
