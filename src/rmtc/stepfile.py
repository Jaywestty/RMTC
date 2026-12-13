"""Loading and validating step files."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from .models import StepFile


class StepFileError(ValueError):
    """A step file could not be read or does not match the schema."""


def load_stepfile(path: Path) -> StepFile:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise StepFileError(f"cannot read {path}: {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise StepFileError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise StepFileError(
            f"{path}: the top level must be a mapping, got {type(data).__name__}"
        )
    try:
        return StepFile.model_validate(data)
    except ValidationError as exc:
        raise StepFileError(f"{path}: invalid step file:\n{exc}") from exc
