"""Read-only local archive preview. Run on loopback for a single developer."""

from pathlib import Path
from typing import Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from eco_agri.archive import attachment_path, checksum, manifest, regular_file, role_path
from eco_agri.media import load_figures


def create_app(root: Path) -> FastAPI:
    """为指定归档根目录创建单机只读查看应用，由调用方配置回环监听。"""
    app = FastAPI(title="EcoAgri 资料校验", version="0.1.0")

    @app.get("/health/live")
    def health() -> dict:
        """检查查看器进程是否可响应。归档内容校验由离线命令负责。"""
        return {"status": "ok"}

    @app.get("/api/v1/revisions/{revision}")
    def details(revision: UUID) -> dict:
        """返回指定版本的清单。版本或清单缺失时返回 404，清单校验失败时返回 409。"""
        try:
            return manifest(root, revision)
        except FileNotFoundError as exc:
            raise HTTPException(404, "资料版本不存在") from exc
        except ValueError as exc:
            raise HTTPException(409, "资料清单无效") from exc

    @app.get("/api/v1/revisions/{revision}/files/{role}")
    def read_file(revision: UUID, role: Literal["original", "converted", "published"]):
        """预览版本中的常规文件。原件以附件下载，Markdown 以纯文本展示。"""
        data = details(revision)
        entry = data["files"][role]
        path = role_path(root / str(revision), data, role)
        try:
            regular_file(path, role)
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "归档文件缺失或无效") from exc
        if role == "original":
            return FileResponse(path, filename=entry["name"], media_type="application/octet-stream")
        # Markdown 可能含 HTML，纯文本和 nosniff 让查看器展示原始内容。
        return FileResponse(path, media_type="text/plain; charset=utf-8",
                            headers={"X-Content-Type-Options": "nosniff"})

    def revision_images(revision: UUID):
        data = details(revision)
        directory = root / str(revision)
        try:
            return directory, data.get("attachments", {}), load_figures(directory, data)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, "图片映射无效") from exc

    @app.get("/api/v1/revisions/{revision}/images")
    def list_images(revision: UUID):
        """返回图号、位置与查看 URL。位置为原页及转换原稿中所在块的末行。

        页码和行号从 1 开始，无法定位或旧映射未记录时为空。
        """
        _, _, figures = revision_images(revision)
        return [
            {"id": item.id, "page": item.page, "source_block_end_line": item.source_block_end_line,
             "url": f"/api/v1/revisions/{revision}/images/{quote(item.id)}"}
            for item in figures
        ]

    @app.get("/api/v1/revisions/{revision}/images/{figure_id}")
    def read_image(revision: UUID, figure_id: str):
        """按版本和图号取图。校验失败时返回 409，未登记的图号返回 404。"""
        directory, attachments, figures = revision_images(revision)
        figure = next((item for item in figures if item.id == figure_id), None)
        if figure is None:
            raise HTTPException(404, "图片不存在")
        try:
            path = regular_file(attachment_path(directory, figure.key), "图片")
            if checksum(path) != attachments[figure.key]:
                raise ValueError("图片校验失败")
        except (ValueError, OSError) as exc:
            raise HTTPException(409, "归档图片无效") from exc
        return FileResponse(
            path, media_type=figure.mime,
            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
        )

    return app
