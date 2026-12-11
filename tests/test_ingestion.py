import asyncio
import base64
import io
import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
from zipfile import ZipFile

import httpx
import pytest

from eco_agri import cli, ingestion_http, retrieval
from eco_agri.api import create_app
from eco_agri.archive import archive, backup, verify
from eco_agri.ingestion import prepare, publish, review
from eco_agri.media import image_references, unpack
from eco_agri.settings import Ingestion, ingestion_dirs, settings


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aU6kAAAAASUVORK5CYII="
)
SOURCE = b"%PDF-synthetic test input only"
ENV = {
    "MINERU_URL": "https://mineru.test.invalid",
    "MINERU_API_KEY": "mineru-fixture",
    "ECOAGRI_VISION_URL": "https://vision.test.invalid/v1",
    "ECOAGRI_VISION_API_KEY": "vision-fixture",
    "RAGFLOW_URL": "https://ragflow.test.invalid",
    "RAGFLOW_API_KEY": "ragflow-fixture",
    "RAGFLOW_DATASET_ID": "dataset-fixture",
}
DOC_ID = "doc-fixture"
DOC_LIST = "/api/v1/datasets/dataset-fixture/documents"
DOCUMENT = f"{DOC_LIST}/{DOC_ID}"
CHUNKS = f"{DOCUMENT}/chunks"


def zip_bytes(members: dict[str, str | bytes]) -> bytes:
    data = io.BytesIO()
    with ZipFile(data, "w") as zipped:
        for name, content in members.items():
            zipped.writestr(name, content)
    return data.getvalue()


class FakeServices:
    """模拟单份资料的转换和发布服务，区分远端拒绝写入和写入成功但客户端丢失回执。"""
    def __init__(self, *, pipeline=True, has_images=True, repeat_image=False, image=PNG):
        self.pipeline = pipeline
        self.has_images = has_images
        self.repeat_image = repeat_image
        self.image = image
        self.image_body_limit = 1 << 20
        self.image_request_sizes = []
        self.task_creates = self.uploads = self.vision_calls = self.parse_calls = 0
        self.rag_uploads = self.image_posts = 0
        self.filename = ""
        self.markdown = b""
        self.run = "UNSTART"
        self.chunks = []
        self.fail_vision = False
        self.drop_rag_upload = False
        self.drop_image_response = False
        self.reject_image_post = False
        self.disable_new_image = False

    def respond(self, request: httpx.Request):
        path = request.url.path
        method = request.method
        header = request.headers.get("authorization")
        host = request.url.host
        data = lambda: json.loads(request.read())
        ok = lambda payload=None: httpx.Response(200, json={"code": 0, "data": payload})

        if host == "mineru.test.invalid":
            assert header == "Bearer mineru-fixture"
            if path == "/v1/tasks" and method == "POST":
                self.task_creates += 1
                assert data()["files"][0]["bytes"] == len(SOURCE)
                assert data()["output_formats"] == ["default"]
                return httpx.Response(202, json={"task_id": "one", "status": "queued", "files": []})
            if path == "/v1/tasks/one":
                file = (
                    {"status": "completed", "result_url": "https://storage.test.invalid/result"} if self.uploads else
                    {"upload": {"url": "https://storage.test.invalid/put", "headers": {"X-Signed": "fixture"}}}
                )
                return httpx.Response(200, json={"status": "running", "files": [file]})
        if host == "storage.test.invalid":
            assert header is None
            if path == "/put":
                assert method == "PUT" and request.headers["x-signed"] == "fixture"
                assert request.read() == SOURCE
                self.uploads += 1
                return httpx.Response(204)
            members = {"result/markdown.md": "# 索引样本\n\n测试区 A-07。\n"}
            if self.has_images:
                members["result/markdown.md"] += "\n![原图](images/page_3_image_0.png)\n"
                members["result/images/page_3_image_0.png"] = self.image
                members["result/structured_content.json"] = '{"pages":[{"page_idx":3}]}'
                if self.repeat_image:
                    members["result/markdown.md"] += "\n## 第二处\n\n![复用](images/page_3_image_0.png)\n"
                    members["result/content_list.json"] = json.dumps([
                        {"img_path": "images/page_3_image_0.png", "page_idx": page} for page in (3, 7)
                    ])
            return httpx.Response(200, content=zip_bytes(members))
        if host == "vision.test.invalid":
            assert path == "/v1/chat/completions" and header == "Bearer vision-fixture"
            self.vision_calls += 1
            assert data()["model"] == "deepseek-flash"
            image_url = data()["messages"][0]["content"][1]["image_url"]["url"]
            assert base64.b64decode(image_url.removeprefix("data:image/png;base64,")) == self.image
            if self.fail_vision:
                return httpx.Response(503, json={"error": "hidden-fixture-detail"})
            return httpx.Response(200, json={"choices": [{"message": {"content": "图中可见示范园的种植布局。"}}]})
        assert host == "ragflow.test.invalid"
        assert header == "Bearer ragflow-fixture"
        if path == DOC_LIST and method == "GET":
            requested_name = request.url.params["keywords"]
            docs = []
            if requested_name == self.filename:
                docs = [{"id": DOC_ID, "name": self.filename, "ingestion_status": self.run,
                         "chunk_count": len(self.chunks)}]
                if self.pipeline:
                    docs[0]["pipeline_id"] = "pipeline-fixture"
            return ok({"docs": docs})
        if path == DOC_LIST and method == "POST":
            self.rag_uploads += 1
            body = request.read()
            assert b'name="file"; filename="ecoagri-' in body
            self.filename = body.split(b'filename="', 1)[1].split(b'"', 1)[0].decode()
            self.markdown = body.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
            assert "A-07" in body.decode()
            if self.has_images:
                assert "图片说明（图-001）" in body.decode()
            assert b"data:image/" not in body
            if self.drop_rag_upload:
                self.drop_rag_upload = False
                raise httpx.ReadTimeout("simulated lost receipt", request=request)
            return ok([{"id": DOC_ID}])
        if path == DOCUMENT and method == "GET":
            return httpx.Response(200, content=self.markdown, headers={"Content-Type": "application/octet-stream"})
        if path in {"/api/v1/documents/ingest", "/api/v1/datasets/dataset-fixture/chunks"}:
            self.parse_calls += 1
            expected = ({"doc_ids": [DOC_ID], "run": "1", "delete": self.run in {"FAILED", "STOPPED"}} if self.pipeline
                        else {"document_ids": [DOC_ID]})
            assert data() == expected
            self.run = "COMPLETED"
            self.chunks = [{"id": "text", "content": "A-07", "image_id": "", "available": True,
                            "doc_type_kwd": "text"}]
            return ok()
        if path == CHUNKS and method == "GET":
            return ok({"chunks": self.chunks})
        if path == CHUNKS and method == "POST":
            self.image_posts += 1
            body_size = len(request.read())
            self.image_request_sizes.append(body_size)
            if body_size > self.image_body_limit:
                return httpx.Response(413)
            assert base64.b64decode(data()["image_base64"]) == self.image
            if self.reject_image_post:
                return httpx.Response(503)
            chunk = {"id": f"image-{self.image_posts}", "content": data()["content"], "image_id": "native-image"}
            self.chunks.append({**chunk, "available": not self.disable_new_image, "doc_type_kwd": "image"})
            if self.drop_image_response:
                self.drop_image_response = False
                raise httpx.ReadTimeout("simulated lost image receipt", request=request)
            return ok({"chunk": chunk})
        pytest.fail(f"Unexpected fixture API {method} {path}")


def test_prepare_review_publish_recover_and_display(tmp_path, monkeypatch, capsys):
    root = tmp_path / "archive"
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    source = inbox / "fixture.pdf"
    source.write_bytes(SOURCE)
    options = Ingestion(poll_seconds=0.001)
    fake = FakeServices()
    fake.fail_vision = True
    transport = httpx.MockTransport(fake.respond)
    with httpx.Client(transport=transport) as http:
        with pytest.raises(ValueError, match="HTTP 503") as error:
            prepare(http, ENV, options, root, source)
        assert "hidden-fixture-detail" not in str(error.value)
        assert not [entry for entry in root.iterdir() if not entry.name.startswith(".")]
        fake.fail_vision = False
        revision = prepare(http, ENV, options, root, source)
        assert prepare(http, ENV, options, root, source) == revision
        assert (fake.task_creates, fake.uploads, fake.vision_calls) == (1, 1, 2)

        directory = root / str(revision)
        assert (directory / "images/page_3_image_0.png").read_bytes() == PNG
        assert (directory / "mineru/structured_content.json").is_file()
        assert "图片说明" not in (directory / "converted.md").read_text()
        markdown = (directory / "published.md").read_text()
        assert "图片说明（图-001）：图中可见示范园的种植布局。（原文第 4 页）" in markdown
        assert "[查看图-001](images/page_3_image_0.png)" in markdown
        verify(root, revision)
        backup(root, tmp_path / "backup", revision)
        verify(tmp_path / "backup", revision)

        edited = tmp_path / "edited.md"
        edited.write_text(markdown.replace("图中可见示范园的种植布局。", "审核后的种植布局。"))
        reviewed = review(root, revision, edited)
        verify(root, reviewed)
        assert reviewed != revision
        relative_image = "images/page_3_image_0.png"
        assert (root / str(reviewed) / relative_image).samefile(directory / relative_image)

        # 模拟写入已落到远端但回执丢失。重跑必须通过查找和分片列表接续，避免重复提交。
        fake.drop_rag_upload = True
        with pytest.raises(ValueError, match="上传发布稿连接失败"):
            publish(http, ENV, options, root, reviewed)
        fake.drop_image_response = True
        with pytest.raises(ValueError, match="写入图片分片连接失败"):
            publish(http, ENV, options, root, reviewed)
        result = publish(http, ENV, options, root, reviewed)
        assert result == {"revision": str(reviewed), "status": "READY", "image_chunks": 1}
        assert (fake.rag_uploads, fake.parse_calls, fake.image_posts) == (1, 1, 1)
        assert "审核后的种植布局" in fake.chunks[-1]["content"]

    async def check_api():
        transport = httpx.ASGITransport(app=create_app(root))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/health/live")).json() == {"status": "ok"}
            assert (await client.get("/docs")).status_code == 200
            prefix = f"/api/v1/revisions/{reviewed}"
            item = (await client.get(prefix + "/images")).json()[0]
            assert item["page"] == 4
            assert item["source_block_end_line"] == 5
            image = await client.get(item["url"])
            assert image.content == PNG and image.headers["content-type"] == "image/png"
            assert (await client.get(prefix + "/images/unknown")).status_code == 404
            assert "审核后的种植布局" in (await client.get(prefix + "/files/published")).text
            corrupt = tmp_path / "corrupt.png"
            corrupt.write_bytes(b"corrupt")
            corrupt.replace(root / str(reviewed) / relative_image)
            assert (await client.get(item["url"])).status_code == 409
            with pytest.raises(ValueError, match="附件校验失败"):
                verify(root, reviewed)
            verify(root, revision)

    asyncio.run(check_api())

    create_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: create_client(transport=transport, **kwargs))
    monkeypatch.setattr(cli, "environment", lambda: {**ENV, "ECOAGRI_ARCHIVE": str(root)})
    resolved = []

    def search(question, env, options):
        resolved.append((question, env["RAGFLOW_DOCUMENT_ID"]))
        return [{"content": fake.chunks[-1]["content"], "image_id": "native-image"}]

    monkeypatch.setattr(retrieval, "retrieve", search)
    monkeypatch.setattr("sys.argv", ["eco-agri", "retrieve", "--revision", str(reviewed), "种植布局如何？"])
    cli.main()
    assert resolved == [("种植布局如何？", DOC_ID)]
    assert json.loads(capsys.readouterr().out)[0]["image_id"] == "native-image"


def test_text_only_cli_uses_builtin_chunking_and_configured_paths(tmp_path, monkeypatch, capsys):
    root = tmp_path / "output"
    inbox, selected_root = ingestion_dirs(
        Ingestion(source_dir=tmp_path, output_dir=root), {"ECOAGRI_SOURCE_DIR": str(tmp_path / "input")},
    )
    assert inbox == tmp_path / "input" and selected_root == root
    assert settings(Path(__file__).resolve().parents[1]).ingestion.vision_model == "deepseek-flash"
    inbox.mkdir()
    source = inbox / "fixture.docx"
    source.write_bytes(SOURCE)
    env = {key: value for key, value in ENV.items() if not key.startswith("ECOAGRI_VISION")}
    env.update(ECOAGRI_SOURCE_DIR=str(inbox), ECOAGRI_ARCHIVE=str(root))
    options = Ingestion(poll_seconds=0.001)
    fake = FakeServices(pipeline=False, has_images=False)
    config = settings(Path(__file__).resolve().parents[1]).model_copy(update={"ingestion": options})
    monkeypatch.setattr(cli, "settings", lambda: config)
    monkeypatch.setattr(cli, "environment", lambda: env)
    client = httpx.Client
    transport = httpx.MockTransport(fake.respond)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))
    monkeypatch.setattr("sys.argv", ["eco-agri", "prepare", "fixture.docx"])
    cli.main()
    revision = UUID(capsys.readouterr().out.strip())
    monkeypatch.setattr("sys.argv", ["eco-agri", "publish", str(revision)])
    cli.main()
    assert json.loads(capsys.readouterr().out)["image_chunks"] == 0
    assert fake.vision_calls == fake.image_posts == 0


@pytest.mark.parametrize("source_exists", [True, False])
def test_vscode_prepare_and_verify(tmp_path, monkeypatch, capsys, source_exists):
    project = Path(__file__).resolve().parents[1]
    script = project / ".vscode" / "prepare_and_verify.py"
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    source = inbox / "示例 文档.pdf"
    if source_exists:
        source.write_bytes(SOURCE)
    root = tmp_path / "archive"
    env = {**ENV, "ECOAGRI_SOURCE_DIR": str(inbox), "ECOAGRI_ARCHIVE": str(root)}
    config = settings(project).model_copy(update={"ingestion": Ingestion(poll_seconds=0.001)})
    monkeypatch.setattr(cli, "settings", lambda: config)
    monkeypatch.setattr(cli, "environment", lambda: env)
    fake = FakeServices(has_images=False)
    client = httpx.Client
    transport = httpx.MockTransport(fake.respond)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))
    monkeypatch.setattr("sys.argv", [str(script), "--", source.name])

    if source_exists:
        runpy.run_path(str(script), run_name="__main__")
        revision, result = capsys.readouterr().out.splitlines()
        assert result == "OK"
        assert (root / str(UUID(revision)) / "published.md").is_file()
    else:
        with pytest.raises(SystemExit) as exc:
            runpy.run_path(str(script), run_name="__main__")
        assert exc.value.code == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "选择的原件不存在" in captured.err
        assert fake.task_creates == 0


def test_prepare_retries_mineru_status_without_another_submit_or_upload(tmp_path):
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    root = tmp_path / "archive"
    fake = FakeServices(has_images=False)
    queries_after_upload = []

    class TimeoutBody(httpx.SyncByteStream):
        def __iter__(self):
            raise httpx.ReadTimeout("fixture response body timed out")

    def respond(request):
        if request.url.path == "/v1/tasks/one" and fake.uploads:
            queries_after_upload.append((request.method, request.url.path))
            if len(queries_after_upload) == 1:
                raise httpx.ConnectTimeout("fixture connection timed out", request=request)
            if len(queries_after_upload) == 2:
                return httpx.Response(200, stream=TimeoutBody())
        return fake.respond(request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        revision = prepare(http, ENV, Ingestion(poll_seconds=0.001), root, source)

    assert queries_after_upload == [("GET", "/v1/tasks/one")] * 3
    assert (fake.task_creates, fake.uploads) == (1, 1)
    verify(root, revision)


@pytest.mark.parametrize(
    ("timeout", "phase", "retries"),
    [(httpx.ConnectTimeout, "连接", 2), (httpx.ReadTimeout, "读取", 0)],
)
def test_prepare_reports_mineru_status_timeout_and_resumes(tmp_path, monkeypatch, capsys, timeout, phase, retries):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    source = inbox / "fixture.pdf"
    source.write_bytes(SOURCE)
    root = tmp_path / "archive"
    env = {**ENV, "ECOAGRI_SOURCE_DIR": str(inbox), "ECOAGRI_ARCHIVE": str(root)}
    options = Ingestion(poll_seconds=0.001, mineru_task_query_retries=retries)
    config = settings(Path(__file__).resolve().parents[1]).model_copy(update={"ingestion": options})
    fake = FakeServices(has_images=False)
    remaining_timeouts = retries + 1
    queries_after_upload = []

    def respond(request):
        nonlocal remaining_timeouts
        if request.url.path == "/v1/tasks/one" and fake.uploads:
            queries_after_upload.append((request.method, request.url.path))
            if remaining_timeouts:
                remaining_timeouts -= 1
                raise timeout("fixture-private-error", request=request)
        return fake.respond(request)

    client = httpx.Client
    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))
    monkeypatch.setattr(cli, "settings", lambda: config)
    monkeypatch.setattr(cli, "environment", lambda: env)

    with pytest.raises(SystemExit) as error:
        cli.main(["prepare", source.name])
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"MinerU 查询任务{phase}超时（已尝试 {retries + 1} 次）" in captured.err
    assert "fixture-private-error" not in captured.err
    assert "mineru.test.invalid" not in captured.err
    assert queries_after_upload == [("GET", "/v1/tasks/one")] * (retries + 1)
    checkpoint = next((root / ".jobs").glob("*/task"))
    assert checkpoint.read_text() == "one"

    cli.main(["prepare", source.name])
    revision = UUID(capsys.readouterr().out.strip())
    assert queries_after_upload == [("GET", "/v1/tasks/one")] * (retries + 2)
    assert (fake.task_creates, fake.uploads) == (1, 1)
    verify(root, revision)


def test_mineru_status_retry_obeys_total_deadline(monkeypatch):
    now = 0.0
    timeouts = []

    def sleep(seconds):
        nonlocal now
        now += seconds

    def respond(request):
        assert request.method == "GET" and request.url.path == "/v1/tasks/one"
        timeouts.append(request.extensions["timeout"]["read"])
        raise httpx.ReadTimeout("fixture read timed out", request=request)

    monkeypatch.setattr(ingestion_http, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep))
    options = Ingestion(request_timeout_seconds=60, task_timeout_seconds=5, poll_seconds=3)
    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        mineru = ingestion_http.MinerU(http, ENV, options)
        deadline = ingestion_http.Deadline(options, "MinerU 解析")
        with pytest.raises(ValueError, match="MinerU 解析超时"):
            mineru.task("one", deadline)

    assert timeouts == [5, 2]
    assert now == 5


def test_failed_pipeline_requires_an_explicit_retry(tmp_path):
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    root = tmp_path / "archive"
    options = Ingestion(poll_seconds=0.001)
    fake = FakeServices(has_images=False)
    with httpx.Client(transport=httpx.MockTransport(fake.respond)) as http:
        revision = prepare(http, ENV, options, root, source)
        fake.filename = f"ecoagri-{revision}.md"
        fake.markdown = (root / str(revision) / "published.md").read_bytes()
        fake.run = "FAILED"
        with pytest.raises(ValueError, match="--retry-parse"):
            publish(http, ENV, options, root, revision)
        assert fake.parse_calls == 0
        assert publish(http, ENV, options, root, revision, retry_parse=True)["status"] == "READY"
    assert fake.parse_calls == 1
    assert fake.rag_uploads == 0


@pytest.mark.parametrize("disabled", [False, True], ids=["removed", "disabled"])
def test_publish_and_retrieve_require_an_enabled_body_chunk(tmp_path, monkeypatch, capsys, disabled):
    root = tmp_path / "archive"
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    fake = FakeServices()
    options = Ingestion(poll_seconds=0.001)
    transport = httpx.MockTransport(fake.respond)
    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))
    monkeypatch.setattr(cli, "environment", lambda: {**ENV, "ECOAGRI_ARCHIVE": str(root)})
    monkeypatch.setattr(retrieval, "retrieve", lambda *args: pytest.fail("query reached retrieval API"))

    with httpx.Client() as http:
        revision = prepare(http, ENV, options, root, source)
        assert publish(http, ENV, options, root, revision)["status"] == "READY"
        if disabled:
            fake.chunks[0]["available"] = False
        else:
            fake.chunks.pop(0)
        assert fake.run == "COMPLETED" and fake.chunks[-1]["available"]
        with pytest.raises(ValueError, match="没有可用的正文分片"):
            publish(http, ENV, options, root, revision)
        assert fake.rag_uploads == fake.parse_calls == fake.image_posts == 1

    monkeypatch.setattr("sys.argv", ["eco-agri", "retrieve", "--revision", str(revision), "fixture"])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 1
    output = capsys.readouterr()
    assert "没有可用的正文分片" in output.err
    assert output.out == ""


def test_publish_checks_encoded_image_size_before_remote_writes(tmp_path, monkeypatch, capsys):
    root = tmp_path / "archive"
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    # The raw input fits within 1 MiB, but its Base64 JSON does not.
    fake = FakeServices(image=PNG.ljust(800 * 1024, b"\0"))
    transport = httpx.MockTransport(fake.respond)
    with httpx.Client(transport=transport) as http:
        revision = prepare(http, ENV, Ingestion(poll_seconds=0.001), root, source)
    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))
    monkeypatch.setattr(cli, "environment", lambda: {**ENV, "ECOAGRI_ARCHIVE": str(root)})
    monkeypatch.setattr("sys.argv", ["eco-agri", "publish", str(revision)])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "图-001" in output.err and "1048576 字节" in output.err
    assert (fake.rag_uploads, fake.parse_calls, fake.image_posts) == (0, 0, 0)
    assert fake.filename == "" and fake.run == "UNSTART"
    verify(root, revision)


def test_image_request_respects_exact_configured_limit(tmp_path):
    root = tmp_path / "archive"
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    options = Ingestion(poll_seconds=0.001)
    fake = FakeServices()
    with httpx.Client(transport=httpx.MockTransport(fake.respond)) as http:
        revision = prepare(http, ENV, options, root, source)
        markdown = (root / str(revision) / "published.md").read_text("utf-8")
        caption = markdown.split("图片说明（图-001）：", 1)[1].split(" · [查看图-001]", 1)[0]
        payload = {"content": f"图-001 · 图片证据\n{caption}", "image_base64": base64.b64encode(PNG).decode("ascii")}
        size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        lower = Ingestion(poll_seconds=0.001, ragflow_image_max_body_bytes=size - 1)
        with pytest.raises(ValueError, match=f"请求体为 {size} 字节"):
            publish(http, ENV, lower, root, revision)
        assert (fake.rag_uploads, fake.parse_calls, fake.image_posts) == (0, 0, 0)

        # A proxy limit lower than the client setting can still reject the POST.
        fake.image_body_limit = size - 1
        exact = Ingestion(poll_seconds=0.001, ragflow_image_max_body_bytes=size)
        with pytest.raises(ValueError, match="图-001.*HTTP 413"):
            publish(http, ENV, exact, root, revision)
        assert (fake.rag_uploads, fake.parse_calls, fake.image_posts) == (1, 1, 1)

        fake.image_body_limit = size
        assert publish(http, ENV, exact, root, revision)["status"] == "READY"
        assert fake.image_request_sizes == [size, size]
        assert publish(http, ENV, lower, root, revision)["status"] == "READY"
        assert (fake.rag_uploads, fake.parse_calls, fake.image_posts) == (1, 1, 2)


def test_review_rejects_dotenv_symlink(tmp_path):
    root = tmp_path / "archive"
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    fake = FakeServices(has_images=False)
    with httpx.Client(transport=httpx.MockTransport(fake.respond)) as http:
        revision = prepare(http, ENV, Ingestion(poll_seconds=0.001), root, source)
    dotenv = tmp_path / ".env"
    dotenv.write_text("FIXTURE_ONLY=placeholder\n", encoding="utf-8")
    reviewed = tmp_path / "reviewed.md"
    reviewed.symlink_to(dotenv)
    with pytest.raises(ValueError, match="符号链接") as error:
        review(root, revision, reviewed)
    assert "FIXTURE_ONLY" not in str(error.value)
    assert [item.name for item in root.iterdir() if not item.name.startswith(".")] == [str(revision)]


def test_revision_retrieval_requires_matching_markdown_and_available_images(tmp_path, monkeypatch, capsys):
    root = tmp_path / "archive"
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    options = Ingestion(poll_seconds=0.001)
    fake = FakeServices()
    transport = httpx.MockTransport(fake.respond)
    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))
    monkeypatch.setattr(cli, "environment", lambda: {**ENV, "ECOAGRI_ARCHIVE": str(root)})
    queries = []

    def search(question, env, options):
        queries.append(env["RAGFLOW_DOCUMENT_ID"])
        return []

    monkeypatch.setattr(retrieval, "retrieve", search)
    with httpx.Client() as http:
        revision = prepare(http, ENV, options, root, source)
        monkeypatch.setattr("sys.argv", ["eco-agri", "retrieve", "--revision", str(revision), "fixture"])

        def assert_rejected(message):
            with pytest.raises(SystemExit) as error:
                cli.main()
            assert error.value.code == 1
            assert message in capsys.readouterr().err
            assert queries == []

        fake.reject_image_post = True
        with pytest.raises(ValueError, match="写入图片分片失败（HTTP 503）"):
            publish(http, ENV, options, root, revision)
        assert fake.run == "COMPLETED"
        assert_rejected("图-001 的 RAGFlow 图片分片尚未就绪")

        original = fake.markdown
        fake.markdown = original.replace(b"A-07", b"B-08")
        fake.reject_image_post = False
        assert_rejected("SHA-256 与本地版本不一致")
        with pytest.raises(ValueError, match="SHA-256 与本地版本不一致"):
            publish(http, ENV, options, root, revision)
        assert fake.image_posts == 1
        assert fake.rag_uploads == fake.parse_calls == 1

        fake.markdown = original
        fake.disable_new_image = True
        with pytest.raises(ValueError, match="图-001 的 RAGFlow 图片分片不可用"):
            publish(http, ENV, options, root, revision)
        assert_rejected("图-001 的 RAGFlow 图片分片不可用")
        with pytest.raises(ValueError, match="图-001 的 RAGFlow 图片分片不可用"):
            publish(http, ENV, options, root, revision)
        assert fake.image_posts == 2

        fake.chunks[-1]["available"] = True
        assert publish(http, ENV, options, root, revision)["status"] == "READY"
        cli.main()
        assert json.loads(capsys.readouterr().out) == []
        assert queries == [DOC_ID]
        assert fake.image_posts == 2


def test_repeated_image_keeps_each_occurrence_and_upgrades_older_preparation(tmp_path):
    root = tmp_path / "archive"
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    options = Ingestion(poll_seconds=0.001)
    fake = FakeServices(repeat_image=True)
    with httpx.Client(transport=httpx.MockTransport(fake.respond)) as http:
        revision = prepare(http, ENV, options, root, source)
        directory = root / str(revision)
        converted = directory / "converted.md"
        markdown = (directory / "published.md").read_text("utf-8")
        mapping = json.loads((directory / "figures.json").read_text("utf-8"))
        assert [(row["id"], row["page"], row["source_block_end_line"]) for row in mapping["figures"]] == [
            ("图-001", 4, 5), ("图-002", 8, 9),
        ]
        assert len({row["key"] for row in mapping["figures"]}) == 1
        assert markdown.index("图-001") < markdown.index("第二处") < markdown.index("图-002")
        assert fake.vision_calls == 1

        # Reproduce the files written by the older preparation logic.
        old_markdown = tmp_path / "old.md"
        old_markdown.write_text(markdown.split("图片说明（图-002）", 1)[0], encoding="utf-8")
        old_index = tmp_path / "old.json"
        first = dict(mapping["figures"][0])
        del first["source_block_end_line"]
        old_index.write_text(json.dumps({"figures": [first]}), encoding="utf-8")
        old = archive(root, source, converted, old_markdown,
                      attachments={"figures.json": old_index, first["key"]: directory / first["key"]})
        checkpoint, = (root / ".jobs").glob("*/revision")
        checkpoint.write_text(str(old), encoding="utf-8")

        regenerated = prepare(http, ENV, options, root, source)
        assert regenerated not in {revision, old}
        assert prepare(http, ENV, options, root, source) == regenerated
        verify(root, old)
        assert (root / str(regenerated) / "published.md").read_text("utf-8") == markdown
        assert fake.task_creates == fake.uploads == fake.vision_calls == 1
        assert publish(http, ENV, options, root, regenerated)["image_chunks"] == 2
        assert [row["content"].split(" · ")[0] for row in fake.chunks[1:]] == ["图-001", "图-002"]


def test_unsafe_zip_and_markdown_image_boundaries(tmp_path):
    zipped = tmp_path / "unsafe.zip"
    zipped.write_bytes(zip_bytes({"markdown.md": "before", "../escape": b"bad"}))
    with pytest.raises(ValueError, match="不安全路径"):
        unpack(zipped, tmp_path / "out")
    assert not (tmp_path / "escape").exists()

    markdown = (
        "<table>\n<tr><td><img src=\"images/chart.png\"></td></tr>\n</table>\n\n"
        "~~~md\n![fixture](images/code.png)\n~~~\n\n"
        "![ref][diagram]\n\n[diagram]: images/diagram.png\n"
    )
    assert list(image_references(markdown)) == [(3, "images/chart.png"), (9, "images/diagram.png")]


def test_review_prompts_and_updates_figures_when_images_removed(tmp_path, monkeypatch, capsys):
    root = tmp_path / "archive"
    source = tmp_path / "fixture.pdf"
    source.write_bytes(SOURCE)
    options = Ingestion(poll_seconds=0.001)
    fake = FakeServices(repeat_image=True)
    transport = httpx.MockTransport(fake.respond)
    with httpx.Client(transport=transport) as http:
        revision = prepare(http, ENV, options, root, source)

    original_md = (root / str(revision) / "published.md").read_text("utf-8")
    # 模拟审核时删除无用的第二处图片及其说明。
    trimmed = tmp_path / "reviewed.md"
    trimmed.write_text(original_md.split("\n## 第二处", 1)[0] + "\n", encoding="utf-8")

    # 直接调用 review 且不传确认回调时，报错并指出缺失图号和图片相对链接。
    with pytest.raises(ValueError, match=r"图-002 \(images/page_3_image_0\.png\)"):
        review(root, revision, trimmed)

    monkeypatch.setattr(cli, "environment", lambda: {**ENV, "ECOAGRI_ARCHIVE": str(root)})

    class FakeStdin(io.StringIO):
        def __init__(self, text: str, *, tty: bool):
            super().__init__(text)
            self._tty = tty

        def isatty(self) -> bool:
            return self._tty

    # 1. 非交互终端未传 --accept-missing-images 时，拒绝静默删除并列出缺失链接。
    monkeypatch.setattr("sys.stdin", FakeStdin("", tty=False))
    with pytest.raises(SystemExit) as error:
        cli.main(["review", str(revision), str(trimmed)])
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "图-002：images/page_3_image_0.png" in captured.err
    assert "--accept-missing-images" in captured.err

    # 2. 交互终端输入 n 时，取消归档且不产生新版本。
    monkeypatch.setattr("sys.stdin", FakeStdin("n\n", tty=True))
    with pytest.raises(SystemExit) as error:
        cli.main(["review", str(revision), str(trimmed)])
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "图-002：images/page_3_image_0.png" in captured.err
    assert "已取消审核归档" in captured.err
    assert [item.name for item in root.iterdir() if not item.name.startswith(".")] == [str(revision)]

    # 3. 交互终端输入 y 时，以审核稿为准生成新版本，stdout 仅输出新 UUID，figures.json 同步移除已删图片。
    monkeypatch.setattr("sys.stdin", FakeStdin("y\n", tty=True))
    cli.main(["review", str(revision), str(trimmed)])
    captured = capsys.readouterr()
    assert "图-002：images/page_3_image_0.png" in captured.err
    reviewed = UUID(captured.out.strip())
    assert reviewed != revision
    verify(root, reviewed)
    mapping = json.loads((root / str(reviewed) / "figures.json").read_text("utf-8"))
    assert mapping["vision_model"] == "deepseek-flash"
    assert [row["id"] for row in mapping["figures"]] == ["图-001"]

    with httpx.Client(transport=transport) as http:
        assert publish(http, ENV, options, root, reviewed) == {
            "revision": str(reviewed), "status": "READY", "image_chunks": 1,
        }
    assert [row["content"].split(" · ")[0] for row in fake.chunks[1:]] == ["图-001"]

    # 4. 删除全部图片并传 --accept-missing-images 时，非交互模式下可直接归档并发布纯正文。
    no_images = tmp_path / "no-images.md"
    no_images.write_text("# 索引样本\n\n测试区 A-07。\n", encoding="utf-8")
    monkeypatch.setattr("sys.stdin", FakeStdin("", tty=False))
    cli.main(["review", "--accept-missing-images", str(reviewed), str(no_images)])
    text_only = UUID(capsys.readouterr().out.strip())
    verify(root, text_only)
    assert json.loads((root / str(text_only) / "figures.json").read_text("utf-8"))["figures"] == []
    fake_text_only = FakeServices(has_images=False)
    with httpx.Client(transport=httpx.MockTransport(fake_text_only.respond)) as http:
        assert publish(http, ENV, options, root, text_only) == {
            "revision": str(text_only), "status": "READY", "image_chunks": 0,
        }
