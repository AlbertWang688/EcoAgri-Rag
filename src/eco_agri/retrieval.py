"""Read-only, single-document baseline for developer acceptance tests."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from eco_agri.settings import Retrieval, bearer_key, required


class NoRedirect(HTTPRedirectHandler):
    """保留调用方指定的检索端点和凭据边界，拒绝自动跳转。"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def retrieve(question: str, env: dict, options: Retrieval) -> list:
    """对 `env` 中指定知识库的一份文档检索，返回第一页分片。

    无命中时返回空列表。业务响应失败、结构无效或命中超出目标文档时抛出异常，
    调用方应中止本次查询。
    """
    dataset = required(env, "RAGFLOW_DATASET_ID")
    document = required(env, "RAGFLOW_DOCUMENT_ID")
    payload = {
        **options.model_dump(exclude={"timeout_seconds"}),
        "question": question,
        "page": 1,
        "dataset_ids": [dataset],
        "document_ids": [document],
    }
    if options.include_knowledge_compilation:
        payload["knowledge_compilation_scope"] = "document"
    request = Request(
        required(env, "RAGFLOW_URL").rstrip("/") + "/api/v1/retrieval",
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + bearer_key(env, "RAGFLOW_API_KEY"),
                 "Content-Type": "application/json"},
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=options.timeout_seconds) as res:
            result = json.load(res)
    except HTTPError as exc:
        raise ValueError(f"检索 HTTP {exc.code}，请检查鉴权和接口地址") from None
    except URLError:
        raise ValueError("无法连接检索服务，请检查网络和 RAGFLOW_URL") from None
    except TimeoutError:
        raise ValueError("检索超时，请检查服务负载和检索超时设置") from None
    if not isinstance(result, dict) or result.get("code") != 0:
        raise ValueError("RAGFlow 业务校验失败，请检查 API Key、资料范围和模型状态")
    body = result.get("data")
    if not isinstance(body, dict) or not isinstance(body.get("chunks"), list):
        raise ValueError("返回结构缺少 data.chunks")
    rows = body["chunks"]
    # 请求已限定文档范围，仍须核对服务返回的证据归属后才能交给调用方。
    for row in rows:
        if not isinstance(row, dict) or row.get("document_id") != document or row.get("dataset_id") != dataset:
            raise ValueError("检索结果超出指定文档或知识库范围")
    return rows
