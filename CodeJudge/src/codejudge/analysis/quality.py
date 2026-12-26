"""Evidence-based suggestions. These rules never prove an optimization is valid."""
import ast
from ..contracts import Finding
from ..languages.python import location


def analyze(tree, source, max_nesting):
    findings = []
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}

    def emit(rule, node, message, evidence, limitation, category="optimization", severity="warning"):
        findings.append(Finding(rule, severity, category, message, location(node, source.text),
            (evidence,), (limitation,), "Inspect the source and confirm semantics before changing it."))

    def enclosing(node, kinds):
        result = []
        while node in parents:
            node = parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                break
            if isinstance(node, kinds):
                result.append(node)
        return result

    for function in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        # Exclude nested scopes when deciding whether a binding is read.
        local = []
        def visit(node):
            if node is not function and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                return
            local.append(node)
            for child in ast.iter_child_nodes(node):
                visit(child)
        visit(function)
        reads = {n.id for n in local if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        for node in local:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id not in reads and not target.id.startswith("_"):
                        emit("PY.UNUSED_BINDING", target, "Local binding has no syntactic read in this function", target.id,
                             "Dynamic access through locals(), closures, debugging or reflection may use it.", "maintainability", "information")

    for node in ast.walk(tree):
        loops = enclosing(node, (ast.For, ast.While, ast.AsyncFor))
        if isinstance(node, (ast.For, ast.While, ast.AsyncFor)) and len(loops) + 1 > max_nesting:
            emit("PY.EXCESSIVE_NESTING", node, "Loop nesting exceeds the configured advisory threshold", str(len(loops) + 1),
                 "Nesting alone does not imply poor complexity or incorrect code.", "maintainability", "information")
        if isinstance(node, ast.Compare) and loops and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
            emit("PY.REPEATED_MEMBERSHIP", node, "Membership inside iteration may repeat a linear search", "Membership Compare inside an enclosing loop",
                 "Only linear-search containers create this cost; sets, mappings, custom dispatch and small inputs differ.")
        if isinstance(node, ast.Call) and loops:
            name = ast.unparse(node.func)
            if name == "sorted" or isinstance(node.func, ast.Attribute) and node.func.attr == "sort":
                emit("PY.REPEATED_SORT", node, "Sorting occurs inside iteration", name,
                     "The callable may be shadowed; adaptive sorting, changing inputs and required output ordering affect whether this is wasteful.")
            if isinstance(node.func, ast.Attribute) and node.func.attr == "copy":
                emit("PY.REPEATED_COPY", node, "A possible copy occurs inside iteration", name,
                     "Custom copy methods may differ; isolation of mutable state may require copying.")
            if name in {"list", "dict", "set", "bytearray"}:
                emit("PY.REPEATED_ALLOCATION", node, "A possible container allocation occurs inside iteration", name,
                     "Names may be shadowed and fresh storage may be required.")
            if name == "len" and len(node.args) == 1 and isinstance(node.args[0], ast.Name):
                mutations = {n.id for loop in loops for s in loop.body for n in ast.walk(s) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
                if node.args[0].id not in mutations:
                    emit("PY.LOOP_INVARIANT_CANDIDATE", node, "Length calculation is a loop-invariant candidate", ast.unparse(node),
                         "Aliases can mutate the object; __len__ may have side effects; builtin len is already constant time.", severity="information")
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice) and loops:
            emit("PY.REPEATED_SLICE", node, "Slicing inside iteration may allocate and copy", "Subscript with Slice inside an enclosing loop",
                 "Views and custom indexing differ; a copy may be necessary.")
        if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Add) and loops and isinstance(node.target, ast.Name):
            # Require an explicit str annotation or earlier string initializer in the same lexical function.
            scope = node
            while scope in parents and not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
                scope = parents[scope]
            typed = any(isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == node.target.id and ast.unparse(n.annotation) == "str" for n in ast.walk(scope))
            initialized = any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == node.target.id for t in n.targets) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str) and n.lineno < node.lineno for n in ast.walk(scope))
            if typed or initialized:
                emit("PY.STRING_CONCAT_LOOP", node, "Repeated string concatenation can cause quadratic copying", "AugAssign(Add) on string-initialized binding " + node.target.id,
                     "CPython can optimize some unaliased local += patterns; this is a potential cost, not an established bound.")
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and isinstance(node.right, ast.Constant) and type(node.right.value) in {int, float} and node.right.value == 0:
            emit("PY.LITERAL_ZERO_DIVISOR", node, "Inspect arithmetic with a literal zero divisor", "BinOp with literal numeric zero denominator",
                 "The path may be unreachable or the left operand may overload arithmetic; this potential issue is advisory.", "correctness", "warning")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
            if not enclosing(node, (ast.With, ast.AsyncWith)) and not isinstance(parents.get(node), ast.withitem):
                emit("PY.RESOURCE_LIFETIME", node, "File lifetime needs inspection", "open() is not directly managed by a with statement",
                     "The name may be shadowed; explicit close or transferring ownership can be correct.", "correctness")
        for field in ("body", "orelse", "finalbody"):
            block = getattr(node, field, None)
            if isinstance(block, list):
                terminated = False
                for statement in block:
                    if terminated:
                        emit("PY.UNREACHABLE_STATEMENT", statement, "Statement follows an unconditional control transfer", type(statement).__name__,
                             "This is a syntactic local observation, not whole-program reachability.", "correctness")
                    terminated |= isinstance(statement, (ast.Return, ast.Raise, ast.Break, ast.Continue))
    return tuple(findings)
