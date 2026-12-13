from pathlib import Path

import pytest

from rmtc.models import RunStatus, StepStatus
from rmtc.runner import Runner
from rmtc.stepfile import load_stepfile

pytestmark = pytest.mark.docker

WORKING_APP = """\
import os
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"hello\\n"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8000"))), Handler).serve_forever()
"""

BROKEN_APP = """\
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

DATABASE_URL = os.environ["DATABASE_URL"]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
"""

WORKING_STEPS = """\
image: python:3.12-slim
network: never
steps:
  - id: install
    type: command
    run: pip install -r requirements.txt
    timeout_seconds: 120
  - id: serve
    type: service
    run: python app.py
    port: 8000
    timeout_seconds: 60
  - id: home
    type: http_check
    url: http://127.0.0.1:8000/
    expect_status: 200
"""

BROKEN_STEPS = """\
image: python:3.12-slim
network: never
steps:
  - id: install
    type: command
    run: pip install -r requirements.txt
  - id: serve
    type: service
    run: python app.py
    port: 8000
    timeout_seconds: 30
  - id: home
    type: http_check
    url: http://127.0.0.1:8000/
"""


def write_project(tmp_path: Path, app: str) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text(app, encoding="utf-8")
    (repo / "requirements.txt").write_text("", encoding="utf-8")
    return repo


def run_project(tmp_path: Path, repo: Path, steps_text: str, docker_client):
    steps_path = tmp_path / "steps.yaml"
    steps_path.write_text(steps_text, encoding="utf-8")
    runner = Runner(load_stepfile(steps_path), repo)
    result = runner.run()
    leftovers = docker_client.containers.list(
        all=True, filters={"label": f"rmtc.run={runner.run_id}"}
    )
    assert leftovers == [], "the sandbox container was not removed"
    return result


def test_working_repo_passes(tmp_path, docker_client):
    repo = write_project(tmp_path, WORKING_APP)
    result = run_project(tmp_path, repo, WORKING_STEPS, docker_client)
    assert result.status is RunStatus.passed, result.error
    assert [step.status for step in result.steps] == [
        StepStatus.passed,
        StepStatus.passed,
        StepStatus.passed,
    ]


def test_broken_repo_fails_with_the_right_step_and_output(tmp_path, docker_client):
    repo = write_project(tmp_path, BROKEN_APP)
    result = run_project(tmp_path, repo, BROKEN_STEPS, docker_client)
    assert result.status is RunStatus.failed
    serve = result.steps[1]
    assert serve.id == "serve"
    assert serve.status is StepStatus.failed
    assert "KeyError" in serve.output_tail
    assert result.steps[2].status is StepStatus.not_verified


def test_manual_step_is_partial(tmp_path, docker_client):
    repo = write_project(tmp_path, WORKING_APP)
    steps = """\
image: python:3.12-slim
network: never
steps:
  - id: create-key
    type: manual
    run: Create an API key in the dashboard
"""
    result = run_project(tmp_path, repo, steps, docker_client)
    assert result.status is RunStatus.partial
    assert result.steps[0].status is StepStatus.not_verified
