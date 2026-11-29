from counter.counter import increment


def test_increment_accepts_an_int() -> None:
    assert isinstance(increment(0), int)
