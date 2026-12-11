# EcoAgri-RAG

EcoAgri-RAG 是一个面向生态农业领域的**证据问答与资料版本管理应用**。它负责把农业原始文档转换为结构清晰、带图片说明的 Markdown，经人工审核归档后发布到 RAGFlow 建立正文与图片索引，确保每一条检索结果都能追溯到可核对的原件和具体版本。

> **相关文档**：[实施 SOP](EcoAgri-RAG-SOP.md) · [现场管道与算子审核](docs/ragflow-review.md) · [仓库开发约定](AGENTS.md)

---

## 当前能力与项目边界

为了便于区分“现在就能跑的功能”和“后续规划”，下表列出了当前仓库的能力边界：

| 阶段 | 状态 | 说明 |
|---|---|---|
| **本地归档、校验与备份** | 已实现 | 原件、转换原稿、清洗发布稿及附件按版本 UUID 归档，支持 SHA-256 完整性校验、本地内容去重和独立备份恢复 |
| **文档转换与图注生成** | 已实现 | 调用 MinerU 4.x Tasks API 解析文档，调用视觉模型为图片生成说明，支持断点续跑与超时重试 |
| **人工审核与发布检索** | 已实现 | 支持修订发布稿生成新版本、将图文发布到 RAGFlow 测试库，并通过 CLI 执行单文档检索 |
| **本地只读查看器** | 已实现 | 绑定回环地址（`127.0.0.1`），提供版本清单、三层文件预览/下载以及按图号查看图片的 API |
| **多跳问答、视频与团队权限** | 待开发 | PostgreSQL 业务库、跨文档多跳编排、视频字幕与时间点定位、对象存储及多用户访问控制见 [实施 SOP](EcoAgri-RAG-SOP.md) |

---

## 一、快速上手（离线教学样例）

以下步骤无需连接任何远端服务，可直接在本地验证归档、校验、查看和备份恢复流程。

### 环境要求

- Python 3.11 或更高版本
- [uv](https://docs.astral.sh/uv/) 包管理工具
- macOS / Linux（zsh 或 bash）；所有命令均在包含本 `README.md` 和 `pyproject.toml` 的**项目根目录**执行

### 1. 初始化配置并运行测试

```bash
test -f .env || (umask 077 && cp .env.example .env)
uv sync --locked
uv run --locked pytest -q
```

- 首次运行会从 `.env.example` 创建私有 `.env`（权限 `0600`，仅当前用户可读写，已被 Git 忽略）。
- `pytest -q` 应全部通过。

### 2. 归档并校验教学样例

项目在 `examples/first-document/` 下提供了一组小型教学样本，分别模拟原件、转换原稿和人工审核后的清洗发布稿：

```bash
REV=$(uv run --locked eco-agri archive \
  --original examples/first-document/source.txt \
  --converted examples/first-document/converted.md \
  --published examples/first-document/published.md)
echo "$REV"
uv run --locked eco-agri verify "$REV"
```

- **预期结果**：先打印新生成的资料版本 UUID，随后 `verify` 输出 `OK`。
- **归档规则**：
  - 每次执行 `archive` 都会生成一个全新版本；处理真实资料时，请分别传入原件、UTF-8 编码的转换原稿和人工审核后的清洗稿。
  - 所有输入文件必须是常规文件；若传入 `.env` 或符号链接，命令会直接报错拒绝。

### 3. 启动本地只读查看器

另开一个终端，进入同一项目根目录并启动查看服务：

```bash
uv run --locked eco-agri serve
```

在浏览器打开 [本地 API 调试页](http://127.0.0.1:8081/docs)（默认监听 `127.0.0.1:8081`）：

1. 展开 `GET /api/v1/revisions/{revision}/files/{role}`，点击 **Try it out**，填入刚才得到的 UUID。
2. 将 `role` 选为 `converted` 或 `published`，点击 **Execute** 查看两版 Markdown 文本：两版都包含“A-07”，而只有转换原稿（`converted`）保留了“第 1 页”。
3. 将 `role` 选为 `original` 可直接下载原件；将请求 URL 粘贴到浏览器地址栏也可直接预览文本。
4. 调用 `GET /api/v1/revisions/{revision}` 可查看该版本的文件清单与 SHA-256 校验值。
5. 查看完毕后，在终端按 `Ctrl+C` 停止服务。

### 4. 备份与独立恢复演练

在保留了 `REV` 变量的终端中运行以下命令，使用临时目录模拟备份盘和恢复目录（生产环境请在 `.env` 的 `ECOAGRI_BACKUP` 中填写独立的受控存储路径）：

```bash
BACKUP_TEST_DIR=$(mktemp -d)
RESTORE_TEST_DIR=$(mktemp -d)
ECOAGRI_BACKUP="$BACKUP_TEST_DIR" uv run --locked eco-agri backup "$REV"
cp -R "$BACKUP_TEST_DIR/$REV" "$RESTORE_TEST_DIR/"
uv run --locked eco-agri --root "$RESTORE_TEST_DIR" verify "$REV"
```

- **预期结果**：`backup` 和 `verify` 均输出 `OK`。
- **备份与校验机制**：
  - 备份仅复制版本清单、三份主文件以及清单中登记的附件，并在复制完成后重新核对 SHA-256。
  - 清单之外的无关文件会被自动跳过；若登记路径中出现符号链接，命令会直接报错。
  - 重复备份同一版本时会校验已有副本；如果目标目录中残留了清单外的文件，请换用干净的空目录。
  - 长期使用时，配置好 `.env` 中的 `ECOAGRI_BACKUP` 后，直接执行 `uv run --locked eco-agri backup "$REV"` 即可。

---

## 二、完整业务流程：转换、审核与发布到 RAGFlow

将真实农业文档处理并发布到 RAGFlow，按「配置 → 转换 → 审核 → 发布与检索」四步推进。

### 第 1 步：配置目录与外部服务

1. **设置输入与输出目录**（默认在 [config/app.yaml](config/app.yaml) 的 `ingestion` 段配置，相对路径均以项目根目录为基准）：
   - `source_dir: var/inbox`：存放待 MinerU 解析的原始文档（对应 `<项目根目录>/var/inbox`）。
   - `output_dir: var/archive`：存放归档产出，每份资料按 `<UUID>/` 子目录保存原件副本、两版 Markdown 和图片等附件。
   - 如需指向实际业务目录，可在 `.env` 中通过 `ECOAGRI_SOURCE_DIR` 和 `ECOAGRI_ARCHIVE` 覆盖（支持相对路径或绝对路径）。注意：**输入目录和输出目录必须相互独立，不能互相包含**。
2. **填写解析与视觉服务凭据**（在项目根目录的 `.env` 中）：
   - `MINERU_URL` 和 `MINERU_API_KEY`（如实例要求鉴权）：MinerU 4.x 服务地址与密钥。
   - `ECOAGRI_VISION_URL` 和 `ECOAGRI_VISION_API_KEY`：兼容 OpenAI `chat/completions` 协议的视觉模型接口根地址与密钥；模型名称在 `config/app.yaml` 的 `ingestion.vision_model` 中指定（默认示例为 `deepseek-flash`）。所选接口须支持图片输入，并有权处理对应资料。**如果文档正文不包含图片，则无需配置视觉服务。**

### 第 2 步：使用 MinerU 转换文档并生成图注（`prepare`）

将一份允许测试的小文档放入原件目录（默认 `var/inbox`），运行以下命令：

```bash
REV=$(uv run --locked eco-agri prepare 'sample.pdf')
uv run --locked eco-agri verify "$REV"
```

- **支持的格式**：支持 MinerU 4.x Tasks API 接受的 PDF、Office 文档、图片等格式（具体取决于部署实例）。
- **批量处理**：省略文件名（直接运行 `uv run --locked eco-agri prepare`）时，会自动处理原件目录第一层中所有受支持的常规文件，每成功处理一份即输出一个版本 UUID。
- **产出内容**：输出目录 `<UUID>/` 下会生成 `converted.md`（转换原稿）、`published.md`（带图注的发布候选稿）、`figures.json`（图片定位与元数据映射），以及 MinerU 返回的 `images/` 和 `mineru/` 附件。

#### 转换过程中的常见细节与容错

- **人工核对方式**：使用本地 Markdown 查看器打开 `<UUID>/published.md`，逐图检查相对图片链接、图号、原页码和文字说明。原文自带图注会被保留，视觉模型补充的图注会写入正文；页码来自 MinerU（无法定位的留空），提取出的图片可能是原页裁切区域。
- **断点续跑**：如果解析或生成图注中途失败，直接重跑同一条 `prepare` 命令即可，程序会自动复用已创建的 MinerU 任务、已下载的结果压缩包和已生成的图片说明缓存。
- **查询超时重试**：轮询 MinerU 任务状态时，若遇到连接超时或读取超时，程序会按 `ingestion.poll_seconds` 等待后重试同一任务 ID 的 GET 查询。单次查询默认最多重试 2 次（由 `ingestion.mineru_task_query_retries` 控制，范围 `0`–`5`），耗时计入解析总等待预算。若重试耗尽，终端会提示最后一次超时的阶段并保留任务 ID，待服务恢复后重跑原命令即可继续查询。
- **同图多次引用**：同一张图片在原稿中多次出现时，每一处都会分配独立的图号和图注，并共用同一份图片文件及生成说明；`figures.json` 会记录每处引用在 `converted.md` 中所在块的末行行号。若需升级早期合并了重复引用的旧归档，重跑原 `prepare` 命令即可生成新版本（会复用已有转换和图注缓存），重新审核后再发布。

### 第 3 步：人工审核与修订（`review`）

如果 `published.md` 的正文或图注需要修改，或者需要删掉解析出的无用图片：

1. 先复制一份 `<UUID>/published.md`（例如复制为 `reviewed.md`），在副本中进行编辑。
2. **编辑约定**：
   - 对于需要保留的图片，请保留每条图片说明中的**图号**和**末尾的图片相对链接**，以免破坏图文映射。
   - 对于无用图片，可直接删除对应的图片及其 `图片说明（图-xxx）：...` 行。
3. 执行 `review` 生成新的可校验版本：

```bash
REV=$(uv run --locked eco-agri review "$REV" reviewed.md)
```

- **缺失图片确认机制**：如果审核稿中删除了部分已登记图片，`review` 会在终端（`stderr`）列出所有缺失的图号与图片相对链接，询问是否以审核稿为准（`[y/N]`）：
  - 输入 `y`：以审核稿为准生成新版本，并同步更新新版本的 `figures.json`（后续 `publish` 只发布保留的图片分片；原件与转换原稿的附件仍完整保留以供追溯）。
  - 输入 `n` 或直接回车：取消归档并返回非零状态，便于你补全缺失图片说明后重试。
  - 在非交互脚本中执行时，为防误删默认报错退出；确认以审核稿为准时可附加 `--accept-missing-images` 跳过交互提示。

### 第 4 步：发布到 RAGFlow 并验证检索（`publish` & `retrieve`）

1. 在 RAGFlow 中创建一个测试知识库，并绑定可用的 Embedding 模型。
2. 在 `.env` 中填写 `RAGFLOW_URL`、`RAGFLOW_API_KEY` 和 `RAGFLOW_DATASET_ID`。
3. 确认审核无误后，执行发布和同版本检索：

```bash
uv run --locked eco-agri publish "$REV"
uv run --locked eco-agri retrieve --revision "$REV" '图中呈现了什么？'
```

- **发布机制**：`publish` 会根据目标文档在 RAGFlow 中的实际绑定情况，自动选择内置分片接口或已发布的数据管道完成正文分片；正文完成后，再通过图片分片 API 将审核过的图注与图片逐一绑定。
- **预期结果**：
  - `publish` 返回 JSON，包含 `READY` 状态和已绑定的图片分片数量。
  - `retrieve --revision` 返回限定在该文档版本内的 JSON 分块列表，可直接核对命中图注和 `image_id`。
- **在聊天界面核对出图**：在 RAGFlow 中新建测试聊天助手，绑定该测试库并开启引用功能，使用图注中可辨识的特征提问，确认回答引用了对应图片分片且界面正确加载了图片（注意：普通正文分片也可能命中相同图注，原生聊天是否出图取决于回答最终引用的是否为带图的分片）。

#### 发布与核对的内置保护机制

- **端到端一致性校验**：`publish` 和 `retrieve --revision` 都会核对目标库中同名 Markdown 与本地发布稿的 SHA-256 是否一致、正文是否已完成分片且至少保留一个启用的正文分片，以及每个预期图片分片是否均已启用且带有 `image_id`。
  - 若正文分片被全部删除或禁用，命令会报错；在测试库中恢复或启用正文分片后重试即可。
  - 若远端同名文件 SHA-256 不一致，请先核对测试库中的同名文档。
  - 若部分图片分片缺失，重跑 `publish` 会自动补齐；若图片分片被禁用，请按报错提示的图号在测试库中启用。
  - 若正文分片明确失败或被取消，排查服务端问题后，可执行 `uv run --locked eco-agri publish "$REV" --retry-parse` 重试该文档分片。
- **图片请求体大小预检**：在上传或重跑正文分片前，`publish` 会预先计算每条图片分片的完整 JSON 请求体大小（包含 Base64 图片、UTF-8 图注及 JSON 字段）。默认上限为 `config/app.yaml` 中的 `ingestion.ragflow_image_max_body_bytes: 1048576`（1 MiB，对应 RAGFlow v1.0 默认 JSON 上限；部署时请取 RAGFlow `MAX_JSON_CONTENT_LENGTH` 与反向代理限制中的较小值）。一旦超限，程序会报告具体图号、实际大小和上限并停止远端写入；可缩小原资料中的图片重新转换审核，或核对服务端的真实上限后重试。

---

## 三、本地图片预览、存储去重与未来对象存储

### 本地 API 预览图片

启动 `uv run --locked eco-agri serve` 后，可在 [本地 API 调试页](http://127.0.0.1:8081/docs) 调用：

- `GET /api/v1/revisions/{revision}/images`：获取该版本的图号、原页码、转换原稿中图片所在块的末行行号（早期版本为空）以及预览 URL。
- 将返回的 URL 路径拼接到 `http://127.0.0.1:8081` 后，即可在浏览器中直接预览原图。API 会按图号查找归档中的相对资源键并校验图片完整性（注：RAGFlow 原生聊天展示的是其自身保存的图片分片副本）。

### 本地内容去重

- 新生成的归档及 `review` 产生的版本会自动按图片内容的 SHA-256 去重：在同一归档根目录内，逐字节相同的图片会共用 `.objects/sha256/` 下的同一份只读文件。
- 每个版本目录下的 `images/` 相对路径通过硬链接保留，因此仍可直接用 Markdown 查看器打开；若文件系统不支持硬链接，则自动退回为保存独立副本。
- 旧归档可直接兼容读取。执行 `backup` 时，系统会将该版本依赖的图片复制为独立文件，恢复时直接携带版本目录即可独立校验。

### 未来对象存储演进（后续开发）

当前实现使用本地磁盘且仅绑定本机回环地址；对象存储接入与团队访问控制将在后续阶段交付。届时业务侧仍沿用「资料版本 + 图号 + 相对资源键」体系：API 在校验用户对文档的访问权限后，从私有桶读取对象或签发短期签名 URL；持久化 Markdown 继续保留相对链接，以便随时离线导出与归档；RAGFlow 的索引和图片副本可继续沿用。

---

## 四、手动连接已有 RAGFlow 测试库（仅检索）

如果你已经在 RAGFlow 界面手动上传并解析了文档，只想用本项目的 CLI 复现单文档检索基线：

1. 在 RAGFlow 中新建测试知识库并绑定已登记的 Embedding，上传 `examples/first-document/published.md` 并触发解析；待解析完成后，打开文件确认至少存在一个包含“A-07”的分块。
2. 在项目根目录的 `.env` 中填入 `RAGFLOW_URL`、`RAGFLOW_API_KEY`（须具备该库读取权限）、`RAGFLOW_DATASET_ID` 和 `RAGFLOW_DOCUMENT_ID`（查询 ID 的方式见 [实施 SOP 第 3 节](EcoAgri-RAG-SOP.md#3-phase-0现有环境和接口调查)）。
3. 执行检索命令：

```bash
uv run --locked eco-agri retrieve '示范园北区观察点的坐标是什么？'
```

- **预期结果**：返回包含原句的 JSON 分块列表，结果可与 RAGFlow 界面的「检索测试」对照。CLI 直接调用 Retrieval 接口，每次查询均不带聊天历史。
- **排错参考**：
  - 返回空数组 `[]`：该次查询在当前阈值与参数下未命中。
  - 缺少配置或 Key 格式无效：根据终端报错中的环境变量名检查 `.env`。
  - HTTP 401 / 403：检查 API Key 有效性及对该知识库的访问权限。
  - 返回内容与目标文档不符：核对 `.env` 中的知识库 ID 和文档 ID。
  - **安全提示**：CLI 输出可能包含资料原文，请仅在受控授权环境中查看。调整 `config/app.yaml` 中的检索参数后，可用同一问题重跑对比效果。

---

## 五、常用 CLI 命令与本地 API 速查

### CLI 命令（`uv run --locked eco-agri <子命令>`）

所有命令均支持全局参数 `--root <目录>` 以临时指定本次使用的归档根目录。

| 子命令 | 用途 | 常用示例 |
|---|---|---|
| `archive` | 手动将三份文件归档为新版本 | `eco-agri archive --original a.txt --converted b.md --published c.md` |
| `verify` | 校验指定版本清单、主文件与附件 SHA-256 | `eco-agri verify <UUID>` |
| `backup` | 备份指定版本到 `ECOAGRI_BACKUP` 并校验 | `eco-agri backup <UUID>` |
| `serve` | 启动本地只读查看器（默认 `127.0.0.1:8081`） | `eco-agri serve` |
| `prepare` | 调用 MinerU 转换原件并生成带图注的发布候选稿 | `eco-agri prepare 'sample.pdf'`（省略文件名则批量处理） |
| `review` | 将人工修改后的 Markdown 保存为新版本（缺图时交互确认） | `eco-agri review <UUID> reviewed.md`（脚本跳过确认加 `--accept-missing-images`） |
| `publish` | 发布指定版本到 RAGFlow 并绑定图片分片 | `eco-agri publish <UUID>`（失败重试加 `--retry-parse`） |
| `retrieve` | 对指定版本或 `.env` 配置的单份文档执行检索 | `eco-agri retrieve --revision <UUID> '你的问题'` |

### 本地只读查看器 API（`eco-agri serve`）

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/health/live` | 检查查看器进程存活状态 |
| `GET` | `/docs` | FastAPI 交互式调试页 |
| `GET` | `/api/v1/revisions/{revision}` | 获取版本清单与文件校验值 |
| `GET` | `/api/v1/revisions/{revision}/files/{role}` | 查看 `converted`/`published` 文本，或下载 `original` 原件 |
| `GET` | `/api/v1/revisions/{revision}/images` | 列出该版本的图号、页码、转换原稿行号和预览 URL |
| `GET` | `/api/v1/revisions/{revision}/images/{figure_id}` | 按图号校验并读取对应图片 |

---

## 六、在 VS Code 中调试

用 VS Code 打开项目根目录，安装并启用 **Python Debugger** 扩展，先在根目录运行一次 `uv sync --locked`。项目自带的调试配置会自动使用 `.venv` 并加载项目根目录的 `.env`：

- **EcoAgri: prepare → verify**：在「运行和调试」面板选中该配置，打好断点后按 `F5`。默认文件名为 `豆类蔬菜.pdf`（可改为原件目录中的其他文件名）。转换成功后会自动将同一 UUID 传给 `verify`，终端依次输出 UUID 和 `OK`；若失败，按终端报错修复后重跑即可。
- **EcoAgri: verify**：选中后按 `F5` 并输入已有版本 UUID，单独校验归档完整性。

---

## 七、配置文件说明

| 文件位置 | 管理内容与使用约定 |
|---|---|
| 项目根目录 `.env` | 真实 API Key、内部服务地址、知识库/文档/算子 ID、数据库 DSN、归档与备份路径。权限设为 `0600`，由 Git 忽略；同名系统环境变量优先级更高 |
| [.env.example](.env.example) | 可提交的环境变量模板与无敏感信息的演示值。复制为 `.env` 后按需填写，离线演练仅需归档相关配置 |
| [config/app.yaml](config/app.yaml) | 可共享的应用配置：本地查看器监听地址、检索参数、转换输入输出目录、视觉模型名、超时重试预算及图片分片请求体上限 |
| [config/operator.yaml](config/operator.yaml) | 算子维护工具使用的领域实体/关系类型、抽取与重分片规则及超时设置（只读现场观察值记录在 [现场审核报告](docs/ragflow-review.md)） |

---

开发与代码审核请遵循项目规范：[仓库约定](AGENTS.md) · [项目开发规范](docs/development-standards.md) · [代码注释规范](docs/code-comments.md)
