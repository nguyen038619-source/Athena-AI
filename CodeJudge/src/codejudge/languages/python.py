"""Parse Python without importing or executing the candidate."""
import ast
from dataclasses import dataclass
from ..contracts import Finding, SourceRange, Structure


def location(node, text):
    lines = text.splitlines()
    def column(line, offset):
        if line < 1 or line > len(lines):
            return 0
        return len(lines[line - 1].encode("utf-8")[:offset].decode("utf-8", errors="ignore"))
    start = getattr(node, "lineno", 1)
    end = getattr(node, "end_lineno", start) or start
    return SourceRange(start - 1, column(start, getattr(node, "col_offset", 0)),
                       end - 1, column(end, getattr(node, "end_col_offset", 0) or 0))


@dataclass(frozen=True)
class ParseResult:
    tree: ast.Module | None
    findings: tuple[Finding, ...]
    structure: tuple[Structure, ...]
    reason: str | None = None


def parse(source, policy):
    try:
        tree = ast.parse(source.text, filename=source.path)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        line = max(0, (getattr(error, "lineno", 1) or 1) - 1)
        col = max(0, (getattr(error, "offset", 1) or 1) - 1)
        return ParseResult(None, (Finding("PY.SYNTAX", "error", "correctness", "Python source could not be parsed",
            SourceRange(line, col, line, col + 1), (type(error).__name__,),
            ("Syntax diagnostics describe the active Python parser version.",), "Check syntax and interpreter compatibility."),), (), "SYNTAX_ERROR")
    if sum(1 for _ in ast.walk(tree)) > policy.max_ast_nodes:
        return ParseResult(None, (), (), "AST_BUDGET_EXCEEDED")
    structures = []
    class Visitor(ast.NodeVisitor):
        scope = "module"
        def visit_FunctionDef(self, node):
            old = self.scope
            self.scope = old + "." + node.name
            structures.append(Structure("function", node.name, old, location(node, source.text)))
            self.generic_visit(node)
            self.scope = old
        visit_AsyncFunctionDef = visit_FunctionDef
        def visit_For(self, node):
            structures.append(Structure("loop", ast.unparse(node.target), self.scope, location(node, source.text), (ast.unparse(node.iter),)))
            self.generic_visit(node)
        def visit_While(self, node):
            structures.append(Structure("loop", "while", self.scope, location(node, source.text), (ast.unparse(node.test),)))
            self.generic_visit(node)
        def visit_Call(self, node):
            structures.append(Structure("call", ast.unparse(node.func), self.scope, location(node, source.text)))
            self.generic_visit(node)
        def visit_List(self, node):
            structures.append(Structure("allocation", "list", self.scope, location(node, source.text)))
            self.generic_visit(node)
    Visitor().visit(tree)
    return ParseResult(tree, (), tuple(structures))
