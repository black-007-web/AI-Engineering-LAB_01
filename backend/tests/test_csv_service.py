import asyncio
import os

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "test")
os.environ.setdefault(
    "SUPABASE_JWKS_URL",
    "https://example.supabase.co/auth/v1/.well-known/jwks.json",
)

import json

import pytest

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


def test_newest_csv_is_default():
    assert [d["id"] for d in cs.select_csv_documents("total units?", DOCS)] \
        == ["d2"]


def test_filename_in_question_wins():
    picked = cs.select_csv_documents("total units in jan_sales", DOCS)
    assert [d["id"] for d in picked] == ["d1"]


def test_comparison_uses_two_newest():
    picked = cs.select_csv_documents("compare these two datasets", DOCS)
    assert [d["id"] for d in picked] == ["d2", "d1"]


def test_no_documents():
    assert cs.select_csv_documents("anything", []) == []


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

    monkeypatch.setattr(cs, "list_ready_csv_documents", fake_list)
    monkeypatch.setattr(cs, "download_from_storage", fake_download)
    monkeypatch.setattr(cs, "generate_answer", fake_generate)

    return calls


def run(question="total units by region"):
    return asyncio.run(cs.analyze_csv(question, "token"))


def test_pandas_computes_and_llm_only_explains(monkeypatch):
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


def test_llm_outage_during_explanation_keeps_exact_numbers(monkeypatch):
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
    assert len(calls) == 3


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

    monkeypatch.setattr(cs, "list_ready_csv_documents", none)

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
