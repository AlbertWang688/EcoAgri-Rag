"""Create and verify portable document revisions."""

import errno
import hashlib
import json
import os
import shutil
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4

ROLES = ("original", "converted", "published")


def checksum(path: Path) -> str:
    """返回供版本清单与内容去重使用的 SHA-256 十六进制摘要。"""
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def archive(
    root: Path, original: Path, converted: Path, published: Path, *,
    attachments: dict[str, Path] | None = None, revision: UUID | None = None,
    original_name: str | None = None,
) -> UUID:
    """将常规文件归档为独立版本，并返回版本 UUID。

    `converted` 和 `published` 须为非空 UTF-8 Markdown。`attachments` 以版本内相对路径为键，
    用于含 `figures.json` 的第二版清单。恢复中的任务可沿用已分配的 `revision`，并通过
    `original_name` 保留暂存前的文件名。三层文件、附件和清单准备好后，才公开版本目录。
    """
    if original_name and original_name.casefold() == ".env":
        raise ValueError(".env 不能作为归档输入")
    files = dict(zip(ROLES, (original, converted, published), strict=True))
    root.mkdir(parents=True, exist_ok=True)
    revision = revision or uuid4()
    bundle = attachments is not None
    # 暂存目录与最终目录同盘，便于用一次 rename 公开完整版本。
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "revision"
        stage.mkdir(mode=0o700)
        entries = {}
        for role, path in files.items():
            filename = f"{role}.md" if bundle and role != "original" else role
            target = stage / filename
            with open_archive_input(path, role) as source:
                if role != "original" and path.suffix.lower() != ".md":
                    raise ValueError(f"{role}: 需要 UTF-8 Markdown 文件")
                with target.open("wb") as output:
                    shutil.copyfileobj(source, output)
            if not target.stat().st_size:
                raise ValueError(f"{role}: 文件缺失或为空")
            if role != "original" and not target.read_text(encoding="utf-8").strip():
                raise ValueError(f"{role}: Markdown 内容为空")
            name = (original_name or path.name) if role == "original" else (filename if bundle else path.name)
            entries[role] = {"name": name, "sha256": checksum(target)}
        metadata = {"schema_version": 2 if bundle else 1, "revision": str(revision), "files": entries}
        if attachments is not None:
            assets = {}
            for key, source in sorted(attachments.items()):
                target = attachment_path(stage, key)
                target.parent.mkdir(parents=True, exist_ok=True)
                with open_archive_input(source, "资料附件") as stream, target.open("wb") as output:
                    shutil.copyfileobj(stream, output)
                digest = checksum(target)
                if key.startswith("images/"):
                    share_image(root, target, digest)
                assets[key] = digest
            metadata["attachments"] = assets
        (stage / "manifest.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        stage.rename(root / str(revision))
    return revision


def share_image(root: Path, staged_image: Path, digest: str) -> None:
    """以 `digest`（暂存图片的 SHA-256）共享只读文件，保留版本内的附件路径。

    复用前校验已有对象的摘要及只读属性。遇到硬链接不受支持或链接数耗尽等情况时，
    保留暂存的独立图片文件。
    """
    key = Path(".objects", "sha256", digest[:2], digest)
    blob = root / key
    if blob.parent.resolve() != (root.resolve() / key.parent):
        raise ValueError("图片存储目录包含符号链接")
    (root / ".objects").mkdir(exist_ok=True, mode=0o700)
    blob.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    staged_image.chmod(0o400)
    try:
        try:
            # 硬链接使并发归档可以共享完整内容，并保留先成功写入的对象。
            os.link(staged_image, blob, follow_symlinks=False)
        except FileExistsError:
            mode = blob.lstat().st_mode
            if not stat.S_ISREG(mode) or mode & 0o222 or checksum(blob) != digest:
                raise ValueError("共享图片校验失败，请从独立备份恢复")
            with tempfile.TemporaryDirectory(dir=staged_image.parent) as tmp:
                linked = Path(tmp) / "image"
                os.link(blob, linked, follow_symlinks=False)
                linked.replace(staged_image)
    except OSError as exc:
        if exc.errno not in {errno.EXDEV, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK}:
            raise


def attachment_path(directory: Path, key: str) -> Path:
    """解析清单或暂存用附件键，校验版本内各级路径并拒绝符号链接。"""
    parts = PurePosixPath(key).parts
    if (key != "figures.json" and (len(parts) < 2 or parts[0] not in {"images", "mineru"})) or (
        "\\" in key or ".." in parts or PurePosixPath(key).as_posix() != key
        or any(part.casefold() == ".env" for part in parts)
    ):
        raise ValueError("资料附件路径无效")
    path = directory
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("资料附件路径包含符号链接")
    return path


def role_path(directory: Path, data: dict, role: str) -> Path:
    """按清单版本定位主文件。新版 Markdown 保留扩展名，便于直接打开相对图片链接。"""
    extension = ".md" if data["schema_version"] == 2 and role != "original" else ""
    return directory / f"{role}{extension}"


def regular_file(path: Path, label: str) -> Path:
    """校验路径末项的文件类型。`label` 是可安全显示的资料角色或操作标签。"""
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"{label}: 需要常规文件，禁止使用符号链接")
    return path


@contextmanager
def open_archive_input(path: Path, label: str):
    """在当前上下文读取常规文件，拒绝 `.env` 和输入路径末项的符号链接。"""
    if path.name.casefold() == ".env":
        raise ValueError(f"{label}: .env 不能作为归档输入")
    try:
        regular_file(path, label)
        # 路径预检后仍可能被替换。打开时禁止跟随链接，并避免在检查描述符前阻塞于管道。
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise ValueError(f"{label}: 文件缺失") from None
    except OSError as exc:
        if exc.errno != errno.ELOOP:
            raise
        raise ValueError(f"{label}: 禁止使用符号链接") from None
    with os.fdopen(fd, "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError(f"{label}: 需要常规文件")
        yield source


def manifest(root: Path, revision: UUID) -> dict:
    """读取并校验给定 UUID 的清单结构和附件键。文件内容的 SHA-256 由 `verify` 校验。"""
    directory = root / str(revision)
    if not stat.S_ISDIR(directory.lstat().st_mode):
        raise ValueError("资料版本须为独立目录，禁止使用符号链接")
    data = json.loads(regular_file(directory / "manifest.json", "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") not in {1, 2} or data.get("revision") != str(revision):
        raise ValueError("清单版本或资料版本 ID 不匹配")
    entries = data.get("files")
    if not isinstance(entries, dict) or set(entries) != set(ROLES):
        raise ValueError("清单缺少三层文件")
    for role, entry in entries.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise ValueError(f"{role}: 文件名缺失")
        if entry["name"].casefold() == ".env":
            raise ValueError("资料清单不能包含 .env")
        if not isinstance(entry.get("sha256"), str):
            raise ValueError(f"{role}: 校验值缺失")
    if data["schema_version"] == 2:
        assets = data.get("attachments")
        if not isinstance(assets, dict) or "figures.json" not in assets:
            raise ValueError("清单缺少图片映射")
        for key, digest in assets.items():
            attachment_path(directory, key)
            if not isinstance(digest, str):
                raise ValueError("资料附件校验值缺失")
    elif "attachments" in data:
        raise ValueError("第一版清单不支持附件")
    return data


def verified_files(directory: Path, data: dict) -> list[Path]:
    """核对主文件与附件摘要，返回相应路径供备份与清单一同复制。"""
    paths = []
    for role in ROLES:
        path = regular_file(role_path(directory, data, role), role)
        if checksum(path) != data["files"][role]["sha256"]:
            raise ValueError(f"{role}: 文件校验失败")
        paths.append(path)
    for key, digest in data.get("attachments", {}).items():
        path = regular_file(attachment_path(directory, key), "资料附件")
        if checksum(path) != digest:
            raise ValueError("资料附件校验失败")
        paths.append(path)
    return paths


def verify(root: Path, revision: UUID) -> None:
    """核对版本清单和登记内容。文件缺失、结构无效或摘要不符时抛出异常。"""
    verified_files(root / str(revision), manifest(root, revision))


def backup(root: Path, destination: Path, revision: UUID) -> None:
    """把清单登记的内容复制到独立备份根目录下的同名 UUID 目录。

    复制后校验，图片以独立副本保存，可脱离归档根目录恢复。目标版本已存在时校验复用。
    内容不符或目标含清单外项目时抛出异常，保留已有副本供排查。
    """
    source = root / str(revision)
    if root.resolve() == destination.resolve() or destination.resolve().is_relative_to(source.resolve()):
        raise ValueError("备份目录须独立于当前归档版本")
    data = manifest(root, revision)
    paths = [source / "manifest.json", *verified_files(source, data)]
    keys = {path.relative_to(source) for path in paths}
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / str(revision)
    if not target.exists() and not target.is_symlink():
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            staging_root = Path(tmp)
            stage = staging_root / str(revision)
            stage.mkdir(mode=0o700)
            for key in keys:
                entry = stage / key
                entry.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(regular_file(source / key, "备份文件"), entry, follow_symlinks=False)
            verify(staging_root, revision)
            if manifest(staging_root, revision) != data:
                raise ValueError("备份期间源清单发生变化")
            try:
                stage.rename(target)
            except OSError:
                # 另一个备份进程可能已生成目标版本，继续使用下方的完整校验确认结果。
                if not target.is_dir():
                    raise
    verify(destination, revision)
    if manifest(destination, revision) != data:
        raise ValueError("备份与源清单不一致")
    directories = {parent for key in keys for parent in key.parents}
    expected = keys | directories
    for parent in directories:
        if any(parent / item.name not in expected for item in (target / parent).iterdir()):
            raise ValueError("已有备份含清单外项目，请改用独立的空备份目录")
