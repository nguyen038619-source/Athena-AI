def f(adj: list[list[int]], start: int):
    visited = [False] * len(adj)
    stack = [start]
    visited[start] = True
    while stack:
        u = stack.pop()
        for v in adj[u]:
            if not visited[v]:
                visited[v] = True
                stack.append(v)
    return visited
