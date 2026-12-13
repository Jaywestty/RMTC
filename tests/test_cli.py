import json

from typer.testing import CliRunner

from rmtc.cli import app

runner = CliRunner()


def test_schema_prints_the_step_file_schema():
    result = runner.invoke(app, ["schema"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "steps" in data["properties"]


def test_schema_report_prints_the_run_schema():
    result = runner.invoke(app, ["schema", "--report"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "status" in data["properties"]


def test_validate_accepts_a_good_file(tmp_path):
    path = tmp_path / "steps.yaml"
    path.write_text(
        "steps:\n  - id: hello\n    type: command\n    run: echo hi\n", encoding="utf-8"
    )
    result = runner.invoke(app, ["validate", str(path)])
    assert result.exit_code == 0
    assert "OK: 1 step(s)" in result.output


def test_validate_rejects_a_bad_file(tmp_path):
    path = tmp_path / "steps.yaml"
    path.write_text("steps: []\n", encoding="utf-8")
    result = runner.invoke(app, ["validate", str(path)])
    assert result.exit_code == 3


def test_run_rejects_a_missing_repo(tmp_path):
    path = tmp_path / "steps.yaml"
    path.write_text(
        "steps:\n  - id: hello\n    type: command\n    run: echo hi\n", encoding="utf-8"
    )
    result = runner.invoke(app, ["run", str(path), "--repo", str(tmp_path / "nope")])
    assert result.exit_code == 3
