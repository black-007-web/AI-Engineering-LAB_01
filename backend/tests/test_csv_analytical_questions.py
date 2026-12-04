"""
The 20 grouped-analysis question patterns (total / average / count of a
measure by one to three dimensions, with a filter), run through the real
CSV engine and compared with an INDEPENDENT plain-Python calculation that
does not use pandas.
"""

import csv
import io
import random
from collections import defaultdict

import pytest

from app.services import csv_analysis as ca
from app.services.csv_service import _planner_prompt


PRODUCTS = ["Laptop", "Phone", "Tablet", "Monitor", "Keyboard", "Mouse"]
REGIONS = ["North", "South", "East", "West", "Central"]
PEOPLE = ["Ava", "Ben", "Cara", "Dev", "Eli"]
CUSTOMERS = ["Retail", "Wholesale", "Corporate"]
PAYMENTS = ["Card", "Cash", "Transfer", "Wallet"]
PROMOS = ["None", "Spring", "Clearance", "Loyalty"]
ORDER_TYPES = ["Online", "In-store"]
RETURNED = ["Yes", "No"]
HEADER = [
    "Order ID", "Product", "Region", "Salesperson", "Customer Type",
    "Payment Method", "Promotion Type", "Order Type", "Returned",
    "Quantity", "Unit Price", "Discount", "Shipping Cost", "Sales",
]


def build_rows(n=600, seed=7):
    rng = random.Random(seed)
    rows = []

    for i in range(n):
        quantity = rng.randint(1, 9)
        price = round(rng.uniform(5, 900), 2)
        discount = round(rng.choice([0, 0.05, 0.1, 0.15, 0.2]), 2)
        shipping = round(rng.uniform(0, 45), 2)

        rows.append({
            "Order ID": f"ORD-{i:05d}",
            "Product": rng.choice(PRODUCTS),
            "Region": rng.choice(REGIONS),
            "Salesperson": rng.choice(PEOPLE),
            "Customer Type": rng.choice(CUSTOMERS),
            "Payment Method": rng.choice(PAYMENTS),
            "Promotion Type": rng.choice(PROMOS),
            "Order Type": rng.choice(ORDER_TYPES),
            "Returned": rng.choice(RETURNED),
            "Quantity": quantity,
            "Unit Price": price,
            "Discount": discount,
            "Shipping Cost": shipping,
            "Sales": round(quantity * price * (1 - discount), 2),
        })

    return rows


ROWS = build_rows()


@pytest.fixture(scope="module")
def df():
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=HEADER)
    writer.writeheader()
    writer.writerows(ROWS)

    return ca.load_csv(buffer.getvalue().encode())


def oracle(group_by, measure, func, filters):
    """Plain-Python reference: {(group values...): value}."""

    buckets = defaultdict(list)

    for row in ROWS:
        if all(str(row[c]) == v for c, v in filters.items()):
            buckets[tuple(row[g] for g in group_by)].append(
                row[measure] if measure else 1
            )

    out = {}

    for key, values in buckets.items():
        if func == "sum":
            out[key] = sum(values)
        elif func == "mean":
            out[key] = sum(values) / len(values)
        else:
            out[key] = len(values)

    return out


def engine(df, group_by, metrics, filters):
    spec = {
        "group_by": group_by,
        "filters": [
            {"column": c, "op": "==", "value": v}
            for c, v in filters.items()
        ],
    }

    if metrics == [("*", "count")]:
        spec["operation"] = "count_rows"
    else:
        spec["operation"] = "aggregate"
        spec["metrics"] = [
            {"column": c, "func": f} for c, f in metrics
        ]

    return ca.run_query(df, spec)


# (id, group_by, [(measure, func)], filters)
QUESTIONS = [
    (1, ["Product", "Region"], [("Sales", "sum")], {"Salesperson": "Ava"}),
    (2, ["Product", "Region"], [("Quantity", "sum")], {"Order Type": "Online"}),
    (3, ["Salesperson", "Product"], [("Sales", "sum")], {"Region": "North"}),
    (4, ["Product", "Customer Type"], [("Sales", "mean")], {"Region": "West"}),
    (5, ["Region", "Payment Method"], [("Sales", "sum")], {"Product": "Laptop"}),
    (6, ["Product", "Payment Method"], [("*", "count")], {"Region": "East"}),
    (7, ["Salesperson", "Customer Type"], [("Quantity", "sum")], {"Product": "Phone"}),
    (8, ["Region", "Promotion Type"], [("Sales", "sum")], {"Salesperson": "Ben"}),
    (9, ["Product", "Region"], [("Discount", "mean")], {"Customer Type": "Retail"}),
    (10, ["Region", "Product"], [("Shipping Cost", "sum")], {"Payment Method": "Card"}),
    (11, ["Product", "Region", "Returned"], [("*", "count")], {"Salesperson": "Cara"}),
    (12, ["Salesperson", "Region"], [("Sales", "sum")], {"Product": "Tablet"}),
    (13, ["Product", "Customer Type"], [("Unit Price", "mean")], {"Region": "South"}),
    (14, ["Product", "Payment Method"], [("Sales", "sum")], {"Returned": "Yes"}),
    (15, ["Region", "Product"], [("Quantity", "sum")], {"Promotion Type": "Spring"}),
    (16, ["Salesperson", "Customer Type"], [("Sales", "sum")], {"Payment Method": "Cash"}),
    (17, ["Region", "Product"], [("*", "count")], {"Promotion Type": "Clearance"}),
    (18, ["Product", "Region"], [("Shipping Cost", "mean")], {"Customer Type": "Corporate"}),
    (19, ["Region", "Salesperson"], [("Sales", "sum")], {"Payment Method": "Transfer"}),
    (20, ["Product", "Region"], [("Sales", "sum"), ("Quantity", "sum")], {"Returned": "No"}),
]


@pytest.mark.parametrize(
    "qid,group_by,metrics,filters",
    QUESTIONS,
    ids=[f"Q{q[0]}" for q in QUESTIONS],
)
def test_grouped_question_matches_independent_calculation(
    df, qid, group_by, metrics, filters
):
    result = engine(df, group_by, metrics, filters)

    # every group is returned (nothing silently dropped by a row cap)
    assert result["truncated"] is False

    got = {}

    for row in result["rows"]:
        got[tuple(row[: len(group_by)])] = row[len(group_by):]

    for index, (measure, func) in enumerate(metrics):
        expected = oracle(
            group_by,
            None if measure == "*" else measure,
            func,
            filters,
        )

        assert set(got) == set(expected), f"Q{qid}: different groups"

        for key, value in expected.items():
            # the engine reports values rounded to 6 decimal places
            assert got[key][index] == pytest.approx(value, abs=1e-6), (
                f"Q{qid} {key}"
            )

    # the filter really was applied to the data
    expected_rows = sum(
        1 for row in ROWS
        if all(str(row[c]) == v for c, v in filters.items())
    )
    assert result["filtered_rows"] == expected_rows
    assert result["total_rows"] == len(ROWS)


def test_filter_value_matching_ignores_case(df):
    lower = engine(df, ["Product"], [("Sales", "sum")], {"Region": "north"})
    exact = engine(df, ["Product"], [("Sales", "sum")], {"Region": "North"})

    assert lower["rows"] == exact["rows"]


def test_value_that_does_not_exist_is_visible_not_silent(df):
    result = engine(df, ["Product"], [("Sales", "sum")], {"Region": "Mars"})

    assert result["filtered_rows"] == 0
    assert result["rows"] == []


def test_planner_is_shown_the_real_values_of_low_cardinality_columns(df):
    profile = ca.profile(df)
    columns = {c["name"]: c for c in profile["columns"]}

    assert columns["Order Type"]["values"] == ["In-store", "Online"]
    assert columns["Returned"]["values"] == ["No", "Yes"]
    assert "values" not in columns["Order ID"]      # 600 distinct ids
    assert "values" not in columns["Sales"]          # numeric

    prompt = _planner_prompt("total quantity for online orders", profile)

    assert '"Online"' in prompt and '"Yes"' in prompt
