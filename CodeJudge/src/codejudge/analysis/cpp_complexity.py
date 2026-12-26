"""Cost inference over a restricted scalar Clang AST, never C++ source regexes."""
from ..contracts import ComplexityClaim, Explanation
from .cost import ONE, UNKNOWN, add, multiply, variable

INTEGER_TYPES = {"bool", "char", "signed char", "unsigned char", "short", "unsigned short", "int", "unsigned int", "long", "unsigned long", "long long", "unsigned long long"}


def kids(node):
    return [c for c in node.get("inner", ()) if c.get("kind")]


def unwrap(node):
    while node.get("kind") in {"ImplicitCastExpr", "ParenExpr", "ConstantExpr", "ExprWithCleanups"} and len(kids(node)) == 1:
        node = kids(node)[0]
    return node


def identity(node):
    return unwrap(node).get("referencedDecl", {}).get("id")


def descendants(node):
    yield node
    for child in kids(node):
        yield from descendants(child)


def analyze_function(function, text, dimensions, locate):
    bounds = {p["id"]: variable(p["name"]) for p in kids(function)
        if p.get("kind") == "ParmVarDecl" and p.get("name") in dimensions and p.get("type", {}).get("qualType") in INTEGER_TYPES}
    unsupported = set()

    def unknown(node, reason):
        unsupported.add(reason + " at line " + str(locate(node, text).start_line + 1))
        return UNKNOWN, Explanation(reason, "unknown", locate(node, text))

    def bound(node):
        node = unwrap(node)
        if node.get("kind") == "IntegerLiteral":
            return ONE if int(node.get("value", -1)) >= 0 else UNKNOWN
        if node.get("kind") == "DeclRefExpr":
            return bounds.get(identity(node), UNKNOWN)
        return UNKNOWN

    def mutation_ids(node):
        result = set()
        for child in descendants(node):
            kind = child.get("kind")
            if kind == "CompoundAssignOperator" or kind == "BinaryOperator" and child.get("opcode") == "=" or kind == "UnaryOperator" and child.get("opcode") in {"++", "--"}:
                if kids(child):
                    result.add(identity(kids(child)[0]))
        return result

    def cost(node):
        kind = node.get("kind")
        inner = kids(node)
        if kind in {"BinaryOperator", "CompoundAssignOperator", "UnaryOperator", "DeclRefExpr"} and node.get("type", {}).get("qualType") not in INTEGER_TYPES | {"float", "double", "long double"}:
            return unknown(node, "Dependent or non-scalar expression type")
        if kind == "ForStmt":
            raw = node.get("inner", ())
            if len(raw) != 5 or raw[1].get("kind"):
                return unknown(node, "Unsupported for-loop form")
            init, _, condition, update, body = raw
            declarations = kids(init)
            if init.get("kind") != "DeclStmt" or len(declarations) != 1 or declarations[0].get("kind") != "VarDecl":
                return unknown(node, "Loop initializer is not one scalar declaration")
            declaration = declarations[0]
            if declaration.get("type", {}).get("qualType") not in INTEGER_TYPES or len(kids(declaration)) != 1:
                return unknown(node, "Non-scalar loop induction variable")
            identifier = declaration["id"]
            condition = unwrap(condition)
            comparisons = kids(condition)
            if condition.get("kind") != "BinaryOperator" or condition.get("opcode") not in {"<", "<="} or len(comparisons) != 2 or identity(comparisons[0]) != identifier:
                return unknown(node, "Unsupported loop condition")
            update = unwrap(update)
            if update.get("kind") != "UnaryOperator" or update.get("opcode") != "++" or not kids(update) or identity(kids(update)[0]) != identifier:
                return unknown(node, "Monotonic unit increment not established")
            start = unwrap(kids(declaration)[0])
            stop = unwrap(comparisons[1])
            upper = bound(stop)
            # for(j=i; j<i+c; ++j) stays constant even inside an n-sized loop.
            if stop.get("kind") == "BinaryOperator" and stop.get("opcode") == "+" and len(kids(stop)) == 2 and identity(start) and identity(kids(stop)[0]) == identity(start) and unwrap(kids(stop)[1]).get("kind") == "IntegerLiteral" and int(unwrap(kids(stop)[1]).get("value", 0)) > 0:
                upper = ONE
            if not bound(start).known or not upper.known:
                return unknown(node, "Nonnegative start/finite upper bound not established")
            bound_ids = {identity(n) for n in descendants(stop) if n.get("kind") == "DeclRefExpr"}
            if mutation_ids(body) & (bound_ids | {identifier}):
                return unknown(node, "Body mutates an induction variable or bound")
            bounds[identifier] = upper
            body_cost, explanation = cost(body)
            result = multiply(upper, body_cost)
            return result, Explanation("counted iteration upper bound", result.big_o(), locate(node, text), (explanation,))
        if kind in {"WhileStmt", "DoStmt", "CXXForRangeStmt", "GotoStmt", "SwitchStmt", "CXXTryStmt", "LambdaExpr"}:
            return unknown(node, "Unsupported control flow " + kind)
        if kind in {"CallExpr", "CXXMemberCallExpr", "CXXOperatorCallExpr", "CXXConstructExpr", "CXXNewExpr", "CXXDeleteExpr", "MemberExpr", "InitListExpr"}:
            return unknown(node, "Uncontracted call, object or allocation " + kind)
        if kind == "VarDecl":
            if node.get("type", {}).get("qualType") not in INTEGER_TYPES:
                return unknown(node, "Non-scalar local storage")
            if inner:
                value = bound(inner[0])
                if value.known:
                    bounds[node["id"]] = value
        if kind in {"BinaryOperator", "CompoundAssignOperator", "UnaryOperator"}:
            if kind == "CompoundAssignOperator" or node.get("opcode") in {"=", "++", "--"}:
                if inner:
                    bounds.pop(identity(inner[0]), None)
        allowed = {"CompoundStmt", "DeclStmt", "VarDecl", "ReturnStmt", "IfStmt", "NullStmt", "BreakStmt", "ContinueStmt", "IntegerLiteral", "FloatingLiteral", "CharacterLiteral", "CXXBoolLiteralExpr", "DeclRefExpr", "ImplicitCastExpr", "ParenExpr", "ConstantExpr", "BinaryOperator", "CompoundAssignOperator", "UnaryOperator", "ArraySubscriptExpr", "ConditionalOperator"}
        if kind not in allowed:
            return unknown(node, "Unsupported AST node " + str(kind))
        values, explanations = [], []
        for child in inner:
            value, explanation = cost(child)
            values.append(value)
            explanations.append(explanation)
        value = add(*values)
        return value, Explanation(kind, value.big_o(), locate(node, text), tuple(explanations))

    body = next(c for c in kids(function) if c.get("kind") == "CompoundStmt")
    value, explanation = cost(body)
    assumptions = ("Function-body upper bound only; builtin scalar arithmetic/comparisons and valid random-access indexing have unit cost.",
        "Declared dimensions are nonnegative integers. All intermediates, indices and increments are within representable bounds; no overflow, undefined behavior or concurrent mutation.",
        "Only counted scalar loops are supported; early exits may lower this upper bound. No claim of a tight bound.")
    return tuple(ComplexityClaim(resource, "worst", tuple(d for d in dimensions if d in result.render()), result.big_o(), assumptions,
        "restricted-clang-ast-v1", "inferred_under_assumptions" if result.known else "unknown", "conditional_upper_bound" if result.known else "unknown",
        "cpp-scalar-unit-cost-v1", function.get("name", "anonymous"), locate(function, text), explanation if resource == "time" else Explanation("scalar locals and loop nesting, no supported dynamic allocation", result.big_o(), locate(body, text)), tuple(sorted(unsupported)))
        for resource, result in (("time", value), ("auxiliary_space", ONE if value.known else UNKNOWN)))
