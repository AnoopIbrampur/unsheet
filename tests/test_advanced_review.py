"""Integration tests for multi-sheet and visible macro recording reviews."""
import csv
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.sax.saxutils import escape
from zipfile import ZipFile

from test_intake import workbook
from test_server import serving
from unsheet import engine, intake, local_vision
from unsheet.excel_evidence import extract
from test_excel_evidence import formula


ROOT = Path(__file__).resolve().parents[1]/"examples"


def synthetic_book():
    def sheet(name):
        with (ROOT/"datasets"/name).open() as stream:
            return "".join("<row>" + "".join(
                f"<c><v>{x}</v></c>" if x.isdigit() else
                f'<c t="inlineStr"><is><t>{escape(x)}</t></is></c>' for x in row) + "</row>"
                for row in csv.reader(stream))
    binary = BytesIO(workbook(sheet("advanced.csv"),sheet("territories.csv")))
    with ZipFile(binary,"a") as archive:
        archive.writestr("xl/vbaProject.bin",b"Opaque inert placeholder. Never interpret this part.")
    return binary.getvalue()


def reading(t,heading,controls):
    return dict(time=t,heading=heading,controls=controls,subtitle="")


def chain(expr):
    return [reading(1,"Calculated column","New column: Region\nFormula: "+expr),
            reading(4,"Macro",'Sub Clean()\nRange("A1").CurrentRegion.RemoveDuplicates Columns:=1, Header:=xlYes\n'
                    'Range("A1").CurrentRegion.AutoFilter Field:=4, Criteria1:="Open"\nEnd Sub'),
            reading(7,"PivotTable","Rows: Region\nColumns: Quarter\nValues: Sum of Sales")]


class AdvancedReviewTests(unittest.TestCase):
    def setUp(self):
        self.tables = {name:intake.parse((ROOT/"datasets"/file).read_bytes(),file)
                       for name,file in [("Orders","advanced.csv"),("Rates","territories.csv")]}

    def test_rebind_and_verify_all_operations(self):
        for expr in ["=XLOOKUP(B2,Rates!A:A,Rates!B:B)", "=VLOOKUP(B2,Rates!$A$2:$B$4,2,FALSE)",
                     "=INDEX(Rates!B:B,MATCH(B2,Rates!A:A,0))"]:
            with self.subTest(expr=expr):
                draft = local_vision.propose({"duration":9},self.tables,chain(expr))
                flow = draft["workflow"]
                self.assertEqual([s["operation"] for s in flow["steps"]],
                                 ["lookup","drop_duplicates","filter","pivot"])
                self.assertEqual(flow["expected_output_schema"],["Region","Q1","Q2"])
                self.assertEqual(engine.execute(flow,self.tables)["output"]["rows"],
                                 [["East",160,55],["West",90,85]])
                fresh = dict(self.tables)
                fresh["Orders"] = {"columns":self.tables["Orders"]["columns"],
                                   "rows":[[800,"BY","Q3","Open",73],[801,"AX","Q3","Open",13]]}
                self.assertEqual(engine.execute(flow,fresh)["output"],
                                 {"columns":["Region","Q3"],"rows":[["West",73],["East",13]]})

    def test_opaque_or_partial_procedure_blocks_partial_draft(self):
        for bad in [reading(4,"Review macro",""),reading(4,"Macro","Sub A()\nUnknown\nEnd Sub"),
                    reading(4,"Review PivotTable",""),reading(4,"PivotTable","Values: Sum of Sales")]:
            rows = chain("=XLOOKUP(B2,Rates!A:A,Rates!B:B)")
            rows[1] = bad
            draft = local_vision.propose({"duration":9},self.tables,rows)
            self.assertIsNone(draft["workflow"])
            self.assertTrue(draft["ambiguities"])
        for expr in ["=VLOOKUP(B2,Rates!A:B,2,TRUE)", "=XLOOKUP(B2,Other!A:A,Other!B:B)"]:
            self.assertIsNone(local_vision.propose({"duration":9},self.tables,chain(expr))["workflow"])

    def test_bar_checks_key_and_not_lookup_range(self):
        cols = self.tables["Orders"]["columns"]
        for row, heading in [(2,"Calculated column"),(3,"Check formula bar")]:
            boxes = formula(cols+["Region"],f"=VLOOKUP(B{row},Rates!$A$2:$B$99,2,FALSE)")
            self.assertEqual(extract(boxes,cols)["heading"],heading)

    def test_xlsm_is_data_only_and_primary_is_explicit(self):
        with TemporaryDirectory() as directory, serving(directory) as call:
            _, sample = call("POST","/api/recordings/example?example=advanced")
            path = "/api/recordings/"+sample["recording"]["id"]+"/propose"
            code, orders = call("POST","/api/files?name=synthetic.xlsm",synthetic_book())
            self.assertEqual(code,201)
            self.assertEqual(orders["sheets"],["Sales","West"])
            _, rates = call("POST","/api/files/"+orders["id"]+"/sheet",{"sheet":"West"})
            body = {"inputs":{"West":rates["id"],"Sales":orders["id"]},"primary":"Sales",
                    "expected_id":sample["expected"]["id"],"readings":chain("=XLOOKUP(B2,West!A:A,West!B:B)")}
            code, review = call("POST",path,body)
            self.assertEqual(code,200)
            self.assertTrue(review["reference_check"]["matched"])
            code, run = call("POST","/api/runs",dict(inputs=body["inputs"],workflow=review["workflow"],
                                                    expected_id=body["expected_id"]))
            self.assertEqual(code,201)
            self.assertTrue(run["validation"]["matched"])
            self.assertEqual(call("POST",path,body | {"primary":"missing"})[0],422)

    def test_pivot_build_is_one_operation_without_dropping_incompatible_fields(self):
        rows = chain("=XLOOKUP(B2,Rates!A:A,Rates!B:B)")
        setup = [reading(5,"Review PivotTable","Rows: Region"),
                 reading(6,"Review PivotTable","Rows: Region\nColumns: Quarter")]
        rows[2:2] = setup
        result = local_vision.propose({"duration":9},self.tables,rows)
        self.assertEqual(len(result["workflow"]["steps"]),4)
        self.assertFalse(result["ambiguities"])
        for conflict in ("Rows: Status", "Rows: Region\nFilters: Status", ""):
            rows[2]["controls"] = conflict
            self.assertIsNone(local_vision.propose({"duration":9},self.tables,rows)["workflow"])

    def test_caption_bindings_and_partial_bar(self):
        expr = "=VLOOKUP(B2,Rates!A:B,2,FALSE)"
        rows = chain(expr)
        rows[0] = reading(1,"Calculate Region "+expr,"")
        self.assertEqual(local_vision.propose({"duration":9},self.tables,rows)["workflow"]["steps"][0]["operation"],
                         "lookup")
        cols = self.tables["Orders"]["columns"]
        lines = formula(cols+["Region"],expr)
        lines[0]["text"] = "fx"
        self.assertEqual(extract(lines,cols)["heading"],"Check formula bar")
