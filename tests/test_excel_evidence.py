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
        with patch.object(mac_vision, "reader", return_value=nullcontext(lambda _: next(stream))):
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
