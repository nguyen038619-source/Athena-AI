def has_duplicates(values: list[int]):
    return len(set(values)) != len(values)


if __name__ == "__main__":
    values = list(map(int, input().split()))
    print("YES" if has_duplicates(values) else "NO")
