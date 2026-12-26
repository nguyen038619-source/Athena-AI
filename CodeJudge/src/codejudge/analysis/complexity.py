"""Restricted Python inference. Unsupported semantics propagate to an unknown claim."""
import ast
import copy
from dataclasses import replace
from ..contracts import ComplexityClaim, Explanation
from ..languages.python import location
from .cost import Cost, ONE, UNKNOWN, add, logarithm, multiply, variable

COST_MODEL = "python-builtins-v1; fixed-width scalar arithmetic/comparison; excludes interpreter/GC and I/O"


class Inference:
    def __init__(self, source, function, dimensions):
        self.source = source
        self.function = function
        self.dimensions = dimensions
        self.bounds = {name: variable(name) for name in dimensions}
        self.containers = {}
        self.scalar = set(dimensions)
        self.assumptions = {"Declared dimensions are finite nonnegative integers; scalar arithmetic/comparison has unit cost."}
        self.unsupported = set()
        self.expected = False
        self.memoized = False
        self.space = ONE
        self.builtins_shadowed = set()
        args = function.args.posonlyargs + function.args.args + function.args.kwonlyargs
        container_index = 0
        for arg in args:
            annotation = ast.unparse(arg.annotation) if arg.annotation else ""
            if annotation in {"list[int]", "list[float]", "tuple[int, ...]", "str", "set[int]"}:
                dim = dimensions[min(container_index, len(dimensions) - 1)]
                self.containers[arg.arg] = (variable(dim), annotation)
                container_index += 1
                self.assumptions.add(f"{dim} denotes len({arg.arg}); {annotation} is the exact builtin type, not a subclass.")
            if annotation in {"int", "float", "bool"}:
                self.scalar.add(arg.arg)
        for node in ast.walk(function):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                self.builtins_shadowed.add(node.id)
        self.builtins_shadowed.update(a.arg for a in args)
        self.builtins_shadowed.discard(function.name)

    def unknown(self, node, reason):
        self.unsupported.add(reason + " at line " + str(getattr(node, "lineno", 1)))
        return UNKNOWN

    def bound(self, node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return ONE if node.value >= 0 else UNKNOWN
        if isinstance(node, ast.Name):
            return self.bounds.get(node.id, UNKNOWN)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "len" and "len" not in self.builtins_shadowed and len(node.args) == 1 and isinstance(node.args[0], ast.Name):
            return self.containers.get(node.args[0].id, (UNKNOWN, ""))[0]
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.FloorDiv)) and isinstance(node.right, ast.Constant) and type(node.right.value) is int and node.right.value > 0:
            return self.bound(node.left)
        return UNKNOWN

    def loop_bound(self, node):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != "range" or "range" in self.builtins_shadowed or node.keywords:
            if isinstance(node, ast.Name) and node.id in self.containers:
                return self.containers[node.id][0]
            return self.unknown(node, "Unknown iteration protocol")
        args = node.args
        if len(args) == 1:
            return self.bound(args[0])
        if len(args) not in {2, 3}:
            return UNKNOWN
        if len(args) == 3 and not (isinstance(args[2], ast.Constant) and type(args[2].value) is int and args[2].value > 0):
            return self.unknown(node, "Nonconstant or nonpositive range step")
        if all(isinstance(a, ast.Constant) and type(a.value) is int for a in args):
            return ONE
        # range(i, i + c) is constant even when nested inside a growing outer loop.
        if isinstance(args[1], ast.BinOp) and isinstance(args[1].op, ast.Add) and ast.dump(args[0]) == ast.dump(args[1].left) and isinstance(args[1].right, ast.Constant) and type(args[1].right.value) is int:
            return ONE
        if isinstance(args[0], ast.Constant) and args[0].value >= 0:
            return self.bound(args[1])
        if self.bound(args[0]).known and self.bound(args[1]).known:
            return self.bound(args[1])
        return self.unknown(node, "Dependent range needs a supported symbolic bound")

    def expr(self, node):
        if node is None or isinstance(node, ast.Constant):
            return ONE
        if isinstance(node, ast.Name):
            return ONE
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id not in self.builtins_shadowed:
                name = node.func.id
                if name == "len" and len(node.args) == 1:
                    if isinstance(node.args[0], ast.Name) and node.args[0].id in self.containers:
                        return ONE
                    if isinstance(node.args[0], ast.Call) and isinstance(node.args[0].func, ast.Name) and node.args[0].func.id in {"list", "set", "sorted"}:
                        return self.expr(node.args[0])
                if name == "range":
                    return ONE if all(self.expr(a).known for a in node.args) else UNKNOWN
                if name in {"sorted", "list", "set", "sum"} and len(node.args) == 1 and not node.keywords and isinstance(node.args[0], ast.Name) and node.args[0].id in self.containers:
                    size, kind = self.containers[node.args[0].id]
                    if kind not in {"list[int]", "list[float]", "tuple[int, ...]", "str"}:
                        return self.unknown(node, "Unsupported collection contract")
                    if name in {"sorted", "list", "set"}:
                        self.space = add(self.space, size)
                    if name == "sorted":
                        self.assumptions.add("Builtin sorting uses unit-cost total comparisons; CPython-compatible O(n log n) contract.")
                        return multiply(size, logarithm(size))
                    if name == "set":
                        self.expected = True
                        self.assumptions.add("Expected hash-table cost requires well-distributed hashes and constant-cost hashing/equality; adversarial collisions are excluded.")
                    return size
            if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id in self.containers:
                size, kind = self.containers[node.func.value.id]
                if node.func.attr == "sort" and kind.startswith("list[") and not node.args and not node.keywords:
                    self.space = add(self.space, size)
                    self.assumptions.add("Exact builtin list.sort with unit-cost total comparisons and O(n) scratch upper bound.")
                    return multiply(size, logarithm(size))
                if node.func.attr == "copy" and not node.args and not node.keywords:
                    self.space = add(self.space, size)
                    return size
            return self.unknown(node, "Unknown call or dynamic dispatch")
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.Lambda, ast.Await, ast.Yield, ast.YieldFrom, ast.Attribute)):
            return self.unknown(node, "Unsupported expression or deferred execution")
        if isinstance(node, ast.Compare):
            costs = [self.expr(node.left), *(self.expr(x) for x in node.comparators)]
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.In, ast.NotIn)):
                    if isinstance(right, ast.Name) and right.id in self.containers:
                        size, kind = self.containers[right.id]
                        if kind == "set[int]":
                            self.expected = True
                            self.assumptions.add("Expected constant hash lookup assumes well-distributed constant-cost integer hashes.")
                        else:
                            costs.append(size)
                    else:
                        costs.append(self.unknown(node, "Unknown membership protocol"))
            return add(*costs)
        if isinstance(node, ast.Subscript):
            if isinstance(node.value, ast.Name) and node.value.id in self.containers:
                if isinstance(node.slice, ast.Slice):
                    size = self.containers[node.value.id][0]
                    self.space = add(self.space, size)
                    return size
                return self.expr(node.slice)
            return self.unknown(node, "Unknown indexing protocol")
        if isinstance(node, (ast.BinOp, ast.UnaryOp, ast.BoolOp)):
            names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
            if not names <= self.scalar | set(self.bounds):
                return self.unknown(node, "Possible overloaded or variable-size arithmetic")
            if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Pow, ast.MatMult)):
                return self.unknown(node, "Unsupported arithmetic cost")
            return add(*(self.expr(x) for x in ast.iter_child_nodes(node) if isinstance(x, ast.expr)))
        if isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
            if isinstance(node, (ast.List, ast.Set, ast.Dict)):
                self.space = add(self.space, ONE)
            return add(*(self.expr(x) for x in ast.iter_child_nodes(node) if isinstance(x, ast.expr)))
        return self.unknown(node, "Unsupported expression " + type(node).__name__)

    def block(self, statements):
        costs, explanations = [], []
        for stmt in statements:
            cost, explanation = self.statement(stmt)
            costs.append(cost)
            explanations.append(explanation)
            if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                break
        return add(*costs), tuple(explanations)

    def statement(self, node):
        children = ()
        operation = type(node).__name__
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            cost = self.expr(node.value)
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if not isinstance(target, ast.Name):
                    cost = self.unknown(node, "Destructuring or indexed storage lifetime is unsupported")
                    continue
                if isinstance(target, ast.Name):
                    exact_length = isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == "len" and self.bound(node.value) == self.bounds.get(target.id)
                    if target.id in self.dimensions and not exact_length:
                        cost = self.unknown(node, "Declared dimension is reassigned")
                    new_bound = self.bound(node.value)
                    alias = self.containers.get(node.value.id) if isinstance(node.value, ast.Name) else None
                    self.bounds.pop(target.id, None)
                    self.containers.pop(target.id, None)
                    self.scalar.discard(target.id)
                    if new_bound.known:
                        self.bounds[target.id] = new_bound
                    if isinstance(node.value, ast.Constant) and type(node.value.value) in {int, float, bool}:
                        self.scalar.add(target.id)
                    elif alias:
                        self.containers[target.id] = alias
                    elif isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == "set" and cost.known:
                        self.containers[target.id] = (self.bound(node.value.args[0]), "set[int]")
                    elif isinstance(node, ast.AnnAssign) and node.annotation and ast.unparse(node.annotation) == "int":
                        self.scalar.add(target.id)
        elif isinstance(node, ast.AugAssign):
            cost = self.expr(ast.BinOp(left=node.target, op=node.op, right=node.value))
            if isinstance(node.target, ast.Name):
                self.bounds.pop(node.target.id, None)
                if node.target.id in self.containers:
                    cost = self.unknown(node, "In-place container arithmetic is unsupported")
            else:
                cost = self.unknown(node, "Indexed mutation is unsupported")
        elif isinstance(node, (ast.Expr, ast.Return)):
            cost = self.expr(node.value)
        elif isinstance(node, ast.For):
            bound = self.loop_bound(node.iter)
            if isinstance(node.target, ast.Name):
                self.bounds[node.target.id] = bound
                self.scalar.add(node.target.id)
            # Mutating an iteration source or its aliases defeats a fixed finite bound.
            iter_names = {x.id for x in ast.walk(node.iter) if isinstance(x, ast.Name)}
            mutations = {x.id for s in node.body for x in ast.walk(s) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}
            if iter_names & mutations:
                bound = self.unknown(node, "Iteration bound is mutated")
            body, children = self.block(node.body)
            cost = multiply(bound, body)
            if node.orelse:
                extra, tail = self.block(node.orelse)
                cost, children = add(cost, extra), children + tail
            self.assumptions.add("Counted iterations use builtin range or an unchanged exact builtin container; early exits can only lower this upper bound.")
        elif isinstance(node, ast.While):
            cost, children = self.while_cost(node)
        elif isinstance(node, ast.If):
            snapshot = (dict(self.bounds), dict(self.containers), set(self.scalar))
            test_cost = self.expr(node.test)
            first, left = self.block(node.body)
            left_state = (dict(self.bounds), dict(self.containers), set(self.scalar))
            self.bounds, self.containers, self.scalar = dict(snapshot[0]), dict(snapshot[1]), set(snapshot[2])
            second, right = self.block(node.orelse)
            self.bounds = {k: v for k, v in self.bounds.items() if left_state[0].get(k) == v}
            self.containers = {k: v for k, v in self.containers.items() if left_state[1].get(k) == v}
            self.scalar &= left_state[2]
            cost, children = add(test_cost, first, second), left + right
            operation = "branch upper bound (sum dominates maximum)"
        elif isinstance(node, ast.Pass):
            cost = ONE
        else:
            cost = self.unknown(node, "Unsupported statement " + type(node).__name__)
        return cost, Explanation(operation, cost.big_o(), location(node, self.source.text), children)

    def while_cost(self, node):
        if isinstance(node.test, ast.Compare) and len(node.test.ops) == 1 and isinstance(node.test.left, ast.Name):
            name = node.test.left.id
            bound = self.bound(node.test.comparators[0])
            tested = {x.id for x in ast.walk(node.test.comparators[0]) if isinstance(x, ast.Name)}
            changed = {x.id for s in node.body for x in ast.walk(s) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}
            if tested & changed:
                return self.unknown(node, "While bound is mutated"), ()
            updates = [x for s in node.body for x in ast.walk(s) if isinstance(x, (ast.Assign, ast.AugAssign)) and any(isinstance(t, ast.Name) and t.id == name for t in (x.targets if isinstance(x, ast.Assign) else [x.target]))]
            # Require one unconditional final update and a literal positive initializer in this function.
            initial = [x for x in self.function.body if isinstance(x, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in x.targets) and isinstance(x.value, ast.Constant) and type(x.value.value) is int and x.value.value > 0 and x.lineno < node.lineno]
            if node not in self.function.body or self.function.body.index(node) == 0 or not initial or initial[-1] is not self.function.body[self.function.body.index(node) - 1]:
                initial = []
            if len(updates) == 1 and node.body and updates[0] is node.body[-1] and isinstance(updates[0], ast.AugAssign) and isinstance(updates[0].value, ast.Constant) and type(updates[0].value.value) is int and updates[0].value.value >= 2:
                update = updates[0]
                if initial and isinstance(update.op, ast.Mult) and isinstance(node.test.ops[0], (ast.Lt, ast.LtE)) and bound.known:
                    body, children = self.block(node.body)
                    self.assumptions.add("Monotonic integer doubling starts positive; the bound is unchanged and Python integers do not overflow (unit-cost model).")
                    return multiply(logarithm(bound), body), children
                if isinstance(update.op, ast.FloorDiv) and isinstance(node.test.ops[0], ast.Gt) and isinstance(node.test.comparators[0], ast.Constant) and node.test.comparators[0].value == 0 and name in self.bounds:
                    initial_bound = self.bounds[name]
                    body, children = self.block(node.body)
                    self.assumptions.add("A nonnegative integer counter decreases by floor division by a constant >=2; it is not otherwise mutated.")
                    return multiply(logarithm(initial_bound), body), children
        return self.unknown(node, "Dynamic while loop; termination/progress not established"), ()

    def claims(self):
        binary = self.binary_search()
        if binary is not None:
            return binary
        recursive = self.recurrence()
        if recursive is not None:
            return recursive
        time, children = self.block(self.function.body)
        # Unknown time implies unknown allocation lifetime as well; no unsupported storage proof.
        space = self.space if time.known else UNKNOWN
        unsupported = tuple(sorted(self.unsupported))
        return tuple(ComplexityClaim(resource, "expected" if self.expected and resource == "time" else "worst",
            tuple(sorted({n for n in self.dimensions if n in value.render()})), value.big_o(),
            tuple(sorted(self.assumptions)), "restricted-python-ast-v1", "inferred_under_assumptions" if value.known else "unknown",
            "conditional_upper_bound" if value.known else "unknown", COST_MODEL, self.function.name,
            location(self.function, self.source.text), Explanation("sequential composition" if resource == "time" else "peak storage upper bound", value.big_o(), location(self.function, self.source.text), children if resource == "time" else ()), unsupported)
            for resource, value in (("time", time), ("auxiliary_space", space)))

    def recurrence(self):
        f = self.function
        calls = [n for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == f.name]
        if not calls or (f.decorator_list and not self.memoized) or len(f.args.args) != 1 or f.args.posonlyargs or f.args.kwonlyargs or f.args.vararg or f.args.kwarg:
            return None
        name = f.args.args[0].arg
        if name not in self.dimensions or len(f.body) < 2 or not isinstance(f.body[0], ast.If) or not isinstance(f.body[-1], ast.Return):
            return None
        guard = f.body[0]
        test = guard.test
        if not (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == name and len(test.ops) == 1 and isinstance(test.ops[0], (ast.LtE, ast.Lt)) and isinstance(test.comparators[0], ast.Constant) and type(test.comparators[0].value) is int and test.comparators[0].value >= 1 and not guard.orelse and len(guard.body) == 1 and isinstance(guard.body[0], ast.Return) and (isinstance(guard.body[0].value, ast.Constant) or isinstance(guard.body[0].value, ast.Name) and guard.body[0].value.id == name)):
            return None
        if any(c not in list(ast.walk(f.body[-1])) for c in calls) or len(calls) > 2:
            return None
        if any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id in {name, f.name} for n in ast.walk(f)):
            return None
        steps = []
        for call in calls:
            if len(call.args) != 1 or call.keywords:
                return None
            arg = call.args[0]
            if not (isinstance(arg, ast.BinOp) and isinstance(arg.left, ast.Name) and arg.left.id == name and isinstance(arg.right, ast.Constant) and type(arg.right.value) is int):
                return None
            if isinstance(arg.op, ast.Sub) and 0 < arg.right.value <= test.comparators[0].value + (1 if isinstance(test.ops[0], ast.LtE) else 0):
                steps.append(("subtract", arg.right.value))
            elif isinstance(arg.op, ast.FloorDiv) and arg.right.value == 2:
                steps.append(("halve", 2))
            else:
                return None
        if len({kind for kind, _ in steps}) != 1:
            return None
        class ReplaceCalls(ast.NodeTransformer):
            def visit_Call(visitor, node):
                if isinstance(node.func, ast.Name) and node.func.id == f.name:
                    return ast.copy_location(ast.Constant(0), node)
                return visitor.generic_visit(node)
        local_statements = ReplaceCalls().visit(copy.deepcopy(f)).body[1:]
        local, explanations = self.block(local_statements)
        dimension = variable(name)
        if local not in {ONE, dimension}:
            return None
        if steps[0][0] == "subtract":
            time = multiply(dimension, local) if len(steps) == 1 else Cost("exp", (dimension,), "2")
            depth = dimension
            recurrence = f"T({name}) <= " + " + ".join(f"T({name}-{step})" for _, step in steps) + " + " + local.render()
        else:
            time = multiply(logarithm(dimension), local) if len(steps) == 1 else dimension if local == ONE else multiply(dimension, logarithm(dimension))
            depth = logarithm(dimension)
            recurrence = f"T({name}) <= {len(steps)} T(floor({name}/2)) + " + local.render()
        space = add(depth, multiply(depth, self.space)) if steps[0][0] == "subtract" else add(depth, self.space)
        if self.memoized:
            if steps[0][0] != "subtract" or local != ONE:
                return None
            time, space = dimension, dimension
            self.expected = True
            self.assumptions.add("functools-cache-v1: an unbounded stdlib cache is shared across self-calls; each integer state is computed once; cache hashing/lookup is expected O(1); cached scalar values have unit size.")
        self.assumptions.add("Self-calls resolve to the same function; no monkey patching. Execution fits the interpreter recursion limit; bounds describe the abstract recurrence, not successful execution for every n.")
        return tuple(ComplexityClaim(resource, "expected" if self.memoized and resource == "time" else "worst", (name,), value.big_o(), tuple(sorted(self.assumptions)),
            "restricted-recurrence-v1", "inferred_under_assumptions", "conditional_upper_bound", COST_MODEL, f.name,
            location(f, self.source.text), Explanation(recurrence + ("; stack depth accounted separately" if resource == "auxiliary_space" else ""), value.big_o(), location(f, self.source.text), explanations))
            for resource, value in (("time", time), ("auxiliary_space", space)))

    def binary_search(self):
        # Exact half-open bisect pattern, not a guess from the presence of a while loop.
        body = self.function.body
        if len(body) != 4 or not all(isinstance(x, ast.Assign) and len(x.targets) == 1 and isinstance(x.targets[0], ast.Name) for x in body[:2]) or not isinstance(body[2], ast.While) or not isinstance(body[3], ast.Return):
            return None
        low, high = body[0].targets[0].id, body[1].targets[0].id
        if low == high or not isinstance(body[0].value, ast.Constant) or body[0].value.value != 0:
            return None
        initial = body[1].value
        if not (isinstance(initial, ast.Call) and isinstance(initial.func, ast.Name) and initial.func.id == "len" and "len" not in self.builtins_shadowed and len(initial.args) == 1 and not initial.keywords and isinstance(initial.args[0], ast.Name)):
            return None
        seq = initial.args[0].id
        if seq not in self.containers or self.containers[seq][1] != "list[int]":
            return None
        loop = body[2]
        if ast.dump(loop.test) != ast.dump(ast.parse(f"{low} < {high}", mode="eval").body) or loop.orelse or len(loop.body) != 2:
            return None
        middle, branch = loop.body
        if not (isinstance(middle, ast.Assign) and len(middle.targets) == 1 and isinstance(middle.targets[0], ast.Name) and isinstance(branch, ast.If)):
            return None
        mid = middle.targets[0].id
        if len({low, high, mid, seq}) != 4 or ast.dump(middle.value) != ast.dump(ast.parse(f"({low}+{high})//2", mode="eval").body):
            return None
        comparison = branch.test
        if not (isinstance(comparison, ast.Compare) and len(comparison.ops) == 1 and isinstance(comparison.ops[0], ast.Lt) and isinstance(comparison.comparators[0], ast.Name) and comparison.comparators[0].id in self.scalar):
            return None
        if ast.dump(comparison.left) != ast.dump(ast.parse(f"{seq}[{mid}]", mode="eval").body):
            return None
        if ast.dump(ast.Module(body=branch.body, type_ignores=[])) != ast.dump(ast.parse(f"{low}={mid}+1")) or ast.dump(ast.Module(body=branch.orelse, type_ignores=[])) != ast.dump(ast.parse(f"{high}={mid}")):
            return None
        if not isinstance(body[3].value, ast.Name) or body[3].value.id != low:
            return None
        self.assumptions.add("Exact builtin random-access list of unit-cost integers; sorted input is required for search correctness. The half-open interval length strictly decreases by at least half at each iteration.")
        size = self.containers[seq][0]
        return tuple(ComplexityClaim(resource, "worst", tuple(self.dimensions[:1]), value.big_o(), tuple(sorted(self.assumptions)), "half-open-bisect-ast-v1", "inferred_under_assumptions", "conditional_upper_bound", COST_MODEL, self.function.name, location(self.function, self.source.text), Explanation("half-open interval shrink invariant", value.big_o(), location(loop, self.source.text))) for resource, value in (("time", logarithm(size)), ("auxiliary_space", ONE)))


def analyze(tree, source, dimensions):
    functions = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    claims = []
    global_bindings = set()
    for statement in tree.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            global_bindings.add(statement.name)
        if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            global_bindings.update(n.id for n in ast.walk(statement) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
            for n in ast.walk(statement):
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    global_bindings.update(alias.asname or alias.name.split(".")[0] for alias in n.names)
    for function in functions:
        inference = Inference(source, function, dimensions)
        inference.builtins_shadowed.update(global_bindings)
        from .patterns import analyze as analyze_pattern
        pattern = analyze_pattern(function, source, dimensions, inference.builtins_shadowed)
        if pattern is not None:
            claims.extend(pattern)
            continue
        if len(function.decorator_list) == 1:
            decorator = function.decorator_list[0]
            name = ast.unparse(decorator)
            cache_imports = {a.asname or a.name for s in tree.body if isinstance(s, ast.ImportFrom) and s.module == "functools" for a in s.names if a.name == "cache"}
            rebound = {n.id for s in tree.body if isinstance(s, (ast.Assign, ast.AnnAssign, ast.AugAssign)) for n in ast.walk(s) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
            inference.memoized = name in cache_imports - rebound
        if (function.decorator_list and not inference.memoized) or isinstance(function, ast.AsyncFunctionDef):
            claims.extend(replace(c, expression="unknown", status="unknown", confidence="unknown", unsupported_constructs=("Decorated/async functions are unsupported",), explanation=Explanation("unsupported execution semantics", "unknown", c.range)) for c in inference.claims())
        else:
            claims.extend(inference.claims())
    return tuple(claims)
