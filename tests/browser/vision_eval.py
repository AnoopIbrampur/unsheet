"""Optional local vision evaluation. Invoked from formulas.cjs at repository root."""

import json
import os
import sys

from unsheet.engine import execute
from unsheet.local_vision import MODEL, review

tables = {"sales": {"columns": ["Region", "Units", "Price", "Status"], "rows": [
    ["West", 1, 10, "Open"], ["North", 3, 10, "Open"], ["East", 4, 90, "Closed"],
    ["West", 3, 10, "Open"],
]}}
proposal = review({"duration": 10}, tables, json.load(sys.stdin), os.getenv("UNSHEET_EVAL_MODEL", MODEL))
print(proposal["message"], proposal["ambiguities"], proposal["readings"])
workflow = proposal["workflow"]
assert [s["operation"] for s in workflow["steps"]] == ["filter", "calculate", "group_by", "sort"]
assert execute(workflow, tables)["output"] == {"columns": ["Region", "sum_Total"],
                                               "rows": [["West", 40], ["North", 30]]}
print("Exact formula report verified.")
