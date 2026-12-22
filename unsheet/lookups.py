"""Parse exact and numeric threshold Excel lookups against explicitly bound input roles."""

import re

from .engine import _cell
from .providers import ProviderError

_BAD = ("Check the lookup. Use XLOOKUP, VLOOKUP or INDEX/MATCH with an explicit supported match mode. "
        "Bind the referenced worksheet as a separate input with its sheet name as the role.")
_CALL = re.compile(r"(?:_xlfn\.)?(XLOOKUP|VLOOKUP|INDEX|MATCH|IFNA|IFERROR)\s*\((.*)\)", re.I)
_RANGE = re.compile(
    r"(?:(?P<sheet>'(?:[^']|'')+'|[\w.-]+)!)?"
    r"\$?([A-Za-z]{1,3})(\$?[1-9]\d*)?\s*:\s*\$?([A-Za-z]{1,3})(\$?[1-9]\d*)?")
_STRUCT = re.compile(r"([\w.]+)\[(?:\[([^\[\]]+)\]:\[([^\[\]]+)\]|([^\[\]]+))\]")


def _call(text):
    match = _CALL.fullmatch(text)
    if not match:
        raise ProviderError(_BAD)
    body = match[2]
    parts, stack = [], []
    start, separator = 0, None
    for pos, ch in enumerate(body):
        if stack and stack[-1] in {"'", '"', "]"}:
            if ch == stack[-1]:
                stack.pop()
            elif ch == "[" and stack[-1] == "]":
                stack.append("]")
        elif ch in ("'", '"', "[", "("):
            stack.append({"(": ")", "[": "]"}.get(ch, ch))
        elif ch in (")", "]"):
            if not stack or ch != stack.pop():
                raise ProviderError(_BAD)
        elif not stack and ch in ",;":
            if separator and separator != ch:
                raise ProviderError(_BAD)
            separator = ch
            parts.append(body[start:pos].strip())
            start = pos + 1
    if stack:
        raise ProviderError(_BAD)
    return match[1].upper(), parts + [body[start:].strip()]


def _literal(text):
    if re.fullmatch(r'"(?:[^"]|"")*"', text):
        return text[1:-1].replace('""', '"')
    if text.upper() in ("TRUE", "FALSE"):
        return text.upper() == "TRUE"
    if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)", text):
        value = float(text) if "." in text else int(text)
        if _cell(value):
            return value
    raise ProviderError("Use a literal fallback value for missing keys.")


def _index(letters, columns):
    position = 0
    for letter in letters.upper():
        position = position * 26 + ord(letter) - 64
    if not 1 <= position <= len(columns):
        raise ProviderError("Lookup range falls outside the bound worksheet.")
    return position - 1


def _named(name, choices):
    matches = [c for c in choices if c.casefold() == name.casefold()]
    if len(matches) != 1:
        raise ProviderError(f"Bind exactly one lookup column named {name!r}.")
    return matches[0]


def _role(name, tables, role):
    if not name:
        return role
    if name.startswith("'"):
        name = name[1:-1].replace("''", "'")
    if re.search(r"[\[\]:/\\]", name):
        raise ProviderError(_BAD)
    def normalize(value):
        return re.sub(r"\s+", "_", value.casefold())

    matches = [key for key in tables if normalize(name) == normalize(key)]
    if len(matches) != 1:
        raise ProviderError(f"Add the worksheet {name!r} as a unique input role named {normalize(name)!r}.")
    return matches[0]


def _range(text, tables, role):
    structured = _STRUCT.fullmatch(text)
    if structured:
        sheet = _role(structured[1], tables, role)
        columns = tables[sheet]["columns"]
        first = columns.index(_named(structured[2] or structured[4], columns))
        last = columns.index(_named(structured[3] or structured[4], columns))
        bounds = (2, 1048576)
    else:
        ref = _RANGE.fullmatch(text)
        if not ref or bool(ref[3]) != bool(ref[5]):
            raise ProviderError(_BAD)
        sheet = _role(ref[1], tables, role)
        columns = tables[sheet]["columns"]
        first, last = _index(ref[2], columns), _index(ref[4], columns)
        bounds = (int(ref[3].lstrip("$")), int(ref[5].lstrip("$"))) if ref[3] else (1, 1048576)
    if last < first or not 1 <= bounds[0] <= bounds[1] <= 1048576:
        raise ProviderError("Use an ascending lookup range within the worksheet.")
    return sheet, bounds, columns[first:last+1]


def _parse(raw):
    name, args = _call(raw)
    options = {}
    if name in {"IFNA", "IFERROR"} and len(args) == 2:
        options["fallback"] = _literal(args[1])
        name, args = _call(args[0])
    if name == "INDEX" and len(args) == 2:
        nested, inner = _call(args[1])
        if nested == "MATCH" and len(inner) in (2, 3):
            mode = inner[2] if len(inner) == 3 else "1"
            if mode in ("1", "+1", "-1"):
                options.update(match="ceiling" if mode == "-1" else "floor", search="last")
            elif mode != "0":
                raise ProviderError(_BAD)
            options["syntax"] = "legacy"
            return inner[0], inner[1], args[0], None, options
    if name == "VLOOKUP" and len(args) in (3, 4):
        mode = args[3].upper() if len(args) == 4 else "TRUE"
        if mode in ("TRUE", "1"):
            options.update(match="floor", search="last")
        elif mode not in ("FALSE", "0"):
            raise ProviderError(_BAD)
        if re.fullmatch(r"[1-9][0-9]*", args[2]):
            options["syntax"] = "legacy"
            return args[0], args[1], None, int(args[2]), options
    if name == "XLOOKUP" and 3 <= len(args) <= 6:
        if len(args) >= 4 and args[3]:
            if "fallback" in options:
                raise ProviderError("Check the two fallback values in this lookup.")
            options["fallback"] = _literal(args[3])
        if len(args) >= 5:
            if args[4] in ("-1", "1", "+1"):
                options["match"] = "floor" if args[4] == "-1" else "ceiling"
            elif args[4] not in ("", "0"):
                raise ProviderError(_BAD)
        if len(args) == 6:
            if args[5] == "-1":
                options["search"] = "last"
            elif args[5] not in ("", "1"):
                raise ProviderError(_BAD)
        return args[0], args[1], args[2], None, options
    raise ProviderError(_BAD)


_CELL_KEY = re.compile(r"\$?([A-Za-z]{1,3})([1-9][0-9]*)")
_ROW_KEY = re.compile(r"\[@(?:\[([^\[\]]+)\]|([^\[\]]+))\]")


def _criteria(key, lookup, index):
    """Parse XLOOKUP(1,(range=key)*(range=key),result) without evaluating Excel."""
    if key != "1" or index is not None:
        return [(key, lookup)]
    terms = re.split(r"\s*\*\s*", lookup)
    if not 2 <= len(terms) <= 6:
        raise ProviderError("Use two to six exact lookup conditions.")
    pairs = []
    for term in terms:
        match = re.fullmatch(r"\(\s*([^()=]+?)\s*=\s*([^()=]+?)\s*\)", term)
        if not match:
            raise ProviderError(_BAD)
        left, right = match.groups()
        if _CELL_KEY.fullmatch(left) or _ROW_KEY.fullmatch(left):
            left, right = right, left
        pairs.append((right, left))
    return pairs


def _row(pairs):
    rows = {cell[2] for key, _ in pairs if (cell := _CELL_KEY.fullmatch(key))}
    if len(rows) > 1:
        raise ProviderError("All lookup criteria must use the same source row.")
    return next(iter(rows), None)


def lookup_key_row(raw):
    """Return the data row of a supported A1 key, ignoring reference ranges."""
    if not isinstance(raw, str) or len(raw) > 512:
        raise ProviderError(_BAD)
    key, lookup, _, index, _ = _parse(raw.strip().removeprefix("=").strip())
    return _row(_criteria(key, lookup, index))


def _source(key, columns):
    cell = _CELL_KEY.fullmatch(key)
    structured = _ROW_KEY.fullmatch(key)
    if cell and 2 <= int(cell[2]) <= 1048576:
        return columns[_index(cell[1], columns)]
    if structured:
        return _named(structured[1] or structured[2], columns)
    raise ProviderError("Use a relative data-row lookup key, such as A2 or [@SKU].")


def lookup_step(target, raw, columns, tables, role):
    """Return None only when another formula parser should handle this input."""
    if not isinstance(raw, str):
        return None
    raw = raw.strip().removeprefix("=").strip()
    if not re.match(r"(?:_xlfn\.)?(?:XLOOKUP|VLOOKUP|INDEX|IFNA|IFERROR)\s*\(", raw, re.I):
        return None
    if len(raw) > 256:
        raise ProviderError(_BAD)
    key, lookup, result, index, options = _parse(raw)
    pairs = _criteria(key, lookup, index)
    _row(pairs)
    sources = [_source(item, columns) for item, _ in pairs]
    sheet, bounds, keys = _range(pairs[0][1], tables, role)
    if len(pairs) > 1:
        if "match" in options:
            raise ProviderError("Threshold matching requires one numeric key.")
        more = []
        for _, ref in pairs[1:]:
            other, span, fields = _range(ref, tables, role)
            if (other, span) != (sheet, bounds) or len(fields) != 1:
                raise ProviderError("Align all lookup conditions on one worksheet and row range.")
            more.append(fields[0])
        if len(set(sources)) != len(sources) or len(set(keys + more)) != len(pairs):
            raise ProviderError("Check repeated lookup columns.")
        options.update(extra_sources=sources[1:], extra_keys=more)
        options.pop("syntax", None)  # MATCH looks for numeric 1 in this form.
    if index is None:
        other, span, values = _range(result, tables, role)
        if (other, span) != (sheet, bounds) or len(keys) != 1 or len(values) != 1:
            raise ProviderError("Use matching key and result ranges on one worksheet.")
        output = values[0]
    elif index <= len(keys):
        output = keys[index-1]
    else:
        raise ProviderError("VLOOKUP result column exceeds the selected range.")
    if target in sources or (sheet == role and target in [keys[0], output, *options.get("extra_keys", [])]):
        raise ProviderError("Lookup refers to its own destination.")
    return {"operation": "lookup", "column": target, "right": sheet, "source": sources[0],
            "key": keys[0], "result": output, "start_row": bounds[0], "end_row": bounds[1], **options}
