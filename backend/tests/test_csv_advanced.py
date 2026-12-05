"""Advanced engine features checked against independent plain-Python math."""

import pytest

from app.services import csv_analysis as ca

CSV = """Order ID,Order Date,Branch,Product,Qty,Sales
A1,2026-01-05,North,Laptop,1,100
A1,2026-01-05,North,Mouse,2,20
A2,2026-02-10,South,Laptop,1,110
A3,2026-02-11,South,Phone,3,300
A4,2026-03-01,North,Phone,1,90
A5,2026-04-20,East,Phone,2,180
"""


@pytest.fixture()
def df():
    return ca.load_csv(CSV.encode())


def rows(result):
    return {tuple(r[:-1]) if False else r[0]: r[1:] for r in result["rows"]}


def test_order_level_average_order_value(df):
    r = ca.run_query(df, {
        "operation": "aggregate", "group_by": ["Branch"],
        "metrics": [
            {"name": "s", "column": "Sales", "func": "sum"},
            {"name": "o", "column": "Order ID", "func": "nunique"},
        ],
        "derived_metrics": [{"name": "aov", "expression":
            {"operator": "/", "left": "s", "right": "o"}}],
    })
    got = rows(r)
    assert got["North"] == [210, 2, 105.0]   # 210 / orders A1, A4
    assert got["South"] == [410, 2, 205.0]
    assert got["East"] == [180, 1, 180.0]


def test_time_grain_month_groups_by_month_in_order(df):
    r = ca.run_query(df, {
        "operation": "aggregate", "group_by": ["Order Date"],
        "time_grain": "month",
        "metrics": [{"name": "s", "column": "Sales", "func": "sum"}],
    })
    assert r["rows"] == [
        ["2026-01", 120], ["2026-02", 410], ["2026-03", 90], ["2026-04", 180],
    ]


def test_time_grain_quarter_and_year(df):
    spec = {"operation": "aggregate", "group_by": ["Order Date"],
            "metrics": [{"name": "s", "column": "Sales", "func": "sum"}]}
    q = ca.run_query(df, {**spec, "time_grain": "quarter"})
    assert q["rows"] == [["2026-Q1", 620], ["2026-Q2", 180]]
    y = ca.run_query(df, {**spec, "time_grain": "year"})
    assert y["rows"] == [["2026", 800]]


def test_time_grain_for_row_counts_sorts_chronologically(df):
    r = ca.run_query(df, {"operation": "count_rows",
                          "group_by": ["Order Date"], "time_grain": "month"})
    assert r["rows"] == [["2026-01", 2], ["2026-02", 2],
                         ["2026-03", 1], ["2026-04", 1]]


def test_time_grain_without_a_date_column_is_an_error(df):
    with pytest.raises(ca.CsvAnalysisError, match="date column"):
        ca.run_query(df, {"operation": "aggregate", "group_by": ["Branch"],
                          "time_grain": "month",
                          "metrics": [{"column": "Sales", "func": "sum"}]})


def test_bad_time_grain_is_an_error(df):
    with pytest.raises(ca.CsvAnalysisError, match="time_grain"):
        ca.run_query(df, {"operation": "aggregate",
                          "group_by": ["Order Date"], "time_grain": "decade",
                          "metrics": [{"column": "Sales", "func": "sum"}]})


def test_unknown_spec_keys_are_rejected_not_ignored(df):
    with pytest.raises(ca.CsvAnalysisError, match="having"):
        ca.run_query(df, {"operation": "aggregate", "having": [1],
                          "metrics": [{"column": "Sales", "func": "sum"}]})


def test_pivot_matches_independent_calculation_with_totals(df):
    r = ca.run_query(df, {
        "operation": "pivot", "group_by": ["Branch"],
        "pivot_column": "Product",
        "metrics": [{"name": "s", "column": "Sales", "func": "sum"}],
    })
    assert r["columns"] == ["Branch", "Laptop", "Mouse", "Phone", "Total"]
    by_branch = {row[0]: row[1:] for row in r["rows"]}
    assert by_branch["North"] == [100, 20, 90, 210]
    assert by_branch["South"] == [110, 0, 300, 410]
    assert by_branch["East"] == [0, 0, 180, 180]
    assert by_branch["Total"] == [210, 20, 570, 800]
    assert r["pivot"]["totals"] is True


def test_pivot_with_a_date_grain_columns(df):
    r = ca.run_query(df, {
        "operation": "pivot", "group_by": ["Branch"],
        "pivot_column": "Order Date", "time_grain": "quarter",
        "metrics": [{"name": "s", "column": "Sales", "func": "sum"}],
    })
    assert r["columns"] == ["Branch", "2026-Q1", "2026-Q2", "Total"]
    assert {row[0]: row[1:] for row in r["rows"]}["Total"] == [620, 180, 800]


def test_pivot_of_an_average_has_no_misleading_total(df):
    r = ca.run_query(df, {
        "operation": "pivot", "group_by": ["Branch"],
        "pivot_column": "Product",
        "metrics": [{"name": "m", "column": "Sales", "func": "mean"}],
    })
    assert "Total" not in r["columns"]
    assert r["pivot"]["totals"] is False


@pytest.mark.parametrize("spec,match", [
    ({"operation": "pivot", "group_by": ["Branch"],
      "metrics": [{"column": "Sales", "func": "sum"}]}, "pivot_column"),
    ({"operation": "pivot", "pivot_column": "Product",
      "metrics": [{"column": "Sales", "func": "sum"}]}, "row grouping"),
    ({"operation": "pivot", "group_by": ["Branch"], "pivot_column": "Product",
      "metrics": []}, "at least one metric"),
    ({"operation": "pivot", "group_by": ["Product"],
      "pivot_column": "Product",
      "metrics": [{"column": "Sales", "func": "sum"}]}, "cannot also"),
])
def test_invalid_pivots_fail_clearly(df, spec, match):
    with pytest.raises(ca.CsvAnalysisError, match=match):
        ca.run_query(df, spec)


def test_date_range_and_conditional_metric_together(df):
    r = ca.run_query(df, {
        "operation": "aggregate", "group_by": ["Branch"],
        "filters": [{"column": "Order Date", "op": "between",
                     "value": ["2026-01-01", "2026-02-28"]}],
        "metrics": [
            {"name": "all", "column": "Sales", "func": "sum"},
            {"name": "laptops", "column": "Sales", "func": "sum"},
        ],
        "metric_filters": {"laptops": [
            {"column": "Product", "op": "==", "value": "Laptop"}]},
    })
    got = rows(r)
    assert got["North"] == [120, 100]
    assert got["South"] == [410, 110]
    assert "East" not in got


def test_multi_branch_question_with_year_range_in_filter_and_counts():
    frame = ca.load_csv(
        b"Order ID,Order Date,Region,Customer Type,Payment Method,Returned,Quantity,Sales\n"
        b"1,2024-03-01,North,Retail,Online,No,2,100\n"
        b"2,2024-05-01,North,Retail,Credit Card,Yes,1,50\n"
        b"3,2025-02-01,South,Corporate,Online,No,3,300\n"
        b"4,2023-02-01,South,Corporate,Online,No,3,999\n"
        b"5,2025-06-01,North,Retail,Cash,No,1,10\n"
    )
    not_returned = [{"column": "Returned", "op": "==", "value": "No"}]
    result = ca.run_query(frame, {
        "operation": "aggregate", "group_by": ["Region", "Customer Type"],
        "filters": [
            {"column": "Order Date", "op": "between", "value": ["2024", "2025"]},
            {"column": "Payment Method", "op": "in", "value": ["Online", "Credit Card"]},
        ],
        "metrics": [
            {"name": "sales", "column": "Sales", "func": "sum"},
            {"name": "qty", "column": "Quantity", "func": "sum"},
            {"name": "orders", "column": "Order ID", "func": "nunique"},
            {"name": "returned_orders", "column": "Order ID", "func": "nunique"},
        ],
        "metric_filters": {
            "sales": not_returned, "qty": not_returned, "orders": not_returned,
            "returned_orders": [{"column": "Returned", "op": "==", "value": "Yes"}],
        },
        "derived_metrics": [{"name": "aov", "expression":
            {"operator": "/", "left": "sales", "right": "orders"}}],
    })
    got = {tuple(r[:2]): r[2:] for r in result["rows"]}
    assert got[("North", "Retail")] == [100, 2, 1, 1, 100.0]
    assert got[("South", "Corporate")] == [300, 3, 1, 0, 300.0]
    # counts stay whole numbers (not 0.0) even for groups with no matches
    assert isinstance(got[("South", "Corporate")][3], int)
