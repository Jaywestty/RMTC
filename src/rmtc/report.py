"""Markdown and JSON reports for a run."""

from __future__ import annotations

from pathlib import Path

from .models import RunResult


def render_markdown(result: RunResult) -> str:
    lines: list[str] = ["# README Truth Checker report", ""]
    lines.append(f"- **Run:** `{result.run_id}`")
    if result.repo:
        lines.append(f"- **Repository:** `{result.repo}`")
    if result.image:
        lines.append(f"- **Image:** `{result.image}`")
    if result.network is not None:
        lines.append(f"- **Network policy:** `{result.network.value}`")
    lines.append(f"- **Started:** {result.started_at}")
    lines.append(f"- **Duration:** {result.duration_seconds:.1f}s")
    lines.append(f"- **Result:** **{result.status.value}** (exit code {result.exit_code})")

    if result.error:
        lines += ["", "## Error", "", "```", result.error, "```"]

    if result.warnings:
        lines += ["", "## Warnings", ""]
        lines += [f"- {warning}" for warning in result.warnings]

    if result.steps:
        lines += [
            "",
            "## Steps",
            "",
            "| Step | Type | Status | Exit code | Duration |",
            "|-|-|-|-|-|",
        ]
        for step in result.steps:
            exit_text = "-" if step.exit_code is None else str(step.exit_code)
            lines.append(
                f"| `{step.id}` | {step.type.value} | {step.status.value} "
                f"| {exit_text} | {step.duration_seconds:.1f}s |"
            )
        for step in result.steps:
            if not step.detail and not step.output_tail:
                continue
            lines += ["", f"### `{step.id}` ({step.type.value}): {step.status.value}"]
            if step.detail:
                lines += ["", step.detail]
            if step.output_tail:
                lines += ["", "```log", step.output_tail, "```"]

    lines.append("")
    return "\n".join(lines)


def write_reports(result: RunResult, directory: Path) -> tuple[Path, Path]:
    """Write the JSON and Markdown reports; return their paths."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"rmtc-{result.run_id}.json"
    markdown_path = directory / f"rmtc-{result.run_id}.md"
    json_path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(result), encoding="utf-8")
    return json_path, markdown_path
