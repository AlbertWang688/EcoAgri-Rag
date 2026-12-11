# 生态农业智能知识库：混合多跳检索与图文视频问答实施 SOP

**修订日期：2026-12-10**

> **当前交付状态说明**
> 本仓库目前已经实现：MinerU 4.x 文档转换、视觉模型图注生成、三层资料版本归档与去重、RAGFlow 正文分片与原生图片分片发布、单文档检索 CLI，以及支持按版本和图号预览归档图片的本地只读 API。
> 下文后续 Phase 中出现的 SQL 建表语句、视频处理脚本、多跳问答编排伪代码、团队服务 API 清单与部署方案，均属于**后续阶段的开发设计参考**，可执行命令以 [README.md](README.md) 和 `eco-agri --help` 为准。
>
> **相关文档**：[运行与验收指南](README.md) · [现场管道与算子审核](docs/ragflow-review.md) · [仓库开发约定](AGENTS.md)

---

## 新手第一次验证（从零跑通）

建议先在开发机项目根目录跑通 [README.md](README.md) 中的离线归档样例，再按以下步骤在浏览器和终端完成一次真实检索验证。下列操作仅限维护者在自己的**测试知识库**范围内执行，切勿直接修改正式库；现场两份 PDF 的绑定版本和配置快照见 [现场审核报告](docs/ragflow-review.md)。

1. **检查服务连接**
   RAGFlow v1.0、Xinference 和 MinerU v4.3 均由 Docker 提供。在项目根目录的私有 `.env` 中填入对应服务根地址（`RAGFLOW_URL`、`XINFERENCE_URL`、`MINERU_URL`）。如需执行检索，在 RAGFlow「个人设置 → API Key」中生成具备测试库读取权限的 Key，填入 `RAGFLOW_API_KEY`。共享运行参数维护在 [config/app.yaml](config/app.yaml)。若在容器内调用，请先核实容器到各服务的网络连通性。
2. **理解 RAGFlow 中的三个核心概念**
   - **知识库（Dataset）**：存放文档原稿与建好的索引。
   - **数据管道（智能体 → 数据管道）**：定义文档如何解析、切分、编译并写入索引。
   - **编译算子（智能体 → 编译算子）**：定义从文本分块中抽取哪些实体、关系和知识结构。
   - **常见踩坑提示**：画布里的「保存草稿」、数据管道的「发布」，以及知识库里的「配置 → 解析方式」是**三个独立动作**。发布管道新版本后，仍需在知识库配置中选中该版本，再对测试文档执行解析。
3. **建立可控的教学测试样本**
   在 RAGFlow 点击「知识库 → 创建知识库」，命名为 `eco-agri-staging` 并绑定可用的 Embedding 模型。解析方式先选用内置 General，或仅包含 `Parser → Token Chunker → Indexer` 的已发布测试管道。只上传 `examples/first-document/published.md` 并点击解析；待状态变为成功且分块数大于 0 后，点开文档确认分块正文包含“A-07”。原件与转换原稿由本地业务归档保存查看。
4. **先测检索，再测生成**
   - 进入该测试库的「检索测试」，输入：`示范园北区观察点的坐标是什么？`。**通过标准**：召回结果包含带有“A-07”的原句。
   - 再新建一个测试聊天助手，绑定该测试库并开启引用功能。新开会话问同一问题，点击引用核对原文；再换问`该点的海拔是多少？`作为无答案题，确认模型不会编造。测试时只以文件和原文引用为准，不把历史聊天当作证据。
5. **用 CLI 复现同一次检索**
   从知识库/文档详情页（或通过下文第 3 节的只读 API）取得知识库 ID 和文档 ID，填入 `.env` 的 `RAGFLOW_DATASET_ID` 和 `RAGFLOW_DOCUMENT_ID`，然后运行：
   ```bash
   uv run --locked eco-agri retrieve '示范园北区观察点的坐标是什么？'
   ```
   - **预期结果**：输出包含原句的 JSON 分块数组。
   - **排错要点**：返回 `[]` 表示当前阈值下未命中；HTTP 401/403 查 Key 与权限；业务码错误查库/文档绑定及模型状态；连接失败查网络；命中错误页则先核对源文档位置与分块内容。
6. **用真实 PDF 做小样本验证**
   选取 3–10 页包含图片、双语段落或跨页表格的已授权资料，由维护者提前标注 1 个标准答案、1 个原页码和 1 个图号。先用 `prepare` 核对转换稿与清洗稿的质量，再发布和检索。如需对比知识图谱效果，请使用**独立测试库或独立版本**，并记录管道发布版本与样本校验值。初次验证无需导入整本书或启动全部模型。

---

### 分阶段实施路线图

| 里程碑 | 状态 | 用户能做什么 | 开发与验收门槛 |
|---|---|---|---|
| **本地原型** | 已交付 | 转换并归档文档，下载原件，在线查看两版 Markdown 和图片 | 跑通 README 的归档、校验、备份与恢复演练，并用带图资料核对图号和原页 |
| **单跳试点** | 进行中 | 人工审核后发布到 RAGFlow，在同一文档内检索图文 | 在测试库完成 MinerU、视觉模型与 RAGFlow 联调；开放团队使用前须补齐资料权限和段落定位映射 |
| **媒体试点** | 待开发 | 预览归档原图、查看聊天引用图、跳转到对应视频操作时间点 | 按第 7 节验收图片召回与引用；视频字幕、时间戳、授权与 ASR 按第 8 节另行交付 |
| **多资料问答** | 待开发 | 按品种、地区、生育期等条件跨文档补查，逐跳给出原文证据 | 先固定两阶段文本检索基线，再对比可选编译产物与图谱；前一跳对象不明确时主动追问 |
| **团队使用** | 待开发 | 按用户身份查资料、换版、撤回和审计 | 完成 ACL、PostgreSQL 迁移、失败对账、恢复和租户/权限隔离测试，并达到第 12 节评测门槛 |

---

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

---

## 1. 目标、范围与最终决策

### 一期核心体验

用户用文字提问，系统跨资料检索并核验事实，最终输出**带原文引用的文字回答、相关的原始图片，以及可跳转到具体时间点的教学视频**。

- **典型问题示例**：“某种植物是否适合与番茄混栽？相关资料是否支持它通过吸引天敌改善虫害管理？有哪些实际操作图片和视频？”
- **核心原则**：系统必须分步查证「混栽关系 → 天敌关联 → 害虫控制证据 → 适用条件」，**绝不能把三条独立的相关关系直接拼凑推断为“田间防治有效”**。

### 一期明确不做

以下能力不在一期范围内，后续按实际需求再行扩展：以图搜图、实时视频流问答、自动病害确诊、自动农药处方、独立视觉向量库、Neo4j 独立图库、额外对象存储集群、Kubernetes 编排。

### 1.1 三层资料处理与发布规范

当前本地 CLI 会为每次归档生成唯一的版本 UUID：用 `prepare` 调用 MinerU 产出转换原稿和发布候选稿，用 `review` 保存人工修订后的新版本，用 `publish` 将审核通过的版本发布到测试库。业务资料 ID、统一权限体系和细粒度段落定位将在团队阶段补齐。

| 资料层 | 保存内容与核对方式 | 在发布与问答中的作用 |
|---|---|---|
| **原件（original）** | 原始 PDF、Word 或 MD 文件，记录来源、授权与 SHA-256，支持下载。若 Word 转成 PDF，另存带版本的查看副本 | 作为最终权威来源，供引用锚定到可核对的原页或章节 |
| **转换原稿（converted）** | MinerU 原始输出 Markdown、结构化 JSON 及提取图片；人工逐页抽查图表、单位与双语次序 | 用于复现转换过程、核对图片位置；手工归档亦支持直接传入三份主文件 |
| **清洗发布稿（published）** | 在转换原稿基础上补充图注与相对链接，经人工审核正文、图注、数值及限定条件；每次修改通过 `review` 生成新版本 | 审核通过的 Markdown 写入 RAGFlow 正文索引；图片可通过版本 UUID、图号和原页精确定位 |

**归档与备份红线**：
- 每次备份都须覆盖三层主文件、清单登记的附件及证据映射（团队阶段还须包含权限记录）。
- 所有输入文件（原件、转换稿、发布稿、附件、审核稿）必须为常规文件，传入 `.env` 或符号链接会被直接拒绝。
- 本地备份会自动跳过清单外文件，遇到登记路径为符号链接时立即报错。
- 恢复演练必须重算哈希、重建索引，并用同一道测试题核对原页；PDF 原生解析管道仅作为隔离对照库使用，**每份资料的每个业务版本只允许有一个正文索引写入方**。

### 1.2 生态农业知识范围与安全边界

- **资料元数据分类**（用于文档归类与过滤，不强制修改现有知识图谱本体）：作物及品种、土壤及根际微生物、营养、水分、病虫害与天敌、混栽/间作/轮作、覆盖/堆肥/绿肥、设施设备、气候与地区、标准法规。
- **来源登记字段**：标题、作者、发布机构、日期、地区、试验条件、授权状态、文档版本。优先级遵循「政府/科研/专业教材 > 田间经验 > 营销材料」，经验与营销材料须单独标注。
- **领域严谨性红线**：
  - 禁止把实验室试验结果直接泛化为田间结论；
  - 禁止把外观症状等同于病害确诊；
  - 农药及投入品的合规性与剂量必须核验当地现行法规和产品标签；
  - 图片仅作为可观察特征或操作演示，不作为独立确诊依据。

---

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

> **说明**：Vision enhancement 位于 RAGFlow 的 Parser 组件内；原生 PDF 对照库的画布结构为 `Begin → Parser → TokenChunker → Compiler → Indexer`（可按需增加 Transformer）。RAGFlow 自身依赖的内部组件（如 MinIO）不会因为业务侧采用本地磁盘归档而移除。

### 2.1 数据所有权划分

明确每类数据的“权威来源（Source of Truth）”和“可重建副本”，避免多头写入造成脏数据：

| 数据类别 | 权威来源 | 可重建副本 |
|---|---|---|
| 原件、转换稿、清洗发布稿 | 业务版本归档及独立备份 | RAGFlow 中用于索引的发布稿副本 |
| 文档正文 Chunk | RAGFlow 原生 Pipeline | PostgreSQL 同步快照 |
| 独立媒体描述 Chunk | 业务数据库 | RAGFlow 媒体数据集 |
| 知识图谱关系 | 经原文验证的领域关系及版本 | RAGFlow Graph Artifact 可作发现线索，PostgreSQL 记录验证结果 |
| 业务权限、版本、关联映射 | PostgreSQL | 独立维护，不依赖 RAGFlow 内部表 |
| 向量与全文索引 | RAGFlow | 可由源文档与处理配置随时重建 |

### 2.2 产品分工与外部编排扩展条件

RAGFlow 1.0 定位为面向 Agent 的数据基础设施，通过 API 提供高质量上下文，同时内置了 Agentic Chat。在本项目中，**RAGFlow 负责文档索引、混合检索与可选知识编译；业务 API 负责权限控制、原文定位、媒体管理与逐跳证据核验**。新手可先用 RAGFlow 自带界面验证入库和单跳检索，未来即使更换上层编排工具，也能继续复用同一套索引。[RAGFlow 1.0 官方说明](https://ragflow.io/blog/announcing-ragflow-1.0-beyond-rag-toward-an-agent-native-database) · [v1.0.0 发布说明](https://github.com/infiniflow/ragflow/releases/tag/v1.0.0)

| 可选编排组件 | 引入前提 | 在本项目中的接入方式 |
|---|---|---|
| **Dify** | 需要业务人员通过可视化界面调整拆题、提示词和对话流 | 通过 HTTP 节点调用带权限控制的业务检索 API，返回带稳定证据 ID 的结果。若直连外部知识库，须先用同一文档和问题对齐两端排序、过滤和引用字段（社区曾报告排序配置差异，须在本版本实测确认，见 [Issue #15149](https://github.com/infiniflow/ragflow/issues/15149)） |
| **LlamaIndex** | 多源路由或查询融合需求超出两阶段检索，且测试集能证明效果提升 | 用 Query Engine 封装现有检索客户端，保留每条结果的原文与媒体定位，试点前后对比逐跳覆盖率与延迟。[文档](https://developers.llamaindex.ai/python/framework/module_guides/querying/) |
| **LangChain / LangGraph** | 需要编写复杂多工具流程、带状态重试、人工审核节点或中断恢复 | 将现有检索客户端注册为 Tool。**单次查询只能选定一个编排执行方**，避免 Dify 和代码编排重复触发检索。[文档](https://docs.langchain.com/oss/python/langchain/retrieval) |

> **跨领域复用**：若将本套架构迁移到其他领域，资料版本、证据、媒体与评测框架均可直接复用，只需单独维护领域词表、编译算子和黄金测试集（例如生态农业记录品种、地区、生育期；机械电子记录型号与手册版本；医疗领域则须单独设计授权、指南版本与专业审核流程）。

---

## 3. Phase-0：现有环境和接口调查

> **阶段状态**：现场验证 · **阶段目标**：在不改动正式知识库的前提下，摸清现有服务的真实 API 契约，并确认配置有可恢复备份。

### 3.1 清点 Docker 服务

服务地址和凭据统一写在本地 `.env`（键名见 [.env.example](.env.example)）。在部署主机执行只读检查，记录容器镜像 `tag/digest`、业务模型 UID、知识库绑定的管道发布日期及审核日期。切勿在宿主机另装一套模型环境，以免运行时不一致。

```bash
docker ps --format 'table {{.Names}}	{{.Image}}	{{.Ports}}'
```

### 3.2 只读 API 连通性验证

以下命令需要 `bash`、`curl` 和 `jq`（适用于内容由本人维护且符合 shell 引用规则的 `.env`）。切勿将完整环境变量、Authorization 请求头或资料原文日志贴到工单中。

```bash
set -a
. ./.env
set +a
curl -fsS "$MINERU_URL/openapi.json" | jq '.paths | keys'
curl -fsS "$XINFERENCE_URL/v1/models" -H "Authorization: Bearer $XINFERENCE_API_KEY" | jq '.data[]?.id'
curl -fsS "$RAGFLOW_URL/api/v1/datasets?page=1&page_size=30" -H "Authorization: Bearer $RAGFLOW_API_KEY" | jq '{code,items:[.data[]? | {id,name}]}'
curl -fsS "$RAGFLOW_URL/api/v1/datasets/$RAGFLOW_DATASET_ID/documents?page=1&page_size=30" -H "Authorization: Bearer $RAGFLOW_API_KEY" | jq '{code,docs:[.data.docs[]? | {id,name}]}'
```

- **预期结果**：
  - MinerU OpenAPI 的 `paths` 包含 `/v1/tasks`；
  - Xinference 无凭据时返回 HTTP 401，携带独立 Key 后返回已登记的模型 UID 列表；
  - RAGFlow 列表接口返回 `code: 0`。
- 选定测试库和文档 ID 写入 `.env`（列表有多页时继续翻页），并将真实文件、模板和教学样本的来源分别登记。

### 3.3 图谱与图片接口核查

1. 在 RAGFlow 打开 `Dataset → Artifacts → Graph`，分别查看文档级和数据集级编译产物。
2. 打开 Chrome 开发者工具（macOS：`Command+Option+I`）→ `Network` → `Fetch/XHR` → 刷新页面，记录图谱请求的 method、path、分页参数、响应字段和认证方式。
3. 打开图片 Chunk，切换到 `Network → Img`，记录图片的实际请求路径。
4. 在服务端使用受支持的正式认证方式重放上述请求，**禁止把浏览器 Cookie 写死到生产代码中**。
5. 核对图谱接口返回的是完整图谱还是仅限前端展示的截断结果，以及是否包含节点/边 ID、关系类型、方向、文档 ID、Chunk ID 和来源证据（lineage）。
6. **集成原则**：优先采用公开 API 或正式导出接口；若只有内部接口可用，必须封装版本适配器、锁定镜像版本并补齐契约测试。**禁止直接读写 RAGFlow 内部数据库作为默认集成方式。**

将上述核查结果以脱敏形式追加到 [现场审核报告](docs/ragflow-review.md)（包含版本、请求样例、脱敏响应、错误码、分页、授权、稳定性与降级方案）。若无法获得真实的原文证据映射，图谱结果只能作为候选线索，不得当作已核实的知识关系。

**Phase-0 通过条件**：现有配置已备份；各服务模型与接口可达；至少能正常读取一个分块；明确图片与图谱接口是否可用。

---

## 4. Phase-1：Xinference 模型服务

> **阶段状态**：现场验证

### 4.1 模型角色与选型要求

| 角色 | 候选模型 | 验证要点 |
|---|---|---|
| **Embedding** | 现有 BGE-M3 | 必须保持同一权重、预处理、维度与向量空间，现场实测并记录维度 |
| **Rerank** | `bge-reranker-v2-m3` | 验证中英文农业术语的重排准确度 |
| **Extraction LLM** | Xinference 注册表中的 Qwen 指令模型等 | 验证 JSON 结构化输出、长文本抽取与证据忠实度 |
| **Chat / Planner LLM** | 同一或不同指令模型 | 验证问题拆解与结构化答案生成 |
| **VLM** | 注册表支持的 Qwen-VL 等 | 验证图像理解、OCR 与客观描述 |
| **ASR** | `whisper-large-v3` 等 | 验证中文语音转录及片段级时间戳 |

> **硬件与并发提示**：不预设未经实测的模型尺寸和量化格式。优先复用已有 Xinference 实例，根据实际显存决定模型常驻共存还是分批启停，必要时扩展独立 GPU Worker。Extraction 与 Chat 可共用同一模型 UID，但须严格控制任务并发。

### 4.2 验证已部署模型服务

通过 3.2 节的已认证模型列表和 Xinference 界面的 `Running Models` 核对实际模型 UID 与类型。先验证 Embedding 和 Chat，到对应里程碑再依次验证 Rerank、Vision 和中文 ASR。注意分别记录 RAGFlow 中的模型登记 ID 和 Xinference 实际 UID。

测试 Embedding 维度：

```bash
read -r -p '已登记的 Embedding UID: ' MODEL_UID
jq -n --arg model "$MODEL_UID" '{model:$model,input:["示范园北区观察点"]}' |
  curl -fsS "$XINFERENCE_URL/v1/embeddings" -H "Authorization: Bearer $XINFERENCE_API_KEY" \
    -H 'Content-Type: application/json' --data-binary @- | jq '{count:(.data|length),dimension:(.data[0].embedding|length)}'
```

- **预期结果**：`count` 为 `1`，`dimension` 为正整数。
- 将模型名、权重版本和向量维度一并登记；若后续更换向量空间，必须在独立的 staging 测试库重建索引。

### 4.3 排查曾出现的 Embedding HTTP 429

历史日志曾记录 6749 个分块进入 Compiler、抽取 87 个实体和 65 条关系后触发 Embedding 429。切忌仅凭该日志武断归因，更不能直接取消 `request_limits` 作为默认修法。

1. **逐档压测定位吞吐上限**：按「单请求 → 小批量（1 / 4 / 8 条）→ 并发 1 / 2 / 4」顺序测试，记录 p95 延迟、成功率、显存占用和 429 响应的 `detail` 信息。
2. **控制并发来源**：先单任务跑一份文档；外部业务客户端默认并发 1，遇限流采用指数退避并尊重 `Retry-After`；注意 RAGFlow 内部 Compiler 的并发需单独控制（外部信号量管不到它），且排队请求也可能计入 Xinference 的 `request_limits` [X2]。
3. **排障注意事项**：若 429 持续出现，依次排查并发限流、推理引擎队列积压与 GPU 资源冲突，避免反复重启容器导致缓存与任务丢失。先用小文档验证通过，大型书籍按章节拆分入库（保留原书页码映射与父文档 ID）。写入型 RAGFlow 请求若发生超时，必须先查询远端结果，禁止盲目自动重试。

**Phase-1 通过条件**：当前里程碑所需模型均独立可用，小文档解析期间无不可恢复的 429 错误，已登记各模型 UID 和版本。

---

## 5. Phase-2：RAGFlow 原生图文与知识编译

> **阶段状态**：现场验证 + 已实现 MinerU 4.3 与 RAGFlow 对接

### 5.1 核心概念速览

- **Dataset（知识库）**：文档与索引的集合。
- **Ingestion Pipeline（数据管道）**：文档入库加工流水线，依次经过 **Parser**（结构解析）→ **Chunker**（分块）→ **Compiler**（调用 **Compilation Operator** 编译抽取知识）→ **Indexer**（构建全文与向量索引）。
- **Artifacts**：展示知识编译生成的产物（如 Wiki / Graph）。
- **Retrieval Testing / Chat / Agent**：查询验证与对话应用。请牢记：**入库管道与查询流程是两条独立链路** [R2][R3]。

### 5.2 配置 Model Providers【RAGFlow 原生】

在 RAGFlow 右上角「个人设置 → Model providers」中选择 Xinference（或该版本支持的 OpenAI-compatible 供应商），分别登记 Embedding、Chat、Vision 和 Rerank，模型名称填写实际 UID：

- 不同供应商的地址框可能要求填根地址或 `/v1` 地址，请以界面提示和容器实际连通测试为准，避免重复拼接 `/v1`。
- 设置默认 Chat 模型，并在测试管道中核对是否显式指定了其他模型，按数据授权决定是否替换。
- 若 Embedding 仍指向同一 BGE-M3 实例，无需重建索引；若更换模型权重或向量空间，必须在 staging 重建并重新评测（即使维度相同也不可混用）。

### 5.3 现场 MinerU 4.3 异步接口【已在 `prepare` 中实现】

现场部署的 MinerU 软件版本为 4.3（由维护者提供），其 OpenAPI 的 `info.version` 为 `1.0.0`（代表 HTTP 契约版本），公开 `/v1/tasks` 异步任务接口（未暴露旧版 `/file_parse` 或 `/v1/file_parse`）。可在浏览器打开 `$MINERU_URL/docs` 查看实时字段定义。

完整的异步调用流程如下（均已封装在项目 `eco-agri prepare` 命令中）：

1. **创建任务**：`POST /v1/tasks`，JSON 请求体在 `files` 数组中传入 `file_name`（可附带 `bytes` 和 `sha256sum`），`output_formats` 设为 `["default"]`；接口受理后返回 HTTP 202、`task_id` 和文件条目。
2. **上传原件并轮询**：从创建响应或后续 `GET /v1/tasks/{task_id}` 中获取 `files[].upload` 里的上传地址和请求头，通过 `PUT` 上传原件二进制，随后轮询同一 `task_id` 并妥善处理 `failed`、`canceled` 和超时。
3. **下载结果与断点续跑**：文件状态变为 `completed` 后，按 `files[].result_url` 下载结果 ZIP 并核对原页。项目的 `prepare` 会按「原件 + 转换配置」缓存已知任务 ID、结果 ZIP 和已生成的图片说明，中断后可直接续跑；同源请求自动附带 `MINERU_API_KEY`，跨源上传/下载则遵循 MinerU 返回的参数。
4. **查询超时自动重试**：在解析总等待预算内，若轮询 `GET` 遇到连接超时或读取超时，`prepare` 默认补查 2 次（由 `ingestion.mineru_task_query_retries` 控制，范围 0–5），超限退出时保留本地任务检查点，服务恢复后重跑原命令即可续查（详见 [README 完整业务流程](README.md#二完整业务流程转换审核与发布到-ragflow)）。
5. **原生 PDF 对照库注意事项**：若在 RAGFlow 原生 PDF 对照库中使用 MinerU V1，请保持**公式**和**表格**开关处于开启状态（本地 RAGFlow v1.0.0 的 V1 适配器在关闭这两项时会提前报错，见 [mineru_v1.go](https://github.com/infiniflow/ragflow/blob/v1.0.0/internal/entity/models/mineru_v1.go)）。另外，本地 V1 适配器发送的是 `ocr_mode`、`tier` 等参数而非旧版语言参数，OCR 效果须以真实 PDF 联调输出为准。

### 5.4 测试库与 Pipeline 对照配置

1. **建立纯 Markdown 检索基线**：为清洗发布稿建立普通检索基线，固定 Embedding、测试题与资料版本；原生 PDF 解析和图谱实验一律放在独立测试库中，避免同一份正文被重复召回。
2. **对照调整管道参数**：现场配置已记录在 [现场审核报告](docs/ragflow-review.md)。在「智能体 → 数据管道」基于测试副本核对 Parser、Chunker、Compiler 和 Indexer 参数，用小样本对照决定是否启用 Compiler。
3. **区分 PDF 对照与 Markdown 业务库**：PDF 对照库重点抽检 MinerU 的表格、多栏、原图与中英术语；Markdown 业务库沿用上游 `prepare` 保存的图文映射，视觉增强开关单独做对照测试。
4. **单变量调整 Chunker**：以现场的 `1024 / 10% 重叠 / 图表窗口 16` 为基线，依次单变量测试 `512`、图表上下文 `128` 以及子块开关，记录每道题的排名与分块总数。
5. **确认 Indexer 与数据授权**：Indexer 对 Processed text 启用全文 + 向量索引；测试开启/关闭编译前，务必确认资料有权发送给所选模型供应商。
6. **发布、绑定并验收**：发布测试管道版本 → 在测试库「配置 → 解析方式」显式选中该版本 → 在「文件列表」触发解析 → 检查版本、块数和日志 → 在「检索测试」核对原句与图号。

### 5.5 Vision Prompt（用于 Parser 视觉分析）

```text
你是生态农业文档视觉分析助手。识别图片类型、作物及可辨识部位、生育阶段、可见病斑/虫体/根系特征、土壤与设施、操作流程、图表指标与单位、学名、图例和重要文字。区分直接观察、原文说明和可能解释。保留必要中英文术语，不凭外观确诊病害或猜测品种、剂量、试验数据。无法辨认则注明。输出适合检索的主题、客观描述、关键文字、条件、关键词及不确定项；不要输出图片 URL 或 Base64。
```

### 5.6 编译算子是否需要修改的判定准则

在「智能体 → 编译算子 → EcoAgriculture-Graph-v1」逐项核对全局规则、实体/关系定义和重分片配置：

- 先用现有实体和关系类型做对照，仅在出现系统性的术语歧义、语义重复或逐边原文支持率不足时再调整本体。
- 保留原始类型拼写；图片和视频通过业务资产及出现位置关联，**不需要为了媒体支持去改动图谱本体**。
- 当图谱或图片来源临时不可用时，保持文字检索基线运行，并在结果中明确标出证据缺口。

---

## 6. Phase-3：业务数据库与资源管理

> **阶段状态**：本地归档与去重已实现 / PostgreSQL 业务库待开发

### 6.1 当前实现与配置规范

在仓库根目录执行 `uv sync --locked` 即可安装依赖（详见 [README.md](README.md)）。当前 `src/eco_agri/` 已实现以下模块，并由 `tests/` 使用临时目录进行自动化测试：

- `archive.py`、`media.py`：三层文件版本归档、SHA-256 校验、图片去重与备份恢复；
- `ingestion.py`、`ingestion_http.py`、`ragflow_publish.py`：MinerU 转换、图注生成、审核换版与 RAGFlow 图文发布；
- `retrieval.py`、`cli.py`、`api.py`、`settings.py`：单文档检索、CLI 入口、本地只读查看 API 与配置校验。

**配置边界**：真实凭据、服务地址、实例 ID、`DATABASE_URL`、`ECOAGRI_ARCHIVE`、`ECOAGRI_BACKUP` 统一存放在根目录 `.env`（权限 `0600`，Git 忽略）；可共享的阈值与监听设置维护在 `config/app.yaml`，由 `settings.py` 强校验。后续接入 Dify、PostgreSQL 或对象存储时沿用同一规范。

**后续团队阶段开发次序**：资料与证据表迁移 → 文档/媒体异步任务 → 限权检索 → 结构化问答 → 浏览器预览 → 备份恢复演练。设计持久层时须纳入三层归档角色、清洗版本、图片出现位置和段落映射；即使两份资料底层原件相同，访问权限仍须按资料版本独立判定。

### 6.2 数据库初始化参考（PostgreSQL DDL）【后续开发参考】

以下 DDL 为**单租户 MVP** 的完整建表依赖顺序参考。正式工程须通过 Alembic 管理迁移，由应用层生成 UUID，并在事务内校验所有外键。**开放多租户服务前，必须补齐 `tenant_id`、复合外键、ACL/RLS 和隔离测试，禁止直接将单租户表结构暴露为多租户服务。**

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

> **业务约束要点**：应用层须保证 `parent_id`/`child` 属于同一文档版本、视频 `end_ms` 不超过实际时长、所有引用与版本严格匹配；原文、图谱镜像和媒体描述分别版本化；不要用实体名称作为唯一主键，以防同名异义实体冲突。

### 6.3 本地磁盘存储抽象与去重设计

**逻辑键约定**：`storage_key` 必须是相对路径（例如 `images/ab/cd/<sha256>.png`），绝不存绝对路径或 URL；`storage_id` 默认 `primary`，物理根目录只在配置中出现。按内容哈希实现二进制精确去重，同一图片在不同文档中的出现位置由 `document_assets` 独立记录。未来迁移到 S3 等对象存储时可直接复用相同的 key。

小文件原子写入参考实现：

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

- **大文件与一致性说明**：视频等大文件须流式计算 SHA-256 并流式写入临时文件，不得整文件读入内存。正式环境禁止外部进程向资源目录写入以防范 symlink race；内容寻址文件一经写入不可变，冲突时先核对哈希；数据库与文件系统无共享事务，通过 `pending/ready` 状态、outbox、对账和清理任务维持最终一致。
- **当前本地归档的落地方式（已实现）**：保留相对的 `images/` 链接和 `figures.json`。本地查看器按版本 UUID 和图号解析相对资源键并校验 SHA-256；同一归档根目录内相同图片共用 `.objects/sha256/` 下的只读文件，各版本以硬链接保留相对路径（不支持硬链接时存独立副本）。重复引用的每一处都有独立图号、图注与转换原稿行号；修订图注通过 `review` 生成新版本；执行 `backup` 时会复制独立文件，方便离线恢复。
- **未来迁移对象存储**：将相对键直接映射到私有桶对象键，由授权接口读取字节或签发短期签名地址；Markdown 继续保留相对引用，确保离线导出仍可还原完整目录。

**Phase-3 通过条件**：迁移脚本可从空库顺利执行；相同图片注册两次只占一份二进制空间，但不同文档保留各自引用；路径穿越攻击被拒绝；数据库与文件均可完整备份和恢复。

---

## 7. Phase-4：文档图片与图谱同步

> **阶段状态**：图文发布已实现 / 批量同步与图谱遍历待开发

### 7.1 文档导入与发布流程

- **当前已实现的 CLI 链路**：`prepare` → 人工审核或 `review` → `publish` → `retrieve --revision`。原件由 MinerU 解析；发布稿上传 RAGFlow 后，由绑定管道或内置分片完成正文索引，随后通过分片 API 绑定审核过的图注与图片。原始 PDF 可在独立对照库验证原生解析。
- **幂等发布与一致性校验**：
  - 使用同一 UUID 重跑 `publish` 时，会先在目标库查找同名文档并下载校验 SHA-256，一致后仅补齐缺失图片分片；确认正文解析完成、至少存在一个启用的正文分片且全部预期图片分片均已启用并带有 `image_id` 时返回 `READY`。
  - `retrieve --revision` 在检索前会执行同样的远端一致性核对。
  - 若正文被清空/禁用，先在测试库恢复或启用；缺失图片分片重跑 `publish` 补齐；被禁用的图片分片按报错图号在测试库启用；单机进程锁防止同一版本并发发布。
- **1 MiB 图片请求体预检**：上传或重跑正文前，按实际发送的 Base64 JSON 大小预检所有待写图片分片（上限由 `ingestion.ragflow_image_max_body_bytes` 配置，默认 `1048576` 字节，部署时取 RAGFlow `MAX_JSON_CONTENT_LENGTH` 与反向代理限制的较小值）。超限时报错并中止远端写入；若服务端仍返回 HTTP 413，请核对中间代理限额。
- **团队阶段状态机设计**：`REGISTERED → RAGFLOW_PARSING → RAGFLOW_READY → SYNCING → VALIDATING → READY`；图谱延迟就绪单记 `GRAPH_WAITING` 并允许文字模式降级；`FAILED / RETRY` 从已完成检查点续跑，未确认的写入请求先对账再决定动作。队列服务、跨机锁、权限隔离与索引回滚在团队阶段交付。

### 7.2 RAGFlow 客户端参考【后续开发参考】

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

> **生产实现补充**：正式客户端须补齐上下文管理器（`close`）、超时分级、错误分类、有限只读重试和契约校验；分页按真实接口上限和 `total` 校验；文档同步期间禁止并发重解析；所有结果按 `(dataset_id, document_id, chunk_id)` 三元组核对身份，同步完成前不删旧快照。

### 7.3 图片同步决策矩阵【后续开发参考】

- **有 `image_id` 且服务端可读**：下载后校验 MIME 并用 Pillow 解码，计算 SHA-256 落盘，关联原 Chunk 与文档出现位置（注意 RAGFlow 返回的可能是裁切图，不对外宣称无损原图）。
- **无 `image_id` 但原文有图**：优先复用归档保留的 MinerU JSON/images，缺失时再外部补解析；保留原页码、bbox、图注和章节，优先按明确图号、页坐标和上下文匹配，低置信度关联转人工审核。
- **缺少有效语义描述**：结合 Xinference VLM、原图 OCR 与原文图注生成描述；纯视觉结果与上下文增强结果分开保存，并记录模型与 Prompt 版本。
- **防重复入库**：已有可检索图片分片时仅同步不重复写入；缺失描述时写入独立媒体数据集，**不修改原正文索引**。
- **图文关联优先级**：明确图号引用 > 同一操作步骤 > 同一父 Chunk > 同一小节 > 同页/相邻页（弱候选）。切勿用 API 返回列表的相邻顺序替代原文顺序；纯视觉结果可跨文档复用，上下文关联独立维护，并同时保存原图与缩略图。

### 7.4 手动媒体 Chunk 入库【原生 API + 后续开发】

- **正文图片（已实现）**：`eco-agri publish` 通过 RAGFlow Add Chunk 接口的 `image_base64` 独立字段上传图片副本，使原生聊天可直接渲染被引用的图片分片，同时正文索引保持纯文本可检索；业务原件与提取图仍由受控归档保管 [R1]。
- **独立媒体数据集试验（后续参考）**：如需试验独立媒体库（例如 `eco_agri_media`，使用兼容 Embedding），在 `.env` 配置 `RAGFLOW_MEDIA_DATASET_ID` 和 `RAGFLOW_MEDIA_DOCUMENT_ID` 后，上传 `media-source.md` 并写入媒体描述分块：

```bash
curl -fsS -X POST "$RAGFLOW_URL/api/v1/datasets/${RAGFLOW_MEDIA_DATASET_ID:?}/documents" \
 -H "Authorization: Bearer $RAGFLOW_API_KEY" -F 'file=@media-source.md'
# 从响应取得文件 ID，填入 .env 的 RAGFLOW_MEDIA_DOCUMENT_ID，按 3.2 重新载入
curl -fsS -X POST "$RAGFLOW_URL/api/v1/datasets/${RAGFLOW_MEDIA_DATASET_ID:?}/documents/${RAGFLOW_MEDIA_DOCUMENT_ID:?}/chunks" \
 -H "Authorization: Bearer $RAGFLOW_API_KEY" -H 'Content-Type: application/json' \
 -d '{"content":"图片：实际图注、可观察植物特征、原文条件及章节","important_keywords":["混栽","种植布局"]}'
```

写入成功后将 `data.chunk.id` 记入 `rag_index_mappings`。外部写入的分块不默认触发 Compiler 或父子分块；幂等键由「源版本 + 片段身份 + 处理版本」生成；请求超时须先列表核对，结果不明时交对账或人工处理，禁止盲重试；**严禁把 URL、Base64 或图片二进制塞进 `content` 文本中**。

### 7.5 图谱同步与证据补齐【现场验证 / 后续开发】

设计 `GraphProvider` 接口（`fetch_document_graph`、`fetch_dataset_graph`、`normalize`、`validate_lineage`），完整保留原始实体类型、关系类型、方向、图谱版本和原始 ID。以文档级贡献作为增量同步单位，数据集级图谱用于合并校验（避免重复计数）；**只有拿到完整快照才能标记已消失的关系，截断响应绝不可用于删除操作**。

根据 Phase-0 实测结果选择落地策略：

| 图谱接口实测情况 | 对应落地策略 |
|---|---|
| 可获取完整图谱与 Chunk 级证据 | 同步至 PostgreSQL，启用受控多跳遍历 |
| 有图谱，但仅能定位到文档级来源 | 在该文档内做文本检索定位原句，验证语义蕴含后再补全关系证据 |
| 仅返回截断图谱或无稳定接口 | 保留原生编译对照；优先上线多轮文本检索，按业务需要独立补抽缺失关系 |
| 现有关系类型不够用 | 先用多轮文本检索补跳；仅在评测证明确实不足时再申请本体变更 |

**补抽取 Prompt 约束**：仅允许使用现有本体定义的类型，输出 `entities` 和 `relations`；每条关系必须携带原文逐字摘录 `evidence_quote`、方向、`polarity`、`qualifiers`（品种、生育期、地区、试验环境）和来源 Chunk ID，严禁凭常识补边或泛化。字符串匹配只验证句子存在，仍须语义审核；严格区分学名、属/种/菌株与品种，优先别名匹配再做语义候选与人工消歧。**每条关系至少具备一条有效证据才允许进入正式图遍历**；跨文档相同关系可合并，但不同限定条件、否定及冲突证据必须完整保留。

**Phase-4 通过条件**：首份指南全部可用 Chunk 同步成功；真实图片可通过业务 Asset API 访问；图片召回能追溯原文；图谱同步范围、证据覆盖和降级策略清晰，且无需为媒体修改本体。

---

## 8. Phase-5：视频入库

> **阶段状态**：后续开发参考

一期仅支持**本地拥有合法使用授权的 MP4/MOV 视频**（也支持仅保存合法外链与时间戳，未经授权禁止下载或重新托管）。视频二进制文件本身不做向量化，而是把语音转录、关键帧视觉描述和操作摘要写入媒体数据集。

### 8.1 原件注册、音轨与抽帧

```bash
ffprobe -v error -show_format -show_streams -of json input.mp4 > metadata.json
ffmpeg -i input.mp4 -vn -ac 1 -ar 16000 audio.wav
mkdir -p frames
ffmpeg -i input.mp4 -vf 'fps=1/5,scale=1280:-2' frames/frame_%06d.jpg
```

- 必须保留真实 PTS 时间戳（固定帧率文件名只能估算时间，正式关键帧清单应从 FFmpeg `showinfo` 或媒体时间戳读取）。
- 若视频无音轨，跳过 ASR，改用关键帧视觉描述加人工注释；长视频须先按时间窗口切分音频，避免超过 ASR 单次请求上限，并核对音轨起点与视频时间轴对齐。

### 8.2 使用 Xinference ASR 转录（替换独立 faster-whisper）

复用 Phase-1 的 ASR UID。若接口返回 `verbose_json` 且含 `segments`，将局部秒数加上窗口起点转为全局毫秒；否则保留窗口级时间戳，**切勿伪造逐句时间**。以下为 60 秒窗口、5 秒重叠的切片参考：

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
                '-i',str(video),'-t',str(end-start),'-vn','-ac','1',
                '-ar','16000',str(wav)],check=True)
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

> 若模型明确不支持 `verbose_json`，降级为 `json` 并记录窗口精度，其余异常不得静默吞掉；全局时间戳须裁剪到视频总时长内，并对重叠区域按时间和文本去重。本示例尚未在实机 ASR 模型上运行，落地前须补齐契约测试 [X3]。

### 8.3 关键帧分析与语义分段

1. 用同一 Xinference VLM 分析抽样帧，剔除高度重复画面，按场景切换优先保留关键操作步骤，要求输出可见对象、工具、动作、参数及无法辨认项，并明确区分画面信息与语音信息。
2. 先按 30–90 秒或单个完整操作切分片段，再对齐字幕边界；每段记录 `start_ms`、`end_ms`、标题、转录文本、视觉描述、缩略图、来源与授权（长操作可同时保留父章节与短片段）。
3. 拼接索引文本：`视频主题 + 片段标题 + ASR 文本 + VLM 描述 + 农业术语 + 适用条件`（注意去除重叠字幕重复）。通过 7.4 节的 Chunk API 写入媒体库，并将 `chunk_video_links` 精确绑定到 `segment_id`（而非整个视频文件）。

**Phase-5 通过条件**：导入 2–3 个真实教学视频；提问能命中正确片段；跳转时间与实际操作吻合；无音轨或转录失败状态可标记；无权访问的视频资源无法播放。

---

## 9. Phase-6：混合多跳检索

> **阶段状态**：单文档检索基线已实现 / 多跳编排待开发

### 9.1 先验证原生检索基线，再开发多跳编排

先在 RAGFlow 的 `Dataset → Retrieval Testing` 和项目 CLI 上建立可复现基线：

- **默认基线参数**（[config/app.yaml](config/app.yaml)）：`page_size=10`、关键词权重 `0.3`（向量 `0.7`）、相似度阈值 `0.2`、关闭知识编译。
- **对齐条件**：对比 UI 与 CLI 结果前，确保全文权重、阈值、候选数、返回条数、Rerank 和文档范围完全一致；终端基线默认使用普通混合检索，若 UI 开启了 Rerank 须单独建对照组记录。
- **对照实验设计**（每次只改一个变量）：

| 实验目标 | 操作方式 | 判定依据 |
|---|---|---|
| **关键词 vs 向量权重（中英资料）** | 固定题目、版本和阈值，全文权重分别测 `0.3` 和 `0.7` | 观察中文“番茄留种”能否把英文原句召回到前 10；再补测一道精确术语题 |
| **阈值与返回条数** | 在上一轮更优权重下，先测阈值 `0.1 / 0.2 / 0.35`，再单独改返回条数 | 同时关注漏召回与无关页，记录 Hit@5 和 Recall@10 |
| **会话历史对生成的影响** | 固定提示词和参数：A 组新开会话直问完整问题；B 组先聊留种再问同一题 | 对照原文引用与答案；即使复述旧答案，也须独立核验引用是否成立 |
| **编译产物与 Rerank 收益** | 在隔离库中每次只切换编译召回或 Rerank，固定题集与候选范围 | 记录正确证据排名、耗时、Token 成本与每跳覆盖率，最终引用必须回到原文 |

**测检索与测聊天的注意事项**：
- 测纯检索直接用「检索测试」或 CLI，完全不受聊天历史干扰；测聊天问答时，每个测试样本都应**新开独立会话**（注意界面提示词若包含“考虑整个会话”，旧消息仍可能影响模型）。
- 如需自动化单轮问答对照，可调用 RAGFlow v1.0 的 `POST /api/v1/chat/completions`，传入测试助手 `chat_id`、`store_history_messages=false`、仅含本题 `user` 消息的 `messages` 数组并省略 `session_id`，同时保证对照组知识库、记忆源与工具一致（见 [HTTP API 文档](https://github.com/infiniflow/ragflow/blob/v1.0.0/docs/references/http_api_reference.md)）。
- **关于“界面会话删不掉”的源码核查**：v1.0.0 后端提供了 `DELETE /api/v1/chats/{chat_id}/sessions`，前端会根据 `isNew` / `is_new` 标记决定仅本地移除还是发 DELETE 请求；后端收到空 `ids` 时可能直接返回成功。遇到删除失败时，可在 Network 面板核对是否发出 DELETE、请求体是否含目标 `ids`、响应业务码及刷新后状态，以区分临时会话、代理或权限问题（源码见 [前端菜单](https://github.com/infiniflow/ragflow/blob/v1.0.0/web/src/pages/next-chats/chat/conversation-dropdown.tsx) · [后端服务](https://github.com/infiniflow/ragflow/blob/v1.0.0/internal/service/chat_session.go)）。

### 9.2 Query Router 与 Planner【后续开发参考】

- **路由策略**：简单定义/事实题走 `fast`；跨资料因果、比较、混栽推荐、病害鉴别走 `deep`；显式找图/找视频走媒体优先；同时允许用户手动指定模式。
- **职责边界**：Planner 只负责识别实体、同义词、作物/地区/生育期约束、所需证据和媒体偏好，**绝不由 LLM 直接给出答案**；历史会话仅用于消歧，不得作为事实证据。

Planner 输出 JSON 示例（关系名须由真实本体动态注入）：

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

> **约束校验**：每条子查询须对应明确的证据缺口，下一轮查询必须利用上一轮新发现的实体，不确定条件设为 `null`。优先使用模型原生 JSON Schema 约束输出，并由服务端 Pydantic 严格校验；校验失败时做有限纠错，仍失败则安全退回原问题检索。

### 9.3 实体链接与有界图遍历【后续开发参考】

- **实体链接顺序**：精确名称 → 别名词典 → 学名 → 模糊匹配（可选 `pg_trgm`，短中文词仍须别名表）→ 语义候选 → LLM 消歧。不同菌株、种、属及同名异义概念禁止自动合并。
- **关系语义约束**：在 `relation_semantics.yaml` 中为每个已有谓词明确定义 `forward`、`reverse`、`symmetric`、`transitive` 及允许的连续跳数。**反向查找不代表关系反向成立，混栽适宜关系也不具备自动传递性。**
- **应用层有界 BFS**：生产环境采用应用层有界广度优先遍历，避免不受控的递归 SQL。每跳仅扩展**当前有效且用户有权访问**的正向已审核关系（否定/不确定关系不用于正向推导，但保留为冲突证据）：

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

> **遍历护栏**：上述 `LIMIT` 限制的是证据行，正式查询应先去重筛选关系再择优取证据。BFS 默认限制每节点最多 10 条边、总扩展不超过 100 节点、最多 3 跳，维护 `visited` 防环，每跳检查条件兼容性并设置 `statement_timeout`。反向查询查 `object_id` 但保留原方向；条件无法判定的路径仅作为文本补查线索，不得直接推导结论。

### 9.4 多路证据融合与迭代检索【后续开发参考】

整合原问题、子查询、图谱边对应 Chunk 和新实体补充检索四路候选：先用 **RRF（倒数排名融合）** 按排名合并，再用 Xinference Rerank 重排，同时保护各跳关键证据不被大量重复段落挤出上下文。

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

> 业务候选 ID 须统一映射到永久的 `(dataset_id, doc_id, chunk_id)`，图谱候选与文本候选均须经过权限过滤；Rerank 需控制单条文本长度防止截断关键证据，父块扩展以真实 `parent_id` 或原文位置为准并控制总上下文 Token。

多跳主流程伪代码（设计蓝图，非现成 SDK 方法）：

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

> `Budget` 使用单调时钟（monotonic deadline），所有网络调用均受剩余时间约束；查询自动去重并限制累计候选数，证据不足时将缺口写入 `unresolved_questions`。全链路记录 `query_run` 审计日志（含阶段、查询、路径、证据 ID、延迟、降级原因与模型版本，不记录凭据或内部推理全文）。

### 9.5 媒体三路召回【后续开发参考】

1. **直接检索**：检索媒体描述与视频字幕。
2. **正文关联**：根据已选正文 Chunk 的明确图号、同父块或同章节查找关联图片/视频。
3. **图谱关联**：根据图谱路径上的真实证据查找对应媒体。

合并后先做**权限与有效版本硬过滤**，再去重，按相关性、证据关联度、作物适配度、来源质量和清晰度排序。初始展示上限设为**图片最多 4 张、视频最多 2 段**（按需展示，不凑数）；弱关联图片仅作参考，不可当结论证据；视频引用必须带时间范围与来源。

### 9.6 跨文档多跳验证方法

用三份真实资料构造黄金样本：文档 A 证明 `X → Y`，文档 B 证明 `Y → Z`，文档 C 给出针对 `Y` 的田间措施 `M`。提问只提及 `X` 和 `Z`，要求系统自主发现中间概念 `Y` 并召回三份证据，且确保任意单份文档都无法独立作答。混栽指南可作为首个单文档图文样本，但真正的多跳能力须引入多份资料后验证。

**Phase-6 通过条件**：简单问题不强制走多跳；至少一道跨资料黄金题能逐轮发现新实体并集齐全部证据；图谱可用时逐边附带证据，不可用时明确降级；预算耗尽时可安全返回部分证据。

---

## 10. Phase-7：图文视频回答与前端

> **阶段状态**：本地只读查看 API 已实现 / 团队问答服务与前端待开发

### 10.1 结构化答案契约【后续开发参考】

**安全原则**：LLM 只允许引用候选证据与媒体的**临时编号**（如 `E1`、`I1`、`V1`），绝不直接生成 URL、本地路径或 Base64；最终资源 URL、时间范围和引用元数据全部由业务后端校验并装配。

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

> 以上仅为契约格式示例。页码必须来自真实源位置，缺失时显示章节或明确标为未知，严禁猜测页码。

- **Answer Prompt 规则**：仅基于候选证据作答并逐项标注引用；明确区分事实、经验、推测与冲突；不把图谱连通路径自动当作因果关系；完整保留农业限定条件；媒体紧跟对应段落插入，无相关媒体时正常纯文字作答；证据不足直接说明。输出符合 Schema 的 `heading / text / table / image / video / warning` 内容块。
- **后端输出校验**：核对编号真实存在且用户有权访问、每条事实均有证据支撑、媒体来源真实、视频时间范围合法，禁止直接渲染模型输出的 HTML 或任意外链。校验失败时做有限修复，仍不通过则剔除无效媒体或退回有据可查的文本回答。

### 10.2 API 清单

- **当前已实现（`uv run --locked eco-agri serve`）**：提供 `/health/live`、`/docs`、版本清单、三层文件预览/下载、图片列表及按图号取图接口（完整路径见 [README API 速查](README.md#本地只读查看器-apieco-agri-serve)）。
- **后续团队服务规划接口**：

| Method | 路径 | 职责 |
|---|---|---|
| `POST` | `/api/v1/chat/query` | 返回完整结构化回答 JSON |
| `POST` | `/api/v1/chat/stream` | SSE 流式推送阶段事件与最终校验答案 |
| `GET` | `/api/v1/assets/{id}/content` | 授权资源读取（支持 HTTP Range 分段加载） |
| `GET` | `/api/v1/video-segments/{id}` | 获取视频片段起止时间、缩略图与播放地址 |
| `POST` | `/api/v1/search/media` | 媒体检索 |
| `POST` | `/api/v1/search/graph` | 受控知识图谱查询 |
| `POST` | `/api/v1/documents/upload` | 注册原件并创建解析任务 |
| `POST` | `/api/v1/documents/{id}/sync` | 同步已有资源 |
| `POST` | `/api/v1/videos/upload` | 创建视频入库任务 |
| `GET` | `/api/v1/jobs/{id}` | 查询异步任务状态 |
| `GET` | `/health/live`、`/health/ready` | 进程存活与服务就绪探针 |

授权资源读取示例（后端设计参考）：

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

- **资源安全与视频 Range 校验**：
  - 禁止 SVG/HTML 等高危类型直接内联展示，须配置安全 MIME 白名单与附件下载策略；权限必须由文档与用户归属推导，不能仅凭 UUID 存在就放行。
  - 浏览器 `<video>` 标签无法自定义 Bearer 请求头，可采用同源 `HttpOnly` 安全会话 Cookie（写操作配 CSRF 防护）或短期受控访问凭据。
  - 固定 Starlette 版本后实测 Range 能力（带有效认证时应返回 `HTTP 206` 与 `Content-Range`）：
    ```bash
    curl -sS -D - -o /dev/null -H 'Range: bytes=0-1023' \
     'http://127.0.0.1:8080/api/v1/assets/VIDEO_UUID/content'
    ```
  - **SSE 事件规范**：`query_started`、`retrieval_round`、`evidence_found`、`media_found`、`answer_complete`、`error`、`done`；前端只渲染经校验的媒体，不暴露模型内部思考过程；客户端取消请求时须立即中止后续模型调用。

### 10.3 前端实施要点【后续开发参考】

首版可使用 Vue/React 或服务端模板 + JS，优先交付四个页面：问答页、引用详情面板、媒体资源页、任务管理页（图谱可视化后续再做）。文字块安全渲染 Markdown；图片块展示图注、页码与原文跳转；视频块展示标题、缩略图、时间范围并支持片段跳转和完整观看。

```javascript
function loadSegment(video, url, startMs, endMs) {
  video.pause(); video.src = url;
  video.onloadedmetadata = () => { video.currentTime = startMs / 1000; };
  video.ontimeupdate = () => { if (video.currentTime >= endMs / 1000) video.pause(); };
  video.load();
}
```

> 受浏览器自动播放策略限制，由用户主动点击播放，并提供“取消片段边界 / 观看完整视频”开关。若源视频编码不被浏览器支持，用 FFmpeg 转码为 MP4（H.264/AAC）播放副本，同时保留原件与时间轴映射。前端验收须覆盖无效媒体 ID、断网、登录过期、404、视频拖拽 seek 和移动端适配。

**Phase-7 通过条件**：文字提问返回真实原文引用；至少能展示一张相关原图和一个可跳转的视频片段；无效编号不渲染；未授权资源拒绝访问；图谱或媒体故障时仍能正常返回文字回答并提示缺失项。

---

## 11. Phase-8：生产化与迁移

> **阶段状态**：后续开发参考

### 11.1 任务调度与版本切换一致性

- **可恢复 Worker**：使用 PostgreSQL `FOR UPDATE SKIP LOCKED` 领取任务，配合 `lease_until` 租约续期、重试上限和 `next_run_at` 退避；数据库变更与 outbox 写入在同一事务完成，绝不在调用外部 HTTP 服务期间持有长数据库锁。Worker 崩溃待租约到期后自动接管；外部写入超时进入对账（reconcile）流程，不盲重试；任务幂等键由「文档版本 + 处理版本 + 任务类型」组成，原生解析失败不得重复写入外部文本 Chunk。
- **零停机版本更新**：计算新 SHA-256 → 注册新版本（`pending`）→ 原生管道解析 → 同步证据/媒体/图谱 → 验收通过 → 在 PostgreSQL 事务中切换 `active` → 停用或清理 RAGFlow 旧版本索引。查询前后均校验 `active` 与权限，切换窗口内通过限定 `document_ids` 防止新旧混杂。
- **安全删除与回收**：移除旧版本时仅删除该版本对图谱关系的证据贡献（仍有其他有效证据的关系予以保留）；删除资产先解除引用并标记 `orphan`，保留 30 天后二次核对并先执行 `dry-run`（涉及隐私或合规删除按专项流程处理）。

### 11.2 部署与安全建议

RAGFlow、Xinference 与 MinerU 由维护者的 Docker 服务提供。未来团队服务中，业务 API 与 Worker 分别挂载只读/可写资源卷，PostgreSQL 与模型服务隔离在内网；Docker Compose 通过 `env_file` 读取根目录 `.env` 中的路径与数据库连接。当前单机查看器仅绑定回环地址；开放多人访问前必须完成身份认证、权限隔离、媒体 Range、操作审计、备份与恢复测试。

### 11.3 容量估算、备份与监控

- **容量初估示例**（按实际业务数据动态修正）：10,000 份文档（每份 10 MiB）≈ 97.7 GiB；每份 20 张图（每张 0.3 MiB）≈ 58.6 GiB；600 个视频（每个 400 MiB）≈ 234.4 GiB；原始文件合计约 390.6 GiB，按 1.5 倍预留约 586 GiB，另需单算视频转码副本、索引、模型权重、RAGFlow 内部存储及独立备份空间，并配置磁盘剩余空间告警。
- **备份与恢复策略**：
  - 当前已交付的本地归档可直接用 README 中的 `backup` 与独立恢复演练验收。
  - 团队阶段须建立 PostgreSQL 一致性备份、文件清单和 RAGFlow 存储卷快照（受控任务读取 `.env` 中的 `DATABASE_URL` 和 `ECOAGRI_BACKUP`，凭据严禁落入命令历史或备份清单）。
  - 备份须在一致检查点或暂停写入后执行，NAS 开启版本化快照，切勿把单向 `rsync` 镜像当作唯一备份；定期在隔离环境恢复并校验哈希、索引、引用与权限。制定明确的 RPO/RTO（如初期 24h / 4h，由业务确认）。
- **核心监控指标**：HTTP 429 频次、任务队列积压、GPU 与显存占用、磁盘余量、检索 p95 延迟、任务失败率、媒体 404 率、证据不足率以及备份耗时。

### 11.4 未来迁移至对象存储

1. 实现 `S3Storage` 接口（`put / open / get / exists / delete`，以及 Range 与短期签名 URL 读取）。
2. 将本地归档文件按**相同 `storage_key`** 全量复制到对象存储并核对清单与 SHA-256。
3. 暂停写入或做增量追平，在 YAML 中切换存储后端（endpoint、bucket 和凭据通过 `.env` 注入），验证无误前保留本地回滚能力。
4. 全量迁移且 key 不变时，PostgreSQL 中的 Asset ID、Storage ID、Storage Key 以及已有图片链接、Chunk、图谱和 Embedding 均无需改动；如需分批迁移，可新增逻辑 `storage_id` 逐条切换。RAGFlow 内部存储迁移属于独立事项，不在此范围内。

---

## 12. 评测、分阶段上线与验收

### 12.1 分阶段上线与特性开关

按文档顶部的路线图逐项验收：只读审核证明配置绑定 → 单跳实测原文命中 → 媒体实测原图预览与视频跳转 → 多跳逐边核验 → 正式上线前完成权限、撤回、压测与恢复演练。一旦发生质量回归，立即回切到已验收的资料、配置与索引版本。

建议设置独立特性开关（Feature Flags）：`native_retrieval`、`iterative_retrieval`、`graph_traversal`、`media_images`、`media_video`、`compiled_retrieval`。默认仅开启 `native_retrieval`，其余按阶段独立灰度，确保图谱等扩展模块故障时不会影响基础文字问答。

### 12.2 黄金测试集与对照实验

- **测试集构成**：以《中英文混栽种植完整指南电纸书.pdf》为首个验证案例（题目须按实际正文核实），补充农业病虫害、土壤生态、技术推广资料及 2–3 个合法教学视频。先跑小样本再扩至整书，构建 **100 道黄金题**：事实 20、关系 20、双跳 15、三跳 15、条件比较 15、图文视频 15。每道题由人工独立标注真实证据 ID、关系、图片/视频片段、适用条件和不可回答项（**禁止让同一 LLM 自评当作真值**）。
- **六组对照实验**：普通 hybrid、hybrid + compiled、原生 Agentic、自定义多轮文本、多轮 + 显式图谱、多轮 + 图谱 + 媒体。严格固定资料、Embedding、题目和最终上下文预算，对比准确率、证据覆盖率、模型调用次数、p50/p95 延迟与成本；分块尺寸（512 vs 1024）和父子分块另设单变量对照组。

### 12.3 量化验收目标（初始基线）

| 指标 | 目标值 | 计算与核对方式 |
|---|---:|---|
| 正文保留率 | ≥ 98% | 抽样原文单元正确保留的比例 |
| 有价值图片提取率 | ≥ 95% | 应保留图片中实际成功提取的比例 |
| 实体类型 / 关系方向准确率 | ≥ 90% | 人工抽审至少 100 个实体/边（不足 100 则全审） |
| 图谱证据支持率 | ≥ 95% | 抽样关系边被原文及限定条件支持的比例 |
| 无证据正向遍历 | 0 | 自动化检查 + 人工抽查 |
| Hit@5 | ≥ 85% | 前 5 条结果至少命中 1 条有效证据的题目比例 |
| Recall@10 | ≥ 80% | 前 10 条召回的黄金证据数 ÷ 全部黄金证据数 |
| MRR | ≥ 0.70 | 首个正确证据排名倒数的平均值 |
| 多跳成功率 | ≥ 75% | 完整集齐所有必要跳与证据的多跳题比例 |
| Citation precision | ≥ 95% | 真正支持对应陈述的引用数 ÷ 全部引用数 |
| Answer accuracy | ≥ 85% | 人工按事实准确性、限定条件和完整性评分 |
| Image precision@3 | ≥ 85% | 前 3 张展示图与问题相关的比例（仅统计需图题） |
| 视频片段相关率 | ≥ 85% | 展示片段实际包含所需操作或事实的比例 |
| 无效媒体 / 越权读取 / 重复索引 | 0 | 自动化回归与故障注入测试 |

> 同时须评测**无答案题的拒答能力**，防止为了凑召回而编造结论。任何安全或权限门槛未达标均禁止上线；质量不达标时优先调优检索、同步、模型和证据校验，再慎重评估局部本体调整；吞吐性能指标以实际硬件压测结果为准。

### 12.4 最终上线验收清单

- [ ] 已登记测试库、管道发布版本、算子配置、资料校验值以及可回退的索引版本。
- [ ] Xinference 的 LLM、VLM、Embedding、Rerank、ASR 均通过实测，429 限流有明确预案。
- [ ] RAGFlow 图谱出口与证据完整性已确认；无法导出时降级逻辑正常生效。
- [ ] 正文、图片、表格和页码全程可追溯，Base64 不进入纯文本索引。
- [ ] 已有文档不重复索引，独立媒体描述单独维护。
- [ ] 本地资源实现哈希去重，存储键保持相对且稳定，Asset API 具备权限校验。
- [ ] 多跳查询能跨资料召回必要证据、逐边核验且停止条件有效。
- [ ] 图片真实相关、视频可精准跳转时间点；无相关媒体时正常返回文字回答。
- [ ] 旧版本停用、删除传播、断点恢复、备份恢复、权限隔离与版本回滚测试全部通过。

---

## 13. 项目开发清单与参考资料

### 13.1 日常开发、调试与算子维护入口

- **VS Code 一键调试**：在「运行和调试」选择 **EcoAgri: prepare → verify** 可一次完成转换和归档校验（终端依次输出 UUID 和 `OK`）；单独校验已有版本选择 **EcoAgri: verify**（详见 [README VS Code 调试指南](README.md#六在-vs-code-中调试)）。
- **研发规范**：开发与审核须遵循 [仓库约定](AGENTS.md)、[项目开发规范](docs/development-standards.md) 和 [代码注释规范](docs/code-comments.md)；每阶段记录可运行入口、依赖、预期结果、错误样例和验收状态。
- **历史算子维护工具**：根目录附带的 `ecoagri_configure.py` 可通过 `uv run --locked python ecoagri_configure.py --help` 查看参数。注意它可能在本地导出包含现场配置的文件；`RAGFLOW_AUTHORIZATION` 须填浏览器请求头完整值（含换行等非法字符会在请求前报错，且凭据值不会回显在错误信息中）。现场审核仅使用页面只读查看；修改测试副本前先导出并核对目标，正式发布另行审批。

### 13.2 当前优先推进事项

1. 用教学样本跑通三层归档、备份恢复和单文档限定检索。
2. 选取一份真实小文档标注原页、图号与标准答案，用 `prepare → review → publish → retrieve` 完整核对清洗稿映射、检索分块和 RAGFlow 聊天出图效果。
3. 参照 [现场审核报告](docs/ragflow-review.md) 的对照组，完成图表上下文窗口、子块开关、跨语言检索和知识编译效果对比。
4. 在基线稳固后，依次交付视频片段入库、两阶段多跳查询、受控图关系和团队权限体系。

### 13.3 参考资料（核对于 2026-12-08）

- **[R1] RAGFlow HTTP API**：https://ragflow.io/docs/http_api_reference — Add/List Chunk、`image_base64`、Retrieval 权重、编译 scope、`use_kg` 限制
- **[R2] RAGFlow 1.0 Pipeline**：https://ragflow.io/docs/v1.0.0/create_ingestion_pipeline
- **[R3] RAGFlow 1.0 Knowledge Compilation**：https://ragflow.io/docs/v1.0.0/knowledge_compilation/overview
- **[R4] Pipeline 组件配置**：https://ragflow.io/docs/v1.0.0/configure_parser_component · https://ragflow.io/docs/v1.0.0/configure_chunker_component · https://ragflow.io/docs/v1.0.0/configure_indexer_component
- **[R5] Dataset 配置**：https://ragflow.io/docs/v1.0.0/dataset_configuration
- **[R6] 模型配置**：https://ragflow.io/docs/v1.0.0/llm_api_key_setup
- **[R7] RAGFlow FAQ**：https://ragflow.io/docs/v1.0.0/faq
- **[X1] Xinference 使用指南**：https://inference.readthedocs.io/en/latest/getting_started/using_xinference.html
- **[X2] Xinference 模型启动与客户端**：https://inference.readthedocs.io/en/stable/user_guide/launch.html · https://inference.readthedocs.io/en/stable/user_guide/client_api.html
- **[X3] Xinference ASR 能力**：https://inference.readthedocs.io/en/stable/models/model_abilities/audio.html
- **[X4] Xinference Embedding 能力**：https://inference.readthedocs.io/en/stable/models/model_abilities/embed.html
- **[M1] MinerU V1 SDK 与同步接口**：https://opendatalab.github.io/MinerU/usage/sdk_api/ · https://opendatalab.github.io/MinerU/zh/usage/file_parse/
- **[M2] MinerU 输出文件说明**：https://opendatalab.github.io/MinerU/zh/reference/output_files/

### 13.4 当前限制与待确认事项

截至目前，已在 RAGFlow 界面完成数据管道、编译算子、知识库绑定、文件列表和 Graph 视图的只读核对，并读取了 MinerU OpenAPI；镜像 digest、真实解析响应、Xinference 已认证模型清单、源文档逐页核对和图谱完整导出仍有待独立实测（详见 [现场审核报告](docs/ragflow-review.md)）。当前代码仓库为单机单用户验证原型，开放团队试点前须优先补齐身份授权与资料撤回机制。
