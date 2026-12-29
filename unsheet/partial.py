"""Check a rule against the part of a long worksheet that a recording shows.

grid_review needs every row on screen. Here Excel's row numbers pin each visible row
to its worksheet position. A candidate runs on the complete input, then every visible
position must agree, including the rows a filter skipped. The result states how much
was seen. It never claims more than that.
"""

import bisect
import re
from difflib import SequenceMatcher
from statistics import median

from . import engine, grid_review, reuse

MAX_ROWS = 20_000
MIN_ROWS = 8
OPENING = .6  # The opening only shows that this is the same file. The ending proves the result.
_MARK = "__unsheet_position__"


def _axis(boxes, width):
    """Find the column letters. Return their height and the left edge of every column.

    Columns can all have different widths. Excel centers each letter, and the row
    numbers mark where column A begins.
    """
    middle = lambda b: b["x"] + b["w"] / 2
    strips = []
    for y, strip in grid_review.bands(boxes):
        letters = [(middle(b), ord(b["text"]) - 65) for b in strip if re.fullmatch("[A-Z]", b["text"])]
        found = {j: x for x, j in _increasing(letters)}
        if y <= .5 and len(found) >= 3 and min(found) <= 1:
            strips.append((y, found))
    # The ribbon also holds single letters, such as B and I. The real strip has the most.
    for y, found in sorted(strips, key=lambda s: -len(s[1])):
        known = sorted(found)
        gaps = [(found[k] - found[j]) / (k - j) for j, k in zip(known, known[1:])]
        if median(gaps) <= .02:
            continue
        # Place an unread letter evenly between its neighbors.
        for j, k in zip(known, known[1:]):
            found.update({i: found[j] + (found[k] - found[j]) * (i - j) / (k - j) for i in range(j + 1, k)})
        if known[0]:
            found[0] = found[1] - gaps[0]
        for j in range(known[-1] + 1, width + 2):
            found[j] = found[j - 1] + gaps[-1]
        centers = [found[j] for j in range(max(width + 2, known[-1] + 1))]
        step = centers[1] - centers[0]
        numbers = [b for b in boxes if b["y"] > y and re.fullmatch("[1-9][0-9]{0,6}", b["text"]) and b["x"] + b["w"] < centers[0]
                   and middle(b) < centers[0] - .3 * step]
        if not numbers:
            continue
        # Row numbers are centered in a strip that starts at the window edge.
        spot = median(middle(b) for b in numbers)
        edge = max(sorted(b["x"] + b["w"] for b in numbers)[int(.9 * (len(numbers) - 1))], 2 * spot if spot < .03 else 0)
        edges = [min(edge, centers[0] - .2 * step)]
        for x, after in zip(centers, centers[1:]):
            # The letter sits halfway between the edges. Reading noise is damped by
            # the midpoint between letters, which is exact for equal widths.
            right, half = 2 * x - edges[-1], (x + after) / 2
            edges.append((right + half) / 2 if x < right < after else half)
        return y, edges
    return None


def _increasing(items):
    """Keep the longest run of increasing row numbers. A misread digit breaks order."""
    best = []
    for k, (_, number) in enumerate(items):
        tails = [b for b in best if b[-1][1] < number]
        best.append(max(tails, key=len, default=[]) + [items[k]])
    return max(best, key=len, default=[])


def view(boxes, columns):
    """Read visible worksheet lines as {number, tokens}, using the row-number gutter."""
    width = len(columns)
    axis = _axis(boxes, width)
    if not axis:
        return None
    top, edges = axis
    middle = lambda b: b["y"] + b["h"] / 2

    def at(b):
        """Column position. The whole part is the column, the rest is how far across."""
        x = b["x"] + b["w"] / 2
        j = min(max(bisect.bisect_right(edges, x) - 1, 0), len(edges) - 2)
        return j + (x - edges[j]) / (edges[j + 1] - edges[j])

    gutter = sorted((middle(b), int(b["text"])) for b in boxes
                    if middle(b) > top + .008 and at(b) < 0 and re.fullmatch("[1-9][0-9]{0,6}", b["text"]))
    if len(gutter) < 5:
        return None
    diffs = sorted(b - a for (a, _), (b, _) in zip(gutter, gutter[1:]) if b - a > .008)
    if not diffs:
        return None
    height = median(d for d in diffs if d < diffs[0] * 1.5)
    origin = gutter[0][0]
    for _ in range(2):
        slots = [(round((y - origin) / height), y) for y, _ in gutter]
        n = len(slots)
        mx, my = sum(s for s, _ in slots) / n, sum(y for _, y in slots) / n
        spread = sum((s - mx) ** 2 for s, _ in slots)
        if not spread:
            return None
        height = sum((s - mx) * (y - my) for s, y in slots) / spread
        origin = my - height * mx
    slot = lambda b: round((middle(b) - origin) / height)
    seen = {}
    for y, number in gutter:
        seen.setdefault(round((y - origin) / height), number)
    last = max(seen)
    first = min(seen)
    # Drop misreads that break the order, then restore a number only where the
    # neighbors count up by one. Never assume it across a filter's gap.
    numbers = dict(_increasing(sorted(seen.items())))
    known = sorted(numbers)
    for a, b in zip(known, known[1:]):
        if numbers[b] - numbers[a] == b - a:
            numbers.update({s: numbers[a] + s - a for s in range(a, b)})
    if first not in numbers and known and numbers[known[0]] - (known[0] - first) == 1:
        numbers.update({s: 1 + s - first for s in range(first, known[0])})
    # The number beside the title line can go unread. The titles themselves identify row 1.
    if numbers.get(first) == 2:
        above = sorted((b for b in boxes if slot(b) == first - 1 and middle(b) > top + .008 and 0 <= at(b) < width), key=lambda b: b["x"])
        if grid_review.titled(columns, [b["text"] for b in above]):
            first -= 1
            numbers[first] = 1
    lines = {}
    for b in sorted(boxes, key=lambda b: b["x"]):
        s = slot(b)
        if first <= s <= last and middle(b) > top + .008 and 0 <= at(b) < width + 1:
            line = lines.setdefault(s, dict(tokens=[], tall=False, boxes=[]))
            line["tokens"].append(b["text"])
            line["boxes"].append(b)
            line["tall"] |= b["h"] > 1.7 * height
    name, header, icon, labels = "", False, False, set()
    if numbers.get(first) == 1 and first in lines:
        head = lines[first]["boxes"]
        clean = grid_review.compact
        hits = sum(any(clean(b["text"]).casefold() == clean(c).casefold() and j <= at(b) < j + 1 for b in head)
                   for j, c in enumerate(columns))
        header = hits >= max(2, width * .6) or grid_review.titled(columns, [b["text"] for b in head])
        icon = any(b.get("filterControl") is True for b in head)
        labels = {b["text"] for b in head if width <= at(b) < width + 1 and b["confidence"] > .55 and len(b["text"]) > 1
                  and not grid_review.icon(b["text"], at(b))}
        if len(labels) == 1:
            label = next(iter(labels))
            if re.fullmatch(r"[A-Za-z_][\w .-]{1,60}", label) and label not in columns:
                name = label
        if not header:
            return None
    body = [dict(number=numbers.get(s), tokens=lines[s]["tokens"] if s in lines else [],
                 tall=s in lines and lines[s]["tall"]) for s in range(first + (1 if header else 0), last + 1)]
    cut = body.pop()["number"] if body else None  # The window can cut through its last line.
    counts = {(int(m[1]), int(m[2])) for b in boxes if b["y"] > .85
              and (m := re.search(r"(\d+)\s*of\s*(\d+)\s*records?\s*found", b["text"], re.I))}
    return dict(name=name, labels=labels, header=header, icon=icon, lines=body, cut=cut, count=counts.pop() if len(counts) == 1 else None)


def _views(table, frames):
    """Read every frame. A filter button beside a new title can be read as extra text.

    The title as it was last read on its own settles which part is the title."""
    found, name = [view(b, table["columns"]) for b in frames], ""
    for seen in found:
        if seen and seen["name"]:
            name = seen["name"]
        elif seen and name in seen["labels"]:
            seen["name"] = name
    return found


def _opening(seen, start, table):
    """The untouched file, also when the first frames were unreadable and a new title is already typed."""
    found = check(seen, start, table, OPENING)
    if not found and seen and seen["name"]:
        found = check(dict(seen, name=""), start, table)
    return found


def state(table):
    return dict(columns=table["columns"], rows=table["rows"], at=list(range(2, len(table["rows"]) + 2)), filtered=False)


def advance(current, steps):
    """Apply steps and track the worksheet row each output row occupies."""
    for step in steps:
        table = dict(columns=current["columns"], rows=current["rows"])
        at, filtered = current["at"], current["filtered"]
        if step["operation"] == "filter":
            table = dict(columns=table["columns"] + [_MARK], rows=[row + [p] for row, p in zip(table["rows"], at)])
        elif step["operation"] == "drop_duplicates" and filtered:
            return None
        try:
            step, = reuse.excel(dict(steps=[step]))["steps"]
            out = engine.REGISTRY[step["operation"]].apply(table, step, engine.Context({"input": table}, []))
        except (ValueError, ArithmeticError, TypeError):
            return None
        if step["operation"] == "filter":
            # Hidden rows keep their numbers. The gaps are evidence.
            at = [row[-1] for row in out["rows"]]
            out = dict(columns=out["columns"][:-1], rows=[row[:-1] for row in out["rows"]])
            filtered = True
        elif step["operation"] == "drop_duplicates":
            at = list(range(2, len(out["rows"]) + 2))
        current = dict(columns=out["columns"], rows=out["rows"], at=at, filtered=filtered)
    return current


def _numbered(lines, positions):
    """Assign unread row numbers only when the neighbors leave a single possibility."""
    numbers = [line["number"] for line in lines]
    k = 0
    while k < len(numbers):
        if numbers[k] is not None:
            k += 1
            continue
        end = k
        while end < len(numbers) and numbers[end] is None:
            end += 1
        low = numbers[k - 1] if k else None
        high = numbers[end] if end < len(numbers) else None
        if low is None and high is None:
            return None
        between = [p for p in positions if (low is None or p > low) and (high is None or p < high)]
        need = end - k
        if low is None:
            between = between[-need:]
        elif high is None:
            between = between[:need]
        if len(between) != need:
            return None
        numbers[k:end] = between
        k = end
    return numbers


def _row(values, tokens):
    cells = [grid_review.compact(v) for v in values if grid_review.compact(v)]
    if cells and tokens and any(same(grid_review.compact(tokens[0]), cells[0]) for same in (grid_review.same_id, grid_review.same_digits)):
        tokens = [cells[0], *tokens[1:]]  # Letters in an ID are read as digits. The rest of the row still has to agree.
    want, got = "".join(cells), grid_review.joined(tokens)
    if want.casefold() == got.casefold():  # OCR confuses the case of some letters. No step changes case.
        edges = {len("".join(cells[:i])) for i in range(1, len(cells))}
        whole = all(len(grid_review.joined(tokens[:i])) in edges for i in range(1, len(tokens)))
        return "exact" if whole else "conflict"
    # Tolerate a few damaged characters. The caller limits how many rows may need this.
    return "near" if SequenceMatcher(None, want, got, autojunk=False).ratio() >= .8 else "conflict"


def check(seen, current, original, share=.8):
    """Return matched worksheet positions, or None on any contradiction.

    `share` is how many of the visible rows must be read without damage."""
    if not seen or not current:
        return None
    extra = current["columns"][len(original["columns"]):]
    if seen["header"] and [seen["name"]] != (extra or [""]):
        return None
    if (seen["icon"] or seen["count"]) and not current["filtered"]:
        return None  # Excel shows an active filter that these steps don't explain.
    if seen["count"] and seen["count"][0] != len(current["rows"]):
        return None  # The status bar counts every row, including those off screen.
    lines = seen["lines"]
    positions = current["at"]
    numbers = _numbered(lines, positions)
    if not numbers:
        return None
    where = dict(zip(positions, range(len(positions))))
    exact, near, hidden = [], [], []
    previous = None
    for line, number in zip(lines, numbers):
        if previous is not None and number > previous + 1:
            hidden.extend(range(previous + 1, number))
        previous = number
        row = where.get(number)
        if not line["tokens"]:
            if row is not None:
                return None
            continue
        if row is None:
            return None
        result = _row(current["rows"][row], line["tokens"])
        if result == "conflict" and not line["tall"]:
            return None
        (exact if result == "exact" else near).append(number)
    # Rows above the first visible one are hidden by a filter or by a frozen header.
    if seen["header"] and numbers[0] > 2 and (hidden or seen["icon"]):
        hidden = list(range(2, numbers[0])) + hidden
    if hidden and (not current["filtered"] or any(p in where for p in hidden)):
        return None
    total = len(exact) + len(near)
    if total < min(MIN_ROWS, len(positions)) or total < 2 or len(exact) < share * total:
        return None
    return dict(exact=exact, near=near, hidden=hidden)


def _split(seen, current):
    """Rows shown and skipped, as indexes into the worksheet before a filter."""
    where = dict(zip(current["at"], range(len(current["at"]))))
    lines = [line for line in seen["lines"] if line["tokens"]]
    known = [line["number"] for line in lines if line["number"] in where]
    if len(known) < 2:
        return [], []
    # A line whose number was not read can still be identified by its cells.
    shown = set(known)
    limit = [n for n in (line["number"] for line in seen["lines"]) if n is not None]
    for k, line in enumerate(lines):
        if line["number"] is None:
            low = next((l["number"] for l in reversed(lines[:k]) if l["number"]), 1)
            high = next((l["number"] for l in lines[k + 1:] if l["number"]), low + 400)
            same = [p for p in range(low + 1, high) if p in where and _row(current["rows"][where[p]], line["tokens"]) == "exact"]
            if len(same) != 1:
                return [], []
            shown.add(same[0])
    start = 2 if seen["header"] and (seen["icon"] or seen["count"]) else min(shown)
    skipped = [where[p] for p in range(start, max(limit)) if p in where and p not in shown]
    return [where[p] for p in sorted(shown)], skipped


def _filters(seen, current):
    shown, skipped = _split(seen, current)
    if len(shown) < 2 or not skipped:
        return
    for i, column in enumerate(current["columns"]):
        kept = [current["rows"][k][i] for k in shown]
        gone = [current["rows"][k][i] for k in skipped]
        if kept[0] is not None and all(v == kept[0] for v in kept) and kept[0] not in gone:
            yield dict(operation="filter", column=column, operator="equals", value=kept[0])
        numbers = [v for v in gone if engine._is_number(v)]
        if not numbers or not all(engine._is_number(v) for v in kept):
            continue
        if seen["count"]:
            # The total picks the boundary among rows that were never on screen.
            ordered = sorted((row[i] for row in current["rows"] if engine._is_number(row[i])), reverse=True)
            total = seen["count"][0]
            if 0 < total < len(ordered):
                if min(kept) > max(numbers) and ordered[total - 1] > ordered[total]:
                    kept.append(ordered[total - 1])
                    numbers.append(ordered[total])
                elif max(kept) < min(numbers) and ordered[-total] < ordered[-total - 1]:
                    kept.append(ordered[-total])
                    numbers.append(ordered[-total - 1])
        if min(kept) > max(numbers):
            if max(numbers) == 0:
                yield dict(operation="filter", column=column, operator="greater_than", value=0)
            else:
                yield dict(operation="filter", column=column, operator="greater_than_or_equal", value=min(kept))
        if max(kept) < min(numbers):
            yield dict(operation="filter", column=column, operator="less_than_or_equal", value=max(kept))


def _single(seen, current, original, frames, allow_two=True):
    """Propose the next action or, without a middle view, two sort levels."""
    if seen["name"] and seen["name"] not in current["columns"]:
        if len(current["columns"]) == len(original["columns"]):
            for steps, detail in grid_review.formulas(original, frames, seen["name"]):
                yield steps, detail
        return
    for step in _filters(seen, current):
        yield [step], "Visible and skipped row numbers"
    columns, rows = current["columns"], current["rows"]
    if not current["filtered"]:
        for column in original["columns"]:
            yield [dict(operation="drop_duplicates", columns=[column])], "First occurrence per key"
    first = next((l for l in seen["lines"] if l["number"] and l["tokens"]), None)
    for i, column in enumerate(columns):
        for line in seen["lines"]:
            k = line["number"] - 2 if line["number"] else -1
            if first is None or not line["tokens"] or not 0 <= k < len(rows) or rows[k][i] is not None:
                continue
            text = grid_review.joined(line["tokens"])
            before, after = grid_review.joined(rows[k][:i]), grid_review.joined(rows[k][i + 1:])
            value = text[len(before):len(text) - len(after)]
            # One damaged cell must not decide the value. Try each distinct reading.
            if value and len(value) <= 60 and text == before + value + after:
                yield [dict(operation="fill_missing", column=column, value=int(value) if re.fullmatch(r"-?\d+", value) else value)], "Previously empty cells"
    sorts = [dict(operation="sort", columns=[c], descending=d) for c in columns for d in (False, True)]
    for step in sorts:
        yield [step], "Row order"
    if allow_two:
        for primary in sorts:
            for secondary in sorts:
                if primary["columns"] != secondary["columns"]:
                    yield [secondary, primary], "Two-level row order"


def _key(seen):
    return seen["name"], tuple((l["number"], grid_review.joined(l["tokens"])) for l in seen["lines"])


def _active(views):
    last = next((v for v in reversed(views) if v and (v["header"] or v["count"])), None)
    return bool(last and (last["icon"] or last["count"]))


def applies(table, frames):
    """True only when the starting sheet runs past the bottom of the window."""
    if not (3 <= len(frames) <= 24 and MIN_ROWS < len(table["rows"]) <= MAX_ROWS and 2 <= len(table["columns"]) <= 12):
        return False
    for boxes in frames[:-1]:
        seen = view(boxes, table["columns"])
        found = _opening(seen, state(table), table)
        if found:
            bottom = max(found["exact"] + found["near"])
            return max(bottom, seen["cut"] or 0) < len(table["rows"]) + 1
    return False


def alternatives(table, frames, prefix=None):
    """Return the simplest explanations that agree with every visible position."""
    if not applies(table, frames):
        return []
    columns = table["columns"]
    views = _views(table, frames)
    final, previous = views[-1], views[-2]
    start = state(table)
    begin = next((i for i, v in enumerate(views[:-1]) if _opening(v, start, table)), None)
    # Damaged text can resemble an untouched row. A change has to explain more rows exactly.
    exact = lambda seen, current: len((check(seen, current, table) or dict(exact=[]))["exact"])
    settled = lambda seen, current: bool(check(seen, current, table)) and not check(seen, current, table)["near"]
    if begin is None or not final or settled(final, start):
        return []
    untouched = exact(final, start)
    middle, known = [], {_key(final)}
    for seen in views[begin + 1:-1]:
        if seen and _key(seen) not in known and not settled(seen, start):
            known.add(_key(seen))
            middle.append(seen)
    best, choices = None, []
    # Scrolling hides the header. A filter seen earlier is still active.
    active = _active(views)

    def consider(steps, detail, supported):
        nonlocal best, choices
        if any(s == steps for s, _ in choices):
            return
        out = advance(start, steps)
        if active and out and not out["filtered"]:
            return
        found = check(final, out, table)
        # Two separate readings of the ending have to agree with the same output.
        if not found or len(found["exact"]) <= untouched or not check(previous, out, table):
            return
        if grid_review.contradicted(table, frames, steps):
            return
        rank = len(found["exact"]), supported, -len(steps)
        if best is None or rank > best:
            best, choices = rank, []
        if rank == best:
            choices.append((steps, f"{detail} · {len(found['exact'] + found['near'])} visible rows matched"))

    if prefix:
        consider(prefix, "Explicit controls", 0)
    else:
        for steps, detail in _single(final, start, table, frames):
            consider(steps, detail, 0)
    for index, seen in enumerate(middle[:12]):
        bases = [(prefix, "Explicit controls")] if prefix else _single(seen, start, table, frames, allow_two=False)
        for steps, detail in bases:
            now = advance(start, steps)
            if not check(seen, now, table) or exact(seen, now) <= exact(seen, start):
                continue
            # Another scroll position of the ending is not a separate action.
            if settled(final, now):
                consider(steps, detail, 0)
                continue
            already = exact(final, now)
            for more, _ in _single(final, now, table, frames, allow_two=False):
                if exact(final, advance(now, more)) > already:
                    consider(steps + more, detail + " · intermediate view confirmed", 1)
            # A scrolled ending cannot show which rows a filter skipped. An earlier view of it can.
            for later in middle[index + 1:12]:
                for more in _filters(later, now) if later["header"] else ():
                    if exact(final, advance(now, [more])) > already:
                        consider(steps + [more], detail + " · intermediate view confirmed", 1)
    return choices


def out_of_view(table, frames):
    """(kept, total) when a filter hid rows but no skipped row number was ever on screen.

    The count says how many rows are gone, not which, so the rule stays unproven."""
    if not applies(table, frames):
        return None
    filtered = [v for v in _views(table, frames) if v and v["count"]]
    if len(filtered) < 2 or len({v["count"] for v in filtered}) != 1:
        return None
    kept, total = filtered[-1]["count"]
    if not 0 < kept < total or total != len(table["rows"]):
        return None
    for seen in filtered:
        numbers = [line["number"] for line in seen["lines"]]
        if None in numbers or seen["header"] and numbers[:1] != [2] or any(b - a != 1 for a, b in zip(numbers, numbers[1:])):
            return None
    return kept, total


def evidence(table, frames, steps):
    """Describe what the ending proves about these exact steps, or None."""
    if not steps or not applies(table, frames) or grid_review.contradicted(table, frames, steps):
        return None
    out = advance(state(table), steps)
    views = _views(table, frames)
    if not check(views[-1], out, table) or not check(views[-2], out, table) or _active(views) and not out["filtered"]:
        return None
    found = [c for c in (check(v, out, table) for v in views) if c]
    exact = {p for c in found for p in c["exact"]}
    near = {p for c in found for p in c["near"]} - exact
    return dict(seen=len(exact | near), unclear=len(near), total=len(out["rows"]))


def gaps(table, frames, steps, start=0):
    """Like reuse.gaps, limited to rows that were actually on screen or skipped."""
    found = []
    views = _views(table, frames)
    for index, step in enumerate(steps):
        if index < start or step["operation"] != "filter" or step["operator"] not in engine.RELATIONS:
            continue
        before = advance(state(table), steps[:index])
        after = advance(before, [step])
        where = dict(zip(before["at"], range(len(before["at"]))))
        column = before["columns"].index(step["column"])
        kept, hidden = set(), set()
        for seen in views:
            result = check(seen, after, table)
            if result:
                kept.update(before["rows"][where[p]][column] for p in result["exact"] + result["near"])
                hidden.update(before["rows"][where[p]][column] for p in result["hidden"] if p in where)
        kept, hidden = ({v for v in s if engine._is_number(v)} for s in (kept, hidden))
        if any(seen and seen["count"] and check(seen, after, table) for seen in views):
            # The verified total settles every row, so the full sheet narrows the interval.
            keep = engine.RELATIONS[step["operator"]]
            values = [row[column] for row in before["rows"] if engine._is_number(row[column])]
            kept.update(v for v in values if keep(v, step["value"]))
            hidden.update(v for v in values if not keep(v, step["value"]))
        if not kept or not hidden:
            continue
        high = step["operator"] in reuse.HIGH
        found.append(dict(step=index, column=step["column"], keeps="high" if high else "low",
                          hidden=max(hidden) if high else min(hidden), kept=min(kept) if high else max(kept)))
    return found
