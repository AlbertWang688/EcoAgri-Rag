"""HTTP clients for the MinerU Tasks and OpenAI-compatible vision APIs."""

import base64
import json
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urljoin

import httpx

from eco_agri.settings import Ingestion, required


class ServiceHTTPError(ValueError):
    """向调用方提供可判断的 HTTP 状态码，省略服务返回的原始错误正文。"""
    def __init__(self, name: str, operation: str, status_code: int):
        super().__init__(f"{name} {operation}失败（HTTP {status_code}）")
        self.status_code = status_code


class ServiceTimeoutError(ValueError):
    """保留连接或读取阶段，供允许重试的调用方使用。"""
    def __init__(self, name: str, operation: str, phase: Literal["连接", "读取"]):
        super().__init__(f"{name} {operation}连接失败或超时")
        self.phase = phase


class Service:
    """外部服务的 HTTP 边界，复用由调用方创建和关闭的客户端。"""
    def __init__(self, http: httpx.Client, name: str, base: str, key: str = ""):
        self.http = http
        self.name = name
        self.base = base.rstrip("/") + "/"
        self.origin = self._origin(self.base)
        self.headers = {"Authorization": "Bearer " + key} if key else {}

    def _origin(self, url: str) -> tuple:
        try:
            parsed = httpx.URL(url)
            if parsed.scheme in {"http", "https"} and parsed.host and not parsed.userinfo:
                return parsed.scheme, parsed.host, parsed.port
        except (httpx.InvalidURL, ValueError):
            pass
        raise ValueError(f"{self.name} 的 URL 无效")

    @contextmanager
    def response(self, method: str, path: str, operation: str, *, headers=None, timeout=None, **kwargs):
        """打开成功响应的流，离开上下文时关闭响应。

        `path` 可以是接口相对路径或服务返回的上传、下载地址。服务凭据仅随同源请求发送，
        签名链接需要的附加请求头由调用方提供。禁用自动跳转以维持此边界。
        """
        url = urljoin(self.base, path)
        origin = self._origin(url)
        authorization = self.headers if origin == self.origin else {}
        options = {"timeout": timeout} if timeout is not None else {}
        try:
            with self.http.stream(
                method, url, headers={**authorization, **(headers or {})},
                follow_redirects=False, **options, **kwargs,
            ) as response:
                if not response.is_success:
                    raise ServiceHTTPError(self.name, operation, response.status_code)
                yield response
        except (httpx.ConnectTimeout, httpx.ReadTimeout) as exc:
            phase: Literal["连接", "读取"] = "连接" if isinstance(exc, httpx.ConnectTimeout) else "读取"
            raise ServiceTimeoutError(self.name, operation, phase) from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ValueError(f"{self.name} {operation}连接失败或超时") from None

    def object(self, method: str, path: str, operation: str, **kwargs) -> dict:
        """读取 JSON 对象响应，对格式错误提供不含原始响应正文的错误信息。"""
        with self.response(method, path, operation, **kwargs) as response:
            try:
                value = json.loads(response.read())
            except (ValueError, UnicodeError):
                raise ValueError(f"{self.name} {operation}返回无效 JSON") from None
        return object_value(value, f"{self.name} {operation}")


def object_value(value, operation: str) -> dict:
    """在读取外部 JSON 字段前确认对象结构，用操作名标记契约错误。"""
    if not isinstance(value, dict):
        raise ValueError(f"{operation}返回结构无效")
    return value


class Deadline:
    """按单调时钟计算异步任务的剩余预算，供请求超时和轮询间隔共用。"""
    def __init__(self, settings: Ingestion, operation: str):
        self.end = time.monotonic() + settings.task_timeout_seconds
        self.interval = settings.poll_seconds
        self.request_timeout = settings.request_timeout_seconds
        self.operation = operation

    def timeout(self) -> float:
        """返回本次请求可用的秒数。任务剩余预算耗尽时结束等待。"""
        remaining = self.end - time.monotonic()
        if remaining <= 0:
            raise ValueError(f"{self.operation}超时，可重跑原命令继续核对")
        return min(remaining, self.request_timeout)

    def pause(self) -> None:
        time.sleep(min(self.interval, self.timeout()))


class MinerU(Service):
    """对接 MinerU `/v1/tasks` 的单文件异步转换流程。"""
    def __init__(self, http: httpx.Client, env: dict, options: Ingestion):
        super().__init__(http, "MinerU", required(env, "MINERU_URL"), env.get("MINERU_API_KEY") or "")
        self.options = options

    def download(
        self, source: Path, name: str, digest: str, checkpoint: Path, output: Path,
    ) -> None:
        """提交或恢复已记录的转换任务，并把完整结果写入 `output`。

        `source` 是已校验的原件副本，`name` 是原文件名，`digest` 是其 SHA-256。
        调用方持有任务锁并管理任务目录。已过期、失败或取消的任务会清除任务 ID，
        其他中断允许按已记录的任务 ID 续跑。
        """
        deadline = Deadline(self.options, "MinerU 解析")
        task_id = checkpoint.read_text("utf-8").strip() if checkpoint.exists() else ""
        if task_id:
            try:
                task = self.task(task_id, deadline)
            except ServiceHTTPError as exc:
                if exc.status_code not in {404, 410}:
                    raise
                checkpoint.unlink()
                raise ValueError("MinerU 的原任务已过期，重跑命令将创建新任务") from None
        else:
            task = self.object(
                "POST", "v1/tasks", "创建任务", timeout=deadline.timeout(),
                json={
                    "files": [{"file_name": name, "bytes": source.stat().st_size, "sha256sum": digest}],
                    "ocr_mode": self.options.ocr_mode,
                    "output_formats": ["default"],
                },
            )
            task_id = task.get("task_id")
            if not isinstance(task_id, str) or not task_id:
                raise ValueError("MinerU 创建任务缺少 task_id")
            temporary = checkpoint.with_suffix(".part")
            temporary.write_text(task_id, encoding="utf-8")
            temporary.replace(checkpoint)
        uploaded = False
        while True:
            status = task.get("status")
            files = task.get("files")
            if not isinstance(files, list) or len(files) > 1:
                raise ValueError("MinerU 任务文件列表无效")
            file = object_value(files[0], "MinerU 任务文件") if files else {}
            file_status = file.get("status")
            if status in ("failed", "canceled", "cancelled") or file_status in ("failed", "canceled", "cancelled"):
                checkpoint.unlink()
                raise ValueError("MinerU 任务失败或已取消，可检查服务后重跑")
            if status == "completed" or file_status == "completed":
                result = file.get("result_url")
                if not isinstance(result, str) or not result:
                    raise ValueError("MinerU 任务完成但缺少结果下载地址")
                self.save_result(result, output, deadline)
                return
            if not uploaded and file.get("upload"):
                self.upload(source, object_value(file["upload"], "MinerU 上传"), deadline)
                uploaded = True
            deadline.pause()
            task = self.task(task_id, deadline)

    def task(self, task_id: str, deadline: Deadline) -> dict:
        """查询已知任务的状态，共用解析期限重试同一 GET 请求的连接或读取超时。"""
        path = "v1/tasks/" + quote(task_id, safe="")
        max_attempts = self.options.mineru_task_query_retries + 1
        attempts = 1
        while True:
            try:
                return self.object("GET", path, "查询任务", timeout=deadline.timeout())
            except ServiceTimeoutError as exc:
                if attempts >= max_attempts:
                    raise ValueError(
                        f"MinerU 查询任务{exc.phase}超时（已尝试 {attempts} 次），可重跑原命令继续查询同一任务"
                    ) from None
            deadline.pause()
            attempts += 1

    def upload(self, source: Path, upload: dict, deadline: Deadline) -> None:
        """按任务返回的 URL 和签名请求头上传原件，保留服务声明的 Content-Length。"""
        url = upload.get("url")
        headers = upload.get("headers") or {}
        if not isinstance(url, str) or not url or not isinstance(headers, dict) or not all(
            isinstance(key, str) and isinstance(value, str) for key, value in headers.items()
        ):
            raise ValueError("MinerU 返回的上传信息无效")
        if not any(key.lower() == "content-length" for key in headers):
            headers = {**headers, "Content-Length": str(source.stat().st_size)}
        with source.open("rb") as stream:
            chunks = iter(lambda: stream.read(1024 * 1024), b"")
            with self.response("PUT", url, "上传原件", headers=headers, content=chunks, timeout=deadline.timeout()):
                pass

    def save_result(self, url: str, output: Path, deadline: Deadline) -> None:
        """下载到临时文件，通过大小和时间检查后才把它公开为可复用的 ZIP。"""
        temporary = output.with_suffix(".part")
        with self.response("GET", url, "下载结果", timeout=deadline.timeout()) as response, temporary.open("wb") as stream:
            size = 0
            for block in response.iter_bytes():
                deadline.timeout()
                size += len(block)
                if size > 512 * 1024 * 1024:
                    raise ValueError("MinerU 结果 ZIP 超过 512 MiB")
                stream.write(block)
        temporary.replace(output)


VISION_PROMPT = (
    "用简短中文说明图片中直接可见的内容，优先说明图表标题、可辨识的图例或操作。"
    "无法辨认时写明，不推测品种、诊断、剂量或数据。只输出一到两句纯文本，不输出链接或 Markdown。"
)


class Vision(Service):
    """使用支持图片输入的 OpenAI 兼容接口生成候选图注。"""
    def __init__(self, http: httpx.Client, env: dict, model: str):
        super().__init__(
            http, "视觉模型", required(env, "ECOAGRI_VISION_URL"), required(env, "ECOAGRI_VISION_API_KEY"),
        )
        self.model = model

    def describe(self, image: Path, mime: str) -> str:
        """发送已校验的图片并返回单行图注。内容缺失、截断或过长时抛出异常。"""
        encoded = base64.b64encode(image.read_bytes()).decode("ascii")
        result = self.object(
            "POST", "chat/completions", "生成图片说明",
            json={"model": self.model, "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": VISION_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
                ],
            }], "max_tokens": 1024},
        )
        try:
            choice = result["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ValueError("视觉模型响应缺少图片说明") from None
        if not isinstance(content, str) or not content.strip():
            raise ValueError("视觉模型返回空图片说明")
        if choice.get("finish_reason") == "length" or len(content) > 1000:
            raise ValueError("视觉模型的图片说明被截断或过长")
        return " ".join(content.split())
