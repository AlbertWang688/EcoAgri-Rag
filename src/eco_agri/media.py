"""Keep the MinerU bundle portable and map reviewed captions to its images."""

import html
import json
import re
import shutil
import stat
from collections import Counter, defaultdict
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit
from zipfile import BadZipFile, ZipFile

from markdown_it import MarkdownIt

from eco_agri.archive import attachment_path, checksum, regular_file


IMAGE_MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp",
}
CAPTION = re.compile(r"图片说明（(图-\d+)）[：:][ \t]*(.+)")
MARKDOWN = MarkdownIt("commonmark", {"html": True}).enable("table")
MIB = 1024 * 1024


@dataclass(frozen=True)
class Figure:
    """同一版本中图片的一次出现。不同图号可共用同一个附件键。

    原文页码和转换原稿所在块的末行从 1 开始，无法定位或旧清单未记录时可为空。
    `generated_caption` 是生成稿原图注，实际发布使用审核稿中的图注。
    """
    id: str
    key: str
    mime: str
    page: int | None
    generated_caption: str
    source_block_end_line: int | None = None


class InvalidMinerUZip(ValueError):
    """缓存的 ZIP 无法读取，准备任务可丢弃缓存后重新下载。"""
    pass


def local_image(src: str) -> str | None:
    """将 MinerU 的本地图片引用归一化为附件键。其他图源返回 `None`。"""
    try:
        target = urlsplit(html.unescape(src))
    except ValueError:
        return None
    if target.scheme or target.netloc:
        return None
    decoded = unquote(target.path)
    path = PurePosixPath(decoded)
    if path.parts and path.parts[0] == "images":
        if ".." in path.parts or "\\" in decoded:
            raise ValueError("MinerU 图片引用含无效路径")
        return path.as_posix()
    return None


def unpack(result: Path, directory: Path) -> tuple[Path, dict[str, Path]]:
    """解包 MinerU 的结果 ZIP 到调用方拥有的暂存目录，返回转换稿路径和附件映射。

    保留相对图片路径和用于定位证据的 JSON。ZIP 无法读取时抛出 `InvalidMinerUZip` 供重试，
    不安全路径、重复文件、主稿不明确或超限时拒绝该结果。
    """
    try:
        with ZipFile(result) as zipped:
            names = {}
            for info in zipped.infolist():
                name = PurePosixPath(info.filename)
                if (name.is_absolute() or ".." in name.parts or "\\" in info.filename or
                        stat.S_ISLNK(info.external_attr >> 16)):
                    raise ValueError("MinerU ZIP 含不安全路径")
                if not info.is_dir():
                    if name in names:
                        raise ValueError("MinerU ZIP 含重复文件")
                    names[name] = info
            md = [name for name in names if name.name == "markdown.md"]
            if not md:
                md = [name for name in names if name.suffix.lower() == ".md" and "images" not in name.parts]
            if len(md) != 1:
                raise ValueError("MinerU ZIP 应包含一份 Markdown")
            main = md[0]
            attachments = {}
            files = [(main, directory / "converted.md")]
            for name in names:
                if not name.is_relative_to(main.parent) or name == main:
                    continue
                relative = name.relative_to(main.parent)
                if relative.parts[0] == "images":
                    key = relative.as_posix()
                elif relative.suffix.lower() == ".json":
                    key = "mineru/" + relative.as_posix()
                else:
                    continue
                path = attachment_path(directory, key)
                files.append((name, path))
                attachments[key] = path
            if sum(names[name].file_size for name, _ in files) > 1024 * MIB:
                raise ValueError("MinerU 解包结果超过 1 GiB")
            for name, target in files:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zipped.open(names[name]) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
    except (BadZipFile, RuntimeError, NotImplementedError):
        raise InvalidMinerUZip("MinerU 返回的结果无法解包，可重跑命令重新下载") from None
    return directory / "converted.md", attachments


def image_mime(path: Path) -> str:
    """按扩展名和文件头确认支持的图片类型，在发送视觉请求前限制图片原始字节数。"""
    mime = IMAGE_MIME.get(path.suffix.lower())
    if path.stat().st_size > 15 * MIB:
        raise ValueError("单张图片超过 15 MiB")
    with path.open("rb") as file:
        prefix = file.read(12)
    valid = {
        "image/png": prefix.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": prefix.startswith(b"\xff\xd8\xff"),
        "image/gif": prefix.startswith((b"GIF87a", b"GIF89a")),
        "image/webp": prefix[:4] == b"RIFF" and prefix[8:] == b"WEBP",
    }
    if not valid.get(mime):
        raise ValueError("MinerU 图片格式无效或暂未支持")
    return mime


def page_index(attachments: dict[str, Path]) -> dict[str, list[int]]:
    """从 MinerU 的平面元数据列表读取每个图片键的有序页码，并转换为从 1 开始的页码。

    多个元数据文件记录同一图片时，采用记录数最多的一组，避免重复计算出现次数。
    从文件名推断页码的兼容逻辑由 `prepare_markdown` 处理。
    """
    pages = {}
    for key, path in attachments.items():
        if key.startswith("mineru/") and (key.endswith("content_list.json") or key.endswith("structured_content.json")):
            metadata = json.loads(path.read_text("utf-8"))
            if not isinstance(metadata, list):
                continue
            entries = defaultdict(list)
            for item in metadata:
                if not isinstance(item, dict):
                    continue
                name = item.get("img_path")
                page = item.get("page_idx")
                if isinstance(name, str) and type(page) is int and page >= 0:
                    asset = local_image(name)
                    if asset:
                        entries[asset].append(page + 1)
            for asset, occurrences in entries.items():
                if len(occurrences) > len(pages.get(asset, [])):
                    pages[asset] = occurrences
    return pages


class HTMLImages(HTMLParser):
    def __init__(self, text: str):
        super().__init__()
        self.sources: list[str] = []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            source = dict(attrs).get("src")
            if source:
                self.sources.append(source)


def image_references(markdown: str):
    """按文档顺序产出 `(块末行, 图片引用)`，插入点位于所在的顶层 Markdown 块之后。"""
    block_end = 0
    for token in MARKDOWN.parse(markdown):
        if token.level == 0 and token.map:
            block_end = token.map[1]
        if token.type == "html_block":
            for source in HTMLImages(token.content).sources:
                yield block_end, source
        for child in token.children or ():
            if child.type == "image":
                source = child.attrGet("src")
                if source:
                    yield block_end, source
            if child.type == "html_inline":
                for source in HTMLImages(child.content).sources:
                    yield block_end, source


def local_image_references(markdown: str):
    """按文档顺序产出可归档的本地图片引用，保留同一图片在各处的出现记录。"""
    for block_end, source in image_references(markdown):
        if (key := local_image(source)) is not None:
            yield block_end, key


def prepare_markdown(markdown: str, attachments: dict[str, Path], describe) -> tuple[str, list[Figure]]:
    """为转换原稿生成带图注的候选稿，返回 Markdown 和按出现顺序排列的图条目。

    `describe(path, mime)` 由调用方提供，同一附件键在一次生成中只需请求一次图注。
    图注插在顶层块之后，以保持列表、代码块和表格的结构。缺失本地图片时抛出异常。
    """
    pages = page_index(attachments)
    references = list(local_image_references(markdown))
    totals = Counter(key for _, key in references)
    occurrences = Counter()
    figures = []
    descriptions = {}
    additions = {}
    for block_end, key in references:
        if key not in attachments:
            raise ValueError("MinerU Markdown 引用了 ZIP 中缺失的图片")
        path = attachments[key]
        if key not in descriptions:
            mime = image_mime(path)
            descriptions[key] = mime, describe(path, mime)
        mime, caption = descriptions[key]
        page = None
        page_numbers = pages.get(key, [])
        # 页码记录须能与各次引用一一对应。来源不明确时保留空页码和原稿位置。
        if len(page_numbers) == totals[key]:
            page = page_numbers[occurrences[key]]
        elif totals[key] == 1 and (page_name := re.match(r"page_(\d+)_", path.name)):
            page = int(page_name[1]) + 1
        occurrences[key] += 1
        figure_id = f"图-{len(figures) + 1:03d}"
        figures.append(Figure(figure_id, key, mime, page, caption, source_block_end_line=block_end))
        page_note = f"（原文第 {page} 页）" if page else ""
        escaped = re.sub(r"([\\\x60*_{}\[\]<>~|])", r"\\\1", caption)
        linked = f"[查看{figure_id}]({quote(key, safe='/')})"
        additions.setdefault(block_end, []).append(f"图片说明（{figure_id}）：{escaped}{page_note} · {linked}")

    output = []
    for index, line in enumerate(markdown.splitlines(keepends=True), start=1):
        output.append(line)
        if index in additions:
            output.append("\n\n" + "\n\n".join(additions[index]) + "\n\n")
    return "".join(output).strip() + "\n", figures


def load_figures(directory: Path, manifest: dict) -> list[Figure]:
    """依据归档清单校验并读取图片映射。无映射的旧版归档返回空列表。"""
    assets = manifest.get("attachments", {})
    if "figures.json" not in assets:
        return []
    index = regular_file(attachment_path(directory, "figures.json"), "图片映射")
    if checksum(index) != assets["figures.json"]:
        raise ValueError("图片映射校验失败")
    try:
        rows = json.loads(index.read_text("utf-8"))["figures"]
        figures = [Figure(**row) for row in rows]
    except (ValueError, KeyError, TypeError):
        raise ValueError("图片映射格式无效") from None
    ids = set()
    for figure in figures:
        if (not isinstance(figure.id, str) or not re.fullmatch(r"图-\d+", figure.id) or figure.id in ids or
                not isinstance(figure.key, str) or not figure.key.startswith("images/") or
                figure.key not in assets or figure.mime not in IMAGE_MIME.values() or
                not isinstance(figure.generated_caption, str) or
                any(value is not None and (type(value) is not int or value < 1)
                    for value in (figure.page, figure.source_block_end_line))):
            raise ValueError("图片映射条目无效")
        ids.add(figure.id)
    return figures


def format_missing_figures(figures: list[Figure]) -> str:
    """格式化缺失图片的图号与相对链接，供终端提示与错误信息复用。"""
    return "、".join(f"{figure.id} ({quote(figure.key, safe='/')})" for figure in figures)


def reviewed_captions(text: str, figures: list[Figure], *, allow_missing: bool = False) -> dict[str, str]:
    """从审核稿提取按图号索引的图注。每个出现的图号须唯一，且保留原图片链接。

    `allow_missing` 为 False 时，审核稿缺少已登记图片会报错并列出缺失图号与相对链接；
    为 True 时返回审核稿中实际保留的图注，由调用方决定如何处理缺失项。
    """
    captions = {}
    indexed = {figure.id: figure for figure in figures}
    for token in MARKDOWN.parse(text):
        match = CAPTION.fullmatch(token.content) if token.type == "inline" and token.level == 1 else None
        if not match:
            continue
        figure_id, line = match.groups()
        if figure_id in captions or figure_id not in indexed:
            raise ValueError("发布稿图片说明的图号重复或未知")
        suffix = f" · [查看{figure_id}]({quote(indexed[figure_id].key, safe='/')})"
        if not line.endswith(suffix):
            raise ValueError(f"{figure_id} 的发布稿图片链接已改变")
        caption = line.removesuffix(suffix).strip()
        if not caption:
            raise ValueError(f"{figure_id} 缺少审核后的图片说明")
        captions[figure_id] = caption
    if not allow_missing:
        missing = [figure for figure in figures if figure.id not in captions]
        if missing:
            raise ValueError(f"发布稿缺少已登记图片的说明：{format_missing_figures(missing)}")
    return captions
