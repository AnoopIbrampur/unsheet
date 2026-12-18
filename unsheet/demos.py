"""Deterministic Unsheet demos with expected results calculated independently."""

from datetime import date, timedelta
from decimal import Decimal
from random import Random

from .intake import csv_bytes

_SALES_COLUMNS = [
    "transaction_id", "customer_id", "order_date", "product", "region", "quantity",
    "unit_price", "discount", "status", "sales_rep",
]
_REGIONS = ("Northeast", "Midwest", "South", "West", None)
_PRODUCTS = ("Trail jacket", "City backpack", "Travel mug", "Packing cubes")
_REPS = ("Jamie Kim", "Cameron Frost", "Taylor Park", "Morgan Bell")


def _table(columns, rows):
    return {"columns": list(columns), "rows": rows}


def _step(operation, **parameters):
    return {"operation": operation, **parameters}


def _filter(column, operator, value=None):
    return _step("filter", column=column, operator=operator, value=value)


def _agg(column, function, alias):
    return {"column": column, "function": function, "alias": alias}


def _workflow(name, summary, inputs, steps, assumptions):
    return {
        "name": name,
        "summary": summary,
        "inputs": [{"id": key, "required_columns": columns} for key, columns in inputs.items()],
        "steps": steps,
        "assumptions": assumptions,
        "warnings": [],
    }


def _sales():
    rng = Random(2191)
    rows = []
    totals = {}
    for index in range(5_800):
        region = rng.choice(_REGIONS)
        region_raw = rng.choice((region, region and region.upper(), region and f" {region.lower()} "))
        order = date(2026, 11, 1) + timedelta(days=index % 28)
        quantity = rng.randint(1, 8)
        unit_cents = rng.choice((1599, 2800, 6450, 11995))
        discount_percent = rng.choice((0, 0, 0, 5, 10, 15))
        status = rng.choices(("Completed", "Cancelled", "Pending"), (82, 11, 7))[0]
        rows.append([
            f"TX-{index + 1:06d}",
            f"C-{rng.randint(1, 900):04d}",
            order.strftime("%m/%d/%Y") if index % 7 == 0 else order.isoformat(),
            rng.choice(_PRODUCTS),
            region_raw,
            quantity,
            unit_cents / 100,
            discount_percent / 100,
            status,
            rng.choice(_REPS),
        ])
        if status != "Cancelled":
            key = region or "Unknown"
            totals[key] = totals.get(key, 0) + quantity * unit_cents * (100 - discount_percent)
    rows.extend(rows[index].copy() for index in range(0, len(rows), 40))
    output = [
        [region, float(Decimal(value) / 10_000)]
        for region, value in sorted(totals.items(), key=lambda item: -item[1])
    ]
    steps = [
        _step("drop_duplicates", columns=["transaction_id"]),
        _step("trim", columns=["region"]),
        _step("title", columns=["region"]),
        _step("fill_missing", column="region", value="Unknown"),
        _filter("status", "not_equals", "Cancelled"),
        _step("calculate", column="net_revenue", expression="quantity * unit_price * (1 - discount)"),
        _step("group_by", columns=["region"], aggregations=[_agg("net_revenue", "sum", "revenue")]),
        _step("sort", columns=["revenue"], descending=True),
    ]
    required = ["transaction_id", "region", "quantity", "unit_price", "discount", "status"]
    return (
        {"sales": _table(_SALES_COLUMNS, rows)},
        _table(["region", "revenue"], output),
        _workflow("Weekly sales reporting", "Summarize net sales revenue by region.",
                  {"sales": required}, steps,
                  ["Keep the first transaction with each ID.", "Pending sales are included."]),
    )


def _reconciliation():
    rng = Random(447)
    customer_columns = ["customer_id", "segment"]
    transaction_columns = ["transaction_id", "customer_id", "status", "revenue"]
    segments = ("Small business", "Mid-market", "Enterprise")
    customers = {f"C-{index:04d}": rng.choice(segments) for index in range(1, 301)}
    transactions = []
    customer_totals = {}
    for index in range(1, 1401):
        customer_id = f"C-{rng.randint(1, 310):04d}"
        status = rng.choice(("Completed", "Completed", "Completed", "Cancelled", "Pending"))
        revenue = rng.randint(10, 279) * 25
        transactions.append([f"R-{index:04d}", customer_id, status, revenue])
        if status == "Completed":
            customer_totals[customer_id] = customer_totals.get(customer_id, 0) + revenue
    expected_by_segment = {}
    for customer_id, revenue in customer_totals.items():
        segment = customers.get(customer_id, "Unmatched")
        count, total = expected_by_segment.get(segment, (0, 0))
        expected_by_segment[segment] = (count + 1, total + revenue)
    steps = [
        _filter("status", "equals", "Completed"),
        _step("join", right="customers", left_on=["customer_id"], right_on=["customer_id"], how="left"),
        _step("fill_missing", column="segment", value="Unmatched"),
        _step("group_by", columns=["segment", "customer_id"],
              aggregations=[_agg("revenue", "sum", "lifetime_revenue")]),
        _step("group_by", columns=["segment"],
              aggregations=[_agg(None, "count", "customers"), _agg("lifetime_revenue", "sum", "revenue")]),
        _step("sort", columns=["segment"]),
    ]
    return (
        {
            "transactions": _table(transaction_columns, transactions),
            "customers": _table(customer_columns, [list(item) for item in customers.items()]),
        },
        _table(["segment", "customers", "revenue"],
               [[segment, *counts] for segment, counts in sorted(expected_by_segment.items())]),
        _workflow("Customer reconciliation", "Link orders to customers and summarize completed sales.",
                  {"transactions": ["customer_id", "status", "revenue"], "customers": customer_columns},
                  steps, ["Orders with no matching customer are retained in the Unmatched segment."]),
    )


def _invoices():
    rng = Random(615)
    columns = ["invoice_id", "vendor", "amount", "payment_date", "due_date", "status"]
    names = ("Maple Office", "Fairview Supply", "Fieldstone Studio", "Cedar Electric")
    rows = []
    outstanding = []
    for index in range(1, 401):
        vendor = rng.choice(names)
        due = date(2026, 12, 1) + timedelta(days=rng.randint(0, 30))
        paid = rng.random() < 0.75
        payment = (due - timedelta(days=rng.randint(0, 10))).isoformat() if paid else None
        row = [
            f"INV-{index:05d}", vendor, rng.randint(500, 65_000), payment,
            due.isoformat(), "Paid" if paid else "Outstanding",
        ]
        rows.append([row[0], f" {vendor.upper()} ", *row[2:]])
        if not paid:
            outstanding.append(row)
        if index % 13 == 0:
            rows.append(rows[-1].copy())
    steps = [
        _step("drop_duplicates", columns=["invoice_id"]),
        _step("trim", columns=["vendor"]),
        _step("title", columns=["vendor"]),
        _filter("payment_date", "is_null"),
        _step("sort", columns=["due_date"]),
    ]
    return (
        {"invoices": _table(columns, rows)},
        _table(columns, sorted(outstanding, key=lambda row: row[4])),
        _workflow("Outstanding invoices", "Deduplicate invoices and list items with no payment date.",
                  {"invoices": ["invoice_id", "vendor", "payment_date", "due_date"]},
                  steps, ["A blank payment date places an invoice on the outstanding report."]),
    )


def _basketball():
    rng = Random(771)
    columns = [
        "player_id", "player_name", "team", "games_played", "minutes", "points", "assists",
        "rebounds", "turnovers", "field_goal_attempts", "free_throw_attempts",
    ]
    output_columns = ["player_name", "team", "points_per_game", "assist_turnover", "true_shooting"]
    firsts = ["Avery", "Drew", "Parker", "Jules", "Casey", "Quinn", "Robin", "Reese", "Tatum", "Kendall"]
    lasts = ["Blake", "Reyes", "Lane", "Ford", "Hale", "Novak", "Chen", "West"]
    rows = []
    expected = []
    for index in range(80):
        name = f"{firsts[index % len(firsts)]} {lasts[index // len(firsts)]}"
        team = ("Falcons", "Comets", "Wolves", "Owls", "Bears")[index % 5]
        games = rng.randint(4, 32)
        attempts = rng.randint(4, 19) * games
        free_throws = rng.randint(1, 7) * games
        points = int(attempts * rng.uniform(0.68, 1.09) + free_throws * 0.85)
        assists = rng.randint(0, 7) * games
        turnovers = rng.randint(1, 5) * games
        rows.append([
            f"P-{index + 1:03d}", name, team, games, rng.randint(7, 31) * games,
            points, assists, rng.randint(1, 14) * games, turnovers, attempts, free_throws,
        ])
        if games >= 15:
            ppg = float(Decimal(points) / games)
            assist_ratio = float(Decimal(assists) / turnovers)
            shooting = float(Decimal(points * 50) / (attempts * 100 + free_throws * 44))
            expected.append([name, team, ppg, assist_ratio, shooting])
    steps = [
        _filter("games_played", "greater_than_or_equal", 15),
        _step("calculate", column="points_per_game", expression="points / games_played"),
        _step("calculate", column="assist_turnover", expression="assists / turnovers"),
        _step("calculate", column="true_shooting",
              expression="points / (2 * (field_goal_attempts + 0.44 * free_throw_attempts))"),
        _step("sort", columns=["points_per_game"], descending=True),
        _step("select", columns=output_columns),
    ]
    required = [
        "player_name", "team", "points", "games_played", "assists", "turnovers",
        "field_goal_attempts", "free_throw_attempts",
    ]
    return (
        {"players": _table(columns, rows)},
        _table(output_columns, sorted(expected, key=lambda row: -row[2])),
        _workflow("Basketball scouting", "Rank eligible players with per-game and efficiency stats.",
                  {"players": required}, steps, ["Players need at least 15 games to qualify."]),
    )


_DEMOS = {
    "sales": {
        "name": "Weekly sales reporting",
        "description": "Clean 5,945 transactions and calculate net revenue by region.",
        "prompt": "Remove duplicate transactions, normalize regions, fill missing regions with Unknown, "
                  "remove cancelled orders, calculate net revenue and total it by region.",
        "input_ids": ["sales"],
        "build": _sales,
    },
    "reconciliation": {
        "name": "Customer reconciliation",
        "description": "Reconcile orders and customer segments, including unmatched customer IDs.",
        "prompt": "Join orders with customers by customer ID and summarize completed sales by segment. "
                  "Include unmatched customers as their own segment.",
        "input_ids": ["transactions", "customers"],
        "build": _reconciliation,
    },
    "invoices": {
        "name": "Outstanding invoices",
        "description": "Deduplicate invoice records and report invoices with missing payment dates.",
        "prompt": "Remove duplicate invoice IDs, standardize vendor names, and list invoices with no payment date.",
        "input_ids": ["invoices"],
        "build": _invoices,
    },
    "basketball": {
        "name": "Basketball scouting",
        "description": "Rank eligible players with points per game, assist-to-turnover and true shooting.",
        "prompt": "Keep players with at least 15 games, calculate per-game and efficiency metrics, "
                  "and rank by points per game.",
        "input_ids": ["players"],
        "build": _basketball,
    },
}


def list_demos():
    """List available demos without loading any rows."""
    return [
        {"id": key, **{field: demo[field] for field in ("name", "description", "prompt", "input_ids")}}
        for key, demo in _DEMOS.items()
    ]


def load_demo(demo_id):
    """Build fresh synthetic tables and a verified workflow definition."""
    if demo_id not in _DEMOS:
        raise ValueError("Demonstration not found.")
    spec = _DEMOS[demo_id]
    inputs, expected, workflow = spec["build"]()
    return {
        "id": demo_id,
        "name": spec["name"],
        "description": spec["description"],
        "prompt": spec["prompt"],
        "input_ids": spec["input_ids"].copy(),
        "inputs": inputs,
        "expected": expected,
        "workflow": workflow,
    }


def write_examples(directory):
    """Write the synthetic source datasets, expected CSVs, and workflow definitions."""
    import json

    target = directory
    for group in ("datasets", "expected_outputs", "workflows"):
        (target / group).mkdir(parents=True, exist_ok=True)
    for spec in list_demos():
        demo = load_demo(spec["id"])
        for input_id, table in demo["inputs"].items():
            (target / "datasets" / f"{demo['id']}-{input_id}.csv").write_bytes(csv_bytes(table))
        (target / "expected_outputs" / f"{demo['id']}.csv").write_bytes(csv_bytes(demo["expected"]))
        (target / "workflows" / f"{demo['id']}.json").write_text(
            json.dumps(demo["workflow"], indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    from pathlib import Path

    write_examples(Path("examples"))
