"""
Deterministic spreadsheet analysis.

Every number K7X reports about a CSV or XLSX file comes from here,
computed by pandas over the complete dataset. The LLM only chooses an
operation (as a JSON spec validated below) and later explains the result;
it never calculates anything itself and no model-written code is executed.
"""

import io
import json
import re
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

import pandas as pd
from openpyxl.utils.exceptions import InvalidFileException

from app.core.config import settings


AGG_FUNCS = {
    "sum", "mean", "median", "min", "max",
    "count", "nunique", "std", "var",
}
NUMERIC_ONLY_FUNCS = {"sum", "mean", "median", "std", "var"}
FILTER_OPS = {"==", "!=", ">", ">=", "<", "<=", "contains", "in"}
OPERATIONS = {
    "aggregate", "describe", "top_n",
    "count_rows", "value_counts", "correlation",
}

MAX_FILTERS = 8
MAX_GROUP_BY = 3
MAX_METRICS = 6
MAX_CHART_POINTS = 30
MAX_TABLE_COLUMNS = 12
MAX_PROFILE_VALUES = 15


class CsvAnalysisError(ValueError):
    """The CSV or the requested analysis is invalid. Safe to show users."""


class CsvPlanningError(CsvAnalysisError):
    """
    The question could not be turned into a runnable calculation. The
    dataset itself is fine, so callers may answer the question another way.
    """


# ----------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------

_NUMERIC_JUNK = re.compile(r"[,\s$€£¥%]")


def _to_numeric_if_mostly_numeric(series: pd.Series) -> pd.Series:
    present = series.notna()

    if not present.any():
        return series

    values = series[present].astype(str)

    # Identifiers such as 007 or 00123 must stay text.
    if values.str.match(r"^0\d+$").any():
        return series

    cleaned = values.str.replace(_NUMERIC_JUNK, "", regex=True)
    numeric = pd.to_numeric(cleaned, errors="coerce")

    if numeric.notna().mean() < 0.9:
        return series

    result = pd.Series(float("nan"), index=series.index, dtype="float64")
    result[present] = numeric.values

    # A column of whole numbers is reported as integers.
    if result.notna().all() and (result % 1 == 0).all():
        return result.astype("int64")

    return result


def _normalize_frame(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = [
        str(name).strip() or f"Column {index + 1}"
        for index, name in enumerate(df.columns)
    ]

    df = df.apply(lambda column: column.str.strip())
    df = df.replace("", pd.NA)
    df = df.dropna(how="all")

    for name in df.columns:
        df[name] = _to_numeric_if_mostly_numeric(df[name])

    return df.reset_index(drop=True)


def load_csv(content: bytes) -> pd.DataFrame:
    """Parse a CSV into a DataFrame, inferring numeric columns."""

    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CsvAnalysisError("The CSV must use UTF-8 encoding.") from exc

    try:
        df = pd.read_csv(
            io.StringIO(text),
            dtype=str,
            keep_default_na=False,
            nrows=settings.CSV_MAX_ROWS + 1,
            skipinitialspace=True,
        )
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise CsvAnalysisError("The CSV could not be parsed.") from exc

    if len(df) > settings.CSV_MAX_ROWS:
        raise CsvAnalysisError(
            f"The CSV has more than {settings.CSV_MAX_ROWS:,} rows, "
            "which is above the analysis limit."
        )

    df = _normalize_frame(df)
    if df.empty:
        raise CsvAnalysisError("The CSV contains no data rows.")

    return df


def load_xlsx(content: bytes) -> pd.DataFrame:
    """Load workbook sheets with matching headers as one dataset."""

    try:
        sheets = pd.read_excel(
            io.BytesIO(content),
            sheet_name=None,
            dtype=str,
            keep_default_na=False,
            nrows=settings.CSV_MAX_ROWS + 1,
        )
    except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
        raise CsvAnalysisError("The XLSX workbook could not be parsed.") from exc

    frames = []
    expected_columns = None
    total_rows = 0

    for sheet_name, sheet in sheets.items():
        if len(sheet) > settings.CSV_MAX_ROWS:
            raise CsvAnalysisError(
                f"Worksheet '{sheet_name}' has more than "
                f"{settings.CSV_MAX_ROWS:,} rows, which is above the "
                "analysis limit."
            )

        sheet = _normalize_frame(sheet)
        if sheet.empty:
            continue

        columns = list(sheet.columns)
        if expected_columns is None:
            expected_columns = columns
        elif columns != expected_columns:
            raise CsvAnalysisError(
                "All non-empty XLSX worksheets must have the same column "
                "headers to analyze the workbook as one dataset."
            )

        total_rows += len(sheet)
        if total_rows > settings.CSV_MAX_ROWS:
            raise CsvAnalysisError(
                f"The XLSX workbook has more than "
                f"{settings.CSV_MAX_ROWS:,} combined data rows, "
                "which is above the analysis limit."
            )

        frames.append(sheet)

    if not frames:
        raise CsvAnalysisError("The XLSX workbook contains no data rows.")

    return pd.concat(frames, ignore_index=True)


def load_dataset(content: bytes, filename: str) -> pd.DataFrame:
    """Load a supported spreadsheet file for exact analysis."""

    extension = Path(filename).suffix.lower()
    if extension == ".csv":
        return load_csv(content)
    if extension == ".xlsx":
        return load_xlsx(content)
    raise CsvAnalysisError("Only CSV and XLSX files can be analyzed.")


def is_numeric(df: pd.DataFrame, column: str) -> bool:
    return pd.api.types.is_numeric_dtype(df[column])


# ----------------------------------------------------------------------
# Profile
# ----------------------------------------------------------------------

def _py(value: Any) -> Any:
    """Convert numpy/pandas scalars into JSON-safe Python values."""

    if value is None or value is pd.NA or value is pd.NaT:
        return None

    if hasattr(value, "item"):
        value = value.item()

    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None

        return round(value, 6)

    if isinstance(value, (int, bool, str)):
        return value

    return str(value)


def profile(df: pd.DataFrame, sample_rows: int = 3) -> dict:
    columns = []

    for name in df.columns:
        info = {
            "name": name,
            "kind": "numeric" if is_numeric(df, name) else "text",
            "nulls": int(df[name].isna().sum()),
            "unique": int(df[name].nunique(dropna=True)),
        }

        if info["kind"] == "numeric":
            info["min"] = _py(df[name].min())
            info["max"] = _py(df[name].max())
        elif 0 < info["unique"] <= MAX_PROFILE_VALUES:
            # Lets the planner map "online orders" or "returned" to the
            # right column and the exact spelling of its values.
            info["values"] = sorted(
                str(v)[:40] for v in df[name].dropna().unique()
            )

        columns.append(info)

    sample = [
        [_py(value) for value in row]
        for row in df.head(sample_rows).itertuples(index=False, name=None)
    ]

    return {
        "rows": int(len(df)),
        "columns": columns,
        "sample": sample,
    }


# ----------------------------------------------------------------------
# Spec validation
# ----------------------------------------------------------------------

def _normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def resolve_column(df: pd.DataFrame, name: Any) -> str:
    text = str(name or "").strip()

    if text in df.columns:
        return text

    lowered = text.lower()

    for column in df.columns:
        if column.lower() == lowered:
            return column

    target = _normalize_name(text)

    if target:
        for column in df.columns:
            if _normalize_name(column) == target:
                return column

    raise CsvAnalysisError(
        f"Unknown column '{text}'. Available columns: "
        + ", ".join(df.columns)
        + "."
    )


def _as_list(value: Any) -> list:
    if value is None:
        return []

    return value if isinstance(value, list) else [value]


def normalize_spec(df: pd.DataFrame, spec: Any) -> dict:
    """Validate an analysis spec and return it with canonical names."""

    if not isinstance(spec, dict):
        raise CsvAnalysisError("The analysis request was not understood.")

    operation = str(spec.get("operation") or "").strip().lower()

    if operation not in OPERATIONS:
        raise CsvAnalysisError(
            f"Unsupported operation '{operation}'."
        )

    filters = []

    for item in _as_list(spec.get("filters"))[:MAX_FILTERS]:
        if not isinstance(item, dict):
            raise CsvAnalysisError("Invalid filter.")

        op = str(item.get("op") or "").strip().lower()

        if op not in FILTER_OPS:
            raise CsvAnalysisError(f"Unsupported filter operator '{op}'.")

        filters.append({
            "column": resolve_column(df, item.get("column")),
            "op": op,
            "value": item.get("value"),
        })

    group_by = [
        resolve_column(df, name)
        for name in _as_list(spec.get("group_by"))[:MAX_GROUP_BY]
    ]

    metrics = []

    for item in _as_list(spec.get("metrics"))[:MAX_METRICS]:
        if not isinstance(item, dict):
            raise CsvAnalysisError("Invalid metric.")

        func = str(item.get("func") or "").strip().lower()

        if func not in AGG_FUNCS:
            raise CsvAnalysisError(f"Unsupported function '{func}'.")

        raw_column = item.get("column")

        if raw_column in (None, "", "*") and func == "count":
            metrics.append({"column": "*", "func": "count"})
            continue

        column = resolve_column(df, raw_column)

        if func in NUMERIC_ONLY_FUNCS and not is_numeric(df, column):
            raise CsvAnalysisError(
                f"'{func}' needs a numeric column, but '{column}' "
                "contains text."
            )

        metrics.append({"column": column, "func": func})

    # "Top N" style operations default to 10 rows. Everything else shows as
    # many rows as allowed, so a grouped total never silently drops groups.
    try:
        limit = int(spec.get("limit"))
    except (TypeError, ValueError):
        limit = (
            10
            if operation in {"top_n", "value_counts"}
            else settings.CSV_MAX_RESULT_ROWS
        )

    limit = max(1, min(limit, settings.CSV_MAX_RESULT_ROWS))

    normalized = {
        "operation": operation,
        "filters": filters,
        "group_by": group_by,
        "metrics": metrics,
        "limit": limit,
        "descending": bool(spec.get("descending", True)),
    }

    sort_by = spec.get("sort_by")
    normalized["sort_by"] = str(sort_by).strip() if sort_by else None

    columns = [
        resolve_column(df, name)
        for name in _as_list(spec.get("columns"))[:MAX_TABLE_COLUMNS]
    ]
    normalized["columns"] = columns

    if operation == "aggregate" and not metrics:
        raise CsvAnalysisError("An aggregate needs at least one metric.")

    if operation == "top_n":
        if not normalized["sort_by"]:
            raise CsvAnalysisError("top_n needs a sort_by column.")

        normalized["sort_by"] = resolve_column(df, normalized["sort_by"])

    if operation == "value_counts" and not (columns or group_by):
        raise CsvAnalysisError("value_counts needs a column.")

    if operation == "correlation":
        numeric = columns or [
            name for name in df.columns if is_numeric(df, name)
        ]

        numeric = [name for name in numeric if is_numeric(df, name)]

        if len(numeric) < 2:
            raise CsvAnalysisError(
                "Correlation needs at least two numeric columns."
            )

        normalized["columns"] = numeric[:8]

    return normalized


# ----------------------------------------------------------------------
# Execution
# ----------------------------------------------------------------------

def _filter_mask(df: pd.DataFrame, item: dict) -> pd.Series:
    column = item["column"]
    op = item["op"]
    value = item["value"]
    series = df[column]

    if op in {"contains"}:
        return series.astype(str).str.contains(
            str(value), case=False, regex=False, na=False
        )

    if op == "in":
        wanted = [str(v).strip().lower() for v in _as_list(value)]

        return series.astype(str).str.strip().str.lower().isin(wanted)

    if is_numeric(df, column):
        try:
            number = float(
                _NUMERIC_JUNK.sub("", str(value))
            )
        except ValueError as exc:
            raise CsvAnalysisError(
                f"'{column}' is numeric, so '{value}' is not a valid "
                "value to compare with."
            ) from exc

        return {
            "==": series == number,
            "!=": series != number,
            ">": series > number,
            ">=": series >= number,
            "<": series < number,
            "<=": series <= number,
        }[op]

    text = series.astype(str).str.strip().str.lower()
    target = str(value).strip().lower()

    if op == "==":
        return text == target

    if op == "!=":
        return text != target

    raise CsvAnalysisError(
        f"'{op}' can only compare numeric columns, and '{column}' "
        "contains text."
    )


def apply_filters(df: pd.DataFrame, filters: list[dict]) -> pd.DataFrame:
    for item in filters:
        df = df[_filter_mask(df, item).fillna(False)]

    return df


def _chart(
    columns: list[str],
    rows: list[list],
    label_cols: int,
    title: str,
) -> dict | None:
    """Bar chart data for a label column(s) + first numeric column."""

    if not rows or len(columns) <= label_cols or len(rows) > MAX_CHART_POINTS:
        return None

    labels = [
        " / ".join(str(value) for value in row[:label_cols])
        for row in rows
    ]

    values = [row[label_cols] for row in rows]

    if not all(isinstance(v, (int, float)) for v in values):
        return None

    return {
        "type": "bar",
        "title": title,
        "labels": labels,
        "values": values,
        "value_label": columns[label_cols],
    }


def _result(
    spec: dict,
    columns: list[str],
    frame: pd.DataFrame,
    title: str,
    total_rows: int,
    filtered_rows: int,
    label_cols: int = 0,
) -> dict:
    total = int(len(frame))

    # Statistics tables are small and always shown in full.
    shown = (
        frame
        if spec["operation"] in {"describe", "correlation"}
        else frame.head(spec["limit"])
    )

    rows = [
        [_py(value) for value in row]
        for row in shown.itertuples(index=False, name=None)
    ]

    return {
        "operation": spec["operation"],
        "title": title,
        "columns": [str(c) for c in columns],
        "rows": rows,
        "row_count": total,
        "truncated": total > len(rows),
        "total_rows": total_rows,
        "filtered_rows": filtered_rows,
        "spec": spec,
        "chart": (
            _chart(
                [str(c) for c in columns], rows, label_cols, title
            )
            if label_cols
            else None
        ),
    }


def _describe_filters(spec: dict) -> str:
    if not spec["filters"]:
        return ""

    parts = [
        f"{f['column']} {f['op']} {f['value']}" for f in spec["filters"]
    ]

    return " where " + " and ".join(parts)


def run_query(df: pd.DataFrame, spec: Any) -> dict:
    """Validate `spec` and execute it with pandas over the full data."""

    spec = normalize_spec(df, spec)
    total_rows = int(len(df))
    data = apply_filters(df, spec["filters"])
    filtered_rows = int(len(data))
    operation = spec["operation"]
    group_by = spec["group_by"]

    if operation == "count_rows":
        if group_by:
            frame = (
                data.groupby(group_by, dropna=False)
                .size()
                .reset_index(name="count")
                .sort_values("count", ascending=not spec["descending"])
            )

            return _result(
                spec, list(frame.columns), frame,
                f"Row count by {', '.join(group_by)}"
                + _describe_filters(spec),
                total_rows, filtered_rows, len(group_by),
            )

        frame = pd.DataFrame({"row_count": [filtered_rows]})

        return _result(
            spec, ["row_count"], frame,
            "Row count" + _describe_filters(spec),
            total_rows, filtered_rows,
        )

    if operation == "aggregate":
        named = {}

        for metric in spec["metrics"]:
            if metric["column"] == "*":
                continue

            name = f"{metric['func']}_{metric['column']}"
            named[name] = (metric["column"], metric["func"])

        star_count = any(m["column"] == "*" for m in spec["metrics"])

        if group_by:
            grouped = data.groupby(group_by, dropna=False)
            sizes = grouped.size().reset_index(name="count")

            if named:
                frame = grouped.agg(**named).reset_index()

                if star_count:
                    frame = frame.merge(sizes, on=group_by, how="left")
            else:
                frame = sizes

            label_cols = len(group_by)
        else:
            values = {
                name: getattr(data[column], func)()
                for name, (column, func) in named.items()
            }

            if star_count:
                values["count"] = filtered_rows

            frame = pd.DataFrame([values])
            label_cols = 0

        sort_by = spec["sort_by"]

        if sort_by and sort_by in frame.columns:
            frame = frame.sort_values(
                sort_by, ascending=not spec["descending"]
            )
        elif group_by and len(frame.columns) > len(group_by):
            frame = frame.sort_values(
                frame.columns[len(group_by)],
                ascending=not spec["descending"],
            )

        title = (
            ", ".join(
                f"{m['func']} of {m['column']}" for m in spec["metrics"]
            )
            + (f" by {', '.join(group_by)}" if group_by else "")
            + _describe_filters(spec)
        )

        return _result(
            spec, list(frame.columns), frame, title,
            total_rows, filtered_rows, label_cols,
        )

    if operation == "top_n":
        sort_by = spec["sort_by"]
        columns = spec["columns"] or list(df.columns)[:MAX_TABLE_COLUMNS]

        if sort_by not in columns:
            columns = [sort_by] + columns

        frame = data.sort_values(
            sort_by, ascending=not spec["descending"], na_position="last"
        )[columns]

        direction = "Highest" if spec["descending"] else "Lowest"

        return _result(
            spec, columns, frame,
            f"{direction} {spec['limit']} rows by {sort_by}"
            + _describe_filters(spec),
            total_rows, filtered_rows,
        )

    if operation == "value_counts":
        column = (spec["columns"] or group_by)[0]

        frame = (
            data[column]
            .value_counts(dropna=False)
            .rename_axis(column)
            .reset_index(name="count")
        )

        return _result(
            spec, list(frame.columns), frame,
            f"Most common values of {column}" + _describe_filters(spec),
            total_rows, filtered_rows, 1,
        )

    if operation == "describe":
        numeric = [
            name for name in (spec["columns"] or data.columns)
            if is_numeric(data, name)
        ]

        if not numeric:
            raise CsvAnalysisError("There are no numeric columns to describe.")

        stats = data[numeric].describe().T.reset_index()
        stats.columns = [
            "column", "count", "mean", "std",
            "min", "p25", "median", "p75", "max",
        ]

        return _result(
            spec, list(stats.columns), stats,
            "Summary statistics" + _describe_filters(spec),
            total_rows, filtered_rows,
        )

    if operation == "correlation":
        matrix = data[spec["columns"]].corr(numeric_only=True)
        frame = matrix.reset_index().rename(columns={"index": "column"})

        return _result(
            spec, list(frame.columns), frame,
            "Correlation (Pearson)" + _describe_filters(spec),
            total_rows, filtered_rows,
        )

    raise CsvAnalysisError(f"Unsupported operation '{operation}'.")


# ----------------------------------------------------------------------
# Comparing two datasets
# ----------------------------------------------------------------------

def compare_datasets(
    name_a: str,
    df_a: pd.DataFrame,
    name_b: str,
    df_b: pd.DataFrame,
) -> dict:
    """Side-by-side exact comparison of two spreadsheet datasets."""

    only_a = [c for c in df_a.columns if c not in df_b.columns]
    only_b = [c for c in df_b.columns if c not in df_a.columns]

    shared_numeric = [
        c for c in df_a.columns
        if c in df_b.columns and is_numeric(df_a, c) and is_numeric(df_b, c)
    ][:15]

    rows = [
        ["rows", int(len(df_a)), int(len(df_b)),
         int(len(df_b)) - int(len(df_a))],
    ]

    for column in shared_numeric:
        for func in ("sum", "mean"):
            a = _py(getattr(df_a[column], func)())
            b = _py(getattr(df_b[column], func)())

            difference = (
                _py(b - a)
                if isinstance(a, (int, float)) and isinstance(b, (int, float))
                else None
            )

            rows.append([f"{func} of {column}", a, b, difference])

    return {
        "operation": "compare",
        "title": f"Comparison of {name_a} and {name_b}",
        "columns": ["measure", name_a, name_b, "difference (B - A)"],
        "rows": rows,
        "row_count": len(rows),
        "truncated": False,
        "total_rows": int(len(df_a)) + int(len(df_b)),
        "filtered_rows": int(len(df_a)) + int(len(df_b)),
        "spec": {"operation": "compare"},
        "chart": None,
        "notes": {
            "only_in_first": only_a,
            "only_in_second": only_b,
            "shared_numeric_columns": shared_numeric,
        },
    }


# ----------------------------------------------------------------------
# Helpers used by the LLM planner/explainer
# ----------------------------------------------------------------------

def extract_json_object(text: str) -> dict:
    """Parse the first JSON object in model output (fences tolerated)."""

    cleaned = re.sub(r"```(?:json)?", "", str(text or "")).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")

    if start == -1 or end <= start:
        raise CsvAnalysisError("The analysis request was not understood.")

    try:
        value = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        raise CsvAnalysisError(
            "The analysis request was not understood."
        ) from exc

    if not isinstance(value, dict):
        raise CsvAnalysisError("The analysis request was not understood.")

    return value


def table_text(result: dict, max_rows: int = 30) -> str:
    """Plain-text rendering of a computed result for the explainer."""

    lines = [" | ".join(result["columns"])]

    for row in result["rows"][:max_rows]:
        lines.append(
            " | ".join("" if v is None else str(v) for v in row)
        )

    if result["row_count"] > min(len(result["rows"]), max_rows):
        lines.append(
            f"... ({result['row_count']} rows in total; "
            "the table above is truncated)"
        )

    return "\n".join(lines)
