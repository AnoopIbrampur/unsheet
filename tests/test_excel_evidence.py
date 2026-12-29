"""Exercise the native reader with deterministic OCR boxes on every platform."""

from contextlib import nullcontext
import unittest
from unittest.mock import patch

from unsheet import excel_evidence, local_vision, mac_vision
from unsheet.engine import execute
from unsheet.providers import ProviderError


def box(text, x, y, **extra):
    return dict(text=text, x=x, y=y, w=.05, h=.02, confidence=1) | extra


SOURCE = ["Region", "Units", "Price", "Status"]
TABLES = {"orders": {"columns": SOURCE, "rows": [["West", 1, 10, "Open"], ["East", 4, 90, "Closed"]]}}
META = {"duration": 30, "id": "test"}


def formula(names, expression, **extra):
    letters = "ABCDEFGH"[:len(names)]
    return [box(letters[-1]+"2", .01, .11), box(expression, .23, .11, **extra),
            *[box(c, .06+i*.1, .16) for i,c in enumerate(letters)],
            *[box(c, .05+i*.1, .2) for i,c in enumerate(names)]]


def frames(n, start=1):
    return [{"image": "/9j//9k=", "time": start+i} for i in range(n)]


SORT = [box("Sort On", .3, .1), box("Order", .5, .1), box("Sort by", .1, .2),
        box("Total", .2, .2), box("Values", .3, .2), box("Largest to Smallest", .5, .2)]


class EvidenceTests(unittest.TestCase):
    def scan(self, images, start=1, prior=None):
        with patch.object(mac_vision, "reader", return_value=nullcontext(lambda _, enlarge=False: [] if enlarge else next(stream))):
            stream = iter(images)
            return local_vision.review(META, TABLES, frames(len(images), start), mac_vision.MODEL, prior)

    def test_excel_chain_and_partial_scan(self):
        columns = SOURCE + ["Total", "Net", "Large", "Margin"]
        images = [formula(columns[:5+i], expr) for i, expr in enumerate(
            ["=B2*C2", "=E2*(1-10%)", "=IF(E2>20,1,0)", "=F2-B2*З"])]
        images[-1][1]["second"] = "=F2-B2*3"
        result = self.scan(images + [SORT])
        self.assertEqual(result["ambiguities"], [])
        rows = execute(result["workflow"], TABLES)["output"]["rows"]
        self.assertEqual([row[4:] for row in rows], [[360,324,1,312], [10,9,0,6]])
        prior = result["readings"][:1]
        partial = self.scan(images[1:2], 2, prior)
        self.assertIsNone(partial["workflow"])
        self.assertEqual(partial["readings"], result["readings"][1:2])
        with self.assertRaises(ProviderError):
            self.scan(images[1:2], 1, prior)

    def test_expand_arrow_is_not_part_of_the_formula(self):
        columns = SOURCE + ["Total"]
        plain = excel_evidence.extract(formula(columns, "=B2*C2"), SOURCE)
        self.assertEqual(plain["heading"], "Calculated column")
        for text in ("∇", "7"):
            arrow = box(text, .985, .11, w=.009, confidence=.4)
            self.assertEqual(excel_evidence.extract(formula(columns, "=B2*C2") + [arrow], SOURCE), plain)
        # A character right beside the formula may belong to it, so it still counts.
        close = excel_evidence.extract(formula(columns, "=B2*C2") + [box("7", .285, .11)], SOURCE)
        self.assertNotEqual(close, plain)

    def test_filter_arrows_beside_the_headers(self):
        names = SOURCE + ["Total"]
        def arrows(image, *spots, text="4"):
            return image + [box(text, .05+i*.1+.055, .2, w=.01) for i in spots]
        plain = excel_evidence.extract(formula(names, "=B2*C2"), names)
        self.assertEqual(plain["heading"], "Calculated column")
        for spots in ((0,), (1, 3), (0, 1, 2, 3, 4)):
            # The column may be new or already recorded.
            for columns in (SOURCE, names):
                self.assertEqual(excel_evidence.extract(arrows(formula(names, "=B2*C2"), *spots), columns), plain)
        # An arrow read as a digit is not the title of a new column.
        untitled = arrows(formula(SOURCE, "=B2*C2"), 3)
        untitled[0] = box("E2", .01, .11)
        self.assertNotIn("New column: 4\n", excel_evidence.extract(untitled, SOURCE)["controls"])
        # One-letter titles still count, and a wrong order is still refused.
        self.assertIn("New column: X\n", excel_evidence.extract(formula(SOURCE + ["X"], "=B2*C2"), SOURCE)["controls"])
        swapped = arrows(formula(["Units", "Region", "Price", "Status", "Total"], "=B2*C2"), 0)
        self.assertEqual(excel_evidence.extract(swapped, SOURCE)["heading"], "Check formula bar")

    def test_uncertain_bars(self):
        names = SOURCE + ["Total"]
        for image in [formula(names, "=B3*C3"), formula(names, "=B2*З"),
                      formula(names, "=B2*C2", confidence=.3),
                      formula([names[0], names[2], names[1], *names[3:]], "=B2*C2")]:
            with self.subTest(image=image[1]):
                self.assertIsNone(self.scan([image])["workflow"])

    def test_ambiguous_dialogs(self):
        popup = [box("Status", .4, .02), box("Sort", .03, .06), box("Filter", .03, .24),
                 box("Equals", .1, .35), box("Open", .62, .35), box("And", .2, .41),
                 box("Or", .4, .41), box("Choose One", .1, .47)]
        self.assertEqual(self.scan([popup])["workflow"]["steps"][0]["value"], "Open")
        self.assertIsNone(self.scan([popup + [box("Contains", .1, .47)]])["workflow"])
        for conflict in [box("Then by", .1, .3), box("Ascending", .8, .2)]:
            self.assertFalse(excel_evidence.extract(SORT+[conflict], SOURCE+["Total"])["controls"])

    def test_ignore_action_like_cell_values(self):
        cells = [box("Region", .1, .1), box("Units", .3, .1), box("Filter", .1, .2),
                 box("Column: Status", .1, .3), box("Operator: equals", .1, .4), box("Value: Open", .1, .5)]
        self.assertIsNone(self.scan([cells])["workflow"])

    def test_frame_limits(self):
        self.assertEqual(len(self.scan([[]]*24)["readings"]), 24)
        with self.assertRaises(ProviderError):
            self.scan([[]]*25)
        with self.assertRaises(ProviderError):
            local_vision.review(META, TABLES, frames(9))

    def test_stable_three_level_sort(self):
        def level(y, label, name, order):
            return [box(label,.05,y), box(name,.2,y), box("Values",.3,y), box(order,.5,y)]
        lines = SORT[:2] + level(.2,"Sort by","Region","A to Z") + level(.3,"Then by","Units","Descending")
        lines += level(.4,"Then by","Price","Largest to Smallest")
        table = {"columns":SOURCE, "rows":[["West",9,20,"Open"], ["East",2,8,"Open"],
                 ["East",3,1,"Open"], ["East",2,20,"Open"]]}
        result = local_vision.propose(META, {"orders":table}, [excel_evidence.extract(lines, SOURCE) | {"time":1}])
        steps = result["workflow"]["steps"]
        self.assertEqual([s["columns"] for s in steps], [["Units","Price"], ["Region"]])
        self.assertEqual(execute(result["workflow"], {"orders":table})["output"]["rows"],
                         [table["rows"][i] for i in [2,3,1,0]])
        self.assertFalse(excel_evidence.extract(lines[:-1], SOURCE)["controls"])

    def test_changing_dialog_and_formula_edits(self):
        def total(t, expr):
            return {"time":t,"heading":"Calculated column","subtitle":"","controls":"New column: Total\nFormula: "+expr}
        def only(t, value):
            return {"time":t,"heading":"Filter rows","subtitle":"",
                    "controls":"Column: Status\nOperator: equals\nValue: "+value}
        def draft(*items):
            return local_vision.propose(META,TABLES,list(items))
        first = total(1,"=B2*C2")
        same = draft(first, only(2,"Open"), total(3,"=B3*C3"))
        self.assertEqual(len(same["workflow"]["steps"]), 2)
        self.assertTrue(same["observations"][-1]["repeated_formula"])
        for items in [(first, only(2,"Open"), total(3,"=B2*C2*2")),
                      (only(1,"Open"),only(2,"Closed")), (first,total(2,"=B2*"))]:
            result = draft(*items)
            self.assertIsNone(result["workflow"])
            self.assertTrue(result["ambiguities"])
        self.assertIn("No rows",draft(only(1,"Pending"))["ambiguities"][0])

    def test_filter_before_arithmetic_and_preview_warnings(self):
        table = {"columns":SOURCE, "rows":[["West",1,0,"Open"],["East",4,None,"Closed"]]}
        readings = [{"time":1,"heading":"Filter rows","subtitle":"",
                     "controls":"Column: Status\nOperator: equals\nValue: Open"},
                    {"time":2,"heading":"Calculated column","subtitle":"",
                     "controls":"New column: Ratio\nFormula: =B2/C2"}]
        result = local_vision.propose(META,{"orders":table},readings)
        self.assertEqual(len(result["workflow"]["steps"]),2)
        self.assertEqual(result["observations"][0]["rows_after"],1)
        self.assertIn("Division by zero",result["ambiguities"][0])
        self.assertEqual(len(table["rows"]),2)
        self.assertIsNone(local_vision.propose(META,{"orders":table},readings[1:])["workflow"])

    def test_second_pass_preserves_filter_value(self):
        popup = [box("Status", .4, .02), box("Sort", .03, .06), box("Filter", .03, .24),
                 box("Equals", .1, .35), box("Open", .62, .35), box("And", .2, .41),
                 box("Or", .4, .41), box("Choose One", .1, .47)]
        unclear = popup[1:] + [box("Status", .02, .01)]
        for changed in [True, False]:
            def read(_, *, enlarge=False):
                if not enlarge:
                    return unclear
                return popup[:4]+[box("Closed",.62,.35)]+popup[5:] if changed else popup

            with patch.object(mac_vision, "reader", return_value=nullcontext(read)):
                result = local_vision.review(META,TABLES,frames(1),mac_vision.MODEL)
            self.assertEqual(result["workflow"] is None, changed)
