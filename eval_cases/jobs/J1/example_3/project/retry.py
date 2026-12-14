MAX_ATTEMPTS = 3


def with_retry(fn):
    for attempt in range(MAX_ATTEMPTS):
        try:
            return fn()
        except OSError:
            if attempt == MAX_ATTEMPTS - 1:
                raise
    return None
