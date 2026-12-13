from rmtc.session import parse_sentinel

TOKEN = "__RMTC_END_abc__"


def test_parses_complete_marker():
    assert parse_sentinel(f"hello\n{TOKEN} 0\n", TOKEN) == ("hello", 0)


def test_parses_failure_code():
    assert parse_sentinel(f"boom\n{TOKEN} 2\n", TOKEN) == ("boom", 2)


def test_waits_for_partial_marker():
    assert parse_sentinel(f"hello\n{TOKEN} 0", TOKEN) is None
    assert parse_sentinel("hello\n__RMTC_END_ab", TOKEN) is None


def test_ignores_other_tokens():
    assert parse_sentinel("hello\n__RMTC_END_other__ 0\n", TOKEN) is None
