"""Project configuration. Run application commands from the project root."""

import os
from pathlib import Path
from typing import Literal

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field


class Options(BaseModel):
    """配置边界拒绝拼错的键，校验错误的文本表示隐藏原始输入值。"""
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Server(Options):
    host: Literal["127.0.0.1", "::1", "localhost"]
    port: int = Field(ge=1, le=65535)


class Retrieval(Options):
    timeout_seconds: int = Field(gt=0, le=300)
    page_size: int = Field(ge=1, le=100)
    keywords_similarity_weight: float = Field(ge=0, le=1)
    similarity_threshold: float = Field(ge=0, le=1)
    include_knowledge_compilation: bool


class Ingestion(Options):
    source_dir: Path = Path("var/inbox")
    output_dir: Path = Path("var/archive")
    ocr_mode: Literal["auto", "txt", "ocr"] = "auto"
    vision_model: str = Field(default="deepseek-flash", min_length=1)
    request_timeout_seconds: int = Field(default=60, gt=0, le=300)
    mineru_task_query_retries: int = Field(default=2, ge=0, le=5)
    ragflow_image_max_body_bytes: int = Field(default=1 << 20, gt=0)
    task_timeout_seconds: int = Field(default=1800, gt=0, le=14400)
    poll_seconds: float = Field(default=3, gt=0, le=30)


class Settings(Options):
    server: Server
    retrieval: Retrieval
    ingestion: Ingestion = Field(default_factory=Ingestion)


def ingestion_dirs(options: Ingestion, env: dict) -> tuple[Path, Path]:
    """返回绝对的原件目录和归档目录。环境变量可覆盖 YAML，相对路径以当前目录解析。"""
    return (
        Path(env.get("ECOAGRI_SOURCE_DIR") or options.source_dir).resolve(),
        Path(env.get("ECOAGRI_ARCHIVE") or options.output_dir).resolve(),
    )


class OperatorField(Options):
    type: str = Field(min_length=1)
    description: str = Field(min_length=1)
    rule: str = Field(min_length=1)


class Operator(Options):
    timeout_seconds: int = Field(gt=0, le=300)
    entities: list[OperatorField] = Field(min_length=1)
    relations: list[OperatorField] = Field(min_length=1)
    global_rules: str = Field(min_length=1)
    rechunk_rules: str = Field(min_length=1)


def yaml_values(path: Path):
    """加载本地配置，遇到语法错误时仅显示文件名以避免回显配置片段。"""
    try:
        return yaml.safe_load(path.read_text("utf-8"))
    except yaml.YAMLError:
        raise ValueError(f"{path.name} 的 YAML 语法无效") from None


def settings(root: Path = Path(".")) -> Settings:
    """读取并校验项目的共享应用配置。用户凭据由 `environment` 单独加载。"""
    return Settings.model_validate(yaml_values(root / "config/app.yaml"))


def operator_settings(root: Path) -> Operator:
    """读取维护工具规则。类型键忽略首尾空白及大小写后，仍须在类别内非空且唯一。"""
    result = Operator.model_validate(yaml_values(root / "config/operator.yaml"))
    for fields in (result.entities, result.relations):
        names = [field.type.strip().casefold() for field in fields]
        if "" in names or len(set(names)) != len(names):
            raise ValueError("operator.yaml 中的类型名称为空或重复")
    return result


def environment(root: Path = Path(".")) -> dict:
    """读取 `.env` 的原始值并叠加进程环境。保留凭据中的字面量，禁用变量插值。"""
    return {**dotenv_values(root / ".env", interpolate=False), **os.environ}


def required(env: dict, key: str) -> str:
    """读取非空配置值。缺失时报变量名，保留有效配置的原始文本。"""
    value = env.get(key)
    if not value or not value.strip():
        raise ValueError(f"请在项目根目录 .env 填写 {key}")
    return value


def bearer_key(env: dict, key: str) -> str:
    """在 HTTP 客户端接触凭据前拒绝空白和控制字符。错误只使用配置键名。"""
    value = required(env, key)
    if any(not 33 <= ord(character) <= 126 for character in value):
        raise ValueError(f"{key} 格式无效，请检查 .env 或环境变量")
    return value
