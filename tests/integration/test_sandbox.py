from pathlib import Path

import pytest

from rmtc.container import Sandbox
from rmtc.models import NetworkPolicy

pytestmark = pytest.mark.docker

LIST_INTERFACES = (
    "python -c \"import os; print(sorted(set(os.listdir('/sys/class/net')) - {'lo'}))\""
)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    (path / "README.md").write_text("# empty sample\n", encoding="utf-8")
    return path


def test_firewall_is_installed_and_steps_cannot_change_it(docker_client, repo):
    sandbox = Sandbox(
        docker_client, image="python:3.12-slim", repo_path=repo, network=NetworkPolicy.always
    )
    with sandbox:
        rules = sandbox._exec_root("iptables -S OUTPUT").output.decode("utf-8", "replace")
        assert "-d 192.168.0.0/16 -j REJECT" in rules
        assert "-d 172.16.0.0/12 -j REJECT" in rules
        assert "-d 10.0.0.0/8 -j REJECT" in rules
        assert "--dport 53 -j ACCEPT" in rules

        session = sandbox.open_session()
        try:
            outcome = session.run("iptables -S OUTPUT 2>&1; echo exit=$?", timeout=30)
            # Non-root steps have no NET_ADMIN, so they cannot remove the rules.
            assert "Permission denied" in outcome.output
            assert "exit=4" in outcome.output or "exit=3" in outcome.output
        finally:
            session.close()


def test_installs_only_disconnects_the_network(docker_client, repo):
    sandbox = Sandbox(
        docker_client,
        image="python:3.12-slim",
        repo_path=repo,
        network=NetworkPolicy.installs_only,
    )
    with sandbox:
        session = sandbox.open_session()
        try:
            assert session.run(LIST_INTERFACES, timeout=30).output.strip() == "['eth0']"
            sandbox.set_network(False)
            assert session.run(LIST_INTERFACES, timeout=30).output.strip() == "[]"
            sandbox.set_network(True)
            assert session.run(LIST_INTERFACES, timeout=30).output.strip() == "['eth0']"
        finally:
            session.close()
