from rmtc.models import RunStatus, StepResult, StepStatus, StepType, summarize


def make(status: StepStatus, step_id: str = "s") -> StepResult:
    return StepResult(id=step_id, type=StepType.command, status=status)


def test_all_passed():
    assert summarize([make(StepStatus.passed)]) is RunStatus.passed


def test_any_failure_wins():
    steps = [make(StepStatus.not_verified, "a"), make(StepStatus.failed, "b")]
    assert summarize(steps) is RunStatus.failed


def test_not_verified_makes_it_partial():
    steps = [make(StepStatus.passed, "a"), make(StepStatus.not_verified, "b")]
    assert summarize(steps) is RunStatus.partial


def test_exit_codes():
    assert RunStatus.passed.exit_code == 0
    assert RunStatus.failed.exit_code == 1
    assert RunStatus.partial.exit_code == 2
    assert RunStatus.error.exit_code == 3
