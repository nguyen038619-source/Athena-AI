"""Public reproducible example workloads; never a source of protected judge tests."""
import random


def integer_arrays(size, seed, shape="random"):
    if type(size) is not int or not 0 <= size <= 100000 or type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("INVALID_GENERATOR_REQUEST")
    rng = random.Random(seed)
    values = [rng.randrange(-size, size + 1) for _ in range(size)]
    if shape == "duplicates":
        return [0] * size
    if shape == "sorted":
        return sorted(values)
    if shape == "reversed":
        return sorted(values, reverse=True)
    if shape == "unique":
        return list(range(size))
    if shape != "random":
        raise ValueError("UNKNOWN_WORKLOAD_SHAPE")
    return values


def minimize_failure(values, fails):
    """Operator-supplied trusted predicate only; bounded deletion-based reduction."""
    current = list(values)
    attempts = 0
    width = max(1, len(current)//2)
    while width and attempts < 128:
        changed = False
        for start in range(0, len(current), width):
            candidate = current[:start] + current[start + width:]
            attempts += 1
            if fails(candidate):
                current, changed = candidate, True
                break
            if attempts >= 128:
                break
        if not changed:
            width //= 2
    return current
