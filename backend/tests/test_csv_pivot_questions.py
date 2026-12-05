"""
The 20 grouped questions answered as cross-tab (pivot) tables, compared with
an independent plain-Python calculation: every cell, row total and grand total.
"""

import pytest

from app.services import csv_analysis as ca
from tests.test_csv_analytical_questions import QUESTIONS, ROWS, df, oracle  # noqa: F401


def pivot_spec(group_by, metrics, filters):
    rows = [group_by[0]] + group_by[2:]
    named = []
    for index, (column, func) in enumerate(metrics):
        named.append({
            "name": f"m{index}",
            "column": column if column != "*" else "*",
            "func": "count" if column == "*" else func,
        })
    return {
        "operation": "pivot",
        "group_by": rows,
        "pivot_column": group_by[1],
        "metrics": named,
        "filters": [
            {"column": c, "op": "==", "value": v} for c, v in filters.items()
        ],
    }


@pytest.mark.parametrize(
    "qid,group_by,metrics,filters", QUESTIONS, ids=[f"Q{q[0]}" for q in QUESTIONS]
)
def test_question_as_pivot_matches_independent_calculation(
    df, qid, group_by, metrics, filters  # noqa: F811
):
    result = ca.run_query(df, pivot_spec(group_by, metrics, filters))
    rows_cols = [group_by[0]] + group_by[2:]
    n_rows = len(rows_cols)
    multi = len(metrics) > 1
    columns = result["columns"]
    body = [r for r in result["rows"] if r[0] != "Total"]
    total = [r for r in result["rows"] if r[0] == "Total"]
    additive_any = any(f in {"sum", "count"} or m == "*" for m, f in metrics)
    # averages have no meaningful total, so a pivot of only averages has none
    assert len(total) == (1 if additive_any else 0)
    assert result["truncated"] is False

    for index, (measure, func) in enumerate(metrics):
        expected = oracle(
            rows_cols + [group_by[1]],
            None if measure == "*" else measure,
            func,
            filters,
        )
        pivot_values = sorted({k[-1] for k in expected})
        for row in body:
            key = tuple(row[:n_rows])
            for value in pivot_values:
                column = f"{value} · m{index}" if multi else value
                cell = row[columns.index(column)]
                want = expected.get(key + (value,))
                if want is None:
                    want = 0 if func in {"sum", "count"} else None
                if want is None:
                    assert cell is None or cell != cell
                else:
                    assert cell == pytest.approx(want, abs=1e-5), (qid, key, value)
        # the row set is exactly the rows that exist in the data
        assert {tuple(r[:n_rows]) for r in body} == {k[:-1] for k in expected}
        if func in {"sum", "count"}:
            total_col = f"Total · m{index}" if multi else "Total"
            grand = sum(expected.values())
            assert total[0][columns.index(total_col)] == pytest.approx(grand, abs=1e-4)


def test_two_measures_use_clear_column_labels(df):  # noqa: F811
    result = ca.run_query(df, pivot_spec(
        ["Product", "Region"], [("Sales", "sum"), ("Quantity", "sum")],
        {"Returned": "No"},
    ))
    assert "North · m0" in result["columns"] and "Total · m1" in result["columns"]
    assert result["pivot"]["metrics"] == ["m0", "m1"]
