"""The ``rmtc`` command line."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Optional

import typer

from .models import NetworkPolicy, RunResult, RunStatus, StepFile
from .report import write_reports
from .runner import Runner
from .source import is_url
from .stepfile import StepFileError, load_stepfile

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Check whether a README's setup steps actually work in a clean container.",
)

_COLORS = {
    RunStatus.passed: typer.colors.GREEN,
    RunStatus.failed: typer.colors.RED,
    RunStatus.partial: typer.colors.YELLOW,
    RunStatus.error: typer.colors.RED,
}


@app.command()
def run(
    steps_file: Annotated[
        Path, typer.Argument(help="Step file (YAML) that lists the commands to run.")
    ],
    repo: Annotated[
        str,
        typer.Option("--repo", "-r", help="Project directory or public repository URL."),
    ] = ".",
    report_dir: Annotated[
        Path,
        typer.Option("--report-dir", help="Directory for the JSON and Markdown reports."),
    ] = Path("rmtc-reports"),
    network: Annotated[
        Optional[NetworkPolicy],
        typer.Option("--network", help="Override the step file's network policy."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Print the JSON report to stdout instead of writing report files.",
        ),
    ] = False,
) -> None:
    """Run every step in a fresh container and report the outcome."""
    if not is_url(repo) and not Path(repo).is_dir():
        typer.secho(
            f"error: repository directory not found: {repo}",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=RunStatus.error.exit_code)
    try:
        step_file = load_stepfile(steps_file)
    except StepFileError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=RunStatus.error.exit_code)

    runner = Runner(step_file, repo, network=network)
    result = runner.run()

    if json_output:
        typer.echo(result.model_dump_json(indent=2))
        raise typer.Exit(code=result.exit_code)

    json_path, markdown_path = write_reports(result, report_dir)

    typer.secho(f"result: {result.status.value}", fg=_COLORS[result.status], bold=True)
    for step in result.steps:
        typer.echo(f"  {step.id:<24} {step.type.value:<12} {step.status.value}")
    if result.error:
        typer.secho(f"error: {result.error}", fg=typer.colors.RED, err=True)
    typer.echo(f"report: {markdown_path}  {json_path}")
    raise typer.Exit(code=result.exit_code)


@app.command()
def validate(
    steps_file: Annotated[Path, typer.Argument(help="Step file (YAML) to validate.")],
) -> None:
    """Check that a step file is valid without running anything."""
    try:
        step_file = load_stepfile(steps_file)
    except StepFileError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=RunStatus.error.exit_code)
    typer.secho(
        f"OK: {len(step_file.steps)} step(s), image {step_file.image}",
        fg=typer.colors.GREEN,
    )


@app.command()
def schema(
    report: Annotated[
        bool,
        typer.Option(
            "--report",
            help="Print the run report schema instead of the step file schema.",
        ),
    ] = False,
) -> None:
    """Print the JSON schema of the step file (or of a run report) for tooling and agents."""
    model = RunResult if report else StepFile
    typer.echo(json.dumps(model.model_json_schema(), indent=2))
