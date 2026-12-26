def lower_bound(xs: list[int], x: int):
    low = 0
    high = len(xs)
    while low < high:
        mid = (low + high) // 2
        if xs[mid] < x:
            low = mid + 1
        else:
            high = mid
    return low
