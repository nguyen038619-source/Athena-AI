def f(xs: list[int]):
    if len(xs) <= 1:
        return xs
    mid = len(xs) // 2
    left = f(xs[:mid])
    right = f(xs[mid:])
    result = []
    i = j = 0
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            result.append(left[i])
            i += 1
        else:
            result.append(right[j])
            j += 1
    result.extend(left[i:])
    result.extend(right[j:])
    return result
