CACHE = {}


def get(key):
    return CACHE[key]


def put(key, value):
    CACHE[key] = value
