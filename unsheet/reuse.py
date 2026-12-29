"""Carry a rule learned from one worksheet over to the next one.

A recording proves less than a workflow needs. A filter that hid 97 and kept 112
could have used any cutoff between them. A lookup range ending on the last recorded
row says nothing about a longer file. Keep what was observed separate from what is
applied elsewhere, and ask when a new row depends on the part nobody saw.
"""

from .engine import RELATIONS, WorkflowError, _is_number, execute

HIGH = ("greater_than_or_equal", "greater_than")
_EXCEL = {"filter", "sort", "drop_duplicates", "calculate"}


def excel(workflow):
    """Execute recorded actions the way Excel does, including case and blank cells."""
    return {**workflow, "steps": [
        {"semantics": "excel", **step} if step["operation"] in _EXCEL else step for step in workflow["steps"]]}


def extend(workflow, tables):
    """Let a lookup that covered its whole worksheet cover the whole next worksheet."""
    steps, notes = [], []
    for step in workflow["steps"]:
        if step["operation"] == "lookup" and "end_row" in step:
            last = len(tables[step["right"]]["rows"]) + 1
            if step.get("start_row", 2) <= 2 and step["end_row"] >= last:
                step = {k: v for k, v in step.items() if k != "end_row"}
            else:
                notes.append(f"The recorded lookup stopped at row {step['end_row']} of {last}. "
                             "That range stays fixed on new files.")
        steps.append(step)
    return {**workflow, "steps": steps}, notes


def _before(workflow, tables, index):
    if not index:
        return tables[workflow["inputs"][0]["id"]]
    return execute(excel({**workflow, "steps": workflow["steps"][:index]}), tables)["output"]


def _values(table, column):
    index = table["columns"].index(column)
    return [row[index] for row in table["rows"] if _is_number(row[index])]


def gaps(workflow, tables, start=0):
    """Return the unseen interval behind each numeric cutoff inferred from row changes.

    Steps before start were read from visible controls and need no question.
    """
    found = []
    for index, step in enumerate(workflow["steps"]):
        if index < start or step["operation"] != "filter" or step["operator"] not in RELATIONS:
            continue
        if not _is_number(step["value"]):
            continue
        keep = RELATIONS[step["operator"]]
        values = _values(_before(workflow, tables, index), step["column"])
        kept = [v for v in values if keep(v, step["value"])]
        hidden = [v for v in values if not keep(v, step["value"])]
        if not kept or not hidden:
            continue
        high = step["operator"] in HIGH
        found.append(dict(step=index, column=step["column"], keeps="high" if high else "low",
                          hidden=max(hidden) if high else min(hidden), kept=min(kept) if high else max(kept)))
    return found


def fits(gap, operator, value):
    """Would this cutoff have shown and hidden the same rows as the recording?"""
    if operator not in RELATIONS or not _is_number(value) or (operator in HIGH) != (gap["keeps"] == "high"):
        return False
    keep = RELATIONS[operator]
    return keep(gap["kept"], value) and not keep(gap["hidden"], value)


def suggestions(gap):
    """Round cutoffs consistent with the recording. Offer them, never assume one."""
    low, high = sorted((gap["hidden"], gap["kept"]))
    inclusive, strict = ("greater_than_or_equal", "greater_than") if gap["keeps"] == "high" else ("less_than_or_equal", "less_than")
    found = []
    if low <= 0 <= high:
        found = [(strict, 0), (inclusive, 0)]
    unit = 10 ** 9
    while unit >= 1 and len(found) < 3:
        for size in (unit, unit / 2, unit / 4) if unit > 1 else (1,):
            if size != int(size):
                continue
            size = int(size)
            value = -(-low // size) * size
            while value <= high and len(found) < 3:
                for operator in (inclusive, strict):
                    if fits(gap, operator, value) and all(v != value for _, v in found):
                        found.append((operator, int(value)))
                        break
                value += size
        unit //= 10
    return [dict(operator=o, value=v) for o, v in found if fits(gap, o, v)][:3]


def settle(workflow, found, index, operator, value):
    """Replace one guessed cutoff with the person's answer."""
    gap = next((g for g in found if g["step"] == index), None)
    if gap is None:
        raise WorkflowError("This cutoff is already confirmed.")
    if not fits(gap, operator, value):
        side = "kept" if gap["keeps"] == "high" else "hid"
        raise WorkflowError(f"That cutoff doesn't match the recording. It {side} {max(gap['kept'], gap['hidden']):g} "
                            f"and {'hid' if side == 'kept' else 'kept'} {min(gap['kept'], gap['hidden']):g}.")
    steps = [dict(step, operator=operator, value=value) if i == index else step for i, step in enumerate(workflow["steps"])]
    return {**workflow, "steps": steps}, [g for g in found if g is not gap]


def undecided(workflow, tables, found):
    """Count new rows whose fate depends on a cutoff the recording never showed.

    With several open cutoffs a later count uses the strictest earlier guess. If that
    guess matters its own question comes first, so ask again after each answer.
    """
    questions = []
    for gap in found:
        low, high = sorted((gap["hidden"], gap["kept"]))
        values = _values(_before(workflow, tables, gap["step"]), gap["column"])
        count = sum(low < v < high for v in values)
        if count:
            questions.append(dict(gap, rows=count, suggestions=suggestions(gap)))
    return questions
