"""Public spreadsheet formats and input limits."""

import csv
import io
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

from unsheet.intake import IntakeError, csv_bytes, list_sheets, parse, profile


def workbook(first_rows, second_rows=None, shared_strings=None, styles=None):
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        sheet_names = ["Sales"] if second_rows is None else ["Sales", "West"]
        entries = "".join(
            f'<sheet name="{name}" sheetId="{index}" r:id="rId{index}"/>'
            for index, name in enumerate(sheet_names, 1)
        )
        archive.writestr(
            "xl/workbook.xml",
            '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{entries}</sheets></workbook>",
        )
        relationships = "".join(
            f'<Relationship Id="rId{index}" Type="urn:spreadsheet/worksheet" '
            f'Target="worksheets/sheet{index}.xml"/>'
            for index in range(1, len(sheet_names) + 1)
        )
        archive.writestr("xl/_rels/workbook.xml.rels", f"<Relationships>{relationships}</Relationships>")
        for index, rows in enumerate((first_rows, second_rows), 1):
            if rows is not None:
                archive.writestr(
                    f"xl/worksheets/sheet{index}.xml", f"<worksheet><sheetData>{rows}</sheetData></worksheet>"
                )
        if shared_strings is not None:
            archive.writestr("xl/sharedStrings.xml", shared_strings)
        if styles is not None:
            archive.writestr("xl/styles.xml", styles)
    return output.getvalue()


class IntakeTests(unittest.TestCase):
    def test_csv_preview_infers_numbers_booleans_and_dates_but_preserves_codes(self):
        table = parse(
            b'\xef\xbb\xbfitem,active,price,id,arrival\r\n"Maple, Large",true,12.5,001,2026-11-18\r\n'
            b'Cedar,false,2,034,\r\n',
            "local.CSV",
        )
        self.assertEqual(table["rows"], [
            ["Maple, Large", True, 12.5, "001", "2026-11-18"],
            ["Cedar", False, 2, "034", None],
        ])
        summary = profile(table, 1)
        self.assertEqual(summary["row_count"], 2)
        self.assertEqual(summary["null_count"], 1)
        self.assertEqual([column["type"] for column in summary["columns"]],
                         ["string", "boolean", "number", "string", "date"])
        self.assertEqual(summary["preview"]["rows"], table["rows"][:1])

    def test_csv_bad_rows_and_headers_are_errors(self):
        for malformed in (b"a,a\n1,2", b"a,\n1,2", b"a,b\n1", b'a,b\n"bad'):
            with self.subTest(malformed=malformed), self.assertRaises(IntakeError):
                parse(malformed, "bad.csv")
        self.assertEqual(parse(b"a,b\n", "empty.csv"), {"columns": ["a", "b"], "rows": []})

    def test_csv_protects_text_formula_prefixes_and_preserves_negative_numbers(self):
        exported = csv_bytes({
            "columns": ["=header", "field", "amount", "text"],
            "rows": [["=formula", "  +formula", -9, "line\nline"], ["@value", "\tdata", 0, None]],
        })
        self.assertEqual(list(csv.reader(io.StringIO(exported.decode()))), [
            ["'=header", "field", "amount", "text"],
            ["'=formula", "'  +formula", "-9", "line\nline"],
            ["'@value", "'\tdata", "0", ""],
        ])

    def test_xlsx_reads_selected_sheet_dates_shared_strings_and_cached_formulas(self):
        header = ('<row><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>Date</t></is></c>'
                  '<c r="C1" t="inlineStr"><is><t>Total</t></is></c></row>')
        first = header + '<row><c r="A2" t="b"><v>1</v></c><c r="C2"><v>10</v></c></row>'
        second = (header + '<row><c r="A2" t="b"><v>0</v></c><c r="B2" s="1"><v>45658</v></c>'
                  '<c r="C2"><f>4+2</f><v>6</v></c></row>')
        data = workbook(
            first, second,
            "<sst><si><r><t>Pen</t></r><r><t>ding</t></r></si></sst>",
            '<styleSheet><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>',
        )
        self.assertEqual(list_sheets(data), ["Sales", "West"])
        self.assertEqual(parse(data, "workbook.xlsx"),
                         {"columns": ["Pending", "Date", "Total"], "rows": [[True, None, 10]]})
        self.assertEqual(parse(data, "workbook.xlsx", "West")["rows"], [[False, "2025-01-01", 6]])
        with self.assertRaisesRegex(IntakeError, "not found"):
            parse(data, "workbook.xlsx", "North")

    def test_xlsx_refuses_formula_without_cached_value(self):
        data = workbook('<row><c t="inlineStr"><is><t>Total</t></is></c></row>'
                        '<row><c><f>4+2</f><v/></c></row>')
        with self.assertRaisesRegex(IntakeError, "no saved value"):
            parse(data, "data.xlsx")

    def test_xlsx_refuses_invalid_archives_and_entity_declarations(self):
        with self.assertRaisesRegex(IntakeError, "valid workbook"):
            parse(b"not a zip file", "broken.xlsx")
        data = workbook('<row><c t="s"><v>0</v></c></row>', shared_strings='<!DOCTYPE sst><sst/>')
        with self.assertRaisesRegex(IntakeError, "document types or entities"):
            parse(data, "data.xlsx")
