"""Local archive, document preparation, and RAGFlow commands."""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from eco_agri.archive import archive, backup, verify
from eco_agri.settings import environment, ingestion_dirs, required, settings


def main(argv: list[str] | None = None) -> None:
    """分发显式参数或进程命令行。批量准备失败时保留已产出的版本 UUID。"""
    parser = argparse.ArgumentParser(description="转换、归档、发布和查询 EcoAgri 资料")
    parser.add_argument("--root", type=Path, help="仅本次命令使用的归档目录")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("archive", help="将原件、转换稿、已审核清洗稿保存为新版本")
    for role in ("original", "converted", "published"):
        create.add_argument(f"--{role}", type=Path, required=True)
    check = commands.add_parser("verify", help="校验指定版本的文件和附件")
    check.add_argument("revision", type=UUID)
    copy = commands.add_parser("backup", help="备份指定版本并校验独立副本")
    copy.add_argument("revision", type=UUID)
    commands.add_parser("serve", help="启动本地只读查看 API")
    prepare = commands.add_parser("prepare", help="用 MinerU 转换原件并生成带图片说明的发布候选稿")
    prepare.add_argument("names", nargs="*", help="原件目录中的文件名，省略时处理目录中的所有支持格式")
    review = commands.add_parser("review", help="将修改后的 Markdown 保存为新版本并保留图片")
    review.add_argument("revision", type=UUID)
    review.add_argument("markdown", type=Path)
    review.add_argument(
        "--accept-missing-images", action="store_true",
        help="审核稿删除了部分已登记图片时，跳过交互确认直接以审核稿为准",
    )
    publish = commands.add_parser("publish", help="确认审核后上传指定版本到 RAGFlow")
    publish.add_argument("revision", type=UUID)
    publish.add_argument("--retry-parse", action="store_true", help="重试这一份失败或取消的文档分片")
    search = commands.add_parser("retrieve", help="按资料版本或 .env 指定的单份文档检索")
    search.add_argument("--revision", type=UUID, help="查询通过 publish 已入库的本地版本")
    search.add_argument("question")
    args = parser.parse_args(argv)
    try:
        env = environment()
        config = settings()
        source, archive_root = ingestion_dirs(config.ingestion, env)
        root = (args.root or archive_root).resolve()
        # 纯归档和校验命令在无网络凭据的环境中也能运行，只在联网命令中创建客户端。
        if args.command in {"prepare", "publish"} or (args.command == "retrieve" and args.revision):
            import httpx

            with httpx.Client(timeout=config.ingestion.request_timeout_seconds) as http:
                if args.command == "prepare":
                    from eco_agri.ingestion import prepare, sources

                    if root.is_relative_to(source) or source.is_relative_to(root):
                        raise ValueError("原件目录和输出目录须独立，且不能互相包含")
                    failed = 0
                    for index, item in enumerate(sources(source, args.names), start=1):
                        try:
                            print(prepare(http, env, config.ingestion, root, item), flush=True)
                        except (ValueError, OSError) as exc:
                            failed += 1
                            reason = error_message(exc)
                            print(f"第 {index} 份原件转换未完成：{reason}", file=sys.stderr)
                    if failed:
                        parser.exit(1, f"共有 {failed} 份转换未完成，可重跑原命令\n")
                    return
                if args.command == "publish":
                    from eco_agri.ingestion import publish

                    result = publish(http, env, config.ingestion, root, args.revision, retry_parse=args.retry_parse)
                    print(json.dumps(result, ensure_ascii=False))
                    return
                from eco_agri.ingestion import published_document

                document = published_document(http, env, config.ingestion, root, args.revision)
                # 显式指定的版本用核对后的远端文档 ID，供后续单文档检索限定范围。
                env = {**env, "RAGFLOW_DOCUMENT_ID": document}
        if args.command == "retrieve":
            from eco_agri.retrieval import retrieve
            print(json.dumps(retrieve(args.question, env, config.retrieval), ensure_ascii=False, indent=2))
            return
        if args.command == "review":
            from eco_agri.ingestion import review

            confirm = (lambda _: True) if args.accept_missing_images else confirm_missing_figures
            print(review(root, args.revision, args.markdown, confirm_missing=confirm))
            return
        if args.command == "serve":
            import uvicorn
            from eco_agri.api import create_app
            server = config.server
            uvicorn.run(create_app(root), host=server.host, port=server.port)
        elif args.command == "archive":
            print(archive(root, args.original, args.converted, args.published))
        elif args.command == "backup":
            backup(root, Path(required(env, "ECOAGRI_BACKUP")), args.revision)
            print("OK")
        else:
            verify(root, args.revision)
            print("OK")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"错误：{error_message(exc)}\n")


def confirm_missing_figures(missing) -> bool:
    """向 stderr 展示审核稿缺失的图片链接并询问用户。非交互终端拒绝静默移除。"""
    lines = ["审核稿缺少以下已登记图片："]
    for figure in missing:
        lines.append(f"  - {figure.id}：{quote(figure.key, safe='/')}")
    if not sys.stdin.isatty():
        raise ValueError(
            "\n".join(lines) + "\n请补全缺失图片说明，或在确认以审核稿为准时附加 --accept-missing-images"
        )
    print("\n".join(lines), file=sys.stderr)
    print("是否以审核稿为准（从新版本中移除以上图片登记）？[y/N] ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().lower() in {"y", "yes"}


def error_message(exc: OSError | ValueError) -> str:
    """为文件系统或编码异常生成不包含实际路径及原始文本片段的诊断。"""
    if isinstance(exc, OSError):
        return f"本地读写失败（{type(exc).__name__}），请检查文件、目录权限和磁盘空间"
    if isinstance(exc, UnicodeError):
        return "文本编码无效，要求 UTF-8"
    return str(exc)
