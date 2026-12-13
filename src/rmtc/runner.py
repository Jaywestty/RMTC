"""Executing the steps of a step file inside the sandbox."""

from __future__ import annotations

import secrets
import shlex
import time
from datetime import datetime, timezone
from pathlib import Path

import docker

from .container import Sandbox, SandboxError
from .models import (
    NetworkPolicy,
    RunResult,
    RunStatus,
    StepFile,
    StepResult,
    StepSpec,
    StepStatus,
    StepType,
    summarize,
)
from .redact import redact, tail
from .session import SessionError, ShellSession, StepTimeout
from .source import SourceError, prepared_repo

LOG_DIR = "/tmp/rmtc"


class Runner:
    """Runs a step file in one sandbox container and collects the results."""

    def __init__(
        self,
        step_file: StepFile,
        repo: str | Path,
        *,
        network: NetworkPolicy | None = None,
    ) -> None:
        self.step_file = step_file
        self.repo = str(repo)
        self.network = network or step_file.network
        self.run_id = (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + secrets.token_hex(3)
        )
        self._known_secrets: list[str] = [value for value in step_file.env.values() if value]

    def run(self) -> RunResult:
        started = time.monotonic()
        result = RunResult(
            run_id=self.run_id,
            status=RunStatus.passed,
            repo=self.repo,
            image=self.step_file.image,
            network=self.network,
        )
        try:
            client = docker.from_env()
            client.ping()
        except Exception as exc:  # noqa: BLE001 - any Docker problem is reported
            result.status = RunStatus.error
            result.error = f"Docker engine is not available: {exc}"
            result.duration_seconds = time.monotonic() - started
            return result

        results: list[StepResult] = []
        try:
            with prepared_repo(self.repo) as repo_path:
                with Sandbox(
                    client,
                    image=self.step_file.image,
                    repo_path=repo_path,
                    workdir=self.step_file.workdir,
                    env=self.step_file.env,
                    network=self.network,
                    allow_host_network=self.step_file.allow_host_network,
                    run_as=self.step_file.run_as,
                    run_id=self.run_id,
                ) as sandbox:
                    if (
                        self.step_file.allow_host_network
                        and self.network is not NetworkPolicy.never
                    ):
                        result.warnings.append(
                            "host/LAN isolation is disabled by 'allow_host_network'"
                        )
                    session = sandbox.open_session()
                    try:
                        session.run('export PATH="$HOME/.local/bin:$PATH"', timeout=30)
                        stopped = False
                        for step in self.step_file.steps:
                            if stopped:
                                results.append(
                                    StepResult(
                                        id=step.id,
                                        type=step.type,
                                        status=StepStatus.not_verified,
                                        detail="not run: an earlier step failed",
                                    )
                                )
                                continue
                            sandbox.set_network(step.type is StepType.command)
                            step_result = self._run_step(step, session)
                            results.append(step_result)
                            if step_result.status is StepStatus.failed:
                                stopped = True
                    finally:
                        session.close()
        except (SourceError, SandboxError) as exc:
            result.status = RunStatus.error
            result.error = str(exc)
            result.steps = results
            result.duration_seconds = time.monotonic() - started
            return result

        result.steps = results
        result.status = summarize(results)
        result.duration_seconds = time.monotonic() - started
        return result

    # -- individual steps -------------------------------------------------

    def _run_step(self, step: StepSpec, session: ShellSession) -> StepResult:
        if step.type is StepType.manual:
            return StepResult(
                id=step.id,
                type=step.type,
                status=StepStatus.not_verified,
                detail="manual step: not run, needs a person",
            )
        if step.type is StepType.command:
            return self._run_command(step, session)
        if step.type is StepType.service:
            return self._run_service(step, session)
        return self._run_http_check(step, session)

    def _run_command(self, step: StepSpec, session: ShellSession) -> StepResult:
        started = time.monotonic()
        try:
            self._export_env(step, session)
            outcome = session.run(step.run or "", timeout=step.timeout_seconds)
        except (StepTimeout, SessionError) as exc:
            return StepResult(
                id=step.id,
                type=step.type,
                status=StepStatus.failed,
                duration_seconds=time.monotonic() - started,
                detail=str(exc),
            )
        passed = outcome.exit_code == 0
        return StepResult(
            id=step.id,
            type=step.type,
            status=StepStatus.passed if passed else StepStatus.failed,
            exit_code=outcome.exit_code,
            duration_seconds=outcome.duration_seconds,
            detail="" if passed else f"command exited with code {outcome.exit_code}",
            output_tail=self._redact(step, tail(outcome.output)),
        )

    def _run_service(self, step: StepSpec, session: ShellSession) -> StepResult:
        started = time.monotonic()
        log_path = f"{LOG_DIR}/{step.id}.log"
        pid_path = f"{LOG_DIR}/{step.id}.pid"
        try:
            self._export_env(step, session)
            session.run(f"mkdir -p {LOG_DIR}", timeout=30)
            session.run(
                f"{{ {step.run} ; }} </dev/null >{shlex.quote(log_path)} 2>&1 & "
                f"echo $! > {shlex.quote(pid_path)}",
                timeout=30,
            )
            ready = session.run(
                self._readiness_script(step, pid_path), timeout=step.timeout_seconds + 15
            )
        except (StepTimeout, SessionError) as exc:
            return StepResult(
                id=step.id,
                type=step.type,
                status=StepStatus.failed,
                duration_seconds=time.monotonic() - started,
                detail=str(exc),
                output_tail=self._service_log_tail(step, session),
            )
        duration = time.monotonic() - started
        if ready.exit_code == 0:
            return StepResult(
                id=step.id,
                type=step.type,
                status=StepStatus.passed,
                duration_seconds=duration,
                detail=f"listening on port {step.port}",
            )
        if ready.exit_code == 2:
            return StepResult(
                id=step.id,
                type=step.type,
                status=StepStatus.failed,
                duration_seconds=duration,
                detail="the service exited before opening its port",
                output_tail=self._service_log_tail(step, session),
            )
        return StepResult(
            id=step.id,
            type=step.type,
            status=StepStatus.failed,
            duration_seconds=duration,
            detail=f"port {step.port} was not open within {step.timeout_seconds}s",
            output_tail=self._service_log_tail(step, session),
        )

    def _run_http_check(self, step: StepSpec, session: ShellSession) -> StepResult:
        started = time.monotonic()
        code = "\n".join(
            [
                "import urllib.error, urllib.request",
                f"url = {step.url!r}",
                "try:",
                "    response = urllib.request.urlopen(url, timeout=30)",
                "    print('STATUS', response.status)",
                "except urllib.error.HTTPError as error:",
                "    print('STATUS', error.code)",
                "except Exception as error:",
                "    print('ERROR', type(error).__name__, error)",
            ]
        )
        try:
            outcome = session.run(f"python -c {shlex.quote(code)}", timeout=step.timeout_seconds)
        except (StepTimeout, SessionError) as exc:
            return StepResult(
                id=step.id,
                type=step.type,
                status=StepStatus.failed,
                duration_seconds=time.monotonic() - started,
                detail=str(exc),
            )
        output = outcome.output.strip()
        status: int | None = None
        for line in output.splitlines():
            if line.startswith("STATUS "):
                status = int(line.split()[1])
        if status is None:
            return StepResult(
                id=step.id,
                type=step.type,
                status=StepStatus.failed,
                duration_seconds=outcome.duration_seconds,
                detail="could not fetch the URL",
                output_tail=tail(output),
            )
        passed = status == step.expect_status
        return StepResult(
            id=step.id,
            type=step.type,
            status=StepStatus.passed if passed else StepStatus.failed,
            exit_code=outcome.exit_code,
            duration_seconds=outcome.duration_seconds,
            detail=f"HTTP {status}" + ("" if passed else f", expected {step.expect_status}"),
            output_tail=tail(output),
        )

    # -- helpers ----------------------------------------------------------

    def _readiness_script(self, step: StepSpec, pid_path: str) -> str:
        inner = (
            f"pid=$(cat {shlex.quote(pid_path)} 2>/dev/null); "
            "while true; do "
            f"if (exec 3<>/dev/tcp/127.0.0.1/{step.port}) 2>/dev/null; then exit 0; fi; "
            'if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then exit 2; fi; '
            "sleep 0.5; "
            "done"
        )
        return f"timeout {step.timeout_seconds} bash -c {shlex.quote(inner)}"

    def _service_log_tail(self, step: StepSpec, session: ShellSession) -> str:
        log_path = f"{LOG_DIR}/{step.id}.log"
        try:
            outcome = session.run(f"tail -n 60 {shlex.quote(log_path)} 2>/dev/null", timeout=30)
        except (SessionError, StepTimeout):
            return ""
        return self._redact(step, tail(outcome.output))

    def _export_env(self, step: StepSpec, session: ShellSession) -> None:
        for name, value in step.env.items():
            session.run(f"export {name}={shlex.quote(value)}", timeout=30)

    def _redact(self, step: StepSpec, text: str) -> str:
        return redact(
            text,
            env=step.env,
            extra_values=[*self._known_secrets, *step.env.values()],
        )
