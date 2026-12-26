def has_duplicates(values: list[int]):
    n = len(values)
    for i in range(n):
        for j in range(i + 1, n):
            if values[i] == values[j]:
                return True
    return False


if __name__ == "__main__":
    values = list(map(int, input().split()))
    print("YES" if has_duplicates(values) else "NO")
