"""Index reviewed Markdown and explicit image evidence in RAGFlow v1.0."""

import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

import httpx

from eco_agri.archive import attachment_path, open_archive_input, regular_file
from eco_agri.ingestion_http import Deadline, Service, ServiceHTTPError, object_value
from eco_agri.media import Figure
from eco_agri.settings import Ingestion, bearer_key, required


class RagFlow(Service):
    """RAGFlow v1.0 的发布客户端。实例内的文档和分片操作限定在同一个知识库。"""
    def __init__(self, http: httpx.Client, env: dict, options: Ingestion):
        super().__init__(http, "RAGFlow", required(env, "RAGFLOW_URL"), bearer_key(env, "RAGFLOW_API_KEY"))
        self.dataset = "api/v1/datasets/" + quote(required(env, "RAGFLOW_DATASET_ID"), safe="")
        self.documents = self.dataset + "/documents"
        self.options = options

    def call(self, method: str, path: str, operation: str, **kwargs):
        """解开成功响应的 `data` 字段。HTTP 成功时仍须检查 RAGFlow 的业务码。"""
        response = self.object(method, path, operation, **kwargs)
        if response.get("code") != 0:
            code = response.get("code")
            detail = f"（业务码 {code}）" if type(code) is int else ""
            raise ValueError(f"RAGFlow {operation}失败{detail}，请检查测试库设置和授权")
        return response.get("data")

    @staticmethod
    def filename(revision: UUID) -> str:
        """用稳定的文档名把本地版本映射到远端文档，便于重跑时核对已有上传。"""
        return f"ecoagri-{revision}.md"

    def find_document(self, revision: UUID, *, timeout=None) -> dict | None:
        """在目标库中返回唯一同名文档。查无文档时返回 `None`，结果不明确时中止发布。"""
        filename = self.filename(revision)
        data = self.call(
            "GET", self.documents, "查找资料版本", timeout=timeout,
            # RAGFlow v1.0 的 name 条件在没有匹配时会返回业务错误，用 keywords 后再精确比对。
            params={"keywords": filename, "page_size": 100},
        )
        data = object_value(data, "RAGFlow 文档列表")
        docs = data.get("docs")
        if not isinstance(docs, list):
            raise ValueError("RAGFlow 文档列表缺少 docs")
        exact = [doc for doc in docs if isinstance(doc, dict) and doc.get("name") == filename]
        total = data.get("total")
        if len(exact) > 1 or (type(total) is int and total > len(docs)):
            raise ValueError("RAGFlow 中的资料版本无法唯一确认")
        return exact[0] if exact else None

    @staticmethod
    def document_id(document: dict) -> str:
        value = document.get("id")
        if not isinstance(value, str) or not value:
            raise ValueError("RAGFlow 文档缺少 ID")
        return value

    def document_url(self, doc_id: str) -> str:
        return self.documents + "/" + quote(doc_id, safe="")

    def check_markdown(self, doc_id: str, expected_digest: str, *, timeout=None) -> None:
        """用归档的 SHA-256 确认远端原稿身份，防止复用内容已不同的同名文档。"""
        digest = hashlib.sha256()
        with self.response("GET", self.document_url(doc_id), "下载发布稿核对校验值", timeout=timeout) as response:
            for block in response.iter_bytes():
                digest.update(block)
        if digest.hexdigest() != expected_digest:
            raise ValueError("RAGFlow 发布稿 SHA-256 与本地版本不一致，请核对同名文档")

    @staticmethod
    def status(document: dict) -> str:
        """统一分片状态，兼容 RAGFlow 文档列表中的旧 `run` 字段。"""
        status = str(document.get("ingestion_status") or document.get("run") or "").upper()
        return {
            "0": "UNSTART", "1": "RUNNING", "2": "CANCEL",
            "3": "DONE", "4": "FAIL", "5": "SCHEDULE",
            "CREATED": "SCHEDULE", "SCHEDULED": "SCHEDULE", "STOPPING": "RUNNING",
            "COMPLETED": "DONE", "FAILED": "FAIL", "STOPPED": "CANCEL",
        }.get(status, status)

    @classmethod
    def require_text_parsed(cls, document: dict) -> None:
        """确认正文任务已结束。实际可用的正文和图片分片由 `check_chunks` 核对。"""
        if cls.status(document) != "DONE":
            raise ValueError("指定版本尚未完成 RAGFlow 正文分片，请运行 publish")

    def parse(self, document: dict, *, retry_parse: bool, timeout: float) -> None:
        """依据文档实际绑定启动正文分片。管道重试可清理该文档此前的分片。"""
        doc_id = self.document_id(document)
        if document.get("pipeline_id"):
            self.call(
                "POST", "api/v1/documents/ingest", "启动绑定管道", timeout=timeout,
                json={"doc_ids": [doc_id], "run": "1", "delete": retry_parse},
            )
        else:
            self.call(
                "POST", self.dataset + "/chunks", "启动内置分片", timeout=timeout,
                json={"document_ids": [doc_id]},
            )

    def wait_for_text(
        self, revision: UUID, published: Path, digest: str, document: dict | None, *, retry_parse: bool,
    ) -> str:
        """上传或复用发布稿并等待正文分片任务完成，返回已核对的远端文档 ID。

        `document` 来自同一知识库的版本查找结果，`None` 表示需要上传。异步处理中持续核对
        文档 ID，重启前及分片完成后按需核对归档摘要。失败或取消的任务仅在显式重试时重启。
        """
        deadline = Deadline(self.options, "RAGFlow 正文分片")
        if document is None:
            with published.open("rb") as stream:
                uploaded = self.call(
                    "POST", self.documents, "上传发布稿", timeout=deadline.timeout(),
                    files={"file": (self.filename(revision), stream, "text/markdown")},
                )
            if not isinstance(uploaded, list) or len(uploaded) != 1:
                raise ValueError("RAGFlow 上传结果不明确，重跑命令将先核对已有文档")
            uploaded_id = self.document_id(object_value(uploaded[0], "RAGFlow 上传"))
            document = self.find_document(revision, timeout=deadline.timeout())
            if document is None or self.document_id(document) != uploaded_id:
                raise ValueError("RAGFlow 上传后暂无法核对文档，请重跑命令")
        doc_id = self.document_id(document)
        status = self.status(document)
        if status != "DONE":
            self.check_markdown(doc_id, digest, timeout=deadline.timeout())
        retrying_previous = retry_parse and status in {"FAIL", "CANCEL"}
        previous_run = (status, document.get("process_begin_at"), document.get("update_time"))
        if status == "UNSTART" or retrying_previous:
            self.parse(document, retry_parse=retrying_previous, timeout=deadline.timeout())
        while True:
            if status == "DONE":
                self.check_markdown(doc_id, digest, timeout=deadline.timeout())
                return doc_id
            if status not in {"UNSTART", "RUNNING", "SCHEDULE", "FAIL", "CANCEL"}:
                raise ValueError("RAGFlow 返回了未知分片状态")
            if status in {"FAIL", "CANCEL"} and not retrying_previous:
                raise ValueError("RAGFlow 分片失败或已取消，排查后可用 --retry-parse 重跑")
            deadline.pause()
            document = self.find_document(revision, timeout=deadline.timeout())
            if document is None or self.document_id(document) != doc_id:
                raise ValueError("RAGFlow 文档在分片期间发生变化")
            status = self.status(document)
            # 重试后的查询可能仍看到上一轮的终态，识别到状态或时间字段变化后才判定新一轮结果。
            if (status, document.get("process_begin_at"), document.get("update_time")) != previous_run:
                retrying_previous = False

    def list_chunks(self, doc_id: str):
        """遍历文档分片列表，保留禁用项以便诊断，并拒绝重复 ID 或不完整的分页。"""
        url = self.document_url(doc_id) + "/chunks"
        page = 1
        seen = set()
        while True:
            data = object_value(self.call("GET", url, "核对已写入分片", params={"page": page, "page_size": 100}),
                                "RAGFlow 分片列表")
            chunks = data.get("chunks")
            if not isinstance(chunks, list):
                raise ValueError("RAGFlow 分片列表缺少 chunks")
            for chunk in chunks:
                row = object_value(chunk, "RAGFlow 分片")
                key = row.get("id")
                if not isinstance(key, str) or not key or key in seen:
                    raise ValueError("RAGFlow 分片分页结果发生变化，请重跑命令")
                seen.add(key)
                yield row
            total = data.get("total")
            if len(chunks) < 100 and (type(total) is not int or len(seen) >= total):
                return
            if not chunks:
                raise ValueError("RAGFlow 分片分页结果不完整，请重跑命令")
            page += 1

    @staticmethod
    def image_content(figure_id: str, caption: str) -> str:
        """生成发布与重试共同用来识别图片分片的文本，图号用于区分相同图注的不同引用。"""
        return f"{figure_id} · 图片证据\n{caption}"

    def check_chunks(self, doc_id: str, captions: dict[str, str]) -> set[str]:
        """返回尚未写入的预期图号。正文无可用分片或已有图片分片禁用、缺少 `image_id` 时报错。"""
        wanted = {self.image_content(figure_id, caption): figure_id for figure_id, caption in captions.items()}
        has_body = False
        existing = set()
        for chunk in self.list_chunks(doc_id):
            content = chunk.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            if content in wanted:
                figure_id = wanted[content]
                image_id = chunk.get("image_id")
                if not isinstance(image_id, str) or not image_id.strip():
                    raise ValueError(f"{figure_id} 的 RAGFlow 分片缺少 image_id，请检查该分片")
                if chunk.get("available") is not True:
                    raise ValueError(f"{figure_id} 的 RAGFlow 图片分片不可用，请在测试库中核对并启用")
                existing.add(figure_id)
            elif chunk.get("available") is True and chunk.get("doc_type_kwd") in ("text", "table"):
                # RAGFlow 的总分片数包含图片，因此需核对实际启用的正文文本或表格分片。
                has_body = True
                if not wanted:
                    break
        if not has_body:
            raise ValueError("RAGFlow 没有可用的正文分片，请在测试库中恢复或启用正文分片")
        return captions.keys() - existing

    def require_chunks(self, doc_id: str, captions: dict[str, str]) -> None:
        """将缺少预期图片分片视为版本未就绪，供检索入口和发布末尾检查。"""
        missing = self.check_chunks(doc_id, captions)
        if missing:
            raise ValueError(f"{min(missing)} 的 RAGFlow 图片分片尚未就绪，请重跑 publish")

    @staticmethod
    def image_payload(content: str, binary: bytes) -> bytes:
        """生成预检和提交共用的 JSON 字节表示，确保图注的 UTF-8 和转义开销一致。"""
        return json.dumps(
            {"content": content, "image_base64": base64.b64encode(binary).decode("ascii")},
            ensure_ascii=False, separators=(",", ":"),
        ).encode("utf-8")

    def check_image_payload_size(self, figure_id: str, size: int) -> None:
        limit = self.options.ragflow_image_max_body_bytes
        if size > limit:
            raise ValueError(
                f"{figure_id} 的图片分片请求体为 {size} 字节，超过 RAGFlow 发布上限 {limit} 字节。"
                "请缩小图片或核对 ingestion.ragflow_image_max_body_bytes 与服务及代理的实际限制"
            )

    def check_image_payloads(self, directory: Path, figures: list[Figure], captions: dict[str, str]) -> None:
        """按整段 Base64 JSON 请求体预检，使用目标服务和代理实际可接受的配置上限。"""
        for figure in figures:
            path = regular_file(attachment_path(directory, figure.key), "图片")
            binary_size = path.stat().st_size
            content = self.image_content(figure.id, captions[figure.id])
            # 用空图片请求体计算字段和图注开销。Base64 每三个原始字节占四个字符，无需 JSON 转义。
            size = len(self.image_payload(content, b"")) + 4 * ((binary_size + 2) // 3)
            self.check_image_payload_size(figure.id, size)

    def publish_images(self, doc_id: str, directory: Path, figures: list[Figure], captions: dict[str, str]) -> int:
        """补写缺失的图片分片，并返回确认可用的图片分片总数。

        写入前预检整批待补项。请求失败可能已提交部分分片，重跑时按图号和审核图注核对远端，
        把缺少 `image_id` 或已禁用的分片报告给操作者处理。
        """
        missing = self.check_chunks(doc_id, captions)
        pending = [figure for figure in figures if figure.id in missing]
        self.check_image_payloads(directory, pending, captions)
        url = self.document_url(doc_id) + "/chunks"
        for figure in pending:
            content = self.image_content(figure.id, captions[figure.id])
            path = attachment_path(directory, figure.key)
            with open_archive_input(path, "图片") as image:
                body = self.image_payload(content, image.read())
            self.check_image_payload_size(figure.id, len(body))
            try:
                data = self.call("POST", url, "写入图片分片", content=body, headers={"Content-Type": "application/json"})
            except ServiceHTTPError as exc:
                if exc.status_code != 413:
                    raise
                raise ValueError(
                    f"{figure.id} 的图片分片请求体为 {len(body)} 字节，RAGFlow 拒绝请求（HTTP 413）。"
                    "请核对服务和代理的限制以及 ingestion.ragflow_image_max_body_bytes"
                ) from None
            chunk = object_value(object_value(data, "RAGFlow 图片分片").get("chunk"), "RAGFlow 图片分片")
            if not chunk.get("id") or not chunk.get("image_id"):
                raise ValueError(f"{figure.id} 的 RAGFlow 图片分片未返回 ID 或 image_id")
        if pending:
            self.require_chunks(doc_id, captions)
        return len(figures)
