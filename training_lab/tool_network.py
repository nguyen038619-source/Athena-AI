"""Compiler network: a small neural network that joins the compile tool to the student.

It reads the student's own hidden state together with what the compile tool reports,
and decides whether to hand in a draft or repair it once. It is trained from scratch
on verified training answers and deliberately broken copies. The student's weights
never change here. Drafts are compiled to check syntax and are never executed; only
the isolated judge runs code. Plain Python, so it adds no dependency.
"""
import ast
import builtins
import math
import random
import warnings
from .formatting import unfence

HIDDEN, PROJECTED, VERSION = 12, 16, "compiler-network-v1"
MAX_CODE = 20000


def _undefined(tree):
    """Names read but never defined anywhere in the program."""
    known = set(dir(builtins)) | {"__name__", "__file__"}; used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name): (used if isinstance(node.ctx, ast.Load) else known).add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): known.add(node.name)
        elif isinstance(node, ast.arg): known.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name: known.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            if any(a.name == "*" for a in node.names): return []
            known.update((a.asname or a.name).split(".")[0] for a in node.names)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name: known.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest: known.add(node.rest)
    return sorted(used-known)


def compile_tool(code):
    """The compile tool: syntax, undefined names and missing output. Nothing runs."""
    result = {"compiled": False, "error": None, "line": None, "undefined": [], "prints": False, "reads": False}
    if not code.strip(): return dict(result, error="EmptyProgram: no code was written")
    if len(code) > MAX_CODE: return dict(result, error="ProgramTooLong: write a shorter program")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(code); compile(tree, "student.py", "exec", dont_inherit=True)
    except SyntaxError as error: return dict(result, error=type(error).__name__+": "+str(error.msg)[:120], line=error.lineno)
    except (ValueError, RecursionError, MemoryError, OverflowError) as error: return dict(result, error=type(error).__name__+": could not compile")
    calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    writes = any(isinstance(n, ast.Attribute) and n.attr in {"write", "writelines"} for n in ast.walk(tree))
    reads = any(isinstance(n, ast.Attribute) and n.attr == "stdin" for n in ast.walk(tree))
    return dict(result, compiled=True, undefined=_undefined(tree), prints="print" in calls or writes, reads="input" in calls or "open" in calls or reads)


def tool_message(tool):
    if tool["error"]: return tool["error"]+(" on line "+str(tool["line"]) if tool["line"] else "")
    problems = (["these names are never defined: "+", ".join(tool["undefined"][:5])] if tool["undefined"] else [])+([] if tool["prints"] else ["the program never prints an answer"])
    return "The program compiles, but "+("; ".join(problems) if problems else "it may give wrong answers. Check the logic and edge cases")+"."


def _tool_features(code, tool):
    error = tool["error"] or ""
    return [float(tool["compiled"]), float(error.startswith("SyntaxError")), float(error.startswith(("IndentationError", "TabError"))),
            float(bool(tool["undefined"])), float(tool["prints"]), float(tool["reads"]), min(1.0, len(code)/1000), min(1.0, code.count("\n")/40)]


class CompilerNetwork:
    """tanh hidden layer and one sigmoid output: the chance that a draft needs repair."""
    def __init__(self, seed=0):
        self.seed, self.mean, self.scale, self.w, self.b, self.v, self.c = seed, [], [], [], [], [], 0.0
        self._projection = None

    def inputs(self, hidden, code, tool):
        # A fixed random projection shrinks the student's state so a few examples suffice.
        if self._projection is None or len(self._projection[0]) != len(hidden):
            rng = random.Random(self.seed); size = 1/math.sqrt(len(hidden))
            self._projection = [[rng.gauss(0, size) for _ in hidden] for _ in range(PROJECTED)]
        if not all(math.isfinite(h) for h in hidden): raise ValueError("NONFINITE_HIDDEN_STATE")
        length = math.sqrt(sum(h*h for h in hidden)/len(hidden)) or 1.0
        return [sum(p*h for p, h in zip(row, hidden))/length for row in self._projection]+_tool_features(code, tool)

    def _forward(self, x):
        x = [(a-m)/s for a, m, s in zip(x, self.mean, self.scale)]
        h = [math.tanh(sum(w*a for w, a in zip(row, x))+b) for row, b in zip(self.w, self.b)]
        z = max(-30.0, min(30.0, sum(v*a for v, a in zip(self.v, h))+self.c))
        return x, h, 1/(1+math.exp(-z))

    def probability(self, x): return self._forward(x)[2]

    def fit(self, rows, *, epochs=None, lr=.05, decay=.001):
        """Real backpropagation with plain gradient steps. rows = [(inputs, needs_repair)]."""
        if len({y for _, y in rows}) != 2: raise ValueError("COMPILER_NETWORK_NEEDS_BOTH_LABELS")
        epochs = epochs or max(20, min(150, 9000//len(rows)))  # About 9,000 updates, however many drafts there are.
        size = len(rows[0][0]); rng = random.Random(self.seed+1)
        self.mean = [sum(x[i] for x, _ in rows)/len(rows) for i in range(size)]
        self.scale = [math.sqrt(sum((x[i]-self.mean[i])**2 for x, _ in rows)/len(rows)) or 1.0 for i in range(size)]
        self.w = [[rng.gauss(0, 1/math.sqrt(size)) for _ in range(size)] for _ in range(HIDDEN)]
        self.b = [0.0]*HIDDEN; self.v = [rng.gauss(0, 1/math.sqrt(HIDDEN)) for _ in range(HIDDEN)]; self.c = 0.0
        share = sum(y for _, y in rows)/len(rows); weight = {0: .5/(1-share), 1: .5/share}; losses = []
        for _ in range(epochs):
            order = list(rows); rng.shuffle(order); total = 0.0
            for raw, y in order:
                x, h, p = self._forward(raw); total -= math.log(max(1e-12, p if y else 1-p))
                g = (p-y)*weight[y]
                for k in range(HIDDEN):
                    back = g*self.v[k]*(1-h[k]*h[k])
                    self.v[k] -= lr*(g*h[k]+decay*self.v[k]); self.b[k] -= lr*back
                    row = self.w[k]
                    for i in range(size): row[i] -= lr*(back*x[i]+decay*row[i])
                self.c -= lr*g
            losses.append(total/len(rows))
        return losses

    def save(self): return {"version": VERSION, "seed": self.seed, "mean": self.mean, "scale": self.scale, "w": self.w, "b": self.b, "v": self.v, "c": self.c}

    @classmethod
    def load(cls, value):
        if value.get("version") != VERSION: raise ValueError("COMPILER_NETWORK_VERSION_MISMATCH")
        self = cls(value["seed"])
        for key in ("mean", "scale", "w", "b", "v", "c"): setattr(self, key, value[key])
        return self


def practice_drafts(answer):
    """Verified answer -> [(draft, needs_repair)]. Broken copies are certain to be wrong; nothing is guessed."""
    lines = answer.rstrip("\n").split("\n")
    body = "def main():\n"+"\n".join("    "+line if line.strip() else line for line in lines)+"\n\nmain()\n"
    drafts = [(answer, 0), ("# solution\n"+answer, 0), (body, 0), (answer.rstrip("\n")+"\n\n# done\n", 0)]
    broken = [answer[:len(answer)//2], answer.rstrip()[:-1], answer.replace(":", "", 1), answer.replace("(", "", 1), " "+answer]
    drafts += [(code, 1) for code in broken if not compile_tool(code)["compiled"]]
    for old, new in (("print(", "pritn("), ("input(", "inptu("), ("print(", "str(")):
        code = answer.replace(old, new)
        if code != answer: drafts.append((code, 1))
    return drafts


def train_network(records, hidden, seed=0, boundary=lambda: True):
    """Train on the train split, then score on whole tasks the network never saw."""
    network = CompilerNetwork(seed); rows = {"train": [], "validation": []}; rule = []
    for record in records:
        for code, label in practice_drafts(record["answer"]):
            if not boundary(): raise ValueError("CANCELLED")
            tool = compile_tool(code)
            rows[record["split"]].append((network.inputs(hidden(record["prompt"], code), code, tool), label))
            if record["split"] == "validation": rule.append(int(not tool["compiled"]) == label)
    losses = network.fit(rows["train"])
    right = sum(int(network.probability(x) >= .5) == y for x, y in rows["validation"])
    summary = {"train_drafts": len(rows["train"]), "validation_drafts": len(rows["validation"]), "network_correct": right, "compiler_only_correct": sum(rule),
               "first_loss": losses[0], "last_loss": losses[-1], "parameters": HIDDEN*(len(rows["train"][0][0])+2)+1,
               # A network that is no better than reading the compiler's answer is not used.
               "decides": "network" if right > sum(rule) else "compiler_only"}
    return network, summary


def solve(generate, network, decides, prompt):
    """Draft, compile, decide, and repair at most once. Returns (code, trace)."""
    draft = unfence(generate(prompt)); tool = compile_tool(draft)
    def risk(code, result): return network.probability(network.inputs(generate.hidden(prompt, code), code, result))
    chance = risk(draft, tool)
    trace = {"compiled": tool["compiled"], "repair_chance": round(chance, 4), "repaired": False, "attempted": False}
    if tool["compiled"] and (decides != "network" or chance < .5): return draft, trace
    request = prompt+"\nYour first program was:\n"+draft[:4000]+"\nThe compiler tool says: "+tool_message(tool)+"\nWrite the corrected complete program."
    try: second = unfence(generate(request))
    except ValueError as error:
        if str(error) != "PROMPT_EXCEEDS_SEQUENCE_LENGTH": raise
        return draft, trace
    trace["attempted"] = True; again = compile_tool(second)
    if again["compiled"] and (not tool["compiled"] or risk(second, again) < chance): trace["repaired"] = True; return second, trace
    return draft, trace
