"""Translate a small, row-relative Excel subset to registered engine steps."""

import json
import re

from .engine import _cell, _expression, _is_number
from .providers import ProviderError, _one

TOKEN = re.compile(
    r"(?P<cell>\$?[A-Za-z]{1,3}[1-9][0-9]*)(?!\w)|"
    r"(?P<block>\[@\[[^\[\]]+\]:\[[^\[\]]+\]\])|"
    r"(?P<table>\[@\[[^\[\]]+\]\]|\[@[^\[\]]+\])|"
    r'(?P<string>"(?:[^"]|"")*")|'
    r"(?P<name>[^\W\d]\w*)|(?P<number>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)|"
    r"(?P<operator><>|>=|<=|[=<>+*/()%,;:\-×÷−])"
)
SYMBOLS = {"×": "*", "÷": "/", "−": "-"}
COMPARISONS = {
    "=": "equals", "<>": "not_equals", ">": "greater_than", "<": "less_than",
    ">=": "greater_than_or_equal", "<=": "less_than_or_equal",
}
BAD_FORMULA = "Use same-row arithmetic, SUM, AVERAGE, ROUND, ABS, MIN, MAX or a simple IF. Review unsupported formulas manually."


def _tokens(raw):
    if not isinstance(raw, str) or len(raw.strip().removeprefix("=").strip()) > 256:
        raise ProviderError("Provide a formula of up to 256 characters after the equals sign.")
    source = raw.strip().removeprefix("=").strip()
    offset = 0
    while offset < len(source):
        if source[offset].isspace():
            offset += 1
            continue
        match = TOKEN.match(source, offset)
        if not match:
            raise ProviderError(BAD_FORMULA)
        yield match.lastgroup, SYMBOLS.get(match[0], match[0])
        offset = match.end()
    yield "end", ""


class _Parser:
    def __init__(self, raw, columns, table=None):
        self.items = list(_tokens(raw))
        self.columns = columns
        self.table = table
        self.index = 0
        self.row = None
        self.separator = None
        self.references = set()

    @property
    def current(self):
        return self.items[self.index][1]

    def take(self, *choices):
        value = self.current
        if not value or (choices and value not in choices):
            raise ProviderError(BAD_FORMULA)
        self.index += 1
        return value

    def separate(self):
        self.separator = self.take(self.separator) if self.separator else self.take(",", ";")

    def reference(self):
        kind, token = self.items[self.index]
        self.take()
        if kind == "cell":
            if any(token.lstrip("$").casefold() == name.casefold() for name in self.columns):
                raise ProviderError("Ambiguous cell name. Use a structured reference like [@A2].")
            letters, number = re.fullmatch(r"\$?([A-Za-z]+)([0-9]+)", token).groups()
            if number == "1" or self.row not in (None, number):
                raise ProviderError("References must use one data row, below the header.")
            self.row = number
            position = 0
            for letter in letters.upper():
                position = position * 26 + ord(letter) - 64
            if position > len(self.columns):
                raise ProviderError(f"Cell {token} falls outside the known columns.")
            return self.columns[position - 1]
        if kind == "table":
            return _one(token[2:-1].strip("[]"), self.columns)
        if kind != "name" or token.upper() in {"TRUE", "FALSE"}:
            raise ProviderError(BAD_FORMULA)
        return _one(token, self.columns)

    def column(self, name):
        self.references.add(name)
        return "col(" + json.dumps(name, ensure_ascii=False) + ")"

    def expression(self):
        # Preserve Excel arithmetic precedence in the engine. Wrap every percentage
        # and aggregate explicitly so they can appear on either side of division.
        parts = [self.factor()]
        while self.current in ("+", "-", "*", "/"):
            parts.extend([self.take(), self.factor()])
        return " ".join(parts)

    def factor(self):
        kind, token = self.items[self.index]
        if token in ("+", "-"):
            return self.take() + self.factor()
        if token == "(":
            self.take()
            value = "(" + self.expression() + ")"
            self.take(")")
        elif kind == "number":
            value = self.take()
        elif kind == "name" and self.items[self.index + 1][1] == "(":
            value = self.aggregate()
        else:
            value = self.column(self.reference())
        if self.current == "%":
            self.take()
            value = "(" + value + " / 100)"
        return value

    def aggregate(self):
        function = self.take().upper()
        self.take("(")
        if function == "ABS":
            value = self.expression()
            self.take(")")
            return f"excel_abs({value})"
        if function == "ROUND":
            value = self.expression()
            self.separate()
            sign = -1 if self.current == "-" else 1
            if self.current in ("+", "-"):
                self.take()
            if not self.current.isascii() or not self.current.isdigit() or int(self.current) > 12:
                raise ProviderError("Use a whole number of decimal places between -12 and 12.")
            places = sign * int(self.take())
            self.take(")")
            return f"excel_round({value}, {places})"
        if function not in ("SUM", "AVERAGE", "MIN", "MAX"):
            raise ProviderError(BAD_FORMULA)
        args = []
        while True:
            start = self.items[self.index][0]
            if start == "block":
                left, right = self.take()[3:-2].split("]:[")
                first = self.columns.index(_one(left, self.columns))
                last = self.columns.index(_one(right, self.columns))
            elif start == "cell" and self.items[self.index + 1][1] == ":":
                first = self.columns.index(self.reference())
                self.take(":")
                if self.items[self.index][0] != "cell":
                    raise ProviderError(BAD_FORMULA)
                last = self.columns.index(self.reference())
            else:
                first = None
                args.append("(" + self.expression() + ")")
            if first is not None:
                if first > last:
                    raise ProviderError("Use a left-to-right range on a single data row.")
                args.extend(self.column(c) for c in self.columns[first:last + 1])
            if self.current == ")":
                self.take()
                break
            self.separate()
        if function in ("MIN", "MAX"):
            return "excel_" + function.lower() + "(" + ", ".join(args) + ")"
        total = "(" + " + ".join(args) + ")"
        if len(total) > 256:
            raise ProviderError("Expanded formula exceeds 256 characters.")
        return total if function == "SUM" else f"({total} / {len(args)})"

    def literal(self):
        kind, token = self.items[self.index]
        if kind == "string":
            return self.take()[1:-1].replace('""', '"')
        if token.upper() in ("TRUE", "FALSE"):
            return self.take().upper() == "TRUE"
        sign = -1 if token == "-" else 1
        if token in ("+", "-"):
            self.take()
        if self.items[self.index][0] != "number":
            raise ProviderError("IF requires literal comparison and result values.")
        number = self.take()
        value = sign * (float(number) if "." in number else int(number))
        if self.current == "%":
            self.take()
            value /= 100
        if not _cell(value):
            raise ProviderError("Use a finite numeric literal.")
        return value

    def values(self, name):
        if self.table and name in self.table["columns"]:
            index = self.table["columns"].index(name)
            for row in self.table["rows"]:
                yield row[index]

    def conditional(self, target):
        self.take()
        self.take("(")
        source = self.reference()
        op = COMPARISONS[self.take(*COMPARISONS)]
        value = self.literal()
        self.separate()
        yes = self.literal()
        self.separate()
        no = self.literal()
        self.take(")")
        if self.current or (not _is_number(value) and op not in ("equals", "not_equals")):
            raise ProviderError(BAD_FORMULA)
        if value == "":
            raise ProviderError("An empty string and a blank cell may compare differently. Review the condition.")
        for cell in self.values(source):
            compatible = type(value) is type(cell) or (_is_number(value) and _is_number(cell))
            if not compatible or (isinstance(value, str) and cell != value and cell.casefold() == value.casefold()):
                raise ProviderError("Check the IF condition for blanks, mixed types or inconsistent capitalization.")
        return {"operation": "conditional", "column": target, "source": source, "operator": op,
                "value": value, "then": yes, "else": no}

    def arithmetic(self):
        result = self.expression()
        if self.current or not self.references:
            raise ProviderError("Check the formula syntax and include a visible source column.")
        if len(result) > 256:
            raise ProviderError("Expanded formula exceeds 256 characters.")
        _expression(result)
        for name in self.references:
            if any(not _is_number(cell) for cell in self.values(name)):
                raise ProviderError(f"Check {name!r} for blanks or nonnumeric cells before using arithmetic.")
        return result


def arithmetic(raw, columns):
    return _Parser(raw, columns).arithmetic()


def formula_step(target, raw, columns, table=None):
    """Map a visible formula to a step. Supply the current table for value checks."""
    parser = _Parser(raw, columns, table)
    if parser.current.upper() == "IF":
        step = parser.conditional(target)
        references = {step["source"]}
    else:
        step = {"operation": "calculate", "column": target, "expression": parser.arithmetic()}
        references = parser.references
    if target in references:
        raise ProviderError("The formula refers to its own destination. Check the cell and header.")
    return step
