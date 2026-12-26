"""Small symbolic upper-bound algebra. Unknown is deliberately contagious."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Cost:
    op: str
    args: tuple["Cost", ...] = ()
    label: str = ""

    @property
    def known(self):
        return self.op != "unknown" and all(a.known for a in self.args)

    def render(self):
        if self.op == "unknown":
            return "unknown"
        if self.op == "one":
            return "1"
        if self.op == "var":
            return self.label
        if self.op == "log":
            return "log(" + self.args[0].render() + ")"
        if self.op == "power":
            return self.args[0].render() + "^" + self.label
        if self.op == "exp":
            return self.label + "^(" + self.args[0].render() + ")"
        separator = " * " if self.op == "product" else " + "
        return separator.join("(" + a.render() + ")" if a.op == "sum" else a.render() for a in self.args)

    def big_o(self):
        return "O(" + self.render() + ")" if self.known else "unknown"


ONE = Cost("one")
UNKNOWN = Cost("unknown")


def variable(name):
    return Cost("var", label=name)


def combine(op, *values):
    if any(not x.known for x in values):
        return UNKNOWN
    flat = []
    for value in values:
        flat.extend(value.args if value.op == op else (value,))
    if op == "product":
        flat = [v for v in flat if v != ONE]
        grouped = {}
        for value in flat:
            base, power = (value.args[0], int(value.label)) if value.op == "power" else (value, 1)
            grouped[base] = grouped.get(base, 0) + power
        flat = [base if power == 1 else Cost("power", (base,), str(power)) for base, power in grouped.items()]
    else:
        flat = list(set(flat))
        # Constants are dominated by any unbounded dimension, under stated nonnegative-size assumptions.
        if len(flat) > 1:
            flat = [v for v in flat if v != ONE]
    ordered = tuple(sorted(flat, key=lambda x: x.render()))
    return ONE if not ordered else ordered[0] if len(ordered) == 1 else Cost(op, ordered)


def add(*values):
    return combine("sum", *values)


def multiply(*values):
    return combine("product", *values)


def logarithm(value):
    return ONE if value == ONE else Cost("log", (value,)) if value.known else UNKNOWN
