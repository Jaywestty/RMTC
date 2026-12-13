import pytest


@pytest.fixture(scope="session")
def docker_client():
    docker = pytest.importorskip("docker")
    try:
        client = docker.from_env()
        client.ping()
    except Exception as exc:  # noqa: BLE001 - any problem means "no Docker here"
        pytest.skip(f"Docker engine is not available: {exc}")
    return client
