# 生态农业智能知识库：混合多跳检索与图文视频问答实施 SOP

**修订日期 2026-12-10**

当前仓库提供 MinerU 转换、图片说明生成、版本归档、RAGFlow 正文分片和原生图片分片发布，以及单文档检索 CLI。本地查看 API 提供按版本、图号预览归档图片的入口。[运行和验收](README.md) · [现场 Pipeline 和 Operator 审核](docs/ragflow-review.md) · [Agent 开发约定](AGENTS.md)

## 新手第一次验证

先在开发机项目根目录完成 README 的示例，再在浏览器做一次真实检索。下列步骤中，测试知识库和远端解析由维护者在自己的测试范围内操作。现场两个 PDF 的绑定版本及配置见审核记录。

1. **检查连接。** RAGFlow v1.0、Xinference、MinerU v4.3 均由 Docker 提供。在项目根目录的私有 `.env` 填服务根地址，变量分别为 `RAGFLOW_URL`、`XINFERENCE_URL`、`MINERU_URL`。如需检索，在 RAGFlow 个人设置的 API Key 页面取得有该测试库读取权限的 Key，填入 `RAGFLOW_API_KEY`。通用参数在 `config/app.yaml`。容器内要验证容器到服务的网络路径。
2. **认识三个对象。** 知识库存资料和索引；智能体 → 数据管道决定如何解析与分块；智能体 → 编译算子定义从块中提取什么结构。画布的“保存草稿”、管道的“发布”与知识库的“配置 → 解析方式”是三个不同动作。发布后仍需选择对应版本并解析测试文档。
3. **建一个可控样本。** 点击「知识库 → 创建知识库」，命名为 eco-agri-staging，选择可用的 Embedding。先选内置 General 或只含 Parser、Token Chunker、Indexer 的已发布测试管道。只上传 `examples/first-document/published.md`，点解析；等到成功且分块数大于 0，点击文件确认正文含 A-07。原件和转换稿在业务档案中查看。
4. **先测检索，再测生成。** 在同一知识库进入「检索测试」，输入“示范园北区观察点的坐标是什么？”。通过条件是召回包含 A-07 的原句。再建测试聊天助手、绑定该库并开启引用，新建会话问同一句话，点引用核对。换问“该点的海拔是多少？”作无答案题。只记录文件和来源，不把历史聊天用作证据。
5. **复现同一次检索。** 在知识库和文档详情或其 API 信息中取相应 ID 填入 .env；也可通过第 3 节只读列表查 ID。执行 `uv run --locked eco-agri retrieve '示范园北区观察点的坐标是什么？'`，预期是含原句的 JSON 分块。空数组表示没有命中。HTTP 401/403 先查 Key 和访问范围；业务错误查文档/数据集绑定及模型；连接错误查容器网络；命中了错误页则先查源位置和分块。
6. **再测真实 PDF。** 选 3–10 页包含图、双语段落或跨页表格的授权资料，由维护者标注一个答案、一个原页、一个图号。先对照转换和清洗结果，再检索。切换图谱实验时使用单独测试库/版本，记录发布版本和样本校验值。初次验证无需导入整本书或启动全部模型。

### 实施顺序

| 里程碑 | 用户能做什么 | 开发与通过条件 |
|---|---|---|
| 本地原型（已交付） | 转换和归档文档，下载原件，查看两版 Markdown 和图片 | 执行 README 的归档、校验和恢复演练，并用带图资料核对图号和原页 |
| 单跳试点 | 审核后发布，在同一文档内检索图文 | 用测试库验证真实 MinerU、视觉模型和 RAGFlow 的联调。团队使用需要资料权限和段落定位映射 |
| 媒体试点 | 预览归档图片、查看聊天引用图、跳到对应视频操作 | 按第 7 节验证图片召回和引用。视频字幕、时间戳、授权和 ASR 另行交付 |
| 多资料问答 | 按品种、地区等条件补查，逐跳给证据 | 先固定两阶段文本检索，再对比可选编译产物和图；前一跳对象不明确时追问 |
| 团队使用 | 按身份查资料、换版、撤回、审计 | 完成 ACL、PG 迁移、失败对账、恢复和隔离测试；按第 12 节评测 |

以下 Phase 编号是技术专题索引。可执行操作以 README 和 CLI --help 为准。后文的 SQL、视频、问答 API、Compose 和常驻 Worker 片段是开发参考。

## 目录

1. [目标、范围与最终决策](#1-目标范围与最终决策)
2. [系统架构与职责](#2-系统架构与职责)
3. [Phase-0：现有环境和接口调查](#3-phase-0现有环境和接口调查)
4. [Phase-1：Xinference 模型服务](#4-phase-1xinference-模型服务)
5. [Phase-2：RAGFlow 原生图文与知识编译](#5-phase-2ragflow-原生图文与知识编译)
6. [Phase-3：业务数据库与资源管理](#6-phase-3业务数据库与资源管理)
7. [Phase-4：文档图片与图谱同步](#7-phase-4文档图片与图谱同步)
8. [Phase-5：视频入库](#8-phase-5视频入库)
9. [Phase-6：混合多跳检索](#9-phase-6混合多跳检索)
10. [Phase-7：图文视频回答与前端](#10-phase-7图文视频回答与前端)
11. [Phase-8：生产化与迁移](#11-phase-8生产化与迁移)
12. [评测、分阶段上线与验收](#12-评测分阶段上线与验收)
13. [项目开发清单与参考资料](#13-项目开发清单与参考资料)

## 1. 目标、范围与最终决策

一期核心体验：用户以文字提问，系统跨资料搜索并核验事实，输出带原文引用的文字、相关原始图片和可跳转至具体时间点的视频。典型问题：某种植物是否适合与番茄混栽？相关资料是否支持其通过吸引天敌改善虫害管理？有哪些实际操作图片和视频？系统须逐步查找混栽关系、天敌关联、控制害虫证据及适用条件，不能将三条相关关系自动推断为田间防治效果。

一期不做：以图搜图、实时视频问答、自动病害确诊、自动农药处方、独立视觉向量库、Neo4j、额外对象存储、Kubernetes。以后按需求扩展。

### 1.1 数据处理与发布

本地 CLI 为每份归档生成版本 UUID。用 `prepare` 通过 MinerU 生成转换原稿和发布候选稿，`review` 保存人工修改后的新版本，`publish` 确认审核并写入测试库。业务资料 ID、统一权限和段落定位是团队阶段的扩展。

| 资料层 | 保存与查看 | 发布用途 |
|---|---|---|
| 原件 | PDF、Word 或原始 MD，保存来源、授权和 SHA-256；可下载。Word 若转换为 PDF，则另存带版本的查看副本 | 引用锚定可核对的原页或章节 |
| 转换原稿 | 保存 MinerU 原始 Markdown、结构化 JSON 和图片。逐页抽查图表、单位和双语次序 | 重现转换并核对图片位置。手工归档继续支持三份主文件 |
| 清洗发布稿 | 在原稿基础上增加图片说明和相对链接，对正文、图注、数值和限定条件做人工审核。修改用 `review` 产生新版本 | 审核通过的 Markdown 进入 RAGFlow 正文索引。图片可用资料版本、图号和原页定位 |

逐份备份三层文件及清单列出的附件和证据映射，团队阶段还需保存权限记录。归档的原件、转换稿、发布稿与附件以及审核稿都须使用常规文件，`.env` 和文件符号链接作为输入时会被拒绝。本地备份跳过清单外项目，遇到登记路径中的符号链接时报错。恢复时重算哈希、重建索引，用同一道题点击原页；本地样例先验证三份文件。PDF 原生管道作为隔离的解析对照。每个业务版本只有一个正文写入路径。

### 1.2 生态农业知识范围

作物及品种、土壤及根际微生物、营养、水分、病虫害和天敌、混栽间作轮作、覆盖堆肥绿肥、设施设备、气候与地区、标准法规。该分类是文档元数据分类，不是强制修改现有本体的要求。

来源记录：标题、作者、发布机构、日期、地区、试验条件、授权、文档版本。政府/科研/专业教材优先，经验和营销材料单独标记。不得把实验室试验泛化至田间；不得把症状等同确诊；农药及投入品合规性、剂量需核验当地现行规定和标签。图片仅作为可观察特征或操作演示，不作为独立确诊依据。

## 2. 系统架构与职责

```mermaid
flowchart TD
  D[原始文档] --> U[MinerU 转换 / 归档 / 清洗审校]
  U --> R[已发布 Markdown 进入 RAGFlow Parser]
  R --> C[Token Chunker]
  C --> I
  C --> G[可选 Compiler / Operator]
  G --> I[Indexer / RAGFlow 检索]
  D --> A[业务资源注册]
  I --> S[Chunk / 图片 / 图谱同步]
  V[独立图片和视频] --> M[FFmpeg / ASR / VLM]
  M --> J[媒体描述索引 API]
  J --> I
  A --> F[本地磁盘]
  S --> F
  S --> P[PostgreSQL: 映射/图谱/证据/关联]
  M --> F
  M --> P
  Q[文字提问] --> T[应用 API / 授权 / 预算]
  T -.-> DF[Dify 拆题及答案草稿]
  T --> I
  T --> P
  I --> E[证据融合 / Rerank / 补充检索]
  P --> E
  E --> T
  E --> K[媒体召回及答案生成]
  K --> W[引用校验 / Web 图文视频]
  F --> W
  X[Xinference 模型平台] -.-> C
  X -.-> G
  X -.-> M
  X -.-> I
  X -.-> K
```

Vision enhancement 在 Parser 中，原生 PDF 对照库的画布是 Begin → Parser → TokenChunker → Compiler → Indexer，可按需添加 Transformer。RAGFlow 内部 MinIO 等依赖不因业务使用本地磁盘而移除。

### 2.1 数据所有权

| 数据 | 权威来源 | 可重建副本 |
|---|---|---|
| 原件、转换稿和清洗稿 | 业务版本归档及独立备份 | RAGFlow 保存用于索引的发布稿 |
| 文档文本 Chunk | RAGFlow 原生 Pipeline | PG 同步快照 |
| 独立媒体描述 Chunk | 业务数据库 | RAGFlow 媒体数据集 |
| 图谱关系 | 经原文验证的领域关系及版本 | 可用 Graph Artifact 作为发现线索，PG 记录验证结果 |
| 业务权限、版本、关联 | PostgreSQL | 不依赖 RAGFlow 内部表 |
| 索引 | RAGFlow | 可从源文档和处理配置重建 |

### 2.2 产品分工与扩展条件

RAGFlow 1.0 官方将方向描述为面向 Agent 的数据基础设施，强调通过接口供应高质量上下文，同时发布了新的 Agentic Chat。对本项目，RAGFlow 承担文档索引、混合检索及可选知识编译；业务 API 管权限、原文定位、媒体和逐跳证据。新手先用自带 UI 验证入库与单跳，业务层可以在更换编排工具后继续复用同一索引。[RAGFlow 1.0 官方说明](https://ragflow.io/blog/announcing-ragflow-1.0-beyond-rag-toward-an-agent-native-database) · [1.0 发布说明](https://github.com/infiniflow/ragflow/releases/tag/v1.0.0)

| 组件 | 引入条件 | 本项目中的接法 |
|---|---|---|
| Dify | 需要业务人员调整拆题、提示词和流程 | 用工作流的 HTTP 节点调用有权限控制的业务检索 API，传回带稳定证据 ID 的结果。若直连外部知识库，先用同一文档和问题对齐两端的排序、过滤、引用字段；社区有人报告过两端排序配置差异，需在本版本复验。[项目社区讨论](https://github.com/infiniflow/ragflow/issues/15149) |
| LlamaIndex | 多源路由或查询融合超过简单两阶段检索，且有题集证明收益 | 用查询引擎封装现有检索客户端，保留每条结果的原文和媒体定位。试点前后对比逐跳证据覆盖和延迟。[LlamaIndex 查询文档](https://developers.llamaindex.ai/python/framework/module_guides/querying/) |
| LangChain / LangGraph | 需要编写多工具流程、带状态的重试、人工审核或中断恢复 | 把相同检索客户端注册为工具。一次查询选择一个流程执行方，以免 Dify 和代码编排各自执行一次检索。[LangChain 检索架构](https://docs.langchain.com/oss/python/langchain/retrieval) |

新领域复用资料版本、证据、媒体及评测接口，单独维护领域词表、算子和黄金题。生态农业记录品种、地区和生育期；机械电子可用型号和手册版本；医疗场景需另行设计资料授权、指南版本及专业审核。

## 3. Phase-0：现有环境和接口调查

**目标：不修改正式知识库，获得真实 API 契约及可恢复备份。**

### 3.1 Docker 服务清点

服务地址与凭据只记录在 .env，见 .env.example 的变量名。以下为部署主机上的只读核对；记录容器镜像 tag/digest、业务使用的模型 UID、数据集绑定的发布日期及审核日期。在宿主机安装另一套模型环境会产生不同的运行时。先从对应服务的容器日志和界面核实。

```bash
docker ps --format 'table {{.Names}}	{{.Image}}	{{.Ports}}'
```

### 3.2 API 验证

以下命令需要 Bash、curl 和 jq。在自己的终端把 .env 中相应地址/Key 提供给 curl（以下 Bash 示例适用于内容由本人维护且按 shell 规则引用的 .env）。实际密钥仅写在本机 .env。预期 RAGFlow 列表的 code 为 0；Xinference 无凭据现场返回 HTTP 401，带其独立 Key 再查 UID；MinerU OpenAPI 的 paths 应含 /v1/tasks。不要把整个环境、授权头或原文日志贴到问题单。

```bash
set -a
. ./.env
set +a
curl -fsS "$MINERU_URL/openapi.json" | jq '.paths | keys'
curl -fsS "$XINFERENCE_URL/v1/models" -H "Authorization: Bearer $XINFERENCE_API_KEY" | jq '.data[]?.id'
curl -fsS "$RAGFLOW_URL/api/v1/datasets?page=1&page_size=30" -H "Authorization: Bearer $RAGFLOW_API_KEY" | jq '{code,items:[.data[]? | {id,name}]}'
curl -fsS "$RAGFLOW_URL/api/v1/datasets/$RAGFLOW_DATASET_ID/documents?page=1&page_size=30" -H "Authorization: Bearer $RAGFLOW_API_KEY" | jq '{code,docs:[.data.docs[]? | {id,name}]}'
```

选择正确的测试库及文档 ID 写入 .env；列表有多页时继续分页。现有真实文件、模板和教学样本分别记录来源。

### 3.3 图谱和图片接口调查【验证】

1. 打开 Dataset → Artifacts → Graph；分别查看文档级和数据集级产物。
2. Chrome 开发者工具（Mac：Command+Option+I）→ Network → Fetch/XHR → 刷新；找到图谱请求，记录 method、path、分页、响应字段、认证方式。
3. 打开图片 Chunk，Network → Img，记录图片实际读取请求。
4. 在服务端用受支持的认证方式重新请求；不把浏览器 Cookie 固化到生产代码。
5. 确认图谱接口返回的是全量还是可视化截断结果；是否有节点/边 ID、关系类型、方向、文档 ID、Chunk ID、证据或 lineage。
6. 优先使用公开 API/正式导出；若仅内部接口可用，封装版本适配器并固定版本、设置契约测试。禁止直接读写 RAGFlow 内部数据库作为默认集成。

在现场审核记录中追加脱敏契约：每个接口记录版本、请求样例、脱敏响应、错误码、分页、授权、是否稳定公开、失败降级。真实证据映射不可得时，图谱只能作为候选线索；不得冒充已验证关系。

**通过条件**：现有配置有备份；模型和接口可达；至少一个正常 Chunk 可读；明确图片与图谱出口是否可用。失败先定位到服务、模型、权限或资源版本。

## 4. Phase-1：Xinference 模型服务

### 4.1 角色与选择

| 角色 | 候选 | 验证要求 |
|---|---|---|
| Embedding | 现有 BGE-M3 | 同一权重、预处理、维度和向量空间；现场测量维度并记录 |
| Rerank | bge-reranker-v2-m3 | 中文及英文农业术语排序 |
| Extraction LLM | Xinference 注册表中的 Qwen 指令模型等 | JSON、长文抽取、证据忠实 |
| Chat/Planner LLM | 同一或不同指令模型 | 问题拆解、结构化回答 |
| VLM | 注册表支持的 Qwen-VL 等 | 图像输入、OCR、描述 |
| ASR | whisper-large-v3 等 | 中文转录及片段时间戳 |

不指定未经硬件验证的模型大小和量化格式。先复用已有 Xinference；按实际显存决定模型共存或分批启动，必要时独立 GPU Worker。Extraction 和 Chat 可共用一个 UID，但任务并发须受控。

### 4.2 已部署模型服务的验证

本项目使用 Docker 部署的 Xinference。用 3.2 的已认证模型列表和 Running Models 页面核对实际 UID 和类型。先验证 Embedding 与 Chat，等对应里程碑再验证 Rerank、Vision 和带时间信息的中文 ASR。可使用模型服务自带的测试界面。以服务器实际登记的模型 ID 代入；RAGFlow 的模型登记 ID 与 Xinference UID 分别记录。

```bash
read -r -p '已登记的 Embedding UID: ' MODEL_UID
jq -n --arg model "$MODEL_UID" '{model:$model,input:["示范园北区观察点"]}' |
  curl -fsS "$XINFERENCE_URL/v1/embeddings" -H "Authorization: Bearer $XINFERENCE_API_KEY" \
    -H 'Content-Type: application/json' --data-binary @- | jq '{count:(.data|length),dimension:(.data[0].embedding|length)}'
```

此 Bash 命令预期 count=1、dimension 为正整数。将模型、权重/版本和维度一起登记，切换向量空间时重建独立测试索引。在线模型、GPU 和 Rerank/ASR 能力尚待已认证测试。

### 4.3 处理曾出现的 Embedding 429

原稿摘录的日志显示 6749 个 Chunk 进入 Compiler，抽出 87 实体、65 关系后 Embedding 429。不能仅凭该日志确定失败原因，也不能以取消 request_limits 作为默认修复。

操作顺序：单请求 → 小批量（1、4、8 条）→ 并发 1、2、4 逐档测试 → 记录 p95、成功率、显存、429 响应 detail → 决定可持续吞吐。先只跑一个文档任务；外部客户端默认并发 1，退避并尊重 Retry-After。RAGFlow 内部 Compiler 请求也需单独控制；外部 Semaphore 不会约束它。等待队列也可能计入 Xinference request_limits。[X2]

若 429 持续：检查是否为并发限流、引擎队列满、GPU 资源冲突；不要反复重启导致模型缓存和任务丢失。先用小文档验证，再按章节处理大型书籍（保留原书页码映射和父文档 ID）。写入型 RAGFlow 请求超时先查结果，不能简单套用自动重试。

**通过条件**：当前里程碑所需的模型独立可用，小文档解析期间无不可恢复 429，记录 UID 与模型版本。

## 5. Phase-2：RAGFlow 原生图文与知识编译

### 5.1 初学者概念

Dataset 是资料和索引的集合；Ingestion Pipeline 是入库加工流水线；Parser 提取结构；Chunker 切分；Compiler 用 Compilation Operator 组织知识；Indexer 建索引；Artifacts 展示编译产物；Retrieval Testing 查看召回；Chat/Agent 是查询应用。入库与查询不是同一个 Pipeline。[R2][R3]

### 5.2 Model providers【原生】

右上角个人设置 → Model providers → Xinference（或该版本支持的 OpenAI-compatible provider）。分别登记 Embedding、Chat、Vision、Rerank，模型名称填实际 UID。不同供应商输入框可能要求根地址或 `/v1` 地址；以界面说明和容器请求测试为准，不重复拼接 `/v1`。设置默认 Chat 模型；在测试管道中核对显式指定的模型，按供应方授权和试点需求决定是否替换。Embedding 若已经是同一 BGE-M3 实例，无需重建索引；若变更模型权重或向量空间，在 staging 重建并评估，不能仅凭维度相同混用。

### 5.3 现场 MinerU 4.3 接口

部署版本来自维护者。现场 OpenAPI 的 info.version 为 1.0.0，标识 HTTP 契约版本。该实例公开 /v1/tasks 异步接口，未列出 /file_parse 或 /v1/file_parse。在浏览器打开 MINERU_URL 下的 /docs，展开以下操作可查看当前请求体与响应。现场只读审核未提交解析任务。

1. POST /v1/tasks，JSON 的 files 数组给出 file_name，可附 bytes 和 sha256sum；output_formats 用 ["default"]。接受后返回 HTTP 202、task_id 和文件信息。
2. 从创建响应或后续 GET /v1/tasks/{task_id} 中取得 files[].upload，按返回的 url 和 headers 上传原始二进制（PUT）。成功后轮询同一 task_id，处理 failed、canceled 和超时。
3. 文件 completed 后按 files[].result_url 下载结果 ZIP，并和原页对照。项目的 `prepare` 实现了上述 Tasks API 流程，按原件和转换配置保存已知任务 ID、结果 ZIP 和已生成的图片说明以便续跑。下载和上传使用 MinerU 返回的地址，同源请求附加 MinerU API Key，跨源传输使用返回的上传参数。
4. 原生 PDF 对照库使用 MinerU V1 时保持公式和表格开关启用。本地 RAGFlow v1.0.0 的 V1 适配器对关闭这两项会提前报错。对 OCR 语言的比较看实际输出；本地 V1 调用传 ocr_mode、tier 等，并未发送旧版接口的语言参数。实际镜像仍需一份 PDF 联调确认。[适配实现](https://github.com/infiniflow/ragflow/blob/v1.0.0/internal/entity/models/mineru_v1.go)

本地 `prepare` 会在解析总预算内，对状态查询的连接超时或读取超时默认补查两次。补查沿用同一任务 ID，只发送 GET。超时导致命令退出时保留本地任务检查点，服务恢复后运行原命令续查。[CLI 操作说明](README.md#转换文档审核并发布到-ragflow)

### 5.4 测试库与 Pipeline 配置

1. 为清洗发布稿建立 Markdown 普通检索基线，固定 Embedding、测试题和资料版本。用独立测试库做原生 PDF 和图谱实验，避免同份正文被重复召回。
2. 现场对象已记录在 [管道与算子审核](docs/ragflow-review.md)。在「智能体 → 数据管道」选择测试副本，记录 Parser、Chunker、Compiler 和 Indexer 的字段。按小样本对照决定是否开启 Compiler。
3. PDF 对照保留 MinerU 表格、多栏和原图，抽检中英术语；Markdown 业务库使用上游转换时保存的图文映射。视觉增强开关单独验证。
4. Chunker 以现场 1024 / 10% / 图表窗口 16 为对照。依次单独比较 512、图表上下文 128、子块开关。记录每题排名和分块数量。
5. Indexer 使用 Processed text 的全文与向量。按审核记录测试有无编译；确认来源资料授权给所选模型供应方。
6. 发布测试版本，去测试知识库「配置 → 解析方式」明确选择发布版。在「文件列表」解析样本，检查对应版本、块数和日志，再从「检索测试」核对原句和图号。

### 5.5 Vision Prompt（复制到 Parser）

```text
你是生态农业文档视觉分析助手。识别图片类型、作物及可辨识部位、生育阶段、可见病斑/虫体/根系特征、土壤与设施、操作流程、图表指标与单位、学名、图例和重要文字。区分直接观察、原文说明和可能解释。保留必要中英文术语，不凭外观确诊病害或猜测品种、剂量、试验数据。无法辨认则注明。输出适合检索的主题、客观描述、关键文字、条件、关键词及不确定项；不要输出图片 URL 或 Base64。
```

### 5.6 算子修改判定

在「智能体 → 编译算子 → EcoAgriculture-Graph-v1」逐项查看全局规则、实体和关系规范、重分片。先用现有种类作对照，从术语歧义、语义重复和逐边原文支持率决定是否修改。保留原始类型拼写。图片和视频用业务资产及出现位置关联。临时失去图谱或图片来源时保持文字基线，并标记证据缺口。

## 6. Phase-3：业务数据库与资源管理

### 6.1 开发环境与配置

从 [README](README.md) 在仓库根目录执行 uv sync --locked。已实现模块为 src/eco_agri 下的 archive、cli、api、retrieval 和 settings，tests 使用临时目录验证。原件与两版 Markdown 的演示命令使用项目 CLI。

根目录 .env 保存凭据、服务地址、实例 ID、DATABASE_URL、ECOAGRI_ARCHIVE、ECOAGRI_BACKUP 等部署值。可提交的阈值、监听设置在 config/app.yaml，字段由 settings.py 校验。实际 .env 权限为仅所有者可读写并由 Git 忽略。未来接入 Dify、PG 或对象存储时按 AGENTS.md 的同一规则扩展。

后续开发次序为资料与证据表迁移、文档/媒体任务、限权检索、结构化问答、浏览器预览和恢复演练。SQL 是设计参考，迁移测试应从空库运行。在持久层中增加三种归档角色及清洗版本、每处出现的定位和段落映射；当底层原件相同时，访问权限仍按资料版本判定。

### 6.2 数据库初始化参考【开发】

以下 DDL 是单租户 MVP 的完整依赖顺序示例；正式项目通过 Alembic 管理，应用生成 UUID，所有外键均须在事务中验证。多租户上线前增加 tenant_id、复合外键、ACL/RLS 和隔离测试；不能直接把单租户 schema 暴露为多租户服务。

```sql
CREATE TABLE assets (
 id uuid PRIMARY KEY, sha256 char(64) NOT NULL UNIQUE,
 asset_type text NOT NULL, mime_type text NOT NULL,
 storage_id text NOT NULL DEFAULT 'primary', storage_key text NOT NULL,
 size_bytes bigint NOT NULL CHECK(size_bytes>=0), width int, height int,
 duration_ms bigint CHECK(duration_ms>=0), status text NOT NULL DEFAULT 'pending',
 metadata jsonb NOT NULL DEFAULT '{}', created_at timestamptz DEFAULT now(),
 UNIQUE(storage_id,storage_key)
);
CREATE TABLE documents (
 id uuid PRIMARY KEY, title text NOT NULL, source_url text,
 metadata jsonb NOT NULL DEFAULT '{}', created_at timestamptz DEFAULT now()
);
CREATE TABLE document_versions (
 id uuid PRIMARY KEY, document_id uuid NOT NULL REFERENCES documents(id),
 source_asset_id uuid NOT NULL REFERENCES assets(id), version_no int NOT NULL,
 parser_config jsonb NOT NULL DEFAULT '{}', active boolean NOT NULL DEFAULT false,
 status text NOT NULL DEFAULT 'registered', UNIQUE(document_id,version_no)
);
CREATE UNIQUE INDEX one_active_version ON document_versions(document_id) WHERE active;
CREATE TABLE document_assets (
 id uuid PRIMARY KEY, version_id uuid NOT NULL REFERENCES document_versions(id),
 asset_id uuid NOT NULL REFERENCES assets(id), role text NOT NULL,
 sequence_no int NOT NULL, page_no int, bbox jsonb, heading_path text,
 caption text, metadata jsonb NOT NULL DEFAULT '{}', UNIQUE(version_id,sequence_no)
);
CREATE TABLE asset_annotations (
 id uuid PRIMARY KEY, asset_id uuid NOT NULL REFERENCES assets(id),
 occurrence_id uuid REFERENCES document_assets(id), kind text NOT NULL,
 model_uid text, model_revision text, prompt_version text,
 result jsonb NOT NULL, created_at timestamptz DEFAULT now()
);
CREATE TABLE video_segments (
 id uuid PRIMARY KEY, asset_id uuid NOT NULL REFERENCES assets(id),
 start_ms bigint NOT NULL CHECK(start_ms>=0), end_ms bigint NOT NULL,
 title text NOT NULL, transcript text, visual_description text, summary text,
 thumbnail_id uuid REFERENCES assets(id), metadata jsonb NOT NULL DEFAULT '{}',
 CHECK(end_ms>start_ms), UNIQUE(asset_id,start_ms,end_ms)
);
CREATE TABLE knowledge_chunks (
 id uuid PRIMARY KEY, version_id uuid NOT NULL REFERENCES document_versions(id),
 parent_id uuid REFERENCES knowledge_chunks(id), kind text NOT NULL,
 content text NOT NULL, content_hash char(64) NOT NULL, page_start int, page_end int,
 heading_path text, positions jsonb, active boolean NOT NULL DEFAULT true,
 metadata jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE rag_document_mappings (
 id uuid PRIMARY KEY, version_id uuid NOT NULL REFERENCES document_versions(id),
 dataset_id text NOT NULL, rag_document_id text NOT NULL, sync_status text NOT NULL,
 synced_at timestamptz, UNIQUE(dataset_id,rag_document_id)
);
CREATE TABLE rag_index_mappings (
 id uuid PRIMARY KEY, chunk_id uuid NOT NULL REFERENCES knowledge_chunks(id),
 dataset_id text NOT NULL, rag_document_id text NOT NULL, rag_chunk_id text NOT NULL,
 rag_image_id text, index_version text NOT NULL, UNIQUE(dataset_id,rag_chunk_id)
);
CREATE INDEX rag_mapping_chunk ON rag_index_mappings(chunk_id);
CREATE TABLE chunk_asset_links (
 id uuid PRIMARY KEY, chunk_id uuid NOT NULL REFERENCES knowledge_chunks(id),
 occurrence_id uuid NOT NULL REFERENCES document_assets(id),
 relation_type text NOT NULL, relevance real, UNIQUE(chunk_id,occurrence_id,relation_type)
);
CREATE TABLE chunk_video_links (
 chunk_id uuid REFERENCES knowledge_chunks(id), segment_id uuid REFERENCES video_segments(id),
 relation_type text NOT NULL, relevance real, PRIMARY KEY(chunk_id,segment_id,relation_type)
);
CREATE TABLE entities (
 id uuid PRIMARY KEY, entity_type text NOT NULL, canonical_name text NOT NULL,
 scientific_name text, attributes jsonb NOT NULL DEFAULT '{}', external_ids jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX entity_name ON entities(canonical_name);
CREATE TABLE entity_aliases (
 entity_id uuid REFERENCES entities(id), alias text NOT NULL,
 PRIMARY KEY(entity_id,alias)
);
CREATE INDEX alias_lookup ON entity_aliases(alias);
CREATE TABLE relations (
 id uuid PRIMARY KEY, subject_id uuid NOT NULL REFERENCES entities(id),
 predicate text NOT NULL, object_id uuid NOT NULL REFERENCES entities(id),
 qualifiers jsonb NOT NULL DEFAULT '{}', polarity text NOT NULL DEFAULT 'positive',
 review_status text NOT NULL DEFAULT 'pending', origin_key text UNIQUE,
 active boolean NOT NULL DEFAULT true
);
CREATE INDEX relation_forward ON relations(subject_id,predicate);
CREATE INDEX relation_reverse ON relations(object_id,predicate);
CREATE TABLE relation_evidence (
 id uuid PRIMARY KEY, relation_id uuid NOT NULL REFERENCES relations(id),
 chunk_id uuid NOT NULL REFERENCES knowledge_chunks(id), evidence_quote text NOT NULL,
 page_no int, source_quality text, active boolean NOT NULL DEFAULT true,
 UNIQUE(relation_id,chunk_id,evidence_quote)
);
CREATE TABLE ingestion_jobs (
 id uuid PRIMARY KEY, idempotency_key text UNIQUE NOT NULL, kind text NOT NULL,
 status text NOT NULL, payload jsonb NOT NULL, checkpoint jsonb NOT NULL DEFAULT '{}',
 attempts int NOT NULL DEFAULT 0, next_run_at timestamptz DEFAULT now(),
 lease_until timestamptz, error_code text, updated_at timestamptz DEFAULT now()
);
CREATE TABLE outbox_events (
 id uuid PRIMARY KEY, event_type text NOT NULL, payload jsonb NOT NULL,
 created_at timestamptz DEFAULT now(), published_at timestamptz
);
CREATE TABLE retrieval_runs (
 id uuid PRIMARY KEY, question text NOT NULL, mode text NOT NULL, status text NOT NULL,
 trace jsonb NOT NULL DEFAULT '{}', created_at timestamptz DEFAULT now()
);
```

业务服务必须约束 parent/child 属于同一文档版本，视频 end_ms 不超过视频实际时长，引用与版本一致。补建 ACL 和审计表后才开放多人访问。原文、图谱镜像、媒体描述可分别版本化；避免使用同名实体作为唯一主键。

### 6.3 本地磁盘抽象

Storage Key 是逻辑相对路径，如 `images/ab/cd/<sha256>.png`，不是绝对路径或 URL。`storage_id=primary`。本地根目录只出现在配置中。内容哈希用于精确去重，图片出现在不同文档的位置由 document_assets 保留。未来可用相同 key 上传至 S3。

```python
from pathlib import Path
import os, tempfile, hashlib

class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, key: str) -> Path:
        if not key or Path(key).is_absolute():
            raise ValueError('invalid key')
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root) or p == self.root:
            raise ValueError('invalid key')
        return p

    def put(self, key: str, data: bytes):
        p = self.resolve(key); p.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
                tmp = Path(f.name); f.write(data); f.flush(); os.fsync(f.fileno())
            os.replace(tmp, p)
        finally:
            if tmp: tmp.unlink(missing_ok=True)

    def get(self, key: str) -> bytes:
        return self.resolve(key).read_bytes()
```

这是小文件实现示例；视频应流式计算 SHA256、流式复制及写入临时文件，不加载整个视频进内存。正式实现禁止外部进程写入资源目录，防止 symlink race；内容寻址文件不可变，冲突时校验哈希，数据库状态 ready 前验证文件。DB 和文件系统不共享事务，通过 pending/ready、outbox、对账和清理恢复一致性。

当前归档保留相对的 `images/` 引用和 `figures.json`。本地查看器用版本 UUID 和图号把引用解析到相对资源键，并校验图片 SHA-256。新版本以图片内容的 SHA-256 为本地去重键，同一归档根目录下的相同图片共用只读文件。各版本用硬链接保留自己的相对路径。重复引用的每一处都有独立图号、图注和转换原稿块位置。能关联 MinerU 页码时保留页码。图注修改用 `review` 生成新版本。备份复制每个版本所需的图片，恢复后可独立校验和查看。

将来接对象存储时，把相对键映射到私有桶的对象键，通过业务授权接口读取字节或签发短期地址。数据库保存版本、图号、对象键和校验值，Markdown 保留相对引用。导出可以将同一组 Markdown 和图片重建为离线目录。

**通过条件**：迁移可从空库运行；相同图片注册两次只保留一份二进制；不同文档仍有独立引用；路径穿越测试失败（被拒绝）；能备份并恢复数据库与文件。

## 7. Phase-4：文档图片与图谱同步

### 7.1 文档导入及同步流程

当前 CLI 的入库顺序为 `prepare` → 人工审核或 `review` → `publish` → `retrieve --revision`。原件由上游 MinerU 解析。发布稿上传后，RAGFlow 的内置分片或绑定管道负责正文索引。正文完成后，通过分片 API 关联图片和审核后的说明。原始 PDF 可在独立对照库验证原生解析。以测试库真实绑定和运行结果验收。

使用同一 UUID 重跑 `publish` 时，先查找目标知识库中的同名文档，下载并比对发布稿 SHA-256，再补齐缺失图片分片。解析完成、有至少一个启用的正文分片，且每个预期图片分片均已启用并带 `image_id` 时返回 `READY`。`retrieve --revision` 在查询前按同样的条件核对远端状态。正文全被删除或禁用时，先恢复或启用正文分片。缺失图片分片可重跑 `publish`，禁用图片分片按提示图号核对并启用。单机进程锁保护同版本发布并发。队列服务、跨机锁、权限隔离和索引回滚在团队阶段实现。

上传或重跑正文前按实际发送的 Base64 JSON 大小预检所有可能写入的图片分片，已有正文时预检待补写的图片分片。`ingestion.ragflow_image_max_body_bytes` 以字节计，默认 1 MiB，部署时与 RAGFlow `MAX_JSON_CONTENT_LENGTH` 和反向代理的较小上限对齐。预检超限时输出图号、大小及上限，本次发布在写入前退出。若服务仍返回 HTTP 413，核对中间代理限额后再续跑。

状态：REGISTERED → RAGFLOW_PARSING → RAGFLOW_READY → SYNCING → VALIDATING → READY；图谱延迟就绪单独记录 GRAPH_WAITING，允许文字模式降级；FAILED / RETRY 从已完成检查点恢复。对于未确认的写入请求先对账。

### 7.2 RAGFlow 客户端参考

```python
import httpx

class RagFlowClient:
    def __init__(self, url, api_key):
        self.client = httpx.Client(base_url=url.rstrip('/'),
            headers={'Authorization':f'Bearer {api_key}'}, timeout=180)

    def call(self, method, path, **kwargs):
        r = self.client.request(method, path, **kwargs)
        r.raise_for_status(); obj = r.json()
        if obj.get('code') != 0:
            raise RuntimeError(f'RAGFlow error code={obj.get("code")}')
        return obj.get('data')

    def chunks(self, ds, doc):
        page = 1; seen = set()
        while True:
            data = self.call('GET',f'/api/v1/datasets/{ds}/documents/{doc}/chunks',
                             params={'page':page,'page_size':100})
            rows = data['chunks']
            if not rows: break
            new = [r for r in rows if r['id'] not in seen]
            if not new: raise RuntimeError('pagination stalled')
            for row in new:
                seen.add(row['id']); yield row
            if len(rows)<100: break
            page += 1

    def retrieve(self, question, ds_ids, doc_ids=None, compiled=False):
        payload = {'question':question,'dataset_ids':ds_ids,'page':1,'page_size':20,
                   'similarity_threshold':0.2,'keywords_similarity_weight':0.3,
                   'include_knowledge_compilation':compiled}
        if compiled: payload['knowledge_compilation_scope']='all'
        if doc_ids is not None:
            if not doc_ids: return []  # 空权限集合绝不能省略过滤器
            payload['document_ids']=doc_ids
        return self.call('POST','/api/v1/retrieval',json=payload)['chunks']
```

正式实现添加 close/context manager、超时、错误分类、有限只读重试及契约校验；分页按真实接口上限与 total 校验，文档同步期间禁止并发重解析导致快照变化。所有结果按 dataset/doc/chunk 三元身份校验。同步完成前不删除旧快照。

### 7.3 图片同步决策

- 有 image_id 且服务端可读取：下载、验证 MIME 和 Pillow 解码、计算 SHA256、保存；映射到原 Chunk 和文档出现位置。RAGFlow 图片可能是裁剪图，不声称无损原图。
- 无 image_id 但原文有图：优先使用已保留 MinerU JSON/images；没有则外部补解析。保留原始页码、bbox、图注、章节；匹配明确图号、页坐标、上下文，低置信关联进入待审核。
- 无足够语义描述：Xinference VLM + 原图 OCR + 原文图注；保存纯视觉结果及上下文增强结果，分别记录模型和 Prompt 版本。
- 已有可检索图片 Chunk：仅同步，不重复入库。缺失可检索描述时，另建媒体数据集的描述记录，不修改原始正文索引。

图文关联优先级：明确图号引用 > 同一操作步骤 > 同一父 Chunk > 同一小节 > 同页/相邻页（弱候选）。不能用 API 列表相邻顺序代替原文顺序。图片纯视觉结果可复用，上下文关联独立维护。保留原图与缩略图。

### 7.4 手动媒体 Chunk 入库【原生 API + 开发】

正文图片随当前资料版本发布。CLI 通过 Add Chunk 的 `image_base64` 字段向 RAGFlow 提供图片副本，便于聊天显示被引用的原生图片分片。Base64 位于独立的请求字段，正文索引可检索文字。业务原件和提取图继续保留在受控归档中。[R1]

以下命令供后续独立媒体数据集试验使用。将媒体测试库及文件 ID 记为本机 .env 的 RAGFLOW_MEDIA_DATASET_ID 和 RAGFLOW_MEDIA_DOCUMENT_ID，按 3.2 重新载入。准备一个自有的 media-source.md 文件，创建使用兼容 Embedding 的 `eco_agri_media` Dataset。上传 Markdown 或文本作媒体来源，然后用 Add Chunk 写入媒体描述。

```bash
curl -fsS -X POST "$RAGFLOW_URL/api/v1/datasets/${RAGFLOW_MEDIA_DATASET_ID:?}/documents" \
 -H "Authorization: Bearer $RAGFLOW_API_KEY" -F 'file=@media-source.md'
# 从响应取得文件 ID，填入 .env 的 RAGFLOW_MEDIA_DOCUMENT_ID，按 3.2 重新载入
curl -fsS -X POST "$RAGFLOW_URL/api/v1/datasets/${RAGFLOW_MEDIA_DATASET_ID:?}/documents/${RAGFLOW_MEDIA_DOCUMENT_ID:?}/chunks" \
 -H "Authorization: Bearer $RAGFLOW_API_KEY" -H 'Content-Type: application/json' \
 -d '{"content":"图片：实际图注、可观察植物特征、原文条件及章节","important_keywords":["混栽","种植布局"]}'
```

记录 data.chunk.id 至 rag_index_mappings。外部写入不假定触发 Compiler 或建立原生父子分块。幂等键由源版本、片段身份、处理版本生成；超时后列出 Chunk 核对，结果不确定时人工或对账任务处理，不盲重试。避免在 content 中放 URL、Base64、原始图片字节。

### 7.5 图谱同步及证据补齐【验证/开发】

实现 GraphProvider：fetch_document_graph、fetch_dataset_graph、normalize、validate_lineage；保持原始实体类型、关系类型、方向、图谱版本和原始 ID。以文档级贡献为增量单位，数据集图谱用于合并/校验；避免把两者重复计数。只有完整快照才可标记已消失关系，部分响应不可用于删除。

情况分支：

| 实测结果 | 采取策略 |
|---|---|
| 能获取完整图谱与 Chunk 证据 | 同步 PostgreSQL，受控多跳 |
| 有图谱但仅文档级来源 | 用该文档内文本检索定位证据，验证蕴含后补关系证据 |
| 仅截断图谱或无稳定接口 | 原生编译保留；多轮文本先上线；按业务需要独立抽取缺失关系 |
| 关系类型不足 | 先用文本补跳；经评测证明不足才提交本体变更 |

补抽取 Prompt：仅使用现有 ontology 中允许的类型，输出 entities 和 relations；关系必须有 verbatim evidence_quote、方向、polarity、qualifiers（品种、生育期、地区、试验环境）、来源 Chunk ID；禁止常识补边和泛化。证据字符串归一化匹配只是存在性检查，仍需语义审核。学名、属/种/菌株、品种区分，别名匹配优先，其次语义候选与人工消歧。每条关系至少一个有效证据才进入正式图遍历。跨文档相同关系可合并，但不同限定条件、否定、冲突证据须保留。

**通过条件**：首份指南所有可用 Chunk 同步成功；真实图像可通过 Asset API 访问；图片召回可回到原文；图谱镜像范围、证据覆盖与降级策略清楚。无须为增加媒体而修改现有本体。

## 8. Phase-5：视频入库

一期支持本地拥有合法使用授权的 MP4/MOV 资料；也可保留合法外链及时间戳，未经授权不下载或重新托管。视频文件不向量化，文本转录、关键帧描述及操作摘要进入媒体 Dataset。

### 8.1 原件注册与处理

```bash
ffprobe -v error -show_format -show_streams -of json input.mp4 > metadata.json
ffmpeg -i input.mp4 -vn -ac 1 -ar 16000 audio.wav
mkdir -p frames
ffmpeg -i input.mp4 -vf 'fps=1/5,scale=1280:-2' frames/frame_%06d.jpg
```

保留真实 PTS/时间戳；固定帧率提取文件名只能提供近似时间。正式关键帧清单应从 FFmpeg showinfo 或媒体时间戳读取。无音轨则跳过 ASR，使用场景描述和人工注释。长视频按窗口切音频，避免整文件超出 ASR 请求限制。先确认音轨起始时间与视频时间轴对齐。

### 8.2 Xinference ASR（替换原 faster-whisper 独立推理服务）

使用 Phase-1 的 ASR UID；若 verbose_json 含 segments，直接保留局部时间戳加窗口起点；否则保留窗口级精度，不伪造逐句时间戳。示例按 60 秒窗口、5 秒重叠切片：

```python
import os, subprocess, tempfile
from pathlib import Path
import httpx

def transcribe_windows(video: Path, duration_seconds: float):
    url=os.environ['XINFERENCE_URL'].rstrip('/')
    token=os.getenv('XINFERENCE_API_KEY')
    headers={'Authorization':f'Bearer {token}'} if token else {}
    with tempfile.TemporaryDirectory() as td, httpx.Client(timeout=180,headers=headers) as c:
        start=0
        while start<duration_seconds:
            end=min(start+60,duration_seconds); wav=Path(td)/'window.wav'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-ss',str(start),
                '-i',str(video),'-t',str(end-start),'-vn','-ac','1','-ar','16000',str(wav)],check=True)
            with wav.open('rb') as f:
                r=c.post(url+'/v1/audio/transcriptions',data={'model':'eco-asr',
                    'response_format':'verbose_json'},files={'file':('window.wav',f,'audio/wav')})
            r.raise_for_status(); obj=r.json()
            yield {'start_ms':round(start*1000),'end_ms':round(end*1000),
                   'text':obj.get('text',''),'segments':obj.get('segments',[]),
                   'timestamp_precision':'segment' if obj.get('segments') else 'window'}
            if end>=duration_seconds: break
            start+=55
```

若模型明确不支持 verbose_json，改用 json 并保留窗口级时间；其他错误不得静默吞掉。处理 segments 时将局部秒数转换成全局毫秒，裁剪到视频时长，重叠区域按时间与文本去重。此示例未针对实际模型运行，需补 ASR 契约测试。[X3]

### 8.3 关键帧与语义分段

使用同一 Xinference VLM API 分析抽样画面；去除高度重复帧，按场景变化优先选择操作步骤画面。要求输出可见对象、工具、动作、参数、不可辨认内容，区分画面与语音。先按 30–90 秒或完整操作划分片段，再结合字幕边界调整。每个片段保存 start_ms/end_ms、标题、转录、视觉描述、缩略图、来源与授权。若整个操作更长，可保留父章节与短片段。

构造索引文本：视频主题 + 片段标题 + ASR + VLM 描述 + 农业术语 + 适用条件。不要把重复重叠字幕多次注入最终答案。通过 7.4 的手动 Chunk API 入库，映射 chunk_video_links 至具体 segment_id，而非只映射视频文件。

**通过条件**：导入 2–3 个真实教学视频；提问能找到正确片段；时间跳转与操作实际吻合；字幕无音轨/失败情况能标记；视频资源无权访问时不能播放。

## 9. Phase-6：混合多跳检索

### 9.1 先验证原生检索，再开发编排

在 Dataset → Retrieval Testing 输入与真实资料相关的问题。设置相似度阈值 0.2、关键词权重 0.3（向量 0.7）、Top N 10，配置 Rerank；记录命中 Chunk。进入 Chat 创建测试助手，绑定隔离的测试数据集，选择 Xinference Chat 模型、引用开启；若版本提供 Agentic/Thinking 模式，比较普通与多轮模式。此处不把原生 Agentic 等同显式图遍历。

首轮在 config/app.yaml 采用 page_size=10、关键词权重 0.3、阈值 0.2、编译产物关闭。运行 README 的 retrieve 命令，对每道题记录命中块 ID、排名和原句。UI 与 CLI 对比前对齐全文权重、阈值、候选数、返回条数、Rerank 和文档范围。若界面启用了 Rerank，先单独记录该组。终端基线使用普通检索。

| 要测什么 | 操作 | 判定依据 |
|---|---|---|
| 关键词还是向量更适合中英资料 | 固定题目、版本和阈值，全文权重分别测 0.3、0.7 | 看中文“番茄留种”能否命中英文原句并排在前十；再试一个精确术语题 |
| 阈值和返回数 | 在上一轮更好的权重上先测试阈值 0.1、0.2、0.35，再单独改返回条数 | 同看漏召回和无关页；记录 Hit@5 和 Recall@10 |
| 历史对生成的影响 | 同一助手固定提示词和参数。A 在新会话直接问完整问题；B 先讨论留种，再问完全相同的问题 | 对照原文引用和答案。能复述旧答案仍需独立检查引用是否支持 |
| 编译和重排是否值得开启 | 在隔离库中一次只切换编译召回或 Rerank，固定题集和候选范围 | 记录正确证据的排名、耗时、令牌成本与每跳覆盖；最终引用回原文 |

截图的提示词要求考虑整个会话。删除这句话可改变回答策略，已有会话消息仍可能进入模型。测检索直接用知识库「检索测试」或 CLI，无需重开聊天；测界面完整问答时每个样本开新会话。需要自动化单轮对照可用 v1.0 的 POST /api/v1/chat/completions，提供测试助手 chat_id、store_history_messages=false、仅含本题 user 消息的 messages 数组，省略 session_id。助手的知识库、其他记忆源和工具也需在对照组保持一致。[v1.0 会话接口](https://github.com/infiniflow/ragflow/blob/v1.0.0/docs/references/http_api_reference.md)

关于“会话删不掉”，v1.0.0 后端实现了 DELETE /api/v1/chats/{chat_id}/sessions。前端单条菜单按当前页面的 isNew 标记选择本地临时删除或发送请求，批量操作按所选条目的 is_new 分流。后端收到空请求体或空 ids 时默认可以返回成功而不删除。仅凭截图不能确定当前实例的原因。可从已有失败请求检查是否发出 DELETE、请求体是否含目标 ids、响应业务码、刷新列表后条目是否仍在，区分临时会话、代理和权限问题。本次未删除现场会话。[前端菜单](https://github.com/infiniflow/ragflow/blob/v1.0.0/web/src/pages/next-chats/chat/conversation-dropdown.tsx) · [后端实现](https://github.com/infiniflow/ragflow/blob/v1.0.0/internal/service/chat_session.go)

### 9.2 Query Router 与 Planner

简单定义/事实走 fast；跨资料因果、比较、混栽推荐、病害鉴别走 deep；显式媒体搜索走媒体优先；均允许用户指定深度。先识别实体、同义词、作物/地区/生育期、所需证据和媒体偏好，不用 LLM 直接回答问题。历史会话只用于消歧，不作为知识证据。

Planner JSON 示例（关系名由真实 ontology 注入，不使用本文新造谓词）：

```json
{
  "mode": "deep",
  "entities": [{"name":"番茄"},{"name":"蚜虫"}],
  "constraints": {"region":null,"cultivation":null},
  "required_evidence": ["伴生植物适宜性","植物与天敌关系","天敌与蚜虫关系","适用条件"],
  "subqueries": ["番茄混栽伴生植物","候选伴生植物与有益昆虫"],
  "media_types": ["image","video"],
  "max_hops": 3
}
```

Prompt：仅生成检索计划；每个子查询对应证据需求；下一轮只能针对未覆盖问题，必须利用上一轮发现的新实体；不确定条件设 null；关系仅使用提供的真实本体；输出严格 JSON，服务端 Pydantic 校验。模型支持 JSON Schema 时优先使用接口约束，否则解析、校验、有限纠错，失败退回原问题检索。

### 9.3 实体链接及图遍历

精确名称 → 别名 → 学名 → 模糊匹配 → 语义候选 → LLM 消歧。不同菌株、种、属和同名异义概念不可自动合并。可选 `pg_trgm`，短中文词依然需要别名词典。`relation_semantics.yaml` 针对每个已有谓词定义 forward、reverse、symmetric、transitive、允许的连续跳数。反向查找不代表原关系反向成立；混栽适宜关系不自动传递。

生产建议使用应用层有界 BFS，而非不受控递归 SQL。每跳只返回有当前有效且用户授权的证据的关系；排除否定/不确定关系作为正向推导边，但保留为冲突证据。示例邻居查询（单租户、已审核关系；多用户需加 ACL；两个方向可分别查询）：

```sql
SELECT r.id,r.subject_id,r.object_id,r.predicate,r.qualifiers,
       re.chunk_id,re.evidence_quote
FROM relations r
JOIN relation_evidence re ON re.relation_id=r.id AND re.active
JOIN knowledge_chunks kc ON kc.id=re.chunk_id AND kc.active
JOIN document_versions dv ON dv.id=kc.version_id AND dv.active
WHERE r.subject_id=:entity_id AND r.active
  AND r.polarity='positive'
  AND r.review_status IN ('reviewed','auto_verified')
  AND r.predicate=ANY(:allowed_predicates)
ORDER BY r.id,re.id
LIMIT :candidate_limit;
```

上述 LIMIT 限制的是证据行；正式查询先筛选去重关系，再选每条边证据，按适用性和质量排序。BFS 每节点最多 10 条边、总扩展 100 节点、最多 3 跳；每条路径维护 visited 避免循环；每跳检查条件兼容性；设置 statement_timeout。反向查询使用 object_id，返回原始方向。对不可判定条件的路径仅作进一步文本检索候选，不直接推理成结论。

### 9.4 多路证据融合与迭代

多路包括原问题、子查询、图谱边对应 Chunk、以新实体发起的补充检索。RRF 按各路排名而非原始相似度融合，再用 Xinference Rerank 对问题与候选文本重排。保留关键不同证据类型覆盖，不能让大量重复段落挤掉必要的一跳。

```python
from collections import defaultdict

def rrf(rank_lists, k=60):
    score=defaultdict(float)
    for rows in rank_lists:
        seen=set()
        for rank, chunk in enumerate(rows,1):
            key=(chunk['dataset_id'],chunk['id'])
            if key not in seen:
                score[key]+=1/(k+rank); seen.add(key)
    return sorted(score,key=score.get,reverse=True)
```

业务统一候选 ID 应取 dataset/doc/chunk 映射后的永久 ID；上例假设响应有 dataset_id，适配器应补齐并验证。图谱候选、普通检索候选均需权限过滤。Reranker 的返回 index 映射回原列表，控制文本长度，避免截断重要证据。父块扩展以真实 parent_id 或原文位置为依据，限制最终上下文 Token。

核心执行伪代码（需实现对应模块，并非 SDK 方法）：

```python
async def query(question, user, mode='auto'):
    scope = await permissions.resolve(user)
    plan = await planner.create(question, mode, ontology)
    budget = Budget(rounds=3, queries=8, hops=3, seconds=60)
    evidence = await retrieve_authorized([question], scope, budget)
    while budget.can_continue():
        linked = await linker.resolve(plan, evidence)
        paths = await graph.walk(linked, scope, budget) if graph.ready else []
        evidence = merge(evidence, await graph.source_evidence(paths, scope))
        gaps = await evaluator.missing(question, plan, evidence)
        if plan.mode == 'fast' or not gaps: break
        queries = await planner.next_queries(gaps, evidence, budget)
        new = await retrieve_authorized(queries, scope, budget)
        if not has_new_evidence(evidence, new): break
        evidence = merge(evidence, new)
    selected = await rank_and_expand(evidence, question, scope)
    media = await media_retriever.find(question, selected, scope)
    draft = await composer.generate(question, selected, media)
    return await validator.check(draft, selected, media, scope)
```

Budget 使用 monotonic deadline，所有网络调用受剩余时间控制；去重查询、限制累计候选数，证据不足时输出 unresolved_questions。记录 query_run ID、阶段、查询字符串、边路径、证据 ID、延迟、降级原因和模型版本（不记录秘密或内部推理全文）。

### 9.5 媒体三路召回

1. 直接检索媒体描述、视频字幕。
2. 根据已选正文 Chunk 的明确图号、同父块、章节关联查图片/视频。
3. 根据图谱路径上的真实证据查相关媒体。

候选合并后按相关性、证据关联、作物适配、来源及清晰度排序，先硬过滤权限与失效版本，再去重。图片最多 4 张，视频最多 2 片段作为初始上限；不是必须展示数量。弱关联图片只作补充参考，不可当作结论证据。视频片段引用须携带时间范围和来源。

### 9.6 多跳可验证例子

用三份实际资料构造黄金样本：文档 A 支持 X→Y，文档 B 支持 Y→Z，文档 C 支持针对 Y 的措施 M；问题只提供 X 和 Z，要求找到中间概念 Y 和三份证据。测试确保任一资料单独不能回答全部问题，检查每跳引用及限制条件。混栽指南作为第一个单资料图文样本，但不假定它包含所有天敌关系。新增资料后才能验证真正跨文档多跳。

**通过条件**：普通问题不强制多跳；至少一个黄金跨资料问题能逐轮发现新实体并获得全部证据；图谱可用时逐边返回证据；图谱不可用时明确降级；达到最大预算时可返回部分证据。

## 10. Phase-7：图文视频回答与前端

### 10.1 结构化答案契约

LLM 只可选择候选证据与媒体临时编号，不生成真实 URL、文件路径或 Base64。业务程序生成最终 URL、时间范围及引用。

```json
{
  "answer_id":"example-only",
  "retrieval_mode":"hybrid_multi_hop",
  "status":"partial",
  "blocks":[
    {"type":"text","text":"此处为有证据支持的回答。","citations":["E1"]},
    {"type":"image","media_id":"I1","caption":"原文图注","citations":["E1"]},
    {"type":"video","media_id":"V1","caption":"操作演示","citations":["E2"]}
  ],
  "media":{
    "I1":{"url":"/api/v1/assets/IMAGE_UUID/content","asset_id":"IMAGE_UUID"},
    "V1":{"url":"/api/v1/assets/VIDEO_UUID/content","segment_id":"SEG_UUID","start_ms":120000,"end_ms":185000}
  },
  "citations":{
    "E1":{"document_id":"DOC_UUID","title":"实际文档标题","page_start":12},
    "E2":{"segment_id":"SEG_UUID","start_ms":120000,"end_ms":185000}
  },
  "unresolved_questions":["尚未核实的适用条件"]
}
```

以上全是契约示例，不是实际检索结果。引用页码应来自源位置，缺失显示章节或明确未知，不猜页码。

Answer Prompt：仅基于候选证据回答，逐项引用；区分事实、经验、推测、冲突；不将可达图路径自动当因果；保留农业限制条件；重要结论引用原文；媒体在对应段落后插入且只能选择候选编号；无相关媒体正常文字回答；证据不足明确说明。输出 Pydantic/JSON Schema 所定义的 heading/text/table/image/video/warning 内容块。

校验：编号存在且有权访问；每项事实有支持证据；媒体相关性与来源真实；视频时间范围合法；不让模型输出 HTML/任意链接直接执行。校验失败有限修复，仍失败则删除无效媒体或退回有证据的文本回答。

### 10.2 API 清单【开发】

| Method | 路径 | 职责 |
|---|---|---|
| POST | /api/v1/chat/query | 完整回答 JSON |
| POST | /api/v1/chat/stream | SSE 阶段事件及最终校验答案 |
| GET | /api/v1/assets/{id}/content | 授权资源读取，支持 Range |
| GET | /api/v1/video-segments/{id} | 片段起止、缩略图和视频 URL |
| POST | /api/v1/search/media | 媒体检索 |
| POST | /api/v1/search/graph | 受控图查询 |
| POST | /api/v1/documents/upload | 注册原件与解析任务 |
| POST | /api/v1/documents/{id}/sync | 同步已有资源 |
| POST | /api/v1/videos/upload | 视频入库任务 |
| GET | /api/v1/jobs/{id} | 任务状态 |
| GET | /health/live、/health/ready | 存活/就绪 |

本仓库的当前启动命令是 `uv run --locked eco-agri serve`。查看 API 提供 `/health/live`、`/docs`、版本清单、三层文件、图片清单和按图号读取图片的接口。上表其余团队服务接口为后续目标。

基础资源读取示例（依赖项由项目实现）：

```python
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
router=APIRouter(prefix='/api/v1')

@router.get('/assets/{asset_id}/content')
async def content(asset_id: UUID, user=Depends(get_current_user)):
    asset=await asset_service.get_authorized(asset_id,user)
    if not asset or asset.status!='ready': raise HTTPException(404)
    path=storage_factory.get(asset.storage_id).resolve(asset.storage_key)
    if not path.is_file(): raise HTTPException(404)
    return FileResponse(path, media_type=asset.mime_type,
        headers={'Cache-Control':'private, max-age=300','X-Content-Type-Options':'nosniff'})
```

上述片段不是独立可执行应用；禁止 SVG/HTML 等危险类型任意 inline，使用安全 MIME 白名单与下载策略；资源授权须由文档和用户权限推导，不能只验证 UUID 存在。Starlette FileResponse 的 Range 能力需固定版本并实测：

```bash
curl -sS -D - -o /dev/null -H 'Range: bytes=0-1023' \
 'http://127.0.0.1:8080/api/v1/assets/VIDEO_UUID/content'
```

带实际认证后期望 HTTP 206 和 Content-Range。浏览器 video 标签无法自由附加 Bearer header，采用同源 HttpOnly 安全会话 Cookie 或短期受控访问凭据。Cookie 模式写操作做 CSRF 防护。SSE 事件：query_started、retrieval_round、evidence_found、media_found、answer_complete、error、done；前端只展示已验证媒体，不暴露模型内部推理。取消请求时停止后续模型调用。

### 10.3 前端实施

第一版可用 Vue/React 或服务端模板 + JS，先完成问答页、引用面板、媒体资源页、任务管理页；图谱可视化后做。文字块安全渲染 Markdown，图片块加载业务 URL、图注、页码及点击原文；视频块显示标题、缩略图、片段起止与来源，支持跳转及完整播放。

```javascript
function loadSegment(video, url, startMs, endMs) {
  video.pause(); video.src = url;
  video.onloadedmetadata = () => { video.currentTime = startMs / 1000; };
  video.ontimeupdate = () => { if (video.currentTime >= endMs / 1000) video.pause(); };
  video.load();
}
```

用户点击播放（浏览器自动播放策略限制），提供取消片段边界/完整观看按钮。浏览器不支持的源编码可用 FFmpeg 转码成 MP4 H.264/AAC 播放副本，保留原件和时间轴映射，视频时长校验。前端测试无效媒体 ID、断网、过期登录、404、视频 seek、移动端尺寸。

**通过条件**：文字问题返回实际引用；至少一张相关原文图片与一个视频片段可展示；不存在的编号不会渲染；未授权资源拒绝读取；图谱/媒体不可用仍可返回文字并说明缺失。

## 11. Phase-8：生产化与迁移

### 11.1 任务与版本一致性

Worker 使用 PostgreSQL `FOR UPDATE SKIP LOCKED` 领取任务，设置 lease_until、续约、重试上限和 next_run_at；在事务内写业务变更和 outbox，外部调用不持有长数据库锁。Worker 崩溃后租约到期可恢复；写入 API 遇超时进入 reconcile，不盲目重试。任务幂等键包含文档版本、处理版本、任务类型。原生解析失败不重复创建外部文本 Chunk。

更新文档：新 SHA256 → 新版本 pending → 原生 Pipeline 解析 → 同步证据/媒体/图谱 → 测试通过 → 在 PG 切换 active → RAGFlow 禁用/移除旧索引。查询前后均检查 active 和权限；切换期间限定 document_ids，避免旧资料混入。图谱关系仅移除旧版本证据贡献，仍有有效证据则保留。删除资产先解除引用、标记 orphan，保留 30 天后二次核对并 dry-run；法律/隐私删除要求另行处理。

### 11.2 部署建议

RAGFlow、Xinference 和 MinerU 由维护者提供的 Docker 服务运行。未来的业务 API 和 Worker 分别使用只读/可写资源卷；PG 与模型服务限制在内部网络。Compose 的 env_file 引用根目录 .env，源卷位置和数据库连接通过其中的变量提供。业务查看器原型只绑定回环地址。上线多人服务前完成授权、媒体 Range、审计、备份及恢复测试。

### 11.3 容量与备份

示例容量（可按实际测量调整）：10,000 份文档×10 MiB≈97.7 GiB；每份 20 张×0.3 MiB≈58.6 GiB；600 个视频×400 MiB≈234.4 GiB；原始总量≈390.6 GiB，业务盘按 1.5 倍约 586 GiB 初估，另计转码、索引、模型、RAGFlow 副本、独立备份。至少保留足够磁盘空闲空间并设置告警，视频转码可能远超初估。

已交付的归档可按 README 运行 backup 和独立恢复演练。团队阶段另行建立 PostgreSQL 一致性备份、文件清单和 RAGFlow 卷快照；数据库连接由受控任务读取 .env 的 DATABASE_URL，备份目的地读取 ECOAGRI_BACKUP，凭据不得写入命令历史或备份清单。

备份需一致检查点或暂停写入，NAS 应有版本化快照，不把 rsync 镜像视为唯一备份。RAGFlow 原生 DB、索引、存储卷及配置独立备份。恢复到隔离环境后检查资源哈希、索引、引用、权限。制定 RPO/RTO（如初期 24h/4h，须由业务确认）。监控 429、任务队列、GPU/显存、磁盘、检索 p95、失败率、媒体 404、证据不足率、备份时间。

### 11.4 未来迁移对象存储

实现 S3Storage 的 put/open/get/exists/delete 与 Range/签名 URL 读取能力；先复制本地文件到对象存储同名 key，校验清单与 SHA256，暂停写入或增量同步，在 YAML 切换后端策略，endpoint、bucket 和凭据经 .env 注入；验证后保留本地回滚。若全量迁移且 key 不变，PG 的 Asset ID、Storage ID、Storage Key 不需要修改；图片链接、Chunk、图谱、Embedding 均保持。部分迁移可增加逻辑 Storage ID 并逐记录切换。RAGFlow 内部存储迁移是独立任务，不在此承诺范围。

## 12. 评测、分阶段上线与验收

### 12.1 阶段上线门槛

按首页里程碑逐项验收。只读现场审核证明配置与绑定；单跳需要实测原文命中；媒体要实际点击原图并播放片段；多跳须逐边核验；正式上线需完成权限、撤回、负载和恢复验证。出现回归时回切到已验收的资料、配置和索引版本。

建议 feature flags：native_retrieval、iterative_retrieval、graph_traversal、media_images、media_video、compiled_retrieval。默认先开 native_retrieval；其他各自独立上线，避免图谱故障导致全站问答不可用。

### 12.2 测试集设计

首个验证案例：《中英文混栽种植完整指南电纸书.pdf》（本轮未逐页读取该文件正文，题目需根据真实内容核实）。加农业病虫害、土壤生态、技术推广资料以及 2–3 个合法视频。先小样本再完整书籍。建立 100 道黄金题：事实 20、关系 20、双跳 15、三跳 15、条件比较 15、图文视频 15。每题标注真实证据 ID、关系、图片/片段、适用条件、不可回答项。用独立人工审核的证据作为真值，而非让同一 LLM 自评。

对照组：普通 hybrid；hybrid+compiled；原生 Agentic；自定义多轮文本；多轮+显式图谱；多轮+图谱+媒体。固定数据、Embedding、题目和最终上下文预算，记录准确率、证据覆盖、模型调用、p50/p95 及成本。512/1024 和父子分块另做对照，不因长度差异强制重解析。

### 12.3 量化验收（初始目标）

| 指标 | 目标 | 计算方法 |
|---|---:|---|
| 正文保留率 | ≥98% | 抽样原文单元正确保留比例 |
| 有价值图片提取率 | ≥95% | 应保留图片中实际保留比例 |
| 实体类型/关系方向准确率 | ≥90% | 人工审核至少 100 个实体/边，样本不足全审 |
| 图谱证据支持率 | ≥95% | 抽样边被原文及条件支持比例 |
| 无证据正向遍历 | 0 | 自动及人工检查 |
| Hit@5 | ≥85% | 至少一个有效证据进入前5的题目比例 |
| Recall@10 | ≥80% | 前10召回黄金证据数/全部黄金证据数 |
| MRR | ≥0.70 | 首个正确证据排名倒数的平均值 |
| 多跳成功率 | ≥75% | 所有必要跳及证据均获得的多跳题比例 |
| Citation precision | ≥95% | 支持对应陈述的引用/全部引用 |
| Answer accuracy | ≥85% | 人工按事实、条件、完整性评分 |
| Image precision@3 | ≥85% | 前3展示图的相关比例（仅需图题） |
| 视频片段相关率 | ≥85% | 展示片段实际含所需操作/事实 |
| 无效媒体、越权读取、重复索引 | 0 | 自动化及故障注入测试 |

评估对无答案题的拒答/不确定性能力，避免为提高召回而编造。未达到关键安全或权限门槛禁止上线；质量不足先调检索、同步、模型及证据处理，再考虑局部本体变更。性能目标依据硬件实测制定，不预先承诺吞吐。

### 12.4 最终验收清单

- [ ] 已登记测试库和绑定发布版本、算子配置、资料校验值和可回退的索引版本。
- [ ] Xinference 的 LLM、VLM、Embedding、Rerank、ASR 都通过实测，429 有处理方案。
- [ ] RAGFlow 图谱出口与证据完整性明确；不能导出时已启用正确降级。
- [ ] 正文、图片、表格、页码可追溯；Base64 不进入文本索引。
- [ ] 已有文档不重复索引；媒体补充记录独立维护。
- [ ] 本地资源哈希去重，存储键相对且永久，Asset API 有授权。
- [ ] 多跳查询能找到跨资料必要证据，逐边核验，停止条件有效。
- [ ] 图片真实且相关；视频可跳转正确时间；无媒体时正常文字回答。
- [ ] 旧版本停用、删除传播、断点恢复、备份恢复、权限和回滚测试通过。

## 13. 项目开发清单与参考资料

### 13.1 开发与验证入口

在 VS Code 选择 **EcoAgri: prepare → verify** 可在一次调试中验证转换和归档校验，终端依次显示版本 UUID 和 `OK`。已有版本可用 **EcoAgri: verify** 单独校验。[VS Code 调试步骤](README.md#在-vs-code-中调试转换和校验)

读取仓库约定和项目开发规范，使用 README 验证项目内已交付命令。每阶段记录可运行入口、依赖、正常结果、错误样例及验收状态。附带的 `ecoagri_configure.py` 为历史算子管理工具，可用 `uv run --locked python ecoagri_configure.py --help` 查看参数。它可能生成包含现场配置的本地文件。`RAGFLOW_AUTHORIZATION` 使用浏览器请求头的完整值，含换行等无效字符时会在请求前报错，凭据值不会出现在错误信息中。现场审核使用页面只读查看。测试副本修改时先导出并核对目标，正式发布另行执行。[仓库约定](AGENTS.md) · [项目开发规范](docs/development-standards.md) · [README](README.md)

### 13.2 当前优先事项

1. 用教学样本完成三层归档、恢复和限定文档检索。
2. 给一份真实小文档标注原页、图号和答案，使用 README 的转换和发布命令核对清洗稿映射、检索结果和 RAGFlow 聊天出图。
3. 使用现场审核里的对照组完成图表窗口、子块、跨语言和编译对照。
4. 再交付视频片段、两阶段查询、受控图关系和团队授权。

### 13.3 参考资料（核对于 2026-12-08）

- [R1] RAGFlow HTTP API：https://ragflow.io/docs/http_api_reference — Add/List Chunk、image_base64、Retrieval 权重、编译 scope、use_kg 限制。
- [R2] RAGFlow 1.0 Pipeline：https://ragflow.io/docs/v1.0.0/create_ingestion_pipeline
- [R3] RAGFlow 1.0 Knowledge Compilation：https://ragflow.io/docs/v1.0.0/knowledge_compilation/overview
- [R4] Pipeline 组件配置：https://ragflow.io/docs/v1.0.0/configure_parser_component ；https://ragflow.io/docs/v1.0.0/configure_chunker_component ；https://ragflow.io/docs/v1.0.0/configure_indexer_component
- [R5] Dataset 配置：https://ragflow.io/docs/v1.0.0/dataset_configuration
- [R6] 模型配置：https://ragflow.io/docs/v1.0.0/llm_api_key_setup
- [R7] RAGFlow FAQ：https://ragflow.io/docs/v1.0.0/faq
- [X1] Xinference 使用：https://inference.readthedocs.io/en/latest/getting_started/using_xinference.html
- [X2] Xinference 模型启动及客户端：https://inference.readthedocs.io/en/stable/user_guide/launch.html ；https://inference.readthedocs.io/en/stable/user_guide/client_api.html
- [X3] Xinference ASR：https://inference.readthedocs.io/en/stable/models/model_abilities/audio.html
- [X4] Xinference Embedding：https://inference.readthedocs.io/en/stable/models/model_abilities/embed.html
- [M1] MinerU V1 SDK：https://opendatalab.github.io/MinerU/usage/sdk_api/ ；同步接口：https://opendatalab.github.io/MinerU/zh/usage/file_parse/
- [M2] MinerU 输出：https://opendatalab.github.io/MinerU/zh/reference/output_files/

### 13.4 实施限制与待确认事项

本次已在用户界面核实管道、算子、知识库绑定、文件列表与 Graph 视图，另已读取 MinerU 的 OpenAPI。镜像 digest、真实解析响应、Xinference 已认证模型清单、源文档逐页对照和图谱完整导出仍待独立测试。现场细节及查验范围见审核记录。当前开发骨架是本地单用户验证入口，团队试点需先实现授权和资料撤回。
