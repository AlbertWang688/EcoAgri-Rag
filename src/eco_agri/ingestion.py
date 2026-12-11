"""Resumable local preparation, review, and publication commands."""

import fcntl
import hashlib
import json
import shutil
import tempfile
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from uuid import UUID, uuid4

import httpx

from eco_agri.archive import archive, attachment_path, checksum, manifest, open_archive_input, regular_file, role_path, verify
from eco_agri.ingestion_http import VISION_PROMPT, MinerU, Vision
from eco_agri.media import (
    Figure, InvalidMinerUZip, format_missing_figures, load_figures, local_image_references, prepare_markdown,
    reviewed_captions, unpack,
)
from eco_agri.ragflow_publish import RagFlow
from eco_agri.settings import Ingestion


DOCUMENT_SUFFIXES = {
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".ods", ".odp",
    ".rtf", ".epub", ".ofd", ".html", ".htm", ".mhtml", ".mht", ".csv", ".tsv",
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff",
}


@contextmanager
def locked(job: Path):
    """在任务目录内持有单机进程锁。发现并发执行时立即报错，离开上下文后释放。"""
    job.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (job / "lock").open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("该资料任务已在另一个进程运行") from None
        yield


def write_text(path: Path, value: str) -> None:
    """替换调用方加锁保护的任务检查点，避免下次运行读到半写的记录。"""
    temporary = path.with_suffix(".part")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def sources(directory: Path, selected: list[str]) -> list[Path]:
    """从原件目录选取受支持的常规文件。空选择表示扫描目录第一层。"""
    if not directory.is_dir():
        raise ValueError("原件目录不存在，请检查 ingestion.source_dir 或 ECOAGRI_SOURCE_DIR")
    if any(Path(name).name != name or name.startswith(".") for name in selected):
        raise ValueError("请传入原件目录中的文件名")
    paths = (
        [directory / name for name in dict.fromkeys(selected)] if selected else
        sorted(path for path in directory.iterdir() if not path.name.startswith(".")
               and path.is_file() and not path.is_symlink() and path.suffix.lower() in DOCUMENT_SUFFIXES)
    )
    if not paths:
        raise ValueError("原件目录没有受支持的文档")
    if any(path.is_symlink() or not path.is_file() or path.suffix.lower() not in DOCUMENT_SUFFIXES for path in paths):
        raise ValueError("选择的原件不存在、为符号链接或格式暂未支持")
    return paths


def prepare(
    http: httpx.Client, env: dict, options: Ingestion, root: Path, source: Path,
) -> UUID:
    """转换 `sources` 选出的原件并生成带图注的发布候选稿，返回归档 UUID。

    相同的输入与处理配置可复用已记录的 MinerU 任务、下载结果和图片说明。调用方管理
    HTTP 客户端。处理中断可用原命令续跑。需要生成图片说明时调用视觉服务。
    """
    mineru = MinerU(http, env, options)
    digest = checksum(source)
    # 转换或图注处理条件改变时单独建任务，便于追溯同一原件的不同处理结果。
    job_signature = [
        source.name, digest, mineru.base, options.ocr_mode,
        env.get("ECOAGRI_VISION_URL"), options.vision_model, VISION_PROMPT,
    ]
    job_id = hashlib.sha256(json.dumps(job_signature).encode()).hexdigest()
    job = root / ".jobs" / job_id
    with locked(job):
        revision_file = job / "revision"
        revision = UUID(revision_file.read_text("utf-8")) if revision_file.exists() else uuid4()
        if (root / str(revision)).is_dir():
            verify(root, revision)
            directory = root / str(revision)
            data = manifest(root, revision)
            figures = load_figures(directory, data)
            if all(figure.source_block_end_line is not None for figure in figures):
                return revision
            converted = role_path(directory, data, "converted").read_text("utf-8")
            if sum(1 for _ in local_image_references(converted)) <= len(figures):
                return revision
            # 旧准备流程合并了重复图引用。给补齐后的产物分配新版本，复用转换及图注缓存。
            revision = uuid4()
        write_text(revision_file, str(revision))
        source_copy = job / "original"
        if not source_copy.exists() or checksum(source_copy) != digest:
            partial = job / "original.part"
            shutil.copyfile(source, partial)
            if partial.stat().st_size == 0 or checksum(partial) != digest:
                raise ValueError("原件为空或在读取期间发生变化")
            partial.replace(source_copy)
        result = job / "result.zip"
        if not result.exists():
            mineru.download(source_copy, source.name, digest, job / "task", result)

        vision = None

        def describe(image: Path, mime: str) -> str:
            nonlocal vision
            cache_path = job / f"caption-{checksum(image)}"
            if cache_path.exists():
                return cache_path.read_text("utf-8")
            if vision is None:
                vision = Vision(http, env, options.vision_model)
            caption = vision.describe(image, mime)
            write_text(cache_path, caption)
            return caption

        with tempfile.TemporaryDirectory(dir=job) as temporary:
            stage = Path(temporary)
            try:
                converted, attachments = unpack(result, stage)
            except InvalidMinerUZip:
                result.unlink()
                raise
            markdown, figures = prepare_markdown(converted.read_text("utf-8"), attachments, describe)
            published = stage / "published.md"
            published.write_text(markdown, encoding="utf-8")
            index = stage / "figures.json"
            index.write_text(json.dumps(
                {"vision_model": options.vision_model, "figures": [asdict(figure) for figure in figures]},
                ensure_ascii=False, indent=2,
            ) + "\n", encoding="utf-8")
            attachments["figures.json"] = index
            return archive(
                root, source_copy, converted, published, attachments=attachments,
                revision=revision, original_name=source.name,
            )


def review(
    root: Path, revision: UUID, reviewed: Path, *,
    confirm_missing: Callable[[list[Figure]], bool] | None = None,
) -> UUID:
    """把审核稿归档为新版本，沿用指定版本的原件、转换稿和附件。

    审核可修改正文和图注。保留图片的图号、图片链接及图注条目须与原图映射一致；若审核稿
    删除了部分已登记图片，调用 `confirm_missing` 确认是否以审核稿为准，确认后同步更新
    新版本的 `figures.json`（保留原件与转换稿依赖的附件文件），未确认则中止归档。
    """
    verify(root, revision)
    data = manifest(root, revision)
    directory = root / str(revision)
    if data["schema_version"] == 1:
        # 旧归档的转换稿在磁盘上没有扩展名，暂存为 Markdown 后走统一归档入口。
        with tempfile.TemporaryDirectory(dir=root) as temporary:
            converted = Path(temporary) / "converted.md"
            shutil.copyfile(role_path(directory, data, "converted"), converted)
            return archive(root, role_path(directory, data, "original"), converted, reviewed,
                           original_name=data["files"]["original"]["name"])
    figures = load_figures(directory, data)
    with open_archive_input(reviewed, "published") as source:
        captions = reviewed_captions(source.read().decode("utf-8"), figures, allow_missing=True)
    missing = [figure for figure in figures if figure.id not in captions]
    attachments = {key: attachment_path(directory, key) for key in data["attachments"]}
    if not missing:
        return archive(
            root, role_path(directory, data, "original"), role_path(directory, data, "converted"), reviewed,
            attachments=attachments, original_name=data["files"]["original"]["name"],
        )
    if confirm_missing is None:
        raise ValueError(f"发布稿缺少已登记图片的说明：{format_missing_figures(missing)}")
    if not confirm_missing(missing):
        raise ValueError("已取消审核归档，请补全缺失图片说明后重试")
    kept = [figure for figure in figures if figure.id in captions]
    index_data = json.loads(attachment_path(directory, "figures.json").read_text("utf-8"))
    index_data["figures"] = [asdict(figure) for figure in kept]
    with tempfile.TemporaryDirectory(dir=root) as temporary:
        updated_index = Path(temporary) / "figures.json"
        updated_index.write_text(json.dumps(index_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        attachments["figures.json"] = updated_index
        return archive(
            root, role_path(directory, data, "original"), role_path(directory, data, "converted"), reviewed,
            attachments=attachments, original_name=data["files"]["original"]["name"],
        )


def publish(
    http: httpx.Client, env: dict, options: Ingestion, root: Path, revision: UUID, *,
    retry_parse: bool = False,
) -> dict:
    """将已审核归档发布到 `env` 指定的 RAGFlow 知识库。

    按版本加锁，返回含 `revision`、`status` 和 `image_chunks` 的就绪结果。
    外部写入失败可能留下部分产物，重跑时先核对已有文档和分片。`retry_parse` 只重启
    已失败或取消的正文任务。
    """
    with locked(root / ".publications" / str(revision)):
        verify(root, revision)
        published, digest, figures, captions = publication_inputs(root, revision)
        ragflow = RagFlow(http, env, options)
        document = ragflow.find_document(revision)
        if document is None or ragflow.status(document) != "DONE":
            # 正文写入前先发现图片请求超限，避免留下只有正文的版本。
            ragflow.check_image_payloads(published.parent, figures, captions)
        doc_id = ragflow.wait_for_text(revision, published, digest, document, retry_parse=retry_parse)
        count = ragflow.publish_images(doc_id, published.parent, figures, captions)
        return {"revision": str(revision), "status": "READY", "image_chunks": count}


def publication_inputs(root: Path, revision: UUID) -> tuple[Path, str, list[Figure], dict[str, str]]:
    """从归档读取发布稿路径、校验过的 SHA-256、图条目及按图号索引的审核图注。"""
    data = manifest(root, revision)
    directory = root / str(revision)
    published = role_path(directory, data, "published")
    binary = regular_file(published, "published").read_bytes()
    digest = data["files"]["published"]["sha256"]
    if hashlib.sha256(binary).hexdigest() != digest:
        raise ValueError("published: 文件校验失败")
    figures = load_figures(directory, data)
    return published, digest, figures, reviewed_captions(binary.decode("utf-8"), figures)


def published_document(http: httpx.Client, env: dict, options: Ingestion, root: Path, revision: UUID) -> str:
    """只读核对指定版本的远端发布稿与图文分片，返回供限定检索使用的文档 ID。

    版本缺失、发布稿摘要不一致或必需分片未就绪时抛出异常，调用方应停止检索。
    """
    _, digest, _, captions = publication_inputs(root, revision)
    ragflow = RagFlow(http, env, options)
    document = ragflow.find_document(revision)
    if document is None:
        raise ValueError("指定版本尚未上传到 RAGFlow，请运行 publish")
    ragflow.require_text_parsed(document)
    doc_id = ragflow.document_id(document)
    ragflow.check_markdown(doc_id, digest)
    ragflow.require_chunks(doc_id, captions)
    return doc_id
