import asyncio
import errno
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from eco_agri import archive as archive_module
from eco_agri.api import create_app
from eco_agri.archive import archive, backup, checksum, verify

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/first-document"


def test_archive_restore_and_review(tmp_path):
    root = tmp_path / "archive"
    revision = archive(root, EXAMPLE / "source.txt", EXAMPLE / "converted.md", EXAMPLE / "published.md")
    restored = tmp_path / "restore"
    shutil.copytree(root, restored)
    verify(restored, revision)

    async def check_api():
        async with AsyncClient(transport=ASGITransport(app=create_app(restored)), base_url="http://test") as client:
            assert (await client.get("/health/live")).json() == {"status": "ok"}
            prefix = f"/api/v1/revisions/{revision}"
            assert (await client.get(prefix)).json()["files"]["original"]["name"] == "source.txt"
            assert (await client.get(f"{prefix}/files/original")).content == (EXAMPLE / "source.txt").read_bytes()
            assert "第 1 页" in (await client.get(f"{prefix}/files/converted")).text
            assert "第 1 页" not in (await client.get(f"{prefix}/files/published")).text
            assert (await client.get(f"{prefix}/files/unknown")).status_code == 422
            assert (await client.get(f"/api/v1/revisions/{uuid4()}")).status_code == 404

    asyncio.run(check_api())
    (restored / str(revision) / "converted").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="converted"):
        verify(restored, revision)


def test_invalid_markdown_leaves_no_revision(tmp_path):
    with pytest.raises(ValueError, match="Markdown"):
        archive(tmp_path, EXAMPLE / "source.txt", EXAMPLE / "source.txt", EXAMPLE / "published.md")
    assert list(tmp_path.iterdir()) == []


def test_verified_backup_is_repeatable_and_detects_corruption(tmp_path):
    root, dest = tmp_path / "archive", tmp_path / "backup"
    revision = archive(root, EXAMPLE / "source.txt", EXAMPLE / "converted.md", EXAMPLE / "published.md")
    source = root / str(revision)
    (source / ".env").write_text("FIXTURE_ONLY=placeholder")
    (source / "editor-copy").symlink_to(source / ".env")
    with pytest.raises(ValueError, match="独立"):
        backup(root, root, revision)
    backup(root, dest, revision)
    backup(root, dest, revision)
    assert {item.name for item in (dest / str(revision)).iterdir()} == {
        "manifest.json", "original", "converted", "published",
    }
    extra = dest / str(revision) / "legacy-extra"
    extra.write_text("fixture")
    with pytest.raises(ValueError, match="含清单外项目"):
        backup(root, dest, revision)
    extra.unlink()
    (dest / str(revision) / "published").write_bytes(b"changed")
    with pytest.raises(ValueError, match="published"):
        backup(root, dest, revision)
    verify(root, revision)


@pytest.mark.parametrize("entry", ["manifest.json", "original", "converted.md", "published.md", "images"])
def test_backup_rejects_symlinks_in_revision_files(tmp_path, entry):
    root, dest = tmp_path / "archive", tmp_path / "backup"
    revision = archive(
        root, EXAMPLE / "source.txt", EXAMPLE / "converted.md", EXAMPLE / "published.md",
        attachments={"images/fixture.png": EXAMPLE / "source.txt", "figures.json": EXAMPLE / "source.txt"},
    )
    path = root / str(revision) / entry
    external = tmp_path / "outside"
    path.rename(external)
    path.symlink_to(external)
    with pytest.raises(ValueError, match="符号链接"):
        backup(root, dest, revision)
    assert not (dest / str(revision)).exists()


def test_archive_rejects_dotenv_as_a_manifest_attachment(tmp_path):
    with pytest.raises(ValueError, match="附件路径无效"):
        archive(
            tmp_path, EXAMPLE / "source.txt", EXAMPLE / "converted.md", EXAMPLE / "published.md",
            attachments={"mineru/.env": EXAMPLE / "source.txt"},
        )
    dotenv = tmp_path / ".env"
    dotenv.write_text("FIXTURE_ONLY=placeholder")
    with pytest.raises(ValueError, match="不能作为归档输入"):
        archive(tmp_path, dotenv, EXAMPLE / "converted.md", EXAMPLE / "published.md")


@pytest.mark.parametrize("role", ["converted", "published", "attachment"])
@pytest.mark.parametrize("source_link", [False, True], ids=["direct", "symlink"])
def test_archive_rejects_dotenv_inputs(tmp_path, role, source_link):
    dotenv = tmp_path / ".env"
    dotenv.write_text("FIXTURE_ONLY=placeholder\n", encoding="utf-8")
    source = dotenv
    if source_link:
        source = tmp_path / "fixture.md"
        source.symlink_to(dotenv)
    inputs = {name: EXAMPLE / f"{name}.md" for name in ("converted", "published")}
    attachments = None
    if role == "attachment":
        attachments = {"mineru/fixture.json": source, "figures.json": EXAMPLE / "source.txt"}
    else:
        inputs[role] = source
    root = tmp_path / "archive"
    with pytest.raises(ValueError, match="符号链接" if source_link else "\\.env") as error:
        archive(root, EXAMPLE / "source.txt", **inputs, attachments=attachments)
    assert "FIXTURE_ONLY" not in str(error.value)
    assert not root.exists() or list(root.iterdir()) == []
def test_concurrent_revisions_share_images_and_backup_is_independent(tmp_path):
    root = tmp_path / "archive"
    same_image = tmp_path / "same.png"
    same_image.write_bytes(b"shared image fixture")
    mapping = tmp_path / "figures.json"
    mapping.write_text('{"figures":[]}', encoding="utf-8")

    def save(label: str):
        original = tmp_path / f"{label}.txt"
        original.write_text(label, encoding="utf-8")
        key = f"images/{label}.png"
        revision = archive(
            root, original, EXAMPLE / "converted.md", EXAMPLE / "published.md",
            attachments={key: same_image, "figures.json": mapping},
        )
        return revision, key

    with ThreadPoolExecutor(max_workers=2) as executor:
        (first, first_key), (second, second_key) = executor.map(save, ("first", "second"))
    first_image = root / str(first) / first_key
    second_image = root / str(second) / second_key
    assert first_image.samefile(second_image)
    assert first_image.stat().st_mode & 0o222 == 0
    digest = checksum(same_image)
    blob = root / ".objects/sha256" / digest[:2] / digest
    assert blob.samefile(first_image)
    assert list((root / ".objects/sha256").glob("*/*")) == [blob]
    verify(root, first)
    verify(root, second)

    # Recovery carries the portable version bundle, independent of the object pool.
    restored = tmp_path / "restore"
    backup(root, restored, second)
    restored_image = restored / str(second) / second_key
    assert not restored_image.samefile(second_image)
    assert not (restored / ".objects").exists()
    verify(restored, second)

    bad_copy = tmp_path / "broken-object"
    bad_copy.write_bytes(b"broken")
    bad_copy.chmod(0o400)
    bad_copy.replace(blob)
    with pytest.raises(ValueError, match="共享图片校验失败"):
        save("third")
    assert len([item for item in root.iterdir() if not item.name.startswith(".")]) == 2
    verify(root, first)
    verify(restored, second)


def test_archive_images_without_hard_link_support(tmp_path, monkeypatch):
    def unsupported(*args, **kwargs):
        raise OSError(errno.ENOTSUP, "hard links unavailable")

    monkeypatch.setattr(archive_module.os, "link", unsupported)
    fixture = tmp_path / "fixture"
    fixture.write_bytes(b"fixture")
    root = tmp_path / "archive"
    revision = archive(
        root, EXAMPLE / "source.txt", EXAMPLE / "converted.md", EXAMPLE / "published.md",
        attachments={"images/fixture.png": fixture, "figures.json": fixture},
    )
    assert (root / str(revision) / "images/fixture.png").read_bytes() == b"fixture"
    verify(root, revision)
