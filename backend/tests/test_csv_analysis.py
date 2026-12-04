import os
from io import BytesIO

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "test")
os.environ.setdefault(
    "SUPABASE_JWKS_URL",
    "https://example.supabase.co/auth/v1/.well-known/jwks.json",
)

import pytest
from openpyxl import Workbook

from app.core.config import Settings, settings
from app.services import csv_analysis as ca
from app.services.csv_analysis import CsvAnalysisError


SALES = (
    b"region,product,units,price\n"
    b"North,A,10,2.5\n"
    b"North,B,5,4\n"
    b"South,A,7,2.5\n"
    b"South,B,3,4\n"
    b"East,A,,2.5\n"
)


@pytest.fixture
def df():
    return ca.load_csv(SALES)


def value_of(result, column):
    return result["rows"][0][result["columns"].index(column)]


def make_xlsx(sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)

    for sheet_name, rows in sheets:
        worksheet = workbook.create_sheet(sheet_name)
        for row in rows:
            worksheet.append(row)

    content = BytesIO()
    workbook.save(content)
    workbook.close()
    return content.getvalue()


def test_numeric_columns_are_inferred_and_ids_stay_text():
    frame = ca.load_csv(
        b"id,amount,note\n007,\"1,200\",a\n008,\"$300\",b\n"
    )

    assert ca.is_numeric(frame, "amount")
    assert frame["amount"].sum() == 1500
    assert not ca.is_numeric(frame, "id")
    assert list(frame["id"]) == ["007", "008"]


def test_xlsx_sheets_with_matching_headers_are_combined():
    content = make_xlsx(
        [
            ("January", [["region", "units"], ["North", 10]]),
            ("February", [["region", "units"], ["North", 5], ["South", 7]]),
        ]
    )

    frame = ca.load_xlsx(content)
    result = ca.run_query(
        frame,
        {"operation": "aggregate", "metrics": [{"column": "units", "func": "sum"}]},
    )

    assert frame["region"].tolist() == ["North", "North", "South"]
    assert value_of(result, "sum_units") == 22


def test_xlsx_sheets_with_different_headers_fail_clearly():
    content = make_xlsx(
        [
            ("Sales", [["region", "units"], ["North", 10]]),
            ("Returns", [["region", "returns"], ["North", 2]]),
        ]
    )

    with pytest.raises(CsvAnalysisError, match="same column headers"):
        ca.load_xlsx(content)


def test_load_dataset_chooses_xlsx_from_filename():
    content = make_xlsx([("Sales", [["units"], [10]])])

    frame = ca.load_dataset(content, "sales.XLSX")

    assert frame["units"].tolist() == [10]


def test_invalid_xlsx_is_rejected():
    with pytest.raises(CsvAnalysisError, match="could not be parsed"):
        ca.load_xlsx(b"not an Excel workbook")


def test_exact_total_over_the_whole_dataset(df):
    result = ca.run_query(
        df,
        {"operation": "aggregate",
         "metrics": [{"column": "units", "func": "sum"}]},
    )

    assert value_of(result, "sum_units") == 25
    assert result["total_rows"] == 5


def test_group_by_totals_are_sorted_and_not_truncated(df):
    result = ca.run_query(
        df,
        {"operation": "aggregate",
         "group_by": ["region"],
         "metrics": [{"column": "units", "func": "sum"}]},
    )

    assert result["rows"] == [["North", 15], ["South", 10], ["East", 0]]
    assert result["truncated"] is False
    assert result["chart"]["labels"] == ["North", "South", "East"]
    assert result["chart"]["values"] == [15, 10, 0]


def test_text_filter_is_case_insensitive(df):
    result = ca.run_query(
        df,
        {"operation": "count_rows",
         "filters": [{"column": "REGION", "op": "==", "value": "north"}]},
    )

    assert value_of(result, "row_count") == 2
    assert result["filtered_rows"] == 2
    assert result["total_rows"] == 5


def test_numeric_filter_is_strict(df):
    result = ca.run_query(
        df,
        {"operation": "count_rows",
         "filters": [{"column": "units", "op": ">", "value": 5}]},
    )

    # 10 and 7 qualify; 5 does not; the blank row never matches.
    assert value_of(result, "row_count") == 2


def test_mean_ignores_missing_values_like_pandas(df):
    result = ca.run_query(
        df,
        {"operation": "aggregate",
         "metrics": [{"column": "units", "func": "mean"}]},
    )

    assert value_of(result, "mean_units") == 6.25


def test_conditional_metrics_derived_aov_and_inclusive_date_range():
    frame = ca.load_csv(
        b"Date,Region,CustomerType,TotalPrice,Quantity,Returned,OrderID,PaymentMethod\n"
        b"2024-01-01,North,Retail,30,1,0,100,Online\n"
        b"2024-01-02,North,Retail,20,2,0,100,Online\n"
        b"2024-12-31T23:59:59,North,Retail,60,3,1,101,Credit Card\n"
        b"2025-01-01,North,Retail,999,1,0,102,Online\n"
        b"2024-06-01,South,Business,100,5,0,200,Credit Card\n"
    )
    result = ca.run_query(
        frame,
        {
            "operation": "aggregate",
            "group_by": ["Region", "CustomerType"],
            "filters": [
                {
                    "column": "Date",
                    "op": "between",
                    "value": ["2024-01-01", "2024-12-31"],
                },
                {
                    "column": "PaymentMethod",
                    "op": "in",
                    "value": ["Online", "Credit Card"],
                },
            ],
            "metrics": [
                {"name": "eligible_revenue", "column": "TotalPrice", "func": "sum"},
                {"name": "eligible_quantity", "column": "Quantity", "func": "sum"},
                {"name": "eligible_orders", "column": "OrderID", "func": "nunique"},
                {"name": "returned_orders", "column": "OrderID", "func": "nunique"},
            ],
            "metric_filters": {
                "eligible_revenue": [
                    {"column": "Returned", "op": "==", "value": 0}
                ],
                "eligible_quantity": [
                    {"column": "Returned", "op": "==", "value": 0}
                ],
                "eligible_orders": [
                    {"column": "Returned", "op": "==", "value": 0}
                ],
                "returned_orders": [
                    {"column": "Returned", "op": "==", "value": 1}
                ],
            },
            "derived_metrics": [
                {
                    "name": "average_order_value",
                    "expression": {
                        "operator": "/",
                        "left": "eligible_revenue",
                        "right": "eligible_orders",
                    },
                }
            ],
        },
    )
    rows = {tuple(row[:2]): row[2:] for row in result["rows"]}

    assert rows[("North", "Retail")] == [50, 3, 1, 1, 50]
    assert rows[("South", "Business")] == [100, 5, 1, 0, 100]
    assert result["filtered_rows"] == 4
    assert result["truncated"] is False


def test_oversized_specs_and_result_limits_are_rejected(monkeypatch, df):
    with pytest.raises(CsvAnalysisError, match="instead of dropping"):
        ca.run_query(
            df,
            {
                "operation": "aggregate",
                "metrics": [
                    {"name": f"metric_{index}", "column": "units", "func": "sum"}
                    for index in range(settings.CSV_MAX_METRICS + 1)
                ],
            },
        )

    monkeypatch.setattr(settings, "CSV_MAX_RESULT_ROWS", 2)
    with pytest.raises(CsvAnalysisError, match="row limit"):
        ca.run_query(
            df,
            {
                "operation": "top_n",
                "sort_by": "units",
                "limit": 3,
            },
        )


def test_derived_metric_rejects_unknown_references(df):
    with pytest.raises(CsvAnalysisError, match="unknown metric"):
        ca.run_query(
            df,
            {
                "operation": "aggregate",
                "metrics": [{"name": "revenue", "column": "price", "func": "sum"}],
                "derived_metrics": [
                    {
                        "name": "aov",
                        "expression": {
                            "operator": "/",
                            "left": "revenue",
                            "right": "missing_orders",
                        },
                    }
                ],
            },
        )


def test_top_n(df):
    result = ca.run_query(
        df,
        {"operation": "top_n", "sort_by": "units", "limit": 2,
         "columns": ["region", "units"]},
    )

    assert result["columns"] == ["region", "units"]
    assert result["rows"] == [["North", 10], ["South", 7]]
    assert result["row_count"] == 5
    assert result["truncated"] is True


def test_value_counts(df):
    result = ca.run_query(
        df, {"operation": "value_counts", "columns": ["product"]}
    )

    assert result["rows"][0] == ["A", 3]
    assert result["rows"][1] == ["B", 2]


def test_describe_and_correlation(df):
    described = ca.run_query(df, {"operation": "describe"})
    assert {row[0] for row in described["rows"]} == {"units", "price"}

    corr = ca.run_query(
        df, {"operation": "correlation", "columns": ["units", "price"]}
    )
    assert corr["columns"] == ["column", "units", "price"]


def test_unknown_column_error_lists_available_columns(df):
    with pytest.raises(CsvAnalysisError, match="Available columns"):
        ca.run_query(
            df,
            {"operation": "aggregate",
             "metrics": [{"column": "revenue", "func": "sum"}]},
        )


def test_numeric_function_on_text_column_is_rejected(df):
    with pytest.raises(CsvAnalysisError, match="numeric"):
        ca.run_query(
            df,
            {"operation": "aggregate",
             "metrics": [{"column": "region", "func": "sum"}]},
        )


@pytest.mark.parametrize(
    "spec",
    [
        {"operation": "__import__('os').system('x')"},
        {"operation": "aggregate", "metrics": [{"column": "units",
                                                 "func": "eval"}]},
        {"operation": "count_rows",
         "filters": [{"column": "units", "op": "like", "value": "1"}]},
        "not a dict",
    ],
)
def test_malicious_or_invalid_specs_are_rejected(df, spec):
    with pytest.raises(CsvAnalysisError):
        ca.run_query(df, spec)


def test_query_does_not_modify_the_dataframe(df):
    before = df.copy()

    ca.run_query(
        df,
        {"operation": "top_n", "sort_by": "units",
         "filters": [{"column": "units", "op": ">", "value": 1}]},
    )

    assert df.equals(before)


def test_dataset_over_row_limit_is_refused(monkeypatch):
    monkeypatch.setattr(settings, "CSV_MAX_ROWS", 2)

    with pytest.raises(CsvAnalysisError, match="more than"):
        ca.load_csv(b"a\n1\n2\n3\n")


def test_empty_and_non_utf8_csv_are_rejected():
    with pytest.raises(CsvAnalysisError):
        ca.load_csv(b"a,b\n,\n")

    with pytest.raises(CsvAnalysisError, match="UTF-8"):
        ca.load_csv(b"a\n\xff\xfe\n")


def test_analysis_limits_reject_unsafe_configuration():
    with pytest.raises(ValueError):
        Settings(
            SUPABASE_URL="https://example.supabase.co",
            SUPABASE_PUBLISHABLE_KEY="test",
            SUPABASE_JWKS_URL=(
                "https://example.supabase.co/auth/v1/.well-known/jwks.json"
            ),
            CSV_MAX_ROWS=1_000_001,
        )


def test_compare_two_datasets_exactly(df):
    other = ca.load_csv(
        b"region,product,units,price\n"
        b"North,A,20,2.5\n"
        b"South,B,5,4\n"
    )

    result = ca.compare_datasets("jan.csv", df, "feb.csv", other)
    rows = {row[0]: row for row in result["rows"]}

    assert rows["rows"][1:] == [5, 2, -3]
    assert rows["sum of units"][1:] == [25, 25, 0]
    assert result["notes"]["only_in_first"] == []


def test_extract_json_object_tolerates_fences_and_rejects_prose():
    parsed = ca.extract_json_object(
        'Sure!\n```json\n{"operation": "count_rows"}\n```'
    )
    assert parsed == {"operation": "count_rows"}

    with pytest.raises(CsvAnalysisError):
        ca.extract_json_object("I cannot do that.")
