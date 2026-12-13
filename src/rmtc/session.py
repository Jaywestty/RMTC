"""A persistent shell inside a container.

Every command runs in the same bash process, so the working directory,
environment variables and activated virtual environments carry from one step
to the next exactly as they would in a developer's terminal.
"""

from __future__ import annotations

import queue
import re
import secrets
import socket
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docker.models.containers import Container


class SessionError(RuntimeError):
    """The shell session could not be used."""


class StepTimeout(SessionError):
    """A step ran longer than its timeout."""


@dataclass
class CommandResult:
    exit_code: int
    output: str
    duration_seconds: float


def parse_sentinel(buffer: str, token: str) -> tuple[str, int] | None:
    """Return (output, exit code) when the end marker for ``token`` is present."""
    match = re.search(rf"\n{re.escape(token)} (-?\d+)\n\Z", buffer)
    if match is None:
        return None
    return buffer[: match.start()], int(match.group(1))


class ShellSession:
    def __init__(
        self,
        container: Container,
        *,
        user: str | None = None,
        workdir: str = "/workspace",
        environment: dict[str, str] | None = None,
        max_capture: int = 1_000_000,
    ) -> None:
        self._token = f"__RMTC_END_{secrets.token_hex(8)}__"
        self._max_capture = max_capture
        self._queue: queue.Queue[bytes | None] = queue.Queue()
        self._alive = True
        self._closed = False

        api = container.client.api
        env_list = [f"{key}={value}" for key, value in (environment or {}).items()]
        self._exec_id = api.exec_create(
            container.id,
            ["bash", "--noprofile", "--norc"],
            stdin=True,
            stdout=True,
            stderr=True,
            tty=False,
            user=user,
            workdir=workdir,
            environment=env_list or None,
        )["Id"]
        raw = api.exec_start(self._exec_id, socket=True, demux=False)
        self._sock = getattr(raw, "_sock", raw)
        self._reader = threading.Thread(
            target=self._read_loop, name="rmtc-shell-reader", daemon=True
        )
        self._reader.start()

    # -- IO ---------------------------------------------------------------

    def _recv(self, size: int) -> bytes:
        sock = self._sock
        if hasattr(sock, "recv"):
            return sock.recv(size)
        data = sock.read(size)
        return data or b""

    def _read_loop(self) -> None:
        pending = b""
        while True:
            try:
                chunk = self._recv(65536)
            except Exception:  # noqa: BLE001 - any read error means EOF for us
                chunk = b""
            if not chunk:
                self._queue.put(None)
                return
            pending += chunk
            # With tty=False, Docker multiplexes stdout/stderr frames, each
            # prefixed by an 8-byte header: stream type, 3 padding bytes and
            # a big-endian payload size. Strip the headers and keep the order.
            while len(pending) >= 8:
                stream_type = pending[0]
                size = int.from_bytes(pending[4:8], "big")
                if len(pending) < 8 + size:
                    break
                payload = pending[8 : 8 + size]
                pending = pending[8 + size :]
                if stream_type in (1, 2) and payload:
                    self._queue.put(payload)

    def _write(self, text: str) -> None:
        data = text.encode("utf-8")
        sock = self._sock
        try:
            if hasattr(sock, "sendall"):
                sock.sendall(data)
            else:
                sock.write(data)
                flush = getattr(sock, "flush", None)
                if flush is not None:
                    flush()
        except (OSError, ValueError) as exc:
            self._alive = False
            raise SessionError("shell session is no longer writable") from exc

    # -- public API -------------------------------------------------------

    @property
    def alive(self) -> bool:
        return self._alive and not self._closed

    def run(self, command: str, timeout: float) -> CommandResult:
        """Run one command and return its output and exit code."""
        if not self.alive:
            raise SessionError("shell session is no longer usable")
        started = time.monotonic()
        script = f"{command.rstrip()}\nprintf '\\n%s %s\\n' '{self._token}' \"$?\"\n"
        self._write(script)
        deadline = started + timeout
        buffer = ""
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._alive = False
                raise StepTimeout(f"timed out after {timeout:g}s")
            try:
                chunk = self._queue.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                continue
            if chunk is None:
                self._alive = False
                raise SessionError("the shell session ended unexpectedly")
            buffer += chunk.decode("utf-8", errors="replace")
            if len(buffer) > self._max_capture:
                buffer = buffer[-self._max_capture :]
            parsed = parse_sentinel(buffer, self._token)
            if parsed is not None:
                output, exit_code = parsed
                return CommandResult(
                    exit_code=exit_code,
                    output=output,
                    duration_seconds=time.monotonic() - started,
                )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._alive = False
        sock = self._sock
        try:
            if hasattr(sock, "shutdown"):
                sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        try:
            if hasattr(sock, "close"):
                sock.close()
        except OSError:
            pass
