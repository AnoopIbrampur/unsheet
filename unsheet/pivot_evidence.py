"""Read Excel PivotTable settings from a field pane, never from result cells."""

import re

from .providers import ProviderError, _one, _slug

_AXES = {"rows": "Rows", "row labels": "Rows", "columns": "Columns", "column labels": "Columns",
         "values": "Values", "filters": "Filters", "report filter": "Filters", "filter": "Filters",
         "function": "Function", "summarize by": "Function", "summarize values by": "Function"}
_FUNCTIONS = {"sum": "sum", "count": "count", "average": "mean", "mean": "mean",
              "minimum": "min", "min": "min", "maximum": "max", "max": "max"}
_PANE = re.compile(r"pivot ?table (fields|builder|field list|settings|layout)$")
_REVIEW = "Check the PivotTable rows, columns, aggregate and filters."
_HINT = "Flat summary in source order. Check subtotals, grand totals, grouping and filters separately."


def _items(value, columns):
    if value in columns:
        return [value]
    return [s.strip() for s in re.split("[;,]", value)] if value else []


def pivot_step(controls, columns):
    """Compile a flat summary. Never infer SUM from a numeric column alone."""
    fields = {}
    for line in controls.strip().splitlines():
        key, separator, value = line.partition(":")
        axis = _AXES.get(_slug(key))
        if not separator or not axis or axis in fields:
            raise ProviderError("Use one line per PivotTable setting. Check repeated or unknown labels.")
        fields[axis] = value.strip()
    if fields.get("Filters"):
        raise ProviderError("Confirm PivotTable filters as separate steps before summarizing.")
    if "Rows" not in fields or not fields.get("Values"):
        raise ProviderError(_REVIEW)
    rows = [_one(item, columns) for item in _items(fields["Rows"], columns)]
    names = [_one(item, columns) for item in _items(fields.get("Columns", ""), columns)]
    if len(names) > 1 or len(set(rows + names)) != len(rows + names):
        raise ProviderError("Use distinct row fields and at most one column field.")
    measures = []
    for item in _items(fields["Values"], columns):
        function = fields.get("Function")
        match = re.fullmatch(r"(\w+)\s+of\s+(.+)", item, re.I)
        if match and match[1].casefold() in _FUNCTIONS:
            if function or item in columns:
                raise ProviderError("Check the aggregation label and source column.")
            function, source = match.groups()
            alias = item
        elif function:
            source = item
            alias = f"{function} of {item}"
        else:
            raise ProviderError("Specify an aggregation such as Sum of Sales or Count of Order ID.")
        operation = _FUNCTIONS.get(function.casefold())
        if not operation:
            raise ProviderError("Unsupported PivotTable aggregation.")
        measures.append({"column": _one(source, columns), "function": operation, "alias": alias})
    if names:
        if len(measures) != 1:
            raise ProviderError("A pivot with a column field needs exactly one value field.")
        return {"operation": "pivot", "columns": rows, "names_from": names[0],
                "values_from": measures[0]["column"], "function": measures[0]["function"]}
    return {"operation": "group_by", "columns": rows, "aggregations": measures}


def _quadrants(lines):
    """Require a unique four-zone grid. Ignore checkboxes in the field list above it."""
    anchors = {}
    for line in lines:
        axis = _AXES.get(_slug(line["text"]))
        if axis and axis != "Function":
            if axis in anchors or line["confidence"] < .6:
                return None
            anchors[axis] = line
    if len(anchors) != 4:
        return None
    filters, cols, rows, values = (anchors[name] for name in ("Filters", "Columns", "Rows", "Values"))
    height = max(a["h"] for a in anchors.values())
    width = cols["x"] - filters["x"]
    if (width <= .025 or abs(filters["y"] - cols["y"]) > height
            or abs(rows["y"] - values["y"]) > height or rows["y"] - filters["y"] < 1.5*height
            or abs(rows["x"] - filters["x"]) > width*.25 or abs(values["x"] - cols["x"]) > width*.25):
        return None
    fields = {name: [] for name in anchors}
    for line in lines:
        if line in anchors.values() or line["y"] < min(filters["y"], cols["y"]):
            continue
        dx = (line["x"] - filters["x"]) / width
        if not -.18 <= dx <= 1.92:
            continue
        text = line["text"].strip(" •›▾▼⌄")
        if not text:
            continue
        if _slug(text) in {"defer layout update", "update"} and line["y"] > values["y"]:
            break
        if line["confidence"] < .6 or re.search(r"[,;\n]|…|\.\.\.", text):
            return None
        upper, lower = (filters, rows) if dx < .82 else (cols, values)
        anchor = lower if line["y"] >= lower["y"] else upper
        if line["y"] < anchor["y"] + anchor["h"]*.6:
            return None
        fields[_AXES[_slug(anchor["text"])]].append(text)
    return "\n".join(f"{key}: {', '.join(fields[key])}" for key in ("Rows", "Columns", "Values", "Filters")
                     if fields[key] or key == "Rows")


def extract(lines, columns):
    for title in lines:
        heading = _slug(title["text"])
        pane = _PANE.fullmatch(heading)
        if not pane and heading not in {"pivottable", "pivot table"}:
            continue
        below = [line for line in lines if line["y"] > title["y"] + title["h"]*.6]
        labeled = [line for line in below if ":" in line["text"] and abs(line["x"]-title["x"]) < .12
                   and _slug(line["text"].partition(":")[0]) in _AXES]
        prompt = [line for line in below if _slug(line["text"]).startswith("drag fields between areas")]
        if not pane and not prompt and len(labeled) < 2:
            continue
        if any(_slug(line["text"]).startswith(("show values as", "calculated field", "calculated item"))
               for line in below):
            return {"heading": "Review PivotTable", "subtitle": "Check custom calculations and display settings.",
                    "controls": ""}
        if prompt:
            below = [line for line in below if line["y"] > prompt[-1]["y"]]
        if labeled and not prompt:
            # Plain labels within worksheet rows are data. Require a distinct
            # settings region when the worksheet header is visible above.
            if len(columns) >= 2:
                for first in lines:
                    if first["y"] >= title["y"] or _slug(first["text"]) != _slug(columns[0]):
                        continue
                    if any(_slug(r["text"]) == _slug(columns[1]) and first["x"] < r["x"]
                           and abs(first["y"]-r["y"]) < first["h"]*.6 for r in lines):
                        return None
            controls = "\n".join(line["text"] for line in labeled)
            if any(line["confidence"] < .6 or re.search(r"…|\.\.\.", line["text"]) for line in labeled):
                controls = None
        else:
            controls = _quadrants(below)
        if not controls or len(controls) > 500 or title["confidence"] < .6:
            return {"heading": "Review PivotTable", "subtitle": _REVIEW, "controls": ""}
        try:
            pivot_step(controls, columns)
        except ProviderError as exc:
            return {"heading": "Review PivotTable", "subtitle": str(exc)[:500], "controls": controls}
        return {"heading": "PivotTable", "subtitle": _HINT, "controls": controls}
    return None


def building(current, later):
    """Merge only adjacent snapshots of the same expanding field assignment."""
    def layout(reading):
        if not isinstance(reading, dict) or reading.get("heading") not in ("Review PivotTable", "PivotTable"):
            return None
        controls = reading.get("controls")
        if not isinstance(controls, str) or len(controls) > 500:
            return None
        fields = {}
        for line in controls.splitlines():
            key, sep, value = line.partition(":")
            if not sep or key not in ("Rows", "Columns", "Values", "Function") or key in fields:
                return None
            fields[key] = value.strip()
        return fields if "Rows" in fields else None

    previous = layout(current)
    if not previous:
        return False
    for item in later:
        fields = layout(item)
        if not fields or any(value and fields.get(key) != value for key, value in previous.items()):
            return False
        if fields.get("Values") and fields != previous:
            return True
        previous = fields
    return False
