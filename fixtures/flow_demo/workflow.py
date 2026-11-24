"""Static-analysis fixture. Nodegraph never executes this module."""
def adjust(value):
    return value * 2


def summarize(values):
    total = 0
    count = 0
    for value in values:
        if value < 0:
            continue
        total += adjust(value)
        count += 1
    try:
        if count:
            return total / count
    except ArithmeticError:
        return 0
    finally:
        record(total)
    return None
