"""Recognize visible VBA as text. Translate only complete, allowlisted table actions.

Nothing here opens Excel, reads a VBA project or executes a macro. The proposed
steps describe a table result, not a replay of worksheet or application state.
"""

import re

from .providers import ProviderError

_FLAGS = re.IGNORECASE | re.ASCII
_START = re.compile(r"(?:Public\s+|Private\s+)?Sub\s+[A-Za-z][A-Za-z0-9_]*\s*\(\s*\)", _FLAGS)
_END = re.compile(r"End\s+Sub", _FLAGS)
_RANGE = re.compile(
    r'(?:ActiveSheet\s*\.\s*)?Range\s*\(\s*"\$?A\$?1'
    r'(?::\$?([A-Z]{1,3})\$?([1-9][0-9]{0,6})"\s*\)|"\s*\)\s*\.\s*CurrentRegion)'
    r'\s*\.\s*(.+)', _FLAGS)
_FILTER = re.compile(
    r'AutoFilter\s+Field\s*:\s*=\s*([1-9][0-9]{0,2})\s*,\s*Criteria1\s*:\s*=\s*'
    r'(?:"([^"\n]{1,100})"|(-?\d+(?:\.\d+)?))', _FLAGS)
_DEDUP = re.compile(
    r'RemoveDuplicates\s+Columns\s*:\s*=\s*(?:Array\s*\(\s*'
    r'([1-9]\d{0,2}(?:\s*,\s*[1-9]\d{0,2})*)\s*\)|([1-9]\d{0,2}))'
    r'\s*,\s*Header\s*:\s*=\s*xlYes', _FLAGS)
_SORT = re.compile(
    r'Sort\s+Key1\s*:\s*=\s*Range\s*\(\s*"\$?([A-Z]{1,3})\$?[12]"\s*\)'
    r'\s*,\s*Order1\s*:\s*=\s*xl(Ascending|Descending)\s*,\s*Header\s*:\s*=\s*xlYes', _FLAGS)
_ERROR = "Show the entire macro with supported table actions only, or describe the steps manually."


def _number(letters):
    value = 0
    for letter in letters.upper():
        value = value * 26 + ord(letter) - 64
    return value


def _condition(raw):
    match = re.fullmatch(r"(>=|<=|<>|>|<|=)?([^=<>*?~]+)", raw)
    if not match or match[2] != match[2].strip():
        raise ProviderError("Check the exact filter value. Wildcards and blank filters need manual review.")
    operator = {None: "equals", "=": "equals", "<>": "not_equals", ">": "greater_than",
                "<": "less_than", ">=": "greater_than_or_equal", "<=": "less_than_or_equal"}[match[1]]
    value = match[2]
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value):
        value = float(value) if "." in value else int(value)
    elif operator not in {"equals", "not_equals"} or re.match(r"[-+.]?\d", value):
        raise ProviderError("Check the filter value and its data type.")
    return operator, value


def macro_steps(controls, columns, row_count=None):
    """Return an atomic sequence or reject the whole procedure, including unknown lines."""
    if not isinstance(controls, str) or len(controls) > 500:
        raise ProviderError(_ERROR)
    lines = [s.strip() for s in controls.splitlines() if s.strip()]
    if len(lines) < 3 or not _START.fullmatch(lines[0]) or not _END.fullmatch(lines[-1]):
        raise ProviderError(_ERROR)

    def column(index):
        if not 1 <= index <= len(columns):
            raise ProviderError("The macro references a column outside the source table.")
        return columns[index-1]

    steps, filters = [], set()
    continuation = ""
    for line in lines[1:-1]:
        if line.startswith("'") and not continuation:
            continue
        line = continuation + line
        if line.endswith(" _"):
            continuation = line[:-1]
            continue
        continuation = ""
        scope = _RANGE.fullmatch(line)
        if not scope:
            raise ProviderError(_ERROR)
        if scope[1] and (_number(scope[1]) != len(columns) or int(scope[2]) < 2
                         or (row_count is not None and int(scope[2]) != row_count + 1)):
            raise ProviderError("Check that the recorded range covers the full table including the header.")
        action = scope[3]
        if match := _FILTER.fullmatch(action):
            name = column(int(match[1]))
            if name in filters:
                raise ProviderError("A later filter may replace an earlier one. Confirm the final criteria.")
            filters.add(name)
            operator, value = _condition(match[2] or match[3])
            steps.append({"operation": "filter", "column": name, "operator": operator, "value": value})
        elif match := _SORT.fullmatch(action):
            steps.append({"operation": "sort", "columns": [column(_number(match[1]))],
                          "descending": match[2].lower() == "descending"})
        elif match := _DEDUP.fullmatch(action):
            keys = [column(int(key)) for key in (match[1] or match[2]).split(",")]
            if len(keys) != len(set(keys)) or filters:
                raise ProviderError("Check the duplicate keys and whether filtered-out rows were included.")
            steps.append({"operation": "drop_duplicates", "columns": keys})
        else:
            raise ProviderError(_ERROR)
    if continuation or not steps:
        raise ProviderError(_ERROR)
    return steps


def _rows(lines):
    rows = []
    for item in sorted(lines, key=lambda i: i["y"] + i["h"]/2):
        if rows:
            first = rows[-1][0]
            delta = item["y"] + item["h"]/2 - first["y"] - first["h"]/2
            if delta <= min(item["h"], first["h"]) * .52:
                rows[-1].append(item)
                continue
        rows.append([item])
    for row in rows:
        row.sort(key=lambda i: i["x"])
    return rows


def extract(lines, columns):
    """Require the editor title above a complete procedure. A Run dialog is opaque."""
    words = [line["text"].strip().casefold() for line in lines]
    editor = next((line for line, word in zip(lines, words)
                   if line["y"] < .32 and line["confidence"] >= .65
                   and re.match(r"^(?:microsoft )?visual basic (?:for applications|editor)\b", word)), None)
    review = {"heading": "Review macro", "subtitle": "A macro name cannot establish what it does. "
              "Show its full procedure or enter the steps manually. No VBA was run.", "controls": ""}
    if not editor:
        if ("run" in words and any(w.rstrip(":") == "macro name" for w in words)
                and any(w in {"macros", "macro", "step into", "edit"} for w in words)):
            return review
        return None
    below = [r for r in lines if r["y"] > editor["y"] + editor["h"] * .5]
    rows = _rows(below)
    # A worksheet containing a pasted snippet is not an editor.
    if len(columns) >= 2 and any({c.casefold() for c in columns[:2]} <=
                                 {r["text"].strip().casefold() for r in row} for row in rows):
        return None
    text = [" ".join(r["text"].strip() for r in row) for row in rows]
    starts = [i for i, s in enumerate(text) if _START.fullmatch(s)]
    ends = [i for i, s in enumerate(text) if _END.fullmatch(s)]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        return review
    selected = rows[starts[0]:ends[0]+1]
    controls = "\n".join(text[starts[0]:ends[0]+1])
    if len(controls) > 500 or any(item["confidence"] < .65 for row in selected for item in row):
        return review
    if any(b[0]["y"] - a[0]["y"] > 4 * max(a[0]["h"], b[0]["h"])
           for a, b in zip(selected, selected[1:])):
        return review
    # A single quote starts a comment in VBA. Repair this OCR substitution
    # only when a second, unambiguous statement uses the very same region.
    corrected = re.sub(r'“([^“”"\n]+)”', r'"\1"', controls)
    if re.search(r'^Range\("A1"\)\.CurrentRegion\.', corrected, _FLAGS | re.M):
        # Both quote shapes occur in OCR. Never infer a digit from a
        # malformed address. A damaged closing mark also needs a separate
        # crop showing the address and both delimiters on this same line.
        prefix = re.compile(r"""^Range\(['"]A1['"]\)\.CurrentRegion\.""", _FLAGS)
        repaired = []
        for line, row in zip(corrected.splitlines(), selected):
            if prefix.match(line):
                line = prefix.sub('Range("A1").CurrentRegion.', line)
            elif line.startswith("Range('A1l).CurrentRegion.") and prefix.match(row[0].get("second") or ""):
                line = line.replace("Range('A1l)", 'Range("A1")', 1)
            repaired.append(line)
        corrected = "\n".join(repaired)
    note = " Check the corrected quotation marks." if corrected != controls else ""
    try:
        macro_steps(corrected, columns)
    except ProviderError as exc:
        return {**review, "subtitle": f"{exc} No VBA was run."}
    return {"heading": "Macro", "controls": corrected,
            "subtitle": "No VBA was run. Verify the whole table, header order, visible rows and text case." + note}
