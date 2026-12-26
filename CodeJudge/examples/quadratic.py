def count(n: int):
    total = 0
    for i in range(n):
        for j in range(n):
            total += i + j
    return total
