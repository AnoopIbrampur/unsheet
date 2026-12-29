"""Read explicit Excel controls and formula bars from local Vision observations.

Treat the sheet body as data. Column labels corroborate layout but ordinary cell
contents never become instructions. Ambiguities stay visible for human review.
"""

import re

from .providers import ProviderError, _slug
from . import lookups, pivot_evidence, macro_evidence

ACTIONS = re.compile(
    r"^(?:remove duplicates?|remove duplicate .+|drop duplicates?|filter(?: rows)?|sort(?: range| rows)?|"
    r"calculated column|calculate .+|new column|rename column|fill missing|fill blanks|group by|exclude cancelled orders|"
    r"(?:total|sum|count|average) .+ by .+|(?:trim|fill missing|select|rename|sort by|drop missing) .+)$", re.I)
FIELDS = {"action", "column", "field", "order", "operator", "condition", "value", "direction",
          "group by", "function", "new column", "new name", "formula", "alias", "expression",
          "output column", "rows", "summarize by", "values"}


def _row(lines, anchor):
    middle = anchor["y"] + anchor["h"] / 2
    return sorted((r for r in lines if abs(r["y"] + r["h"]/2 - middle)
                   < max(0.004, min(anchor["h"], r["h"]) * 0.65)), key=lambda r: r["x"])


def _index(letters):
    value = 0
    for letter in letters:
        value = value * 26 + ord(letter) - 64
    return value - 1


def _reading(heading="", subtitle="", controls=""):
    return {"heading": heading[:500], "subtitle": subtitle[:500], "controls": controls[:500]}


def _normalize_expression(expression, bar):
    # Translate lookalike letters only in A1 references, never in strings, names
    # or structured references. For a digit, require another independent reading.
    letters = str.maketrans("АВСЕНКМОРТХУ", "ABCEHKMOPTXY")
    parts = re.split(r'("[^"]*"|\[[^\]]*\])', expression)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"(?<!\w)[A-ZАВСЕНКМОРТХУ]{1,3}(?=\d+\b)",
                          lambda match: match[0].translate(letters), parts[i])
    cleaned = "".join(parts)
    if "З" in cleaned and '"' not in cleaned and "[" not in cleaned:
        proposed = cleaned.replace("З", "3")
        if any(r.get("second", "").strip().lstrip("• ").removeprefix("=") == proposed.lstrip("=") for r in bar):
            cleaned = proposed
    return cleaned


def _formula(lines, columns):
    for box in lines:
        address = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", box["text"])
        if not address or box["x"] > .13 or box["y"] > .49 or address[2] == "1":
            continue
        bar = [r for r in _row(lines, box) if r["x"] >= box["x"] + box["w"]]
        # The arrow that expands the bar sits alone at its far end. It is not part of the formula.
        if len(bar) > 1 and len(bar[-1]["text"].strip()) == 1 and bar[-1]["x"] - bar[-2]["x"] - bar[-2]["w"] > .05:
            bar.pop()
        raw = " ".join(r["text"] for r in bar)
        if "=" not in raw or not bar:
            continue
        prefix, _, expr = raw.partition("=")
        if len(prefix) > 24 or re.search(r"\d", prefix):
            continue
        original = "=" + expr.strip()
        expr = _normalize_expression(original, bar)
        position = _index(address[1])
        # Require a visible worksheet header row with the same ordered prefix.
        # Never guess a target from the address alone, especially after scrolling.
        uncertain = _reading("Check formula bar", f"Cell {address[0]} · Verify header order and destination.",
                             "Formula: " + expr)
        if (position > len(columns) or position >= 250 or len(expr) > 256 or box["confidence"] < .55 or
                any(r["confidence"] < .55 for r in bar if "=" in r["text"])):
            return uncertain
        for header in lines:
            if not box["y"] < header["y"] < box["y"] + .24:
                continue
            if _slug(header["text"]) != _slug(columns[0]):
                continue
            row = [r for r in _row(lines, header) if r["x"] >= header["x"]]
            # Filter arrows are read as single stray characters between titles.
            # Keep them only when a title is missing without them.
            known = {_slug(c) for c in columns}
            titles = [r for r in row if len(r["text"]) > 1 or _slug(r["text"]) in known]
            if len(titles) > position and len(titles) >= len(columns):
                row = titles
            if len(row) <= position or len(row) < len(columns):
                continue
            if any(_slug(cell["text"]) != _slug(name) for cell,name in zip(row,columns)):
                continue
            # Cross-check the column letter strip when neighboring letters are visible.
            strip = [r for r in lines if box["y"] + box["h"] < r["y"] < header["y"] - .003
                     and re.fullmatch("[A-Z]{1,3}", r["text"])]
            # Labels can end in a narrow I when the recognizer includes a grid
            # border. Accept that only with two corroborating neighboring labels.
            aligned = [(i, r["text"]) for i, cell in enumerate(row[:position+1]) for r in strip
                       if cell["x"] <= r["x"] + r["w"]/2 < (row[i+1]["x"] if i+1<len(row)
                                                            else cell["x"]+cell["w"])]
            matched = {i for i, name in aligned if _index(name) == i}
            if len(strip) < 2 or any(
                    _index(name) != i and not (name.endswith("I") and len(name) > 1
                    and _index(name[:-1]) == i and {i-2,i-1} <= matched) for i, name in aligned):
                continue
            target = row[position]
            name = target["text"]
            if target["confidence"] < .6 or not re.match(r"^[\w][\w .()%-]{0,79}$", name):
                continue
            if position == len(columns) and re.fullmatch(r"\d", name):
                continue  # A filter arrow beside an untitled column.
            if position < len(columns):
                name = columns[position]
            outside = re.sub(r'"[^"]*"|\[[^\]]*\]', '', expr)
            # Only the lookup key is row-relative. The other references
            # describe a table, often on another sheet and spanning many rows.
            if re.search(r"\b(?:XLOOKUP|VLOOKUP|INDEX)\s*\(", outside, re.I):
                try:
                    key_row = lookups.lookup_key_row(expr)
                except ProviderError:
                    key_row = None  # The translator will report the unsupported syntax.
                if key_row and key_row != address[2]:
                    return uncertain
            elif any(n != address[2] for n in re.findall(r"(?<!\w)[A-Za-z]{1,3}(\d+)\b", outside)):
                return uncertain
            detail = f"Excel {address[0]} · Check that this applies to all rows."
            if original != expr:
                detail += " Original recognition " + original
            return _reading("Calculated column", detail,
                            f"New column: {name}\nFormula: {expr}")
        return uncertain
    return None


def _sort_dialog(lines, columns):
    labels = {_slug(r["text"]) for r in lines}
    if not {"sort by", "sort on", "order"}.issubset(labels):
        return None
    unknown = _reading("Review sort settings", "Check sort columns, levels and direction.")
    directions = {"a to z", "z to a", "smallest to largest", "largest to smallest",
                  "ascending", "descending", "a z", "z a"}
    anchors = [r for r in lines if _slug(r["text"]) in {"sort by", "then by"}]
    if len(anchors) > 6 or [_slug(r["text"]) for r in anchors] != ["sort by"] + ["then by"]*(len(anchors)-1):
        return unknown
    # A partially read extra row or expanded order menu is ambiguous.
    visible_orders = [r for r in lines if _slug(r["text"]) in directions or
                      _slug(r["text"]).removesuffix(" c") in directions]
    if len(visible_orders) != len(anchors):
        return unknown
    levels = []
    for anchor in anchors:
        settings = [_slug(r["text"]) for r in _row(lines, anchor) if r["x"] > anchor["x"]
                    and r["confidence"] >= .6]
        # The drop-down arrow may appear as a trailing C in a direction.
        orders = [order for order in directions if order in settings or order+" c" in settings]
        names = [c for c in columns if _slug(c) in settings]
        if (anchor["confidence"] < .6 or len(names) != 1 or len(orders) != 1
                or not {"values", "cell values"}.intersection(settings)):
            return unknown
        levels.append((names[0], orders[0]))
    if len({name for name, _ in levels}) != len(levels):
        return unknown
    if len(levels) == 1:
        name, order = levels[0]
        return _reading("Sort range", "Confirm the previewed sort was applied.",
                        f"Column: {name}\nOrder: {order}")
    controls = "\n".join(f"Column {i}: {name}\nOrder {i}: {order}"
                         for i, (name, order) in enumerate(levels, 1))
    if len(controls) > 500:
        return unknown
    return _reading("Sort levels", "Confirm priority from top to bottom. Ties use the next level.", controls)


def _filter_dialog(lines, columns):
    # The dropdown also displays two inactive sort choices. Only use the
    # comparison row below Filter, with an explicitly unused second condition.
    anchors = [r for r in lines if _slug(r["text"]) == "filter"]
    operators = {"equals", "does not equal", "greater than", "less than",
                 "greater than or equal to", "less than or equal to", "contains",
                 "starts with", "ends with"}
    for anchor in anchors:
        height = anchor["h"]
        top = anchor["y"]
        left = anchor["x"]
        above = [r for r in lines if _slug(r["text"]) == "sort" and
                 abs(r["x"]-left) < 2*height and top-14*height < r["y"] < top]
        if not above:
            continue
        sort = above[-1]
        below = [r for r in lines if top < r["y"] < top + 16*height
                 and left - height <= r["x"] < left + 34*height]
        labels = {_slug(r["text"]) for r in below}
        if "and" not in labels or "or" not in labels:
            continue
        unknown = _reading("Review filter settings", "Confirm the column, comparison and value.")
        matches = [r for r in below if _slug(r["text"]) in operators]
        if len(matches) != 1 or "choose one" not in labels:
            return unknown
        operator = matches[0]
        values = [r for r in _row(below, operator) if r["x"] > operator["x"]+operator["w"]]
        if len(values) != 1 or min(values[0]["confidence"], operator["confidence"]) < .6:
            return unknown
        value = values[0]
        headers = [name for name in columns for r in lines
                   if _slug(name) == _slug(r["text"]) and r["confidence"] >= .6
                   and sort["y"]-5*height < r["y"] < sort["y"]
                   and left < r["x"] < value["x"] + value["w"]
                   and len({_slug(item["text"]) for item in _row(lines, r)}
                           & {_slug(c) for c in columns}) == 1]
        if len(headers) > 1 or any(c in value["text"] for c in "*?~"):
            return unknown
        condition = f"Operator: {operator['text']}\nValue: {value['text']}"
        if not headers:
            return _reading("Check filter column", "The dropdown title is unclear.", condition)
        return _reading("Filter rows", "Verify the selected condition and its value.",
                        f"Column: {headers[0]}\n{condition}")
    return None


def consistent(original, closer, lines):
    """A retry may fill a gap but must preserve already visible values."""
    if original["heading"] == "Check formula bar":
        location = original["subtitle"].split(" ·")[0].removeprefix("Cell ")
        return (closer["subtitle"].startswith("Excel " + location + " ·")
                and closer["controls"].split("\n")[-1] == original["controls"])
    fields = [field.partition(": ")[2] for field in closer["controls"].splitlines()]
    if len(fields) != 3:
        return False
    column, operator, value = fields
    return (any(r["text"].strip() == column for r in lines)
            and original["controls"] == f"Operator: {operator}\nValue: {value}")


def extract(lines, columns, *, retry_macro=None):
    lines = sorted((dict(item, text=item["text"].strip()) for item in lines if item["text"].strip()),
                   key=lambda r: (r["y"],r["x"]))
    if not lines:
        return _reading()
    dialog = (macro_evidence.extract(lines, columns, retry_macro) or pivot_evidence.extract(lines, columns)
              or _filter_dialog(lines, columns) or _sort_dialog(lines, columns))
    if dialog:
        return dialog
    formula = _formula(lines, columns)
    if formula:
        return formula
    # Preserve partial lookup evidence when the name box is outside a crop.
    for line in lines:
        if line["y"] < .4 and re.search(r"=\s*(?:_xlfn\.)?(?:XLOOKUP|VLOOKUP|INDEX)\s*\(", line["text"], re.I):
            if any(_slug(field["text"]) == "fx" for field in _row(lines, line)):
                return _reading("Check formula bar", "Show the cell address, worksheet headers and full lookup.",
                                "Formula: =" + line["text"].partition("=")[2])
    # Limit caption matching to the area above a recognized table. A cell
    # containing "Filter" and notes below it are data, even on sparse rows.
    if len(columns) >= 2:
        first, second = map(_slug, columns[:2])
        for header in lines:
            if _slug(header["text"]) == first and any(
                    r["x"] > header["x"] and _slug(r["text"]) == second for r in _row(lines, header)):
                lines = [r for r in lines if r["y"] < header["y"] - header["h"] / 2]
                break
    # Screen tutorials and labeled controls. Ignore ordinary toolbar captions
    # surrounded by other controls, and headings below the spreadsheet header.
    for title in lines:
        if not ACTIONS.fullmatch(title["text"]) or title["confidence"] < .55:
            continue
        # A docked inspector can share a baseline with unrelated grid cells.
        # Require a clear gutter, a prominent heading and aligned labels.
        neighbors = [r for r in _row(lines, title) if r is not title]
        if neighbors and (title["x"] < .45 or title["h"] < .028
                          or any(r["x"] + r["w"] > title["x"] - .12 for r in neighbors)):
            continue
        below = [r for r in lines if r["y"] > title["y"] + title["h"]*.7
                 and abs(r["x"]-title["x"]) < .085 and r["confidence"] >= .55]
        fields = []
        for item in below:
            label, sep, value = item["text"].partition(":")
            if sep and _slug(label) in FIELDS and value.strip():
                fields.append(item["text"])
        if neighbors:
            if (not fields or len(below) != len(fields)
                    or any(abs(r["x"]-title["x"]) > .025 or r["y"]-title["y"] > .45 for r in below)):
                continue
        if fields:
            return _reading(title["text"], "", "\n".join(fields))
        if title["y"] < .32 and title["h"] >= .045 and below:
            return _reading(title["text"], below[0]["text"])
    return _reading()


def visible_labels(lines, table, target):
    """Corroborate an appended text result using a row number and leading ID.

    OCR can join adjacent cells. Accept only complete ID tokens and isolated
    left-aligned labels under the destination header. Never infer a step here.
    """
    headers = [r for r in lines if r["text"].strip() == target and r["confidence"] >= .8]
    if len(headers) != 1:
        return {}
    header = headers[0]
    strip = _row(lines, header)
    if [r["text"].strip() for r in strip][-len(table["columns"])-1:] != table["columns"] + [target]:
        return {}
    first = strip[-len(table["columns"])-1]
    matches = {}
    for anchor in lines:
        text = anchor["text"].strip()
        if (anchor["x"] >= first["x"] or anchor["y"] <= header["y"]
                or anchor["confidence"] < .8 or not re.fullmatch(r"[1-9][0-9]{0,6}", text)):
            continue
        index = int(text) - 2
        if not 0 <= index < len(table["rows"]):
            continue
        key = table["rows"][index][0]
        if key is None or not re.fullmatch(r"[\w-]+", str(key)):
            continue
        cells = [r for r in _row(lines, anchor) if r["x"] >= first["x"] - .005 and r["confidence"] >= .8]
        if len(cells) < 2 or cells[0]["text"].strip().split(" ")[0] != str(key):
            continue
        labels = [r["text"].strip() for r in cells[1:] if abs(r["x"] - header["x"]) < .006]
        if len(labels) == 1:
            matches[index] = labels[0]
    return matches
