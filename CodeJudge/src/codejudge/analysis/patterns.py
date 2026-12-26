"""Exact AST patterns with explicit algorithm invariants, not name-based guesses."""
import ast
import copy
from ..contracts import ComplexityClaim, Explanation
from ..languages.python import location

GRAPH = '''def f(adj: list[list[int]], start: int):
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
'''

MERGE = '''def f(xs: list[int]):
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
'''


def matches(function, template, mapping):
    if len(mapping) != len(set(mapping.values())) or {"len", "list", "int"} & set(mapping):
        return False
    class Rename(ast.NodeTransformer):
        def visit_Name(self, node):
            node.id = mapping.get(node.id, node.id)
            return node
        def visit_arg(self, node):
            node.arg = mapping.get(node.arg, node.arg)
            return self.generic_visit(node)
        def visit_FunctionDef(self, node):
            node.name = "f"
            return self.generic_visit(node)
    normalized = Rename().visit(copy.deepcopy(function))
    return ast.dump(normalized) == ast.dump(ast.parse(template).body[0])


def analyze(function, source, dimensions, shadowed):
    if function.decorator_list or {"len", "list", "int"} & shadowed:
        return None
    args = function.args.args
    body = function.body
    mapping, template, expressions, assumptions, explanation, variables = {}, None, (), (), "", ()
    if len(args) == 2 and len(body) == 5:
        try:
            names = [args[0].arg, args[1].arg, body[0].targets[0].id, body[1].targets[0].id,
                     body[3].body[0].targets[0].id, body[3].body[1].target.id]
            mapping = dict(zip(names, ("adj", "start", "visited", "stack", "u", "v")))
            if {"V", "E"} <= set(dimensions) and len(mapping) == 6 and matches(function, GRAPH, mapping):
                template = GRAPH
                expressions = ("O(E + V)", "O(V)")
                variables = ("V", "E")
                assumptions = ("Adjacency lists are exact builtin lists of integer vertices; V is the vertex count and E is the total number of adjacency entries.",
                    "V>=1, 0<=start<V, and every neighbor lies in [0,V); the adjacency structure is unchanged.",
                    "Each vertex is marked before pushing, so it is pushed/popped at most once; each reachable edge is scanned at most once.",
                    "Unit-cost indices and integers, builtin list.pop and amortized list.append; boolean visited storage and stack each use O(V) peak space.")
                explanation = "One visit per marked vertex, one scan per reachable adjacency entry; unreachable components only reduce the upper bound."
        except (AttributeError, IndexError):
            pass
    if template is None and len(args) == 1 and len(body) == 10:
        try:
            names = [args[0].arg, body[1].targets[0].id, body[2].targets[0].id, body[3].targets[0].id,
                     body[4].targets[0].id, body[5].targets[0].id, body[5].targets[1].id, function.name]
            mapping = dict(zip(names, ("xs", "mid", "left", "right", "result", "i", "j", "f")))
            if len(mapping) == 8 and matches(function, MERGE, mapping):
                template = MERGE
                dim = dimensions[0]
                expressions = (f"O(log({dim}) * {dim})", f"O({dim})")
                variables = (dim,)
                assumptions = (f"{dim} denotes the length of an exact builtin list[int]; comparison and scalar operations use unit cost.",
                    "Self-calls resolve to this same function; no monkey patching. Slices partition into floor(n/2) and ceil(n/2).",
                    "Each merge increments exactly one index per loop and copies at most n entries; builtin append has amortized O(1) cost and extend/slices are linear.",
                    "T(n)<=T(floor(n/2))+T(ceil(n/2))+O(n). Sequential recursive branches and geometrically shrinking live lists give O(n) peak auxiliary storage including O(log n) frames.",
                    "The abstract recurrence assumes sufficient interpreter recursion capacity; output storage conventions do not change this O(n) upper bound.")
                explanation = "Balanced two-way recursion plus a linear merge; peak live storage is bounded along one active recursion path."
        except (AttributeError, IndexError):
            pass
    if template is None:
        return None
    return tuple(ComplexityClaim(resource, "worst", variables, expression, assumptions,
        "exact-ast-algorithm-contracts-v1", "inferred_under_assumptions", "conditional_upper_bound",
        "python-builtins-v1, fixed-size scalars and amortized builtin list operations", function.name,
        location(function, source.text), Explanation(explanation, expression, location(function, source.text)))
        for resource, expression in zip(("time", "auxiliary_space"), expressions))
