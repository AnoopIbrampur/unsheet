"""Score ordered outputs and individual frame readings independently of the reference check."""
from contextlib import nullcontext
import json
import sys
import time
from unittest.mock import patch

from benchmarks.cases import cases
from unsheet import engine, local_vision, mac_vision


def score(case, readings=None, reader=None):
    tables = {"input":case["source"]}
    start = time.monotonic()
    if reader:
        with patch.object(mac_vision, "reader", return_value=nullcontext(reader)):
            review = local_vision.review({"duration":6}, tables, readings, mac_vision.MODEL)
    else:
        review = local_vision.propose({"duration":6}, tables, case["screens"])
    flow = review["workflow"]
    output = engine.execute(flow, tables)["output"] if flow else None
    elapsed = round(1000*(time.monotonic()-start))
    errors = []
    for i, expected in enumerate(case["screens"]):
        found = [r for r in review["readings"] if int(r["time"]//2)==i]
        if not any(all(r[k]==expected[k] for k in ("heading","controls","subtitle")) for r in found):
            errors.append(dict(index=i, found=found))
    return dict(id=case["id"], domain=case["domain"], plan=case["plan"], errors=errors,
                matched=output==case["expected"], proposed=bool(flow), model_and_run_ms=elapsed)


def main():
    tasks=list(cases("--holdout" in sys.argv))
    if "--video" not in sys.argv:
        for task in tasks:
            print(json.dumps(score(task)))
        return
    with mac_vision.reader() as reader:
        count=0
        for line in sys.stdin:
            batch=json.loads(line)
            if batch["id"]!=tasks[count]["id"]:
                raise ValueError("Unexpected video sequence")
            result=score(tasks[count],batch["frames"],reader)
            print(json.dumps(dict(result,width=batch["width"],sample_ms=batch["ms"])),flush=True)
            count+=1
        if count!=len(tasks):
            raise ValueError("Incomplete recording set")


if __name__=="__main__":
    main()
