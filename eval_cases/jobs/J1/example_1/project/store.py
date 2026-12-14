def _open(path):
    return open(path, 'w')


def save(path, text):
    with _open(path) as handle:
        handle.write(text)
