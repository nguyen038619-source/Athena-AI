def solve(n: int):
    total = 0
    for i in range(n):
        total += i
    return total


if __name__ == "__main__":
    print(solve(int(input())))
