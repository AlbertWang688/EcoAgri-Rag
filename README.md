# EcoAgri-RAG

生态农业证据问答项目。当前可用 MinerU 转换文档，生成带图片说明的 Markdown，经人工审核后发布到 RAGFlow 分片和检索。原件、转换原稿、发布稿和附件按版本归档，可独立备份校验。跨资料问答、视频定位和团队权限在后续阶段交付。[实施 SOP](EcoAgri-RAG-SOP.md) · [现场管道和算子审核](docs/ragflow-review.md)

## 第一次运行

在含本 README 的项目根目录操作。需要 Python 3.11 或更新版本及 uv，示例命令适用于 macOS/Linux 的 zsh、bash。

```bash
test -f .env || (umask 077 && cp .env.example .env)
uv sync --locked
uv run --locked pytest -q
REV=$(uv run --locked eco-agri archive \
  --original examples/first-document/source.txt \
  --converted examples/first-document/converted.md \
  --published examples/first-document/published.md)
echo "$REV"
uv run --locked eco-agri verify "$REV"
```

预期打印新的资料版本 UUID，然后显示 `OK`。教学样本提供三份输入。对真实资料，分别传入原件、转换出的 UTF-8 Markdown 和人工审核过的清洗稿。每次归档产生一个新版本。归档和审核输入使用常规文件，传入 `.env` 或文件符号链接时会报错。

在另一终端进入同一目录运行查看器。

```bash
uv run --locked eco-agri serve
```

按默认配置打开 [API 调试页](http://127.0.0.1:8081/docs)。展开 `GET /api/v1/revisions/{revision}/files/{role}`，点 **Try it out**，输入刚得到的 UUID。选择 `converted` 或 `published`，点 **Execute** 查看 Markdown。两版都应有“A-07”，只有转换原稿保留“第 1 页”。用请求 URL 在浏览器中打开可直接查看文本，选择 `original` 可下载原件。另一个 GET 接口可看文件名和校验值。按 Ctrl+C 停止服务。

## 备份和独立恢复演练

在保留 `REV` 的终端运行以下命令。练习用临时目录模拟备份盘和恢复位置，生产部署应在 .env 的 `ECOAGRI_BACKUP` 填独立受控存储。

```bash
BACKUP_TEST_DIR=$(mktemp -d)
RESTORE_TEST_DIR=$(mktemp -d)
ECOAGRI_BACKUP="$BACKUP_TEST_DIR" uv run --locked eco-agri backup "$REV"
cp -R "$BACKUP_TEST_DIR/$REV" "$RESTORE_TEST_DIR/"
uv run --locked eco-agri --root "$RESTORE_TEST_DIR" verify "$REV"
```

预期两次显示 `OK`。备份只复制版本清单、三份主文件和清单登记的附件，复制后会校验 SHA-256。清单外文件会跳过，登记路径中的符号链接会报错。重复备份同一版本会核对已有副本，旧副本含清单外项目时请改用独立的空备份目录。保留独立临时目录直至验收结束。长期使用时直接执行 `uv run --locked eco-agri backup "$REV"`。

## 转换文档、审核并发布到 RAGFlow

1. 在 `config/app.yaml` 的 `ingestion` 下设置输入和输出目录。CLI 将相对目录解析到当前工作目录，项目约定从含 `README.md` 和 `pyproject.toml` 的项目根目录运行。
   - `source_dir: var/inbox` 指向 `<项目根目录>/var/inbox`。把待 MinerU 解析的原始文档放在这里。
   - `output_dir: var/archive` 指向 `<项目根目录>/var/archive`。转换后，每份资料的原件副本、Markdown 和图片存入该目录下的 `<UUID>/`。
   - 实际业务目录可在项目根目录的 `.env` 用 `ECOAGRI_SOURCE_DIR` 和 `ECOAGRI_ARCHIVE` 覆盖。可填写相对路径或绝对路径。两个目录须独立，且不能互相包含。
2. 在 `.env` 填写 `MINERU_URL` 和实例要求的 `MINERU_API_KEY`。设置 `ECOAGRI_VISION_URL` 为提供 OpenAI 兼容 `chat/completions` 的 API 根地址，并填写 `ECOAGRI_VISION_API_KEY`。模型在 `ingestion.vision_model` 指定，示例为 `deepseek-flash`。所选接口必须支持图片输入，并有权处理该资料。正文没有图片的文档无需视觉服务。
3. 把一份允许测试的小文档放入原件目录，运行下面的命令。支持 MinerU 4.x Tasks API 的 PDF、Office、图片和其他文档格式，具体取决于部署。文件名省略时批量处理目录第一层的支持格式；每个成功项输出一个 UUID。

```bash
REV=$(uv run --locked eco-agri prepare 'sample.pdf')
uv run --locked eco-agri verify "$REV"
```

预期输出目录出现 `<UUID>/converted.md`、`published.md`、`figures.json`，以及 MinerU 返回的 `images/` 和 `mineru/` 附件。使用 Markdown 查看器打开本地 `published.md`，逐图检查相对链接、图号、原页和说明。原有图注保留，新增图注写入正文。页码来自 MinerU，无法定位的图片留空；图片可能是从原页裁切的区域。转换或生成说明失败时重跑原命令，会复用已知 MinerU 任务、下载结果或成功说明。

MinerU 任务状态查询遇到连接超时或读取超时时，按 `ingestion.poll_seconds` 等待后重试同一任务 ID 的 GET 请求。每次查询默认最多重试 2 次，由 `ingestion.mineru_task_query_retries` 设置，范围为 0 到 5。重试计入解析总等待时间。尝试次数用尽时，终端会报告最后一次超时的阶段并保留任务 ID。服务恢复后，从终端或 VS Code 重跑原命令即可续查。

同一图片在原稿出现多次时，每处都有独立图号和说明，共用同一份图片文件及生成说明。`figures.json` 记录各处在 `converted.md` 中所在块的末行行号。旧版 `prepare` 合并了重复引用时，重跑同一条 `prepare` 命令会生成新版本，并复用可用的转换结果与图注缓存。对新版本重新审核后再发布。

需要修改时，先复制 `published.md`，在副本修改正文或图注。保留每条图片说明的图号和末尾图片链接。以下命令生成新的可校验版本。

```bash
REV=$(uv run --locked eco-agri review "$REV" reviewed.md)
```

4. 在 RAGFlow 创建测试知识库，配置可用 Embedding。在 `.env` 填写 `RAGFLOW_URL`、`RAGFLOW_API_KEY`、`RAGFLOW_DATASET_ID`。审核通过后执行发布。项目会按该文档实际绑定选择内置分片接口或已发布数据管道，再用图片分片 API 绑定图注和图片。

```bash
uv run --locked eco-agri publish "$REV"
uv run --locked eco-agri retrieve --revision "$REV" '图中呈现了什么？'
```

预期发布返回 `READY` 和图片分片数量。`publish` 和 `retrieve --revision` 都会核对目标知识库中的 Markdown 与本地发布稿 SHA-256 一致、正文已完成分片且至少有一个启用的正文分片，以及每个预期图片分片均已启用并带 `image_id`。正文块全部删除或禁用时，两条命令都会报错，可在测试库恢复或启用正文块后重试。远端同名文件校验失败时，先核对测试库中的文件。缺失图片分片时重跑 `publish`，分片被禁用时先按报错图号在测试库中核对并启用。正文分片明确失败或取消时，排查服务后可使用 `publish "$REV" --retry-parse` 重试这一份文档。

上传或重跑正文分片前，`publish` 会检查图片分片请求体的大小，包含 Base64 图片、UTF-8 图注和 JSON 字段。`config/app.yaml` 的 `ingestion.ragflow_image_max_body_bytes` 默认 `1048576` 字节，对应 RAGFlow v1.0 的默认 JSON 上限。部署时填 RAGFlow 的 `MAX_JSON_CONTENT_LENGTH` 与反向代理限制中的较小值。超过上限会报告图号、请求体大小和上限，并停止远端写入。缩小原资料中的图片后重新转换审核，或核对目标服务的有效上限后重试。

检索返回同版本的 JSON 分块，可核对图注和 `image_id`。在 RAGFlow 聊天助手绑定测试库并打开引用，用图注中可辨识的内容提问，核对回答引用了图片分片且界面加载了对应图片。普通正文分片可以命中同一图注，原生聊天出图取决于回答是否引用带图的分片。

### 在 VS Code 中调试转换和校验

用 VS Code 打开项目根目录，启用 Python Debugger 扩展，在项目根目录运行 `uv sync --locked`。调试配置使用 uv 创建的 `.venv`，并由应用读取项目根目录的 `.env`。

- 在「运行和调试」选择 **EcoAgri: prepare → verify**，设好断点后按 F5。文件名默认是 `豆类蔬菜.pdf`，可改成原件目录中的其他文件名。转换成功后，调试会话将同一 UUID 传给 `verify`，终端依次显示 UUID 和 `OK`。转换失败时按终端报错修复后重跑。
- 校验已有版本时，选择 **EcoAgri: verify**，按 F5 并输入版本 UUID。

### 本地显示和未来对象存储

运行 `uv run --locked eco-agri serve`。从本地 API 调试页调用 `GET /api/v1/revisions/{revision}/images`，获取图号、原页、转换原稿图片所在块的末行行号和查看 URL。早期版本的行号字段为空。把 URL 路径拼到本地查看器的浏览器地址后即可预览图片。API 根据图号查归档中的相对资源键，并校验图片内容。RAGFlow 自带聊天读取的是它的图片分片副本。[本地 API 调试页](http://127.0.0.1:8081/docs)

新归档和 `review` 生成的版本按完整图片的 SHA-256 去重。同一个归档根目录内，内容逐字节相同的图片共用 `.objects/sha256/` 下一个只读文件。各版本的 `images/` 相对路径通过硬链接保留，仍可直接在 Markdown 查看器打开。文件系统缺少硬链接支持时保存独立副本。已有归档可直接读取。备份把该版本的图片复制成独立文件，恢复时带上版本目录即可。

迁移到对象存储时，业务侧继续使用资料版本、图号和相对资源键，图片 API 在校验文档访问权限后从私有桶读取，或返回短期签名地址。持久 Markdown 保留相对链接，离线归档仍可连同 `images/` 一起复制。RAGFlow 的索引和图片副本可以沿用。当前实现使用本地磁盘，本地查看器绑定回环地址。对象存储接入和团队访问控制属于后续开发。

## 手动连接自己的 RAGFlow 测试库

1. 在 RAGFlow 新建测试知识库，绑定已登记的 Embedding，上传 `examples/first-document/published.md` 并解析。等到解析成功，点文件确认至少有一个包含“A-07”的分块。
2. 用编辑器打开本机项目根目录 .env，填写 `RAGFLOW_URL`、有测试库访问权的 `RAGFLOW_API_KEY`、`RAGFLOW_DATASET_ID`、`RAGFLOW_DOCUMENT_ID`。后两者要指向刚解析的测试样本。操作入口和查询 ID 的方法见 SOP 第 3 节。
3. 执行以下命令。预期返回含原句的 JSON 分块，可对照 RAGFlow 的「检索测试」。CLI 直接请求 retrieval 接口，每次运行都没有聊天历史。

```bash
uv run --locked eco-agri retrieve '示范园北区观察点的坐标是什么？'
```

空数组表示该次未命中。缺配置或 Key 格式无效时查看报错中的变量名，401/403 查 Key 和授权，资料不符先核对库和文件 ID。CLI 输出可能含原文，只在授权环境查看。调整检索参数后重跑，在同一题下比较结果。

## 配置放在哪里

| 位置 | 内容 |
|---|---|
| 项目根目录的 .env | API Key、内部服务地址、资料和算子 ID、数据库 DSN、归档与备份位置。仅本机所有者可读写，Git 忽略。环境变量可覆盖同名值 |
| [.env.example](.env.example) | 可提交的键名模板及演示相对路径。复制后按需填写，离线演练只需归档位置 |
| [config/app.yaml](config/app.yaml) | 本地查看器、检索参数、转换输入和输出的演示目录、模型名、超时及图片分片请求体上限 |
| [config/operator.yaml](config/operator.yaml) | 算子管理工具使用的领域类型、抽取/重分片规则和超时。只读现场审核的观察值在审核记录中 |

团队服务和 PostgreSQL 接入在后续阶段交付。开发与审核遵循项目规范。[仓库约定](AGENTS.md) · [项目开发规范](docs/development-standards.md) · [代码注释规范](docs/code-comments.md)
