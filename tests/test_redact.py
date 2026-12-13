from rmtc.redact import redact, tail


def test_redacts_values_of_secret_like_env_names():
    text = "connecting with DATABASE_PASSWORD=hunter2..."
    assert "hunter2" not in redact(text, env={"DATABASE_PASSWORD": "hunter2"})


def test_keeps_values_of_ordinary_env_names():
    assert redact("port 8000", env={"PORT": "8000"}) == "port 8000"


def test_redacts_known_token_patterns():
    assert "ghp_" not in redact("token ghp_abcdefghijklmnopqrstuvwxyz123456")
    assert "sk-" not in redact("key sk-abcdefghijklmnopqrstuvwx")


def test_redacts_explicit_values():
    assert redact("value is s3cr3t-here", extra_values=["s3cr3t-here"]) == "value is [REDACTED]"


def test_tail_keeps_the_end():
    text = "\n".join(f"line {i}" for i in range(200))
    result = tail(text, max_lines=10)
    assert "line 199" in result
    assert "line 0\n" not in result
    assert "earlier lines omitted" in result
