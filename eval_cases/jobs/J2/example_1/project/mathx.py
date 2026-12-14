def divide(a, b):
    return a / b


def average(values):
    total = 0
    for value in values:
        total += value
    return divide(total, len(values))
