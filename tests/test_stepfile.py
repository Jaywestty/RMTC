from pathlib import Path

import pytest

from rmtc.models import NetworkPolicy, StepType
from rmtc.stepfile import StepFileError, load_stepfile

VALID = """\
image: python:3.12-slim
steps:
  - id: install
    type: command
    run: pip install -r requirements.txt
  - id: serve
    type: service
    run: uvicorn app.main:app
    port: 8000
  - id: docs
    type: http_check
    url: http://127.0.0.1:8000/docs
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "steps.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_a_valid_step_file(tmp_path):
    step_file = load_stepfile(write(tmp_path, VALID))
    assert [step.type for step in step_file.steps] == [
        StepType.command,
        StepType.service,
        StepType.http_check,
    ]
    assert step_file.network is NetworkPolicy.installs_only
    assert step_file.image == "python:3.12-slim"
    assert step_file.steps[1].timeout_seconds == 300


def test_rejects_unknown_fields(tmp_path):
    text = "steps:\n  - id: a\n    type: command\n    run: echo hi\n    typo: true\n"
    with pytest.raises(StepFileError, match="Extra inputs are not permitted"):
        load_stepfile(write(tmp_path, text))


def test_rejects_duplicate_ids(tmp_path):
    text = (
        "steps:\n"
        "  - id: a\n    type: command\n    run: echo 1\n"
        "  - id: a\n    type: command\n    run: echo 2\n"
    )
    with pytest.raises(StepFileError, match="duplicate step ids: a"):
        load_stepfile(write(tmp_path, text))


def test_rejects_service_without_port(tmp_path):
    text = "steps:\n  - id: serve\n    type: service\n    run: python app.py\n"
    with pytest.raises(StepFileError, match="needs 'port'"):
        load_stepfile(write(tmp_path, text))


def test_rejects_http_check_without_url(tmp_path):
    text = "steps:\n  - id: docs\n    type: http_check\n"
    with pytest.raises(StepFileError, match="needs 'url'"):
        load_stepfile(write(tmp_path, text))


def test_rejects_empty_step_list(tmp_path):
    with pytest.raises(StepFileError, match="at least 1 item"):
        load_stepfile(write(tmp_path, "steps: []\n"))


def test_rejects_bad_yaml(tmp_path):
    with pytest.raises(StepFileError, match="invalid YAML"):
        load_stepfile(write(tmp_path, "steps: [\n"))


def test_rejects_missing_file(tmp_path):
    with pytest.raises(StepFileError, match="cannot read"):
        load_stepfile(tmp_path / "nope.yaml")
