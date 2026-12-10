import io
import json
import os
import runpy
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest
from pydantic import ValidationError

from eco_agri import cli, retrieval
from eco_agri.settings import environment, operator_settings, required, settings

ROOT = Path(__file__).resolve().parents[1]


def test_dotenv_literal_and_process_override(tmp_path, monkeypatch):
    monkeypatch.delenv("EXAMPLE_LITERAL", raising=False)
    monkeypatch.setenv("EXAMPLE_TARGET", "override")
    (tmp_path / ".env").write_text("EXAMPLE_LITERAL='x${NAME}#y'\nEXAMPLE_TARGET=file\n")
    values = environment(tmp_path)
    assert values["EXAMPLE_LITERAL"] == "x${NAME}#y"
    assert values["EXAMPLE_TARGET"] == "override"
    with pytest.raises(ValueError, match="MISSING_INPUT"):
        required(values, "MISSING_INPUT")


def test_yaml_only_accepts_supported_options(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    config_file = config / "app.yaml"
    base = (ROOT / "config/app.yaml").read_text()
    config_file.write_text(base + "\nunexpected_option: private-example\n")
    with pytest.raises(ValidationError) as exc:
        settings(tmp_path)
    assert "private-example" not in str(exc.value)
    config_file.write_text(base.replace("127.0.0.1", "0.0.0.0"))
    with pytest.raises(ValidationError):
        settings(tmp_path)
    config_file.write_text(base.replace("ragflow_image_max_body_bytes: 1048576", "ragflow_image_max_body_bytes: 0"))
    with pytest.raises(ValidationError, match="ragflow_image_max_body_bytes"):
        settings(tmp_path)
    for retries in (-1, 6):
        config_file.write_text(base.replace("mineru_task_query_retries: 2", f"mineru_task_query_retries: {retries}"))
        with pytest.raises(ValidationError, match="mineru_task_query_retries"):
            settings(tmp_path)


def test_single_document_retrieval(monkeypatch):
    env = {"RAGFLOW_URL": "https://test.invalid", "RAGFLOW_API_KEY": "fixture",
           "RAGFLOW_DATASET_ID": "kb", "RAGFLOW_DOCUMENT_ID": "doc"}
    opts = settings(ROOT).retrieval
    chunks = [{"dataset_id": "kb", "document_id": "doc", "content": "A-07"}]

    class FakeOpener:
        def open(self, request, timeout):
            assert request.full_url == "https://test.invalid/api/v1/retrieval"
            assert request.get_header("Authorization") == "Bearer fixture"
            payload = json.loads(request.data)
            expected = {
                **opts.model_dump(exclude={"timeout_seconds"}), "page": 1, "question": "问题",
                "dataset_ids": ["kb"], "document_ids": ["doc"],
            }
            if opts.include_knowledge_compilation:
                expected["knowledge_compilation_scope"] = "document"
            assert payload == expected
            assert timeout == opts.timeout_seconds
            return io.BytesIO(json.dumps({"code": 0, "data": {"chunks": chunks}}).encode())

    monkeypatch.setattr(retrieval, "build_opener", lambda *args: FakeOpener())
    assert retrieval.retrieve("问题", env, opts) == chunks
    opts = opts.model_copy(update={"include_knowledge_compilation": True})
    assert retrieval.retrieve("问题", env, opts) == chunks
    chunks[0]["document_id"] = "another"
    with pytest.raises(ValueError, match="超出"):
        retrieval.retrieve("问题", env, opts)
    env["RAGFLOW_DOCUMENT_ID"] = ""
    with pytest.raises(ValueError, match="RAGFLOW_DOCUMENT_ID"):
        retrieval.retrieve("问题", env, opts)


@pytest.mark.parametrize("separator", ["\n", "\r", "\t", " ", "非"])
def test_cli_keeps_invalid_ragflow_key_out_of_errors(monkeypatch, capsys, separator):
    key = f"fixture-private-start{separator}fixture-private-end"
    env = {"RAGFLOW_URL": "https://test.invalid", "RAGFLOW_API_KEY": key,
           "RAGFLOW_DATASET_ID": "kb", "RAGFLOW_DOCUMENT_ID": "doc"}
    monkeypatch.setattr(cli, "environment", lambda: env)
    monkeypatch.setattr("sys.argv", ["eco-agri", "retrieve", "fixture"])
    monkeypatch.setattr(retrieval, "build_opener", lambda *args: pytest.fail("invalid key reached HTTP client"))
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 1
    stderr = capsys.readouterr().err
    assert "RAGFLOW_API_KEY" in stderr
    assert "fixture-private" not in stderr


def test_operator_template_and_duplicate_guard(tmp_path):
    template = (ROOT / "config/operator.yaml").read_text()
    config = tmp_path / "config"
    config.mkdir()
    (config / "operator.yaml").write_text(template)
    operator = operator_settings(tmp_path)
    assert any(item.type == "Plant" for item in operator.entities)
    assert any(item.type == "COMPANION_WITH" for item in operator.relations)
    (config / "operator.yaml").write_text(template.replace("type: Animal", "type: Plant", 1))
    with pytest.raises(ValueError, match="重复"):
        operator_settings(tmp_path)


@pytest.mark.parametrize("separator", ["\n", "\r\n"])
def test_operator_cli_does_not_print_malformed_authorization(tmp_path, separator):
    result = subprocess.run(
        [sys.executable, str(ROOT / "ecoagri_configure.py"), "--export-only"],
        cwd=ROOT, capture_output=True, text=True, timeout=5,
        env={**os.environ, "RAGFLOW_URL": "https://operator.test.invalid",
             "RAGFLOW_OPERATOR_GROUP_ID": "group-fixture", "ECOAGRI_OPERATOR_EXPORT": str(tmp_path),
             "RAGFLOW_AUTHORIZATION": f"Bearer fixture-private-start{separator}fixture-private-end"},
    )
    assert result.returncode != 0
    assert "fixture-private" not in result.stderr
    assert "RAGFLOW_AUTHORIZATION" in result.stderr
    assert result.stdout == ""
    assert list(tmp_path.iterdir()) == []


def test_operator_cli_preserves_valid_header_and_sanitizes_request_errors(tmp_path, monkeypatch, capsys):
    token = "Bearer fixture-private-value"
    for key, value in {
        "RAGFLOW_URL": "https://operator.test.invalid", "RAGFLOW_OPERATOR_GROUP_ID": "group-fixture",
        "ECOAGRI_OPERATOR_EXPORT": str(tmp_path), "RAGFLOW_AUTHORIZATION": token,
    }.items():
        monkeypatch.setenv(key, value)

    class FakeOpener:
        def open(self, request, timeout):
            assert request.get_header("Authorization") == token
            raise ValueError(f"HTTP client exception contains {token}")

    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: FakeOpener())
    monkeypatch.setattr(sys, "argv", ["ecoagri_configure.py", "--export-only"])
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(ROOT / "ecoagri_configure.py"), run_name="__main__")
    assert error.value.code == 1
    output = capsys.readouterr()
    assert "ValueError" in output.err
    assert "fixture-private" not in output.err
    assert list(tmp_path.iterdir()) == []
