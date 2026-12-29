import unittest

from unsheet import partial as p

COLUMNS = ["Item", "Amount", "City"]
CITIES = ["York", "Leeds", "Derby"]


def table(n=200):
    return dict(columns=COLUMNS, rows=[[f"K{100 + i}", (i * 37) % 499 + 1, CITIES[i * i % 3]] for i in range(n)])


def screen(lines, header=COLUMNS, icon=None, count=None, start=0):
    """Boxes for (row number, cells) lines, with an empty list for a blank line."""
    left, pitch, top, height = .0165, .0635, .256, .0211
    make = lambda text, x, y, w=.03: dict(text=text, x=x, y=y - .0105, w=w, h=.021, confidence=.98)
    out = [make(c, left + (i + .5) * pitch - .0045, top, .009) for i, c in enumerate("ABCDEFGH")]
    if header:
        lines = [(1, header)] + lines
    for k, (number, cells) in enumerate(lines):
        y = top + (k + 1) * height
        out.append(make(str(number), .003, y, .0095))
        out += [make(str(v), left + i * pitch + .002, y) for i, v in enumerate(cells) if v is not None]
    if icon is not None:
        out.append(dict(make("Y", left + (icon + 1) * pitch - .011, top + height, .01), filterControl=True))
    if count:
        out.append(make(count, .058, .974, .085))
    return out


def shown(current, first=0, size=30, blanks=5, **options):
    at = list(zip(current["at"], current["rows"]))[first:first + size]
    end = 201 if len(at) < size else None
    return screen(at + ([(end + i + 1, []) for i in range(blanks)] if end else []), **options)


class LongSheets(unittest.TestCase):
    def setUp(self):
        self.table = table()
        self.start = p.state(self.table)
        self.before = shown(self.start)

    def after(self, *steps, **options):
        now = p.advance(self.start, list(steps))
        return shown(now, header=now["columns"], **options)

    def solve(self, *endings):
        return p.alternatives(self.table, [self.before, self.before, *endings])

    def test_sort_is_checked_against_the_whole_sheet(self):
        step = dict(operation="sort", columns=["Amount"], descending=True)
        end = self.after(step)
        (steps, _), = self.solve(end, end)
        self.assertEqual(steps, [step])
        self.assertEqual(p.evidence(self.table, [self.before, self.before, end, end], steps), dict(seen=29, unclear=0, total=200))

    def test_filter_after_a_sort_with_a_scrolled_ending(self):
        sort = dict(operation="sort", columns=["Amount"], descending=True)
        keep = dict(operation="filter", column="Amount", operator="less_than_or_equal", value=150)
        middle, now = p.advance(self.start, [sort]), p.advance(self.start, [sort, keep])
        total = f"{len(now['rows'])} of 200 records found"
        end = shown(now, first=6, header=None, count=total)
        views = [self.before, self.before, shown(middle), shown(now, icon=1, count=total), end, end]
        found = [s for s, _ in p.alternatives(self.table, views)]
        self.assertEqual([[s["operation"] for s in steps] for steps in found], [["sort", "filter"]])
        self.assertEqual(p.advance(self.start, found[0])["rows"], now["rows"])
        # Without the view that shows the skipped rows, the filter stays unproven.
        self.assertEqual(p.alternatives(self.table, views[:3] + [end, end]), [])

    def test_filter_whose_hidden_rows_were_never_on_screen(self):
        sort = dict(operation="sort", columns=["Amount"], descending=True)
        keep = dict(operation="filter", column="Amount", operator="greater_than_or_equal", value=60)
        middle, now = p.advance(self.start, [sort]), p.advance(self.start, [sort, keep])
        total = f"{len(now['rows'])} of 200 records found"
        top = shown(now, icon=1, count=total)
        views = [self.before, self.before, shown(middle), top, top]
        self.assertEqual(p.alternatives(self.table, views), [])
        self.assertEqual(p.out_of_view(self.table, views), (len(now["rows"]), 200))
        # Scrolling to the end shows the skipped numbers, and the same rule is proven.
        low = shown(now, first=len(now["rows"]) - 20, header=None, count=total)
        self.assertIsNone(p.out_of_view(self.table, views + [low, low]))
        found = [s for s, _ in p.alternatives(self.table, views + [low, low])]
        self.assertEqual(p.advance(self.start, found[0])["rows"], now["rows"])
        self.assertIsNone(p.out_of_view(self.table, [self.before, self.before, shown(middle), shown(middle)]))

    def test_funnel_on_another_column_rejects_the_rule(self):
        step = dict(operation="filter", column="City", operator="equals", value="York")
        for marks, expected in (("001", [[step]]), ("010", []), ("01", [[step]])):
            end = self.after(step, icon=2)
            end[0]["filters"] = marks
            self.assertEqual([s for s, _ in self.solve(end, end)], expected)
            self.assertEqual(bool(p.evidence(self.table, [self.before, self.before, end, end], [step])), bool(expected))

    def test_extra_filter_button_is_not_a_column(self):
        step = dict(operation="filter", column="Amount", operator="less_than_or_equal", value=150)
        end = self.after(step, icon=1)
        # Three columns and four buttons. One is a misread, so none of the positions count.
        end[0]["filters"] = "0010"
        self.assertEqual([s for s, _ in self.solve(end, end)][0][0]["column"], "Amount")
        end[0]["filters"] = "001"
        self.assertEqual(self.solve(end, end), [])

    def added(self, title, typed=True):
        """Sheet with a new column, before or after its values are filled in."""
        rows = [row + ([row[1] * 2] if typed else []) for row in self.table["rows"]]
        return shown(dict(rows=rows, at=self.start["at"]), header=COLUMNS + title)

    def test_title_typed_before_the_first_readable_frame(self):
        damaged = [dict(b, text="#") if b["text"] in COLUMNS else b for b in self.before]
        typed, end = self.added(["Twice"], typed=False), self.added(["Twice"])
        calc = [dict(operation="calculate", column="Twice", expression='col("Amount") * 2')]
        self.assertTrue(p.evidence(self.table, [damaged, typed, end, end], calc))
        # Values already in the new column mean the untouched file was never shown.
        self.assertIsNone(p.evidence(self.table, [damaged, end, end, end], calc))

    def test_filter_button_beside_a_new_title(self):
        end = self.added(["Twice"])
        button = dict(end[-1], text="15TI", x=.0165 + 3 * .0635 + .052, w=.012)
        button["y"] = next(b["y"] for b in end if b["text"] == "Twice")
        both = end + [button]
        names = lambda *frames: [v["name"] for v in p._views(self.table, frames)]
        self.assertEqual(names(self.before, end, both), ["", "Twice", "Twice"])
        # Without an earlier reading, or with a different one, the title stays unclear.
        self.assertEqual(names(self.before, both), ["", ""])
        self.assertEqual(names(self.before, self.added(["Double"]), both), ["", "Double", ""])

    def test_filter_uses_skipped_row_numbers(self):
        step = dict(operation="filter", column="City", operator="equals", value="York")
        end = self.after(step, icon=2)
        self.assertEqual([s for s, _ in self.solve(end, end)], [[step]])

    def test_a_row_that_should_be_visible_is_a_contradiction(self):
        step = dict(operation="filter", column="City", operator="equals", value="York")
        now = p.advance(self.start, [step])
        lines = list(zip(now["at"], now["rows"]))
        del lines[4]
        seen = p.view(screen(lines[:30]), COLUMNS)
        self.assertIsNone(p.check(seen, now, self.table))

    def test_status_bar_count_finds_the_boundary_off_screen(self):
        step = dict(operation="filter", column="Amount", operator="greater_than_or_equal", value=30)
        now = p.advance(self.start, [step])
        end = shown(now, icon=1, count=f"{len(now['rows'])} of 200 records found")
        frames = [self.before, self.before, end, end]
        (steps, _), = p.alternatives(self.table, frames)
        self.assertEqual(p.advance(self.start, steps)["rows"], now["rows"])
        gap, = p.gaps(self.table, frames, steps)
        values = [r[1] for r in self.table["rows"]]
        self.assertEqual((gap["kept"], gap["hidden"]), (min(v for v in values if v >= 30), max(v for v in values if v < 30)))
        wrong = shown(now, icon=1, count="17 of 200 records found")
        self.assertEqual(p.alternatives(self.table, [self.before, self.before, wrong, wrong]), [])

    def test_count_proves_a_filter_whose_arrow_was_not_recognized(self):
        order = dict(operation="sort", columns=["Amount"], descending=False)
        keep = dict(operation="filter", column="Amount", operator="greater_than_or_equal", value=200)
        now = p.advance(self.start, [order, keep])
        self.assertGreater(now["at"][0], 2)
        end = shown(now, count=f"{len(now['rows'])} of 200 records found")
        choices = p.alternatives(self.table, [self.before, self.before, self.after(order), end, end])
        (steps, _), = choices
        self.assertEqual([s["operation"] for s in steps], ["sort", "filter"])
        self.assertEqual(p.advance(self.start, steps)["rows"], now["rows"])
        wrong = shown(now, count=f"{len(now['rows']) - 1} of 200 records found")
        self.assertEqual(p.alternatives(self.table, [self.before, self.before, self.after(order), wrong, wrong]), [])

    def test_titles_identify_the_first_row_without_its_number(self):
        step = dict(operation="sort", columns=["Amount"], descending=True)
        unread = lambda boxes: [b for b in boxes if b["text"] != "1"]
        end = unread(self.after(step))
        self.assertTrue(p.view(end, COLUMNS)["header"])
        self.assertEqual([s for s, _ in self.solve(end, end)], [[step]])
        other = unread(shown(self.start, header=["Fuel", "Airline", "Gate"]))
        self.assertFalse(p.view(other, COLUMNS)["header"])

    def test_without_a_count_the_interval_covers_only_visible_rows(self):
        step = dict(operation="filter", column="Amount", operator="greater_than_or_equal", value=300)
        end = self.after(step, icon=1, size=12)
        frames = [self.before, self.before, end, end]
        (steps, _), = p.alternatives(self.table, frames)
        gap, = p.gaps(self.table, frames, steps)
        self.assertLess(gap["hidden"], 300)
        self.assertGreaterEqual(gap["kept"], 300)

    def test_active_filter_icon_blocks_an_unfiltered_explanation(self):
        step = dict(operation="sort", columns=["Amount"], descending=True)
        end = self.after(step, icon=1)
        self.assertEqual(self.solve(end, end), [])
        scrolled = shown(p.advance(self.start, [step]), first=10, header=None)
        self.assertEqual(self.solve(end, scrolled, scrolled), [])

    def test_scrolled_ending_without_a_header(self):
        step = dict(operation="sort", columns=["Item"], descending=True)
        now = p.advance(self.start, [step])
        scrolled = shown(now, first=40, header=None)
        self.assertEqual([s for s, _ in self.solve(shown(now), scrolled, scrolled)], [[step]])

    def test_one_conflicting_row_blocks_the_result(self):
        step = dict(operation="sort", columns=["Amount"], descending=True)
        end = self.after(step)
        broken = [dict(b) for b in end]
        next(b for b in broken if b["text"].startswith("K"))["text"] = "Q777"
        self.assertEqual(self.solve(end, broken), [])

    def test_endings_must_agree(self):
        end = self.after(dict(operation="sort", columns=["Amount"], descending=True))
        self.assertEqual(self.solve(end, self.before), [])
        self.assertEqual(self.solve(self.before, end), [])

    def test_id_letters_read_as_digits(self):
        row=['WO805',55,324,'Painting']
        for raw in ('wO805','w0805','W0805','wW0805','N1805','W805'):
            self.assertEqual(p._row(row,[raw,'55','324 Painting']),'exact',raw)
        self.assertNotEqual(p._row(row,['w0806','55','324 Painting']),'exact')
        self.assertNotEqual(p._row(row,['w0805','56','324 Painting']),'exact')

    def test_damaged_text_is_reported_not_hidden(self):
        step = dict(operation="sort", columns=["Amount"], descending=True)
        end = self.after(step)
        soft = [dict(b) for b in end]
        for b in [b for b in soft if b["text"].startswith("K")][:3]:
            b["text"] = b["text"].replace("1", "l", 1).replace("2", "Z", 1)
        frames = [self.before, self.before, soft, soft]
        (steps, _), = p.alternatives(self.table, frames)
        self.assertGreater(p.evidence(self.table, frames, steps)["unclear"], 0)

    def test_opening_tolerates_a_word_that_is_always_misread(self):
        step = dict(operation="sort", columns=["Amount"], descending=True)
        end = self.after(step)
        misread = lambda boxes, words: [dict(b, text=b["text"].replace("o", "").replace("ee", "e")) if b["text"] in words else b for b in boxes]
        opening = misread(self.before, ["York"])
        share = sum(b["text"] == "York" for b in self.before) / 30
        self.assertTrue(.2 < share < .4, share)
        solve = lambda first, last: [s for s, _ in p.alternatives(self.table, [first, first, last, last])]
        self.assertEqual(solve(opening, end), [[step]])
        # The ending proves the result, so it stays strict.
        self.assertEqual(solve(self.before, misread(end, ["Leeds", "York"])), [])
        self.assertEqual(solve(misread(self.before, ["Leeds", "York"]), end), [])

    def test_real_excel_windows(self):
        # Uneven column widths, a ribbon with letters, a cut bottom row, swapped case and joined titles.
        edges = [.0185, .085, .125, .24, .30, .35, .40, .45]
        make = lambda text, x, y, w: dict(text=text, x=x, y=y - .0105, w=w, h=.021, confidence=.95)
        def excel(current, first=0, arrows=False):
            out = [make(c, .09 + i * .03, .14, .008) for i, c in enumerate("BIU")]
            out += [make(c, (a + b) / 2 - .005, .256, .01) for c, a, b in zip("ABCDEFG", edges, edges[1:])]
            head = [(1, current["columns"])] if not first else []
            lines = (head + list(zip(current["at"], current["rows"])))[first and first - 1:][:30]
            for k, (number, cells) in enumerate(lines):
                y = .278 + k * .0222
                out.append(make(str(number), .0095 - .0035 * len(str(number)), y, .007 * len(str(number))))
                for i, v in enumerate(cells):
                    text = str(v).replace("K1", "k1") if number % 5 == 0 else str(v)
                    out.append(make(text if number != lines[-1][0] else text[1:] or "?", edges[i] + .002, y, .02))
            if arrows:
                titles = [b for b in out if b["text"] in COLUMNS]
                for b in titles:
                    out.remove(b)
                out += [make("Item", edges[0] + .002, .278, .02), make("Amount-TCity", edges[1] + .002, .278, .1)]
            return out
        for step, arrows in [(dict(operation="sort", columns=["Amount"], descending=True), False),
                             (dict(operation="filter", column="City", operator="equals", value="York"), True),
                             (dict(operation="calculate", column="Double", expression='col("Amount") * 2'), False)]:
            now = p.advance(self.start, [step])
            frames = [excel(self.start), excel(self.start), excel(now, arrows=arrows), excel(now, arrows=arrows)]
            self.assertEqual(p.evidence(self.table, frames, [step]), dict(seen=28, unclear=0, total=len(now["rows"])), step)
            if step["operation"] != "calculate":
                self.assertEqual([s for s, _ in p.alternatives(self.table, frames)], [[step]])
            scrolled = frames[:3] + [excel(now, first=16)] * 2
            self.assertTrue(p.evidence(self.table, scrolled, [step]), step)
            self.assertIsNone(p.evidence(self.table, [excel(self.start)] * 2 + [excel(self.start)] * 2, [step]))

    def test_fully_visible_sheets_keep_the_strict_check(self):
        small = dict(columns=COLUMNS, rows=self.table["rows"][:12])
        before = shown(p.state(small), size=12, blanks=0)
        self.assertFalse(p.applies(small, [before, before, before]))

    def test_row_numbers_survive_isolated_misreads(self):
        boxes = [dict(b) for b in self.before]
        next(b for b in boxes if b["text"] == "14")["text"] = "74"
        boxes.remove(next(b for b in boxes if b["text"] == "20"))
        seen = p.view(boxes, COLUMNS)
        self.assertEqual([line["number"] for line in seen["lines"]], list(range(2, 31)))


if __name__ == "__main__":
    unittest.main()
