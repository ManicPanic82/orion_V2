from text import slug


def test_slug():
    assert slug('Hello World') == 'hello-world'


def test_slug_punct():
    assert slug('Hi!') == 'hi'
