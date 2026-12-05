import asyncio
import os
from io import BytesIO

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "test")
os.environ.setdefault(
    "SUPABASE_JWKS_URL",
    "https://example.supabase.co/auth/v1/.well-known/jwks.json",
)

import json

import pytest
from openpyxl import Workbook

from app.services import csv_analysis as ca
from app.services import csv_service as cs
from app.services.csv_analysis import CsvAnalysisError


CSV = (
    b"region,units\n"
    b"North,10\nNorth,5\nSouth,7\nSouth,3\n"
)

DOCS = [
    {"id": "d2", "original_filename": "feb_sales.csv", "title": "feb_sales.csv",
     "storage_path": "u/d2.csv"},
    {"id": "d1", "original_filename": "jan_sales.csv", "title": "jan_sales.csv",
     "storage_path": "u/d1.csv"},
]

XLSX_DOC = {
    "id": "xlsx1",
    "original_filename": "monthly_sales.xlsx",
    "title": "monthly_sales.xlsx",
    "storage_path": "u/monthly_sales.xlsx",
}


def test_newest_csv_is_default():
    assert [d["id"] for d in cs.select_spreadsheet_documents("total units?", DOCS)] \
        == ["d2"]


def test_filename_in_question_wins():
    picked = cs.select_spreadsheet_documents("total units in jan_sales", DOCS)
    assert [d["id"] for d in picked] == ["d1"]


def test_comparison_uses_two_newest():
    picked = cs.select_spreadsheet_documents("compare these two datasets", DOCS)
    assert [d["id"] for d in picked] == ["d2", "d1"]


def test_no_documents():
    assert cs.select_spreadsheet_documents("anything", []) == []


def test_xlsx_filename_is_selected():
    picked = cs.select_spreadsheet_documents(
        "calculate total units in monthly_sales",
        [XLSX_DOC],
    )

    assert picked == [XLSX_DOC]


def install(monkeypatch, replies):
    """Fake storage + LLM; replies are returned by generate_answer in order."""

    async def fake_list(_token):
        return DOCS[:1]

    async def fake_download(_token, _path, max_bytes=0):
        return CSV

    calls = []

    async def fake_generate(prompt, system_prompt=None, **_):
        calls.append(system_prompt)
        reply = replies.pop(0)

        if isinstance(reply, Exception):
            raise reply

        return {"answer": reply, "provider": "groq", "model": "fake"}

    monkeypatch.setattr(cs, "list_ready_spreadsheet_documents", fake_list)
    monkeypatch.setattr(cs, "download_from_storage", fake_download)
    monkeypatch.setattr(cs, "generate_answer", fake_generate)

    return calls


def run(question="total units by region"):
    return asyncio.run(cs.analyze_csv(question, "token"))


def test_pandas_computes_and_llm_only_explains(monkeypatch):
    monkeypatch.setattr(cs.ca.settings, "CSV_LLM_EXPLAIN", True)
    spec = {
        "operation": "aggregate",
        "group_by": ["region"],
        "metrics": [{"column": "units", "func": "sum"}],
    }

    install(monkeypatch, [json.dumps(spec), "North leads with 15 units."])

    outcome = run()

    assert outcome["result"]["rows"] == [["North", 15], ["South", 10]]
    assert outcome["answer"] == "North leads with 15 units."
    assert outcome["explained_by_llm"] is True


def test_xlsx_upload_can_be_analyzed_with_the_same_pandas_flow(monkeypatch):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["region", "units"])
    sheet.append(["North", 10])
    sheet.append(["South", 5])
    content = BytesIO()
    workbook.save(content)
    workbook.close()
    replies = [
        json.dumps(
            {
                "operation": "aggregate",
                "metrics": [{"column": "units", "func": "sum"}],
            }
        ),
        "The workbook contains 15 units.",
    ]

    async def get_document_file_info(_document_id, _token):
        return {
            **XLSX_DOC,
            "status": "ready",
        }

    async def download(_token, _path, max_bytes=0):
        return content.getvalue()

    async def generate_answer(*_args, **_kwargs):
        return {
            "answer": replies.pop(0),
            "provider": "groq",
            "model": "fake",
        }

    monkeypatch.setattr(cs, "get_document_file_info", get_document_file_info)
    monkeypatch.setattr(cs, "download_from_storage", download)
    monkeypatch.setattr(cs, "generate_answer", generate_answer)

    outcome = asyncio.run(
        cs.analyze_csv(
            "calculate total units",
            "token",
            document_ids=[XLSX_DOC["id"]],
        )
    )

    assert outcome["result"]["rows"] == [[15]]
    assert outcome["datasets"] == [
        {"document_id": "xlsx1", "title": "monthly_sales.xlsx"}
    ]


def test_llm_outage_during_explanation_keeps_exact_numbers(monkeypatch):
    monkeypatch.setattr(cs.ca.settings, "CSV_LLM_EXPLAIN", True)
    spec = {
        "operation": "aggregate",
        "metrics": [{"column": "units", "func": "sum"}],
    }

    install(monkeypatch, [json.dumps(spec), RuntimeError("down")])

    outcome = run("what is the total units?")

    assert outcome["explained_by_llm"] is False
    assert outcome["result"]["rows"] == [[25]]
    assert "25" in outcome["answer"]


def test_rejected_spec_gets_one_corrective_retry(monkeypatch):
    bad = {"operation": "aggregate",
           "metrics": [{"column": "revenue", "func": "sum"}]}
    good = {"operation": "aggregate",
            "metrics": [{"column": "units", "func": "sum"}]}

    calls = install(
        monkeypatch,
        [json.dumps(bad), json.dumps(good), "Total is 25."],
    )

    outcome = run("total units")

    assert outcome["result"]["rows"] == [[25]]
    # two planning calls; the answer text is built in code (no LLM call)
    assert len(calls) == 2
    assert outcome["explained_by_llm"] is False


def test_two_invalid_specs_give_a_clear_error(monkeypatch):
    bad = json.dumps({"operation": "delete_everything"})

    install(monkeypatch, [bad, bad])

    with pytest.raises(CsvAnalysisError, match="exactly"):
        run()


def test_unsupported_question_is_reported_not_retried(monkeypatch):
    calls = install(
        monkeypatch,
        [json.dumps({"unsupported": "needs a forecast"})],
    )

    with pytest.raises(CsvAnalysisError, match="forecast"):
        run("forecast next month")

    assert len(calls) == 1


def test_no_csv_available(monkeypatch):
    async def none(_token):
        return []

    monkeypatch.setattr(cs, "list_ready_spreadsheet_documents", none)

    with pytest.raises(ValueError, match="No CSV"):
        run()


def test_deterministic_summary_for_single_row():
    df = ca.load_csv(CSV)
    result = ca.run_query(
        df,
        {"operation": "aggregate",
         "metrics": [{"column": "units", "func": "sum"}]},
    )

    assert "sum_units: 25" in cs.deterministic_summary(result)


def test_planner_gets_a_large_output_budget_and_failure_is_explained(monkeypatch):
    import asyncio
    import pandas as pd
    from app.services import csv_service as cs
    from app.services.csv_analysis import CsvPlanningError

    seen = []

    async def generate_answer(*_args, **kwargs):
        seen.append(kwargs.get("max_tokens"))
        # a reply cut off mid-JSON, as when the token budget is too small
        return {"answer": '{"operation": "aggregate", "metrics": [{"na',
                "provider": "groq", "model": "fake", "finish_reason": "length"}

    monkeypatch.setattr(cs, "generate_answer", generate_answer)
    frame = pd.DataFrame({"a": [1, 2]})

    try:
        asyncio.run(cs.plan_query("q", {"rows": 2, "columns": [], "sample": []}, frame))
        raise AssertionError("expected a planning error")
    except CsvPlanningError as exc:
        assert "split it into two smaller questions" in str(exc)

    assert seen == [cs.ca.settings.CSV_PLANNER_MAX_TOKENS] * 2
    assert cs.ca.settings.CSV_PLANNER_MAX_TOKENS >= 4096


def _grouped(rows, **extra):
    return {"operation": "aggregate", "columns": ["Product", "Type", "avg"],
            "rows": rows, "row_count": len(rows), "truncated": False,
            "total_rows": 1500, "filtered_rows": 311,
            "spec": {"group_by": ["Product", "Type"], **extra}}


def test_default_answer_is_one_short_takeaway_without_repeating_the_table():
    result = _grouped([["Monitor", "Retail", 4028.984867],
                       ["Printer", "Wholesale", 3937.646738],
                       ["Tablet", "Wholesale", 2171.344977]])

    text = cs.takeaway(result)

    assert text == ("Highest: Monitor · Retail (4,028.98); "
                    "lowest: Tablet · Wholesale (2,171.34).")
    assert "Printer" not in text and len(text) < 120


def test_takeaway_states_the_assumption_and_empty_results():
    result = _grouped([["Ann", "x", 10], ["Bob", "x", 5]],
                      assumption="performance = total Sales")
    assert cs.takeaway(result).endswith("Assumed: performance = total Sales")

    empty = {**_grouped([]), "filtered_rows": 0}
    assert "No rows matched" in cs.takeaway(empty)


def test_default_path_makes_no_explanation_llm_call(monkeypatch):
    spec = {"operation": "aggregate", "group_by": ["region"],
            "metrics": [{"column": "units", "func": "sum"}]}
    calls = install(monkeypatch, [json.dumps(spec)])

    outcome = run()

    assert len(calls) == 1           # only the planner call: fewer tokens
    assert outcome["answer"].startswith("Highest: North (15)")
