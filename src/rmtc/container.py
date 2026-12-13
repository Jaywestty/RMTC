"""The disposable container that steps run in."""

from __future__ import annotations

import io
import tarfile
import threading
from pathlib import Path

import docker
from docker.errors import APIError, DockerException, ImageNotFound, NotFound

from .models import NetworkPolicy, RunAs
from .session import ShellSession


class SandboxError(RuntimeError):
    """The sandbox container could not be prepared or controlled."""


_EXCLUDED_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "node_modules",
    ".pytest_cache",
    ".mypy_cache",
}

_PRIVATE_NETWORKS = "10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16"


def _tar_directory(root: Path) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for path in sorted(root.rglob("*")):
            relative = path.relative_to(root)
            if any(part in _EXCLUDED_DIRS for part in relative.parts):
                continue
            tar.add(path, arcname=str(relative))
    return buffer.getvalue()


class Sandbox:
    """One disposable container with the repository copied into it."""

    def __init__(
        self,
        client: docker.DockerClient,
        *,
        image: str,
        repo_path: Path,
        workdir: str = "/workspace",
        env: dict[str, str] | None = None,
        network: NetworkPolicy = NetworkPolicy.installs_only,
        allow_host_network: bool = False,
        run_as: RunAs = RunAs.nonroot,
        run_id: str = "run",
    ) -> None:
        self.client = client
        self.image = image
        self.repo_path = Path(repo_path)
        self.workdir = workdir
        self.env = dict(env or {})
        self.network = network
        self.allow_host_network = allow_host_network
        self.run_as = run_as
        self.run_id = run_id
        self.container = None
        self._network_connected = network is not NetworkPolicy.never

    # -- lifecycle --------------------------------------------------------

    def __enter__(self) -> Sandbox:
        self._ensure_image()
        kwargs: dict = {
            "image": self.image,
            "command": ["sleep", "infinity"],
            "labels": {"rmtc.run": self.run_id, "rmtc.tool": "rmtc"},
            "environment": self.env,
            "working_dir": "/",
            "mem_limit": "2g",
            "nano_cpus": 1_000_000_000,
            "pids_limit": 512,
            "security_opt": ["no-new-privileges"],
            "network_mode": "none" if self.network is NetworkPolicy.never else "bridge",
            "detach": True,
        }
        if self._needs_firewall():
            kwargs["cap_add"] = ["NET_ADMIN"]
        try:
            self.container = self.client.containers.create(**kwargs)
            self.container.start()
            self._prepare()
        except DockerException as exc:
            self.__exit__(None, None, None)
            raise SandboxError(f"could not start the sandbox container: {exc}") from exc
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.container is None:
            return
        try:
            self.container.remove(force=True)
        except (NotFound, APIError):
            pass
        self.container = None

    def open_session(self) -> ShellSession:
        if self.container is None:
            raise SandboxError("sandbox container is not running")
        user = "runner" if self.run_as is RunAs.nonroot else "root"
        return ShellSession(self.container, user=user, workdir=self.workdir)

    def set_network(self, connected: bool) -> None:
        """Connect or disconnect the default network (policy ``installs-only``)."""
        if self.network is not NetworkPolicy.installs_only:
            return
        if connected == self._network_connected:
            return
        if self.container is None:
            raise SandboxError("sandbox container is not running")
        network = self.client.networks.get("bridge")
        try:
            if connected:
                network.connect(self.container)
            else:
                network.disconnect(self.container, force=True)
        except DockerException as exc:
            raise SandboxError(f"could not change the container network state: {exc}") from exc
        self._network_connected = connected

    # -- setup ------------------------------------------------------------

    def _ensure_image(self) -> None:
        try:
            self.client.images.get(self.image)
        except ImageNotFound:
            try:
                self.client.images.pull(self.image)
            except DockerException as exc:
                raise SandboxError(f"could not pull image '{self.image}': {exc}") from exc

    def _prepare(self) -> None:
        self._exec_root(f"mkdir -p {self.workdir}")
        archive = _tar_directory(self.repo_path)
        if not self.container.put_archive(self.workdir, archive):
            raise SandboxError("could not copy the repository into the container")
        self._ensure_user()
        if self._needs_firewall():
            self._install_firewall()
        self._exec_root(f"chown -R runner:runner {self.workdir}")

    def _ensure_user(self) -> None:
        self._exec_root(
            "id -u runner >/dev/null 2>&1 || useradd -m -u 1000 -s /bin/bash runner"
        )

    def _needs_firewall(self) -> bool:
        return self.network is not NetworkPolicy.never and not self.allow_host_network

    def _install_firewall(self) -> None:
        script = "\n".join(
            [
                "set -e",
                "if ! command -v iptables >/dev/null 2>&1; then",
                "  apt-get update -qq",
                "  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq iptables >/dev/null",
                "fi",
                "iptables -A OUTPUT -o lo -j ACCEPT",
                "iptables -A OUTPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT",
                # DNS must stay reachable: Docker's embedded resolver forwards to
                # upstream servers that may live on the host or the VM network.
                "iptables -A OUTPUT -p udp --dport 53 -j ACCEPT",
                "iptables -A OUTPUT -p tcp --dport 53 -j ACCEPT",
                f"for net in {_PRIVATE_NETWORKS}; do iptables -A OUTPUT -d \"$net\" -j REJECT; done",
                "iptables -A OUTPUT -j ACCEPT",
                "sysctl -w net.ipv6.conf.all.disable_ipv6=1 >/dev/null 2>&1 || true",
            ]
        )
        try:
            self._exec_root(script, timeout=600)
        except SandboxError as exc:
            raise SandboxError(
                "could not enforce host/LAN network isolation inside the container. "
                "If you trust this repository, set 'allow_host_network: true' in the step file.\n"
                f"{exc}"
            ) from exc

    # -- command execution ------------------------------------------------

    def _exec(self, command: str, *, user: str | None = None, timeout: float = 300.0):
        if self.container is None:
            raise SandboxError("sandbox container is not running")
        outcome: dict[str, object] = {}

        def target() -> None:
            try:
                outcome["result"] = self.container.exec_run(
                    ["bash", "-c", command], user=user, workdir="/"
                )
            except Exception as exc:  # noqa: BLE001 - reported to the caller
                outcome["error"] = exc

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            raise SandboxError(
                f"container command timed out after {timeout:g}s: {command.splitlines()[0][:120]}"
            )
        if "error" in outcome:
            raise SandboxError(f"container command failed: {outcome['error']}")
        return outcome["result"]

    def _exec_root(self, command: str, *, timeout: float = 300.0, check: bool = True):
        result = self._exec(command, user="root", timeout=timeout)
        if check and result.exit_code != 0:
            output = result.output
            if isinstance(output, bytes):
                output = output.decode("utf-8", errors="replace")
            raise SandboxError(
                f"setup command failed (exit {result.exit_code}): "
                f"{command.splitlines()[0][:120]}\n{str(output).strip()[-2000:]}"
            )
        return result
