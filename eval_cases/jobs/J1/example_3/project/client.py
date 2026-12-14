from retry import with_retry


def fetch(url):
    return with_retry(lambda: url)
