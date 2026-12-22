"""Frozen synthetic tasks. No Unsheet imports or model-generated answers."""
from itertools import permutations
import json
import random
import sys

DOMAINS = [
    ("Accounting", "Invoice", "Ledger", "Balance", "Tax"),
    ("Inventory", "Item", "Depot", "Units", "Reserve"),
    ("Sales", "Order", "Region", "Revenue", "Bonus"),
    ("Payroll", "Employee", "Team", "Wages", "Overtime"),
    ("Operations", "Ticket", "Site", "Minutes", "Delay"),
    ("Finance", "Trade", "Fund", "Cost", "Fee"),
]


def cases(holdout=False):
    rng = random.Random(30971)
    plans = list(permutations("fsdcrb", 3))
    plans.extend(pair + ("g",) for pair in permutations("fsdcrb", 2))
    rng.shuffle(plans)
    for i, plan in enumerate(plans):
        domain, key, group, amount, extra = DOMAINS[i % 6]
        limit = rng.randrange(11, 45)
        columns = [key, group, amount, extra, "Owner"]
        data = [[100 + j % 13, rng.choice(["East", "West", "Central"]),
                 rng.randint(1, 100), rng.randint(1, 20), rng.choice([None, "Lee", "Sam"])]
                for j in range(24)]
        source = dict(columns=columns.copy(), rows=data)
        rows = [r.copy() for r in data]
        fields = {
            "f": ("Filter rows", f"Column: {amount}\nOperator: Greater than\nValue: {limit}"),
            "s": ("Sort range", f"Column: {amount}\nOrder: Descending"),
            "d": ("Remove duplicates", f"Column: {key}"),
            "c": ("Calculated column", "New column: Combined\nFormula: =C2+D2"),
            "r": ("Rename column", f"Column: {group}\nNew name: Division"),
            "b": ("Fill missing", "Column: Owner\nValue: Pending"),
        }
        screens = []
        for action in plan:
            if action == "f":
                rows = [r for r in rows if r[2] > limit]
            elif action == "s":
                rows.sort(key=lambda r: -r[2])
            elif action == "d":
                rows = list({r[0]: next(x for x in rows if x[0] == r[0]) for r in rows}.values())
            elif action == "c":
                columns.append("Combined")
                for r in rows:
                    r.append(r[2]+r[3])
            elif action == "r":
                columns[1] = "Division"
            elif action == "b":
                for r in rows:
                    r[4] = r[4] or "Pending"
            elif action == "g":
                metric = len(columns)-1 if "Combined" in columns else 2
                fields["g"] = ("Group by", f"Group by: {columns[1]}\nColumn: {columns[metric]}\nFunction: Sum\nAlias: Total")
                totals = {}
                for r in rows:
                    totals[r[1]] = totals.get(r[1], 0) + r[metric]
                columns, rows = [columns[1], "Total"], [[k,v] for k,v in totals.items()]
            heading, controls = fields[action]
            screens.append(dict(heading=heading, subtitle="", controls=controls, time=len(screens)*2+1))
        if (i >= 108) == holdout:
            yield dict(id=i, domain=domain, plan="".join(plan), screens=screens, source=source,
                       expected=dict(columns=columns, rows=rows))


if __name__ == "__main__":
    print(json.dumps([{k:c[k] for k in ("id","domain","screens")} for c in cases("--holdout" in sys.argv)]))
