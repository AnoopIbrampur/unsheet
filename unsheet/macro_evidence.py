"""Recognize visible VBA as text. Translate only complete, allowlisted table actions.

Nothing here opens Excel, reads a VBA project or executes a macro. The proposed
steps describe a table result, not a replay of worksheet or application state.
"""

import re

from .engine import WorkflowError
from .formulas import _tokens, formula_step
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


MAX_CONTROLS = 3000
_NAME = r"[A-Za-z][A-Za-z0-9_]{0,63}"
_REF = (r'(?:ActiveSheet\s*\.\s*)?Range\s*\(\s*"\$?[A-Z]{1,3}\$?[1-9]\d{0,6}'
        r'(?::\$?[A-Z]{1,3}\$?[1-9]\d{0,6})?"\s*\)(?:\s*\.\s*CurrentRegion)?')
_DECLARE = re.compile(rf"Dim\s+({_NAME})\s+As\s+(?:Excel\.)?Range", _FLAGS)
_BIND = re.compile(rf"Set\s+({_NAME})\s*=\s*({_REF})", _FLAGS)
_WITH = re.compile(rf"With\s+({_NAME}|{_REF})", _FLAGS)
_ALIAS = re.compile(rf"({_NAME})\s*\.\s*(.+)", _FLAGS)
_WRITE = re.compile(
    r'(?:ActiveSheet\s*\.\s*)?Range\s*\(\s*"\$?([A-Z]{1,3})\$?([12])'
    r'(?::\$?([A-Z]{1,3})\$?([1-9]\d{0,6}))?"\s*\)\s*\.\s*(.+)', _FLAGS)
_HEADER = re.compile(r'Value2?\s*=\s*"([A-Za-z_][\w .()%_-]{0,79})"', _FLAGS)
_FORMULA = re.compile(r'Formula(R1C1)?\s*=\s*"(=(?:[^"]|""){1,256})"', _FLAGS)
_RC = re.compile(r"(?<!\w)RC(?:\[([+-]?\d{1,3})\]|([1-9]\d{0,2}))(?!\w)", _FLAGS)
_FILL_ERROR = "Use a named, appended column and fill its entire data range from row 2."


def _statements(lines):
    """Expand local range names and one-level With blocks to literal range calls."""
    aliases = {}
    assigned_region = False
    block = None
    used = False
    continuation = ""
    in_loop = False
    for raw in lines:
        if raw.startswith("'") and not continuation:
            continue
        if raw.endswith(" _"):
            if raw.count('"') % 2:
                raise ProviderError(_ERROR)
            continuation += raw[:-1]
            continue
        line = continuation + raw
        continuation = ""
        # Keep the entire body for strict validation. A declaration or
        # range assignment inside a loop must not disappear into alias state.
        if in_loop:
            yield line
            if re.match(r"Next\b", line, _FLAGS):
                in_loop = False
            continue
        if _FOR.fullmatch(line):
            if block:
                raise ProviderError(_LOOP_ERROR)
            in_loop = True
            yield line
            continue
        if re.fullmatch(r"End\s+With", line, _FLAGS):
            if not block or not used:
                raise ProviderError(_ERROR)
            block = None
            continue
        if assigned_region and re.search(r"\.\s*Value2?\s*=", line, _FLAGS):
            raise ProviderError("Bind the table range after adding formula columns.")
        if block:
            if not line.startswith("."):
                raise ProviderError(_ERROR)
            used = True
            yield block + line
        elif match := _DECLARE.fullmatch(line):
            key = match[1].lower()
            if key in aliases or key in {"range", "activesheet"}:
                raise ProviderError(_ERROR)
            aliases[key] = None
        elif match := _BIND.fullmatch(line):
            key = match[1].lower()
            if aliases.get(key) or key in {"range", "activesheet"}:
                raise ProviderError(_ERROR)
            aliases[key] = match[2]
            if re.search(r"CurrentRegion$", match[2], _FLAGS):
                assigned_region = True
        elif match := _WITH.fullmatch(line):
            if match[1].lower() == "activesheet" or re.fullmatch(_REF, match[1], _FLAGS):
                block = match[1]
            else:
                block = aliases.get(match[1].lower())
            if not block:
                raise ProviderError(_ERROR)
            used = False
        elif (match := _ALIAS.fullmatch(line)) and match[1].lower() in aliases:
            scope = aliases[match[1].lower()]
            if not scope:
                raise ProviderError(_ERROR)
            yield scope + "." + match[2]
        else:
            yield line
    if block or continuation:
        raise ProviderError(_ERROR)


def _formula_step(match, target, columns):
    raw = match[2].replace('""', '"')
    if match[1]:
        def relative(ref):
            index = len(columns) + 1 + int(ref[1]) if ref[1] else int(ref[2])
            if not 1 <= index <= len(columns):
                raise ProviderError(_FILL_ERROR)
            return _letters(index) + "2"

        # Never reinterpret quoted strings or accept A1 references under FormulaR1C1.
        parts = re.split(r'("(?:[^"]|"")*")', raw)
        for i in range(0, len(parts), 2):
            if re.search(r"(?<!\w)[A-Za-z]{1,3}\d+\b", _RC.sub("", parts[i])):
                raise ProviderError(_FILL_ERROR)
            parts[i] = _RC.sub(relative, parts[i])
        raw = "".join(parts)
    for kind, text in _tokens(raw):
        if kind == "cell" and re.search(r"\d+$", text)[0] != "2":
            raise ProviderError(_FILL_ERROR)
        if kind in {"table", "block"} or (kind == "name" and text.upper() not in
                {"IF", "TRUE", "FALSE", "SUM", "AVERAGE", "ROUND", "ABS", "MIN", "MAX"}):
            raise ProviderError(_FILL_ERROR)
    try:
        return formula_step(target, raw, columns)
    except WorkflowError as exc:
        raise ProviderError(_FILL_ERROR) from exc


_LONG = re.compile(rf"Dim\s+({_NAME})\s+As\s+Long", _FLAGS)
_LAST = re.compile(rf'({_NAME})\s*=\s*Cells\s*\(\s*Rows\.Count\s*,\s*([1-9]\d{{0,2}}|"[A-Z]{{1,3}}")\s*\)'
                   r'\s*\.End\s*\(\s*xlUp\s*\)\s*\.Row', _FLAGS)
_DYNAMIC = re.compile(rf'Range\s*\(\s*"([A-Z]{{1,3}})2:\1"\s*&\s*({_NAME})\s*\)\s*\.\s*(.+)', _FLAGS)
_CELLS_HEADER = re.compile(r'Cells\s*\(\s*1\s*,\s*([1-9]\d{0,2})\s*\)\s*\.\s*(Value2?\s*=.+)', _FLAGS)
_FOR = re.compile(rf"For\s+({_NAME})\s*=\s*2\s+To\s+([1-9]\d{{0,6}}|{_NAME})", _FLAGS)
_CELL = re.compile(rf'Cells\s*\(\s*({_NAME})\s*,\s*([1-9]\d{{0,2}})\s*\)\s*\.Value2?\b', _FLAGS)
_LOOP_ERROR = "Show a full row loop from row 2 with one calculation or two matching If/Else assignments to a new column."


def _letters(index):
    letters = ""
    while index:
        index, digit = divmod(index - 1, 26)
        letters = chr(65 + digit) + letters
    return letters


def _branch(lines, counter, condition):
    """Require both arms to assign literal results to the same destination."""
    source = _CELL.match(condition)
    if not source or source[1].lower() != counter:
        raise ProviderError(_LOOP_ERROR)
    test = re.fullmatch(r'\s*(>=|<=|<>|=|>|<)\s*(-?\d+(?:\.\d+)?)\s+Then', condition[source.end():], _FLAGS)
    if not test:
        raise ProviderError(_LOOP_ERROR)
    yes, otherwise, no, close = (next(lines, "") for _ in range(4))
    if otherwise.lower() != "else" or not re.fullmatch(r"End\s+If", close, _FLAGS):
        raise ProviderError(_LOOP_ERROR)
    destinations, values = [], []
    for arm in (yes, no):
        target, _, value = arm.partition("=")
        dest = _CELL.fullmatch(target.strip())
        if (not dest or dest[1].lower() != counter or int(dest[2]) <= int(source[2])
                or not re.fullmatch(r'-?\d+(?:\.\d+)?|"[A-Za-z0-9 _.-]{1,80}"', value.strip())):
            raise ProviderError(_LOOP_ERROR)
        destinations.append(dest[2])
        values.append(value.strip().replace('"', '""'))
    if destinations[0] != destinations[1]:
        raise ProviderError(_LOOP_ERROR)
    cell = _letters(int(source[2])) + "2"
    return _letters(int(destinations[0])), f"IF({cell}{test[1]}{test[2]},{values[0]},{values[1]})"


def _row_loops(statements, columns, table, row_count):
    """Lower a narrow row-local loop to a fill. Never execute VBA or iterate its bounds."""
    declared, limits = set(), {}
    # During OCR only the column schema is known. The final pass binds
    # dynamic bounds to the current table and verifies the anchor.
    bottom = row_count + 1 if row_count is not None else 2
    lines = iter(statements)
    for line in lines:
        if match := _LONG.fullmatch(line):
            name = match[1].lower()
            if name in declared or name in {"cells", "range", "rows", "activesheet"}:
                raise ProviderError(_LOOP_ERROR)
            declared.add(name)
            continue
        if match := _LAST.fullmatch(line):
            name = match[1].lower()
            index = (int(match[2]) if match[2].isdigit() else _number(match[2][1:-1])) - 1
            if name not in declared or name in limits or index >= len(columns):
                raise ProviderError(_LOOP_ERROR)
            if table is not None and (not table["rows"] or table["rows"][-1][index] in (None, "")):
                raise ProviderError("The last-row anchor is blank. Verify the loop covers every input row.")
            limits[name] = index
            continue
        if match := _DYNAMIC.fullmatch(line):
            if match[2].lower() not in limits:
                raise ProviderError(_FILL_ERROR)
            yield f'Range("{match[1]}2:{match[1]}{bottom}").{match[3]}'
            continue
        if match := _CELLS_HEADER.fullmatch(line):
            yield f'Range("{_letters(int(match[1]))}1").{match[2]}'
            continue
        match = _FOR.fullmatch(line)
        if not match:
            yield line
            continue
        counter, bound = match[1].lower(), match[2].lower()
        if counter not in declared or counter in limits:
            raise ProviderError(_LOOP_ERROR)
        if bound in limits:
            bound = str(bottom)
        if not bound.isdigit() or not 2 <= int(bound) <= 1048576:
            raise ProviderError(_LOOP_ERROR)
        body = next(lines, "")
        if branch := re.fullmatch(r"If\s+(.+)", body, _FLAGS):
            column, formula = _branch(lines, counter, branch[1])
            if not re.fullmatch(r"Next\s+" + counter, next(lines, ""), _FLAGS):
                raise ProviderError(_LOOP_ERROR)
            yield f'Range("{column}2:{column}{bound}").Formula = "={formula}"'
            continue
        end = next(lines, "")
        target, sep, expression = body.partition("=")
        dest = _CELL.fullmatch(target.strip())
        if (not sep or not dest or dest[1].lower() != counter
                or not re.fullmatch(r"Next\s+" + counter, end, _FLAGS)):
            raise ProviderError(_LOOP_ERROR)
        # Alternating terms and arithmetic operators only. Do not accept
        # references to a previous row, an accumulator, or a function call.
        parts = re.split(r"([+*/-])", expression)
        if len(parts) > 31:
            raise ProviderError(_LOOP_ERROR)
        for i in range(0, len(parts), 2):
            token = parts[i].strip()
            ref = _CELL.fullmatch(token)
            if ref and ref[1].lower() == counter and int(ref[2]) < int(dest[2]):
                parts[i] = _letters(int(ref[2])) + "2"
            elif not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.\d+)?", token):
                raise ProviderError(_LOOP_ERROR)
        column = _letters(int(dest[2]))
        formula = "".join(parts)
        yield f'Range("{column}2:{column}{bound}").Formula = "={formula}"'


def macro_steps(controls, columns, row_count=None, *, table=None):
    """Return an atomic sequence or reject the whole procedure, including unknown lines."""
    if not isinstance(controls, str) or len(controls) > MAX_CONTROLS:
        raise ProviderError(_ERROR)
    lines = [s.strip() for s in controls.splitlines() if s.strip()]
    if any(len(line) > 500 for line in lines):
        raise ProviderError(_ERROR)
    columns = list(columns)
    if len(lines) < 3 or not _START.fullmatch(lines[0]) or not _END.fullmatch(lines[-1]):
        raise ProviderError(_ERROR)

    def column(index):
        if not 1 <= index <= len(columns):
            raise ProviderError("The macro references a column outside the source table.")
        return columns[index-1]

    steps, filters = [], set()
    header = seed = None
    if table is not None:
        row_count = len(table["rows"])
    for line in _row_loops(_statements(lines[1:-1]), columns.copy(), table, row_count):
        write = _WRITE.fullmatch(line)
        if write and not _RANGE.fullmatch(line):
            # Only append formula columns before filtering or changing row counts.
            if filters or any(s["operation"] == "drop_duplicates" for s in steps):
                raise ProviderError(_FILL_ERROR)
            position = _number(write[1])
            if position != len(columns) + 1 or position > 250:
                raise ProviderError(_FILL_ERROR)
            if write[2] == "1":
                label = _HEADER.fullmatch(write[5])
                if (header or write[3] or not label or label[1] != label[1].strip()
                        or label[1].casefold() in {c.casefold() for c in columns}):
                    raise ProviderError(_FILL_ERROR)
                header = label[1]
                continue
            if not header:
                raise ProviderError(_FILL_ERROR)
            assignment = _FORMULA.fullmatch(write[5])
            if not write[3]:
                if not assignment or seed:
                    raise ProviderError(_FILL_ERROR)
                seed = assignment
                continue
            if (_number(write[3]) != position or int(write[4]) < 2
                    or (row_count is not None and int(write[4]) != row_count + 1)):
                raise ProviderError(_FILL_ERROR)
            if seed:
                if write[5].casefold() != "filldown":
                    raise ProviderError(_FILL_ERROR)
                assignment = seed
            if not assignment:
                raise ProviderError(_FILL_ERROR)
            steps.append(_formula_step(assignment, header, columns))
            columns.append(header)
            header = seed = None
            continue
        if header:
            raise ProviderError(_FILL_ERROR)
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
    if header or not steps:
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


def _same_procedure(first, second):
    def normalize(text):
        parts = re.split(r'("[^"\n]*")', text)
        return "".join(p if i % 2 else re.sub(r"[ \t]+", "", p) for i, p in enumerate(parts))
    first = re.sub(r"""(\bRange\s*\(\s*)'(?=\$?[A-Z]{1,3}\$?\d+"\s*\))""", r'\1"', first, flags=_FLAGS)
    return normalize(first) == normalize(second)


def extract(lines, columns, retry=None):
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
    if len(starts) > 1 or len(ends) > 1 or (starts and ends and starts[0] >= ends[0]):
        return review
    first, stop = starts[0] if starts else 0, ends[0]+1 if ends else len(rows)
    selected = rows[first:stop]
    controls = "\n".join(text[first:stop])
    partial = not (starts and ends)
    if partial and len(selected) < 3:
        return review
    if len(controls) > MAX_CONTROLS or any(item["confidence"] < .65 for row in selected for item in row):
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
    # In this named argument position only, the identifier is fixed by VBA.
    # Never rewrite a literal, a cell address or a user-supplied variable.
    pattern = r'(\.\s*AutoFilter\s+Field\s*:=\s*\d+\s*,\s*)Criterial(?=\s*:=)'
    corrected, repairs = re.subn(pattern, r'\1Criteria1', corrected, flags=_FLAGS)
    if repairs:
        note += " Verify Criteria1, initially read as Criterial."
    if partial:
        if retry and re.search(r"\bRange\s*\(\s*'", corrected, _FLAGS):
            other = retry()
            if other.get("heading") == "Macro fragment" and _same_procedure(corrected, other["controls"]):
                return dict(other, subtitle=other["subtitle"] + " Check enlarged range quotes.")
        return {"heading": "Macro fragment", "controls": corrected,
                "subtitle": "Incomplete editor view. Include overlapping lines through End Sub." + note}
    if re.search(r"\.\s*Formula|^For\s+", corrected, _FLAGS | re.M):
        note += " Fixed fill ranges become rules for every row. Verify the formulas."
    try:
        macro_steps(corrected, columns)
    except ProviderError as exc:
        # Accept a damaged opening range quote only with a second complete
        # procedure. Require every statement, range and literal to agree.
        if retry and re.search(r"\bRange\s*\(\s*'", corrected, _FLAGS):
            other = retry()
            if other.get("heading") == "Macro" and _same_procedure(corrected, other["controls"]):
                return dict(other, subtitle=other["subtitle"] + " Check the enlarged range quotation marks.")
        return {**review, "subtitle": f"{exc} No VBA was run."}
    return {"heading": "Macro", "controls": corrected,
            "subtitle": "No VBA was run. Verify the whole table, header order, visible rows and text case." + note}


def _binding_key(line):
    # Normalize only literal Set ... = Range(...) bindings for alignment.
    # A damaged quote cannot enter the procedure without an intact copy.
    candidate = re.sub(r"""(\bRange\s*\(\s*)'(?=\$?[A-Z]{1,3}\$?\d+")""", r'\1"', line, flags=_FLAGS)
    match = _BIND.fullmatch(candidate)
    return (match[1], re.sub(r"\s+", "", match[2])) if match else line


def _join(left, right):
    """Require a unique, informative suffix/prefix in both visible windows."""
    if left == right:
        return left
    matches = []
    a, b = [[_binding_key(line) for line in seq] for seq in (left, right)]
    for n in range(2, min(len(left), len(right)) + 1):
        shared = right[:n]
        if a[-n:] != b[:n]:
            continue
        if len({s for s in shared if not s.startswith("'")}) < 2:
            continue
        if not any("=" in s and not s.startswith("'") for s in shared):
            continue
        if any(sum(seq[i:i+n] == b[:n] for i in range(len(seq)-n+1)) != 1 for seq in (a, b)):
            return None
        matches.append(n)
    if len(matches) != 1:
        return None
    n = matches[0]
    overlap = [y if _BIND.fullmatch(y) else x for x, y in zip(left[-n:], right[:n])]
    return left[:-n] + overlap + right[n:]


def stitched(readings):
    """Map the final frame of each complete adjacent scroll to its start and procedure."""
    result = {}
    first, merged, last = None, [], None
    for i, item in enumerate(readings):
        if item["heading"] != "Macro fragment":
            first = None
            continue
        lines = [s.strip() for s in item["controls"].splitlines() if s.strip()]
        if not lines or len(lines) > 100:
            first = None
            continue
        if first is None:
            if not _START.fullmatch(lines[0]) or _END.fullmatch(lines[-1]):
                continue
            first, merged = i, lines
        elif item["time"] - readings[i-1]["time"] > 10:
            first = None
            continue
        elif lines != last:
            merged = _join(merged, lines)
            if not merged or len(merged) > 150:
                first = None
                continue
        last = lines
        if _END.fullmatch(merged[-1]):
            text = "\n".join(merged)
            if first < i and len(text) <= MAX_CONTROLS:
                result[i] = (first, dict(item, heading="Macro", controls=text,
                    subtitle=f"Joined {i-first+1} overlapping editor views. Check every statement and fill range. "
                             "Check OCR punctuation against the original views. No VBA ran."))
            first = None
    return result
