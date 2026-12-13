from rmtc.models import RunResult, RunStatus, StepResult, StepStatus, StepType
from rmtc.report import render_markdown, write_reports


def sample_result() -> RunResult:
    return RunResult(
        run_id="20260101T000000-abcdef",
        status=RunStatus.failed,
        repo="examples/broken-app",
        image="python:3.12-slim",
        steps=[
            StepResult(
                id="install",
                type=StepType.command,
                status=StepStatus.passed,
                exit_code=0,
                duration_seconds=1.2,
            ),
            StepResult(
                id="serve",
                type=StepType.service,
                status=StepStatus.failed,
                detail="the service exited before opening its port",
                output_tail="KeyError: 'DATABASE_URL'",
            ),
        ],
    )


def test_markdown_contains_the_outcome():
    text = render_markdown(sample_result())
    assert "**failed**" in text
    assert "`serve`" in text
    assert "KeyError" in text


def test_reports_are_written(tmp_path):
    json_path, markdown_path = write_reports(sample_result(), tmp_path)
    assert json_path.exists() and markdown_path.exists()
    assert '"status": "failed"' in json_path.read_text(encoding="utf-8")
