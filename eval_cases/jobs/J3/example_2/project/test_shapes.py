from shapes import area


def test_area_square():
    assert area(3) == 9


def test_area_error():
    raise RuntimeError('boom')
