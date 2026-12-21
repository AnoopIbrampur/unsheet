"""Translate visible, row-relative spreadsheet arithmetic into engine expressions."""

import json
import re

from .engine import _expression
from .providers import ProviderError, _one

TOKEN = re.compile(
    r"(?P<cell>\$?[A-Za-z]{1,3}[1-9]\d*)(?!\w)|"
    r"(?P<table>\[@\[[^\[\]]+\]\]|\[@[^\[\]]+\])|"
    r"(?P<name>[^\W\d]\w*)|(?P<number>\d+(?:\.\d+)?|\.\d+)|"
    r"(?P<operator>[+*/()\-])"
)


def arithmetic(raw, columns):
    """Reject absolute rows, ranges, unsupported functions and ambiguous references."""
    source = raw.strip().removeprefix("=").strip()
    if len(source) > 256:
        raise ProviderError("Formula too long for local review.")
    source = source.translate(str.maketrans("×÷−", "*/-"))
    row = None
    tokens = []
    references = 0
    offset = 0
    while offset < len(source):
        if source[offset].isspace():
            offset += 1
            continue
        match = TOKEN.match(source, offset)
        if not match:
            raise ProviderError("Use same-row arithmetic. Fixed rows, ranges and functions need manual review.")
        token = match[0]
        offset = match.end()
        if match.lastgroup in ("operator", "number"):
            tokens.append(token)
            continue
        if match.lastgroup == "cell":
            if token in columns:
                raise ProviderError("Ambiguous cell name. Use a structured reference like [@A2].")
            letters, number = re.fullmatch(r"\$?([A-Za-z]+)(\d+)", token).groups()
            if number == "1" or row not in (None, number):
                raise ProviderError("References must use one data row, below the header.")
            row = number
            position = 0
            for letter in letters.upper():
                position = position * 26 + ord(letter) - 64
            if position > len(columns):
                raise ProviderError(f"Cell {token} falls outside the known columns.")
            name = columns[position - 1]
        else:
            if match.lastgroup == "table":
                token = token[2:-1].strip("[]")
            name = _one(token, columns)
        references += 1
        tokens.append("col(" + json.dumps(name, ensure_ascii=False) + ")")
    if not references:
        raise ProviderError("The formula needs at least one visible source column.")
    expression = " ".join(tokens)
    _expression(expression)
    return expression
