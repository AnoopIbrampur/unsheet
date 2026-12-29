import unittest

from unsheet import engine, reuse
from unsheet.sql import SqlExportError, export_sql


def flow(*steps, columns=("Item", "Amount", "City")):
    return dict(name="Test", inputs=[dict(id="input", required_columns=list(columns))], steps=list(steps))


def sheet(*rows, columns=("Item", "Amount", "City")):
    return dict(columns=list(columns), rows=[list(r) for r in rows])


ROWS = sheet(["a", 97, "York"], ["b", 112, "Leeds"], ["c", 300, "York"], ["d", 12, "Leeds"])
CUT = dict(operation="filter", column="Amount", operator="greater_than_or_equal", value=112)


class Cutoffs(unittest.TestCase):
    def test_interval_comes_from_the_recording(self):
        gap, = reuse.gaps(flow(CUT), {"input": ROWS})
        self.assertEqual((gap["hidden"], gap["kept"], gap["keeps"]), (97, 112, "high"))
        for operator, value, good in [("greater_than_or_equal", 100, True), ("greater_than_or_equal", 112, True),
                                      ("greater_than", 97, True), ("greater_than_or_equal", 97, False),
                                      ("greater_than", 112, False), ("less_than", 100, False)]:
            self.assertEqual(reuse.fits(gap, operator, value), good, (operator, value))

    def test_low_side(self):
        gap, = reuse.gaps(flow(dict(CUT, operator="less_than_or_equal", value=97)), {"input": ROWS})
        self.assertEqual((gap["hidden"], gap["kept"], gap["keeps"]), (112, 97, "low"))
        self.assertTrue(reuse.fits(gap, "less_than", 100))
        self.assertFalse(reuse.fits(gap, "less_than", 97))

    def test_controls_that_were_read_need_no_question(self):
        self.assertEqual(reuse.gaps(flow(CUT), {"input": ROWS}, start=1), [])

    def test_ask_only_when_a_new_row_depends_on_it(self):
        found = reuse.gaps(flow(CUT), {"input": ROWS})
        clear = {"input": sheet(["x", 97, "York"], ["y", 112, "York"], ["z", None, "York"])}
        self.assertEqual(reuse.undecided(flow(CUT), clear, found), [])
        question, = reuse.undecided(flow(CUT), {"input": sheet(["x", 98, "York"], ["y", 111, "York"])}, found)
        self.assertEqual(question["rows"], 2)
        self.assertIn(dict(operator="greater_than_or_equal", value=100), question["suggestions"])

    def test_answer_must_match_the_recording(self):
        found = reuse.gaps(flow(CUT), {"input": ROWS})
        with self.assertRaisesRegex(engine.WorkflowError, "kept 112 and hid 97"):
            reuse.settle(flow(CUT), found, 0, "greater_than_or_equal", 90)
        for bad in (True, None, "100", float("nan")):
            with self.assertRaises(engine.WorkflowError):
                reuse.settle(flow(CUT), found, 0, "greater_than_or_equal", bad)
        settled, left = reuse.settle(flow(CUT), found, 0, "greater_than_or_equal", 100)
        self.assertEqual((settled["steps"][0]["value"], left), (100, []))
        self.assertEqual(CUT["value"], 112)
        with self.assertRaises(engine.WorkflowError):
            reuse.settle(settled, left, 0, "greater_than_or_equal", 100)

    def test_cutoff_on_a_calculated_column(self):
        steps = [dict(operation="calculate", column="Due", expression='col("Amount") - 100'),
                 dict(operation="filter", column="Due", operator="greater_than", value=0)]
        gap, = reuse.gaps(flow(*steps), {"input": ROWS}, start=1)
        self.assertEqual((gap["hidden"], gap["kept"]), (-3, 12))
        self.assertEqual(reuse.suggestions(gap)[0], dict(operator="greater_than", value=0))

    def test_suggestions_always_fit(self):
        for low in (-40, -1, 0, 3, 97, 995, 12000):
            for width in (1, 2, 7, 40, 900):
                for keeps in ("high", "low"):
                    ends = (low, low + width)
                    gap = dict(keeps=keeps, hidden=ends[keeps == "low"], kept=ends[keeps == "high"])
                    found = reuse.suggestions(gap)
                    self.assertTrue(found, gap)
                    self.assertTrue(all(reuse.fits(gap, s["operator"], s["value"]) for s in found), gap)


class Lookups(unittest.TestCase):
    step = dict(operation="lookup", column="First", source="Item", key="Item", right="input",
                result="Amount", start_row=2, end_row=5)

    def test_whole_sheet_range_grows(self):
        grown, notes = reuse.extend(flow(self.step), {"input": ROWS})
        self.assertNotIn("end_row", grown["steps"][0])
        self.assertEqual(notes, [])
        longer = {"input": sheet(*ROWS["rows"], ["e", 5, "York"])}
        with self.assertRaises(engine.WorkflowError):
            engine.execute(flow(self.step), longer)
        self.assertEqual(engine.execute(grown, longer)["output"]["rows"][-1][-1], 5)

    def test_partial_range_stays_fixed(self):
        kept, notes = reuse.extend(flow(dict(self.step, end_row=3)), {"input": ROWS})
        self.assertEqual(kept["steps"][0]["end_row"], 3)
        self.assertIn("row 3", notes[0])


class ExcelSemantics(unittest.TestCase):
    def run_steps(self, table, *steps):
        return engine.execute(reuse.excel(flow(*steps)), {"input": table})["output"]["rows"]

    def test_case_and_mixed_cells(self):
        table = sheet(["a", 5, "York"], ["b", "n/a", "YORK"], ["c", None, "Leeds"], ["d", 9, "leeds"])
        pick = lambda *s: "".join(r[0] for r in self.run_steps(table, *s))
        self.assertEqual(pick(dict(operation="filter", column="City", operator="equals", value="york")), "ab")
        self.assertEqual(pick(dict(operation="filter", column="Amount", operator="greater_than", value=5)), "d")
        self.assertEqual(pick(dict(operation="drop_duplicates", columns=["City"])), "ac")
        self.assertEqual(pick(dict(operation="sort", columns=["Amount"])), "adbc")
        self.assertEqual(pick(dict(operation="sort", columns=["Amount"], descending=True)), "bdac")
        self.assertEqual(pick(dict(operation="sort", columns=["City"])), "cdab")

    def test_blank_counts_as_zero_only_for_excel(self):
        table = sheet(["a", None, "York"])
        step = dict(operation="calculate", column="More", expression='col("Amount") + 2')
        self.assertEqual(self.run_steps(table, step)[0][-1], 2)
        self.assertIsNone(engine.execute(flow(step), {"input": table})["output"]["rows"][0][-1])

    def test_default_behavior_is_unchanged(self):
        table = sheet(["a", 5, "York"], ["b", 6, "YORK"])
        step = dict(operation="filter", column="City", operator="equals", value="York")
        self.assertEqual(len(engine.execute(flow(step), {"input": table})["output"]["rows"]), 1)

    def test_sql_refuses_what_it_cannot_reproduce(self):
        with self.assertRaisesRegex(SqlExportError, "Excel"):
            export_sql(reuse.excel(flow(CUT)))


if __name__ == "__main__":
    unittest.main()
