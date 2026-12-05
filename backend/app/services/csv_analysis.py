"""
Deterministic spreadsheet analysis.

Every number K7X reports about a CSV or XLSX file comes from here,
computed by pandas over the complete dataset. The LLM only chooses an
operation (as a JSON spec validated below) and later explains the result;
it never calculates anything itself and no model-written code is executed.
"""

import io
import json
import math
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
FILTER_OPS = {
    "==", "!=", ">", ">=", "<", "<=", "contains", "in", "between",
}
OPERATIONS = {
    "aggregate", "describe", "top_n",
    "count_rows", "value_counts", "correlation", "pivot",
}

TIME_GRAINS = {"day", "week", "month", "quarter", "year"}

# Every key a spec may contain. Anything else is rejected instead of being
# ignored, so a requested calculation (a HAVING clause, a rolling window...)
# can never be silently dropped.
SPEC_KEYS = {
    "operation", "metrics", "group_by", "filters", "metric_filters",
    "derived_metrics", "sort_by", "descending", "limit", "columns",
    "time_grain", "pivot_column", "assumption",
}
IGNORED_SPEC_KEYS = {"title", "explanation", "reasoning", "comment", "notes"}

MAX_CHART_POINTS = 30
MAX_PROFILE_VALUES = 15
MAX_DERIVED_EXPRESSION_DEPTH = 8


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
_DATE_COLUMN_NAME = re.compile(r"(?:date|datetime|timestamp|time)", re.I)
_ISO_DATE_VALUE = re.compile(
    r"^\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?(?:[ T].*)?$"
)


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


def _date_series(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, format="mixed", errors="coerce")


def _is_date_column(df: pd.DataFrame, column: str) -> bool:
    series = df[column]

    if is_numeric(df, column) or series.dropna().empty:
        return False

    if _DATE_COLUMN_NAME.search(column):
        return _date_series(series).notna().any()

    text = series.dropna().astype(str).str.strip()
    date_shaped = text.str.match(_ISO_DATE_VALUE)

    return (
        bool(date_shaped.any())
        and date_shaped.mean() >= 0.8
        and _date_series(text).notna().mean() >= 0.8
    )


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
        kind = (
            "numeric" if is_numeric(df, name)
            else "date" if _is_date_column(df, name)
            else "text"
        )
        info = {
            "name": name,
            "kind": kind,
            "nulls": int(df[name].isna().sum()),
            "unique": int(df[name].nunique(dropna=True)),
        }

        if kind == "numeric":
            info["min"] = _py(df[name].min())
            info["max"] = _py(df[name].max())
        elif kind == "date":
            dates = _date_series(df[name]).dropna()
            info["min"] = dates.min().date().isoformat()
            info["max"] = dates.max().date().isoformat()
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


def _limited_items(value: Any, limit: int, label: str) -> list:
    items = _as_list(value)
    if len(items) > limit:
        raise CsvAnalysisError(
            f"The analysis request has {len(items)} {label}; the limit is "
            f"{limit}. Narrow the request instead of dropping calculations."
        )
    return items


def _normalize_filters(df: pd.DataFrame, value: Any) -> list[dict]:
    filters = []
    for item in _as_list(value):
        if not isinstance(item, dict):
            raise CsvAnalysisError("Invalid filter.")

        op = str(item.get("op") or "").strip().lower()
        if op not in FILTER_OPS:
            raise CsvAnalysisError(f"Unsupported filter operator '{op}'.")

        filter_value = item.get("value")
        if op == "between" and (
            not isinstance(filter_value, (list, tuple))
            or len(filter_value) != 2
        ):
            raise CsvAnalysisError(
                "A between filter needs exactly two boundary values."
            )

        filters.append({
            "column": resolve_column(df, item.get("column")),
            "op": op,
            "value": list(filter_value) if op == "between" else filter_value,
        })

    return filters


def _normalize_expression(
    expression: Any,
    known_names: set[str],
    depth: int = 0,
) -> Any:
    if depth > MAX_DERIVED_EXPRESSION_DEPTH:
        raise CsvAnalysisError("A derived metric expression is too complex.")

    if isinstance(expression, str):
        if expression not in known_names:
            raise CsvAnalysisError(
                f"Derived metric references unknown metric '{expression}'."
            )
        return expression

    if isinstance(expression, bool):
        raise CsvAnalysisError("Boolean values are not valid metric operands.")

    if isinstance(expression, (int, float)):
        if not math.isfinite(float(expression)):
            raise CsvAnalysisError("Metric operands must be finite numbers.")
        return expression

    if not isinstance(expression, dict):
        raise CsvAnalysisError("Invalid derived metric expression.")

    operator = str(
        expression.get("operator") or expression.get("op") or ""
    ).strip()
    if operator not in {"+", "-", "*", "/"}:
        raise CsvAnalysisError(
            f"Unsupported derived metric operator '{operator}'."
        )

    if "left" not in expression or "right" not in expression:
        raise CsvAnalysisError(
            "A derived metric operation needs left and right operands."
        )

    return {
        "operator": operator,
        "left": _normalize_expression(
            expression["left"], known_names, depth + 1
        ),
        "right": _normalize_expression(
            expression["right"], known_names, depth + 1
        ),
    }


def normalize_spec(df: pd.DataFrame, spec: Any) -> dict:
    """Validate an analysis spec and return it with canonical names."""

    if not isinstance(spec, dict):
        raise CsvAnalysisError("The analysis request was not understood.")

    unknown_keys = set(spec) - SPEC_KEYS - IGNORED_SPEC_KEYS
    if unknown_keys:
        raise CsvAnalysisError(
            "Unsupported analysis option(s): "
            + ", ".join(sorted(map(str, unknown_keys)))
            + ". Ask for these as separate steps or rephrase the question."
        )

    operation = str(spec.get("operation") or "").strip().lower()

    if operation not in OPERATIONS:
        raise CsvAnalysisError(
            f"Unsupported operation '{operation}'."
        )

    filters = _normalize_filters(
        df,
        _limited_items(
            spec.get("filters"), settings.CSV_MAX_FILTERS, "global filters"
        ),
    )
    group_by = [
        resolve_column(df, name)
        for name in _limited_items(
            spec.get("group_by"), settings.CSV_MAX_GROUP_BY, "grouping columns"
        )
    ]
    if len(set(group_by)) != len(group_by):
        raise CsvAnalysisError("A grouping column cannot be repeated.")

    metrics = []

    for item in _limited_items(
        spec.get("metrics"), settings.CSV_MAX_METRICS, "metrics"
    ):
        if not isinstance(item, dict):
            raise CsvAnalysisError("Invalid metric.")

        func = str(item.get("func") or "").strip().lower()

        if func not in AGG_FUNCS:
            raise CsvAnalysisError(f"Unsupported function '{func}'.")

        raw_column = item.get("column")

        if raw_column in (None, "", "*") and func == "count":
            column = "*"
        else:
            column = resolve_column(df, raw_column)

            if func in NUMERIC_ONLY_FUNCS and not is_numeric(df, column):
                raise CsvAnalysisError(
                    f"'{func}' needs a numeric column, but '{column}' "
                    "contains text."
                )

        default_name = "count" if column == "*" else f"{func}_{column}"
        name = str(item.get("name") or default_name).strip()
        if not name or len(name) > 80:
            raise CsvAnalysisError("Metric names must contain 1 to 80 characters.")
        metrics.append({"name": name, "column": column, "func": func})

    metric_names = {metric["name"] for metric in metrics}
    if len(metric_names) != len(metrics):
        raise CsvAnalysisError(
            "Metric names must be unique. Give repeated calculations "
            "different names."
        )
    if metric_names.intersection(group_by):
        raise CsvAnalysisError(
            "Metric names cannot overwrite grouping column names."
        )

    raw_metric_filters = spec.get("metric_filters") or {}
    if not isinstance(raw_metric_filters, dict):
        raise CsvAnalysisError("Metric filters must be an object by metric name.")

    unknown_metric_filters = set(raw_metric_filters) - metric_names
    if unknown_metric_filters:
        raise CsvAnalysisError(
            "Metric filters reference unknown metric(s): "
            + ", ".join(sorted(map(str, unknown_metric_filters)))
            + "."
        )
    metric_filters = {
        name: _normalize_filters(df, value)
        for name, value in raw_metric_filters.items()
    }
    if sum(map(len, metric_filters.values())) + len(filters) > settings.CSV_MAX_FILTERS:
        raise CsvAnalysisError(
            f"The analysis supports at most {settings.CSV_MAX_FILTERS} "
            "filters across the whole plan."
        )

    derived_metrics = []
    if spec.get("derived_metrics") and operation != "aggregate":
        raise CsvAnalysisError(
            "Derived metrics are only supported for aggregate operations."
        )
    for item in _limited_items(
        spec.get("derived_metrics"),
        settings.CSV_MAX_DERIVED_METRICS,
        "derived metrics",
    ):
        if not isinstance(item, dict):
            raise CsvAnalysisError("Invalid derived metric.")
        name = str(item.get("name") or "").strip()
        if not name or len(name) > 80:
            raise CsvAnalysisError(
                "Derived metric names must contain 1 to 80 characters."
            )
        if name in metric_names or name in group_by:
            raise CsvAnalysisError(f"Metric name '{name}' is already in use.")
        expression = item.get("expression")
        if expression is None and (
            "left" in item and "right" in item
        ):
            expression = {
                "operator": item.get("operator") or item.get("op"),
                "left": item["left"],
                "right": item["right"],
            }
        expression = _normalize_expression(expression, metric_names)
        derived_metrics.append({"name": name, "expression": expression})
        metric_names.add(name)

    # "Top N" style operations default to 10 rows. Everything else shows as
    # many rows as allowed, so a grouped total never silently drops groups.
    if spec.get("limit") is None:
        limit = (
            10
            if operation in {"top_n", "value_counts"}
            else settings.CSV_MAX_RESULT_ROWS
        )
    else:
        try:
            limit = int(spec["limit"])
        except (TypeError, ValueError) as exc:
            raise CsvAnalysisError("The result row limit must be an integer.") from exc
    if limit < 1 or limit > settings.CSV_MAX_RESULT_ROWS:
        raise CsvAnalysisError(
            f"The result row limit must be between 1 and "
            f"{settings.CSV_MAX_RESULT_ROWS}."
        )

    normalized = {
        "operation": operation,
        "filters": filters,
        "group_by": group_by,
        "metrics": metrics,
        "metric_filters": metric_filters,
        "derived_metrics": derived_metrics,
        "limit": limit,
        "descending": bool(spec.get("descending", True)),
    }

    sort_by = spec.get("sort_by")
    normalized["sort_by"] = str(sort_by).strip() if sort_by else None

    time_grain = spec.get("time_grain")
    normalized["time_grain"] = None
    date_group_columns = [
        name for name in group_by if _is_date_column(df, name)
    ]
    pivot_column = None
    if operation == "pivot":
        if not spec.get("pivot_column"):
            raise CsvAnalysisError("A pivot needs a pivot_column.")
        pivot_column = resolve_column(df, spec["pivot_column"])
        if pivot_column in group_by:
            raise CsvAnalysisError(
                "The pivot column cannot also be a row grouping column."
            )
        if not group_by:
            raise CsvAnalysisError(
                "A pivot needs at least one row grouping column."
            )
        if not metrics or derived_metrics:
            raise CsvAnalysisError(
                "A pivot needs at least one metric and no derived metrics."
            )
        if _is_date_column(df, pivot_column):
            date_group_columns.append(pivot_column)
    elif spec.get("pivot_column"):
        raise CsvAnalysisError("pivot_column is only valid for a pivot.")
    normalized["pivot_column"] = pivot_column
    assumption = str(spec.get("assumption") or "").strip()
    normalized["assumption"] = assumption[:200] or None

    if time_grain:
        time_grain = str(time_grain).strip().lower()
        if time_grain not in TIME_GRAINS:
            raise CsvAnalysisError(
                f"Unsupported time_grain '{time_grain}'. Use one of: "
                + ", ".join(sorted(TIME_GRAINS)) + "."
            )
        if operation not in {"aggregate", "count_rows", "pivot"}:
            raise CsvAnalysisError(
                "time_grain is only supported for aggregates, row counts "
                "and pivots."
            )
        if not date_group_columns:
            raise CsvAnalysisError(
                "time_grain needs a date column in group_by."
            )
        normalized["time_grain"] = time_grain
        normalized["date_group_columns"] = date_group_columns
        if not normalized["sort_by"] and "descending" not in spec:
            # time series read chronologically unless told otherwise
            normalized["sort_by"] = date_group_columns[0]
            normalized["descending"] = False

    columns = [
        resolve_column(df, name)
        for name in _limited_items(
            spec.get("columns"),
            settings.CSV_MAX_TABLE_COLUMNS,
            "selected columns",
        )
    ]
    normalized["columns"] = columns

    if operation == "aggregate" and not metrics:
        raise CsvAnalysisError("An aggregate needs at least one metric.")

    if operation == "top_n":
        if not normalized["sort_by"]:
            raise CsvAnalysisError("top_n needs a sort_by column.")

        normalized["sort_by"] = resolve_column(df, normalized["sort_by"])

    if operation == "aggregate":
        if any(metric_filters.values()) and not metrics:
            raise CsvAnalysisError("Metric filters need at least one metric.")
        valid_sort_columns = set(group_by) | metric_names
        if normalized["sort_by"] and normalized["sort_by"] not in valid_sort_columns:
            raise CsvAnalysisError(
                "Aggregate sort_by must name a grouping column or metric."
            )

    if operation != "aggregate" and any(metric_filters.values()):
        raise CsvAnalysisError(
            "Metric-specific filters are only supported for aggregates."
        )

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

        if len(numeric) > 8:
            raise CsvAnalysisError(
                "Correlation supports at most eight numeric columns."
            )
        normalized["columns"] = numeric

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

    if _is_date_column(df, column):
        parsed = _date_series(series).dt.date

        def date_bound(bound: Any, upper: bool = False):
            text = str(bound).strip()
            try:
                if re.fullmatch(r"\d{4}", text):
                    text = f"{text}-12-31" if upper else f"{text}-01-01"
                elif re.fullmatch(r"\d{4}-\d{2}", text):
                    period = pd.Period(text, freq="M")
                    text = (
                        period.end_time.date().isoformat()
                        if upper
                        else period.start_time.date().isoformat()
                    )
                return pd.to_datetime(text, format="mixed", errors="raise").date()
            except (TypeError, ValueError) as exc:
                raise CsvAnalysisError(
                    f"'{bound}' is not a valid date for '{column}'. "
                    "Use YYYY-MM-DD."
                ) from exc

        if op == "between":
            lower, upper = value
            return parsed.between(
                date_bound(lower), date_bound(upper, upper=True), inclusive="both"
            )

        target = date_bound(value, upper=op == "<=")
        if op == "==":
            return parsed == target
        if op == "!=":
            return parsed != target
        if op == ">":
            return parsed > target
        if op == ">=":
            return parsed >= target
        if op == "<":
            return parsed < target
        if op == "<=":
            return parsed <= target

    if is_numeric(df, column):
        raw_values = value if op == "between" else [value]
        try:
            numbers = [
                float(_NUMERIC_JUNK.sub("", str(raw_value)))
                for raw_value in raw_values
            ]
        except (TypeError, ValueError) as exc:
            raise CsvAnalysisError(
                f"'{column}' is numeric, so '{value}' is not a valid "
                "value to compare with."
            ) from exc

        if op == "between":
            return series.between(numbers[0], numbers[1], inclusive="both")

        number = numbers[0]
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
        f"'{op}' can only compare numeric or date columns, and "
        f"'{column}' contains text."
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
    heading: str | None = None,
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
        "heading": heading or title.replace(_describe_filters(spec), "", 1),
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


FUNC_LABEL = {
    "sum": "Total", "mean": "Average", "median": "Median", "min": "Minimum",
    "max": "Maximum", "count": "Count of", "nunique": "Distinct",
    "std": "Std. dev. of", "var": "Variance of",
}


def _heading(spec: dict, by: list[str], extra: str = "") -> str:
    """Short human title; the filters are shown separately as chips."""

    parts = [
        f"{FUNC_LABEL.get(m['func'], m['func'])} "
        f"{'rows' if m['column'] == '*' else m['column']}"
        for m in spec["metrics"]
    ] + [d["name"] for d in spec["derived_metrics"]]
    text = " · ".join(parts) or "Result"
    if by:
        text += " by " + " and ".join(by)
    return text + extra


def _describe_filters(spec: dict) -> str:
    if not spec["filters"]:
        return ""

    parts = [
        f"{f['column']} {f['op']} {f['value']}" for f in spec["filters"]
    ]

    return " where " + " and ".join(parts)


def _evaluate_expression(expression: Any, values: dict[str, Any]) -> Any:
    if isinstance(expression, str):
        return values[expression]

    if not isinstance(expression, dict):
        return expression

    left = _evaluate_expression(expression["left"], values)
    right = _evaluate_expression(expression["right"], values)
    if left is None or right is None:
        return None

    operator = expression["operator"]
    if operator == "/" and right == 0:
        return None

    result = {
        "+": lambda: left + right,
        "-": lambda: left - right,
        "*": lambda: left * right,
        "/": lambda: left / right,
    }[operator]()
    return result if math.isfinite(float(result)) else None


def _metric_value(data: pd.DataFrame, metric: dict, row_count: int) -> Any:
    if metric["column"] == "*":
        return row_count
    return data[metric["column"]].agg(metric["func"])


def _pivot_result(
    spec: dict,
    frame: pd.DataFrame,
    row_columns: list[str],
    pivot_column: str,
    total_rows: int,
    filtered_rows: int,
) -> dict:
    metrics = spec["metrics"]
    multi = len(metrics) > 1

    if frame[pivot_column].nunique(dropna=False) > settings.CSV_MAX_TABLE_COLUMNS:
        raise CsvAnalysisError(
            f"'{pivot_column}' has more than "
            f"{settings.CSV_MAX_TABLE_COLUMNS} distinct values, which is "
            "too wide for a pivot table. Filter it or pick another column."
        )

    frame = frame.copy()
    frame[pivot_column] = frame[pivot_column].map(
        lambda v: "(blank)" if pd.isna(v) else str(v)
    )
    names = [metric["name"] for metric in metrics]
    wide = frame.pivot_table(
        index=row_columns, columns=pivot_column, values=names,
        aggfunc="first", dropna=False,
    )
    # columns: (metric, pivot value) -> ordered by pivot value, then metric
    values = sorted({column[1] for column in wide.columns})
    ordered = [(n, v) for v in values for n in names]
    wide = wide.reindex(columns=pd.MultiIndex.from_tuples(ordered))
    label = (lambda n, v: f"{v} · {n}") if multi else (lambda n, v: str(v))
    additive = {m["name"]: m["func"] in {"sum", "count"} for m in metrics}

    flat = pd.DataFrame(index=wide.index)
    for n, v in ordered:
        column = wide[(n, v)]
        flat[label(n, v)] = column.fillna(0) if additive[n] else column
    total_names = []
    for n in names:
        if additive[n]:
            total = "Total" if not multi else f"Total · {n}"
            flat[total] = sum(
                flat[label(n, v)] for v in values
            )
            total_names.append(total)
    flat = flat.reset_index()
    flat.columns = [str(c) for c in flat.columns]

    sort_by = spec["sort_by"]
    if sort_by in flat.columns:
        flat = flat.sort_values(sort_by, ascending=not spec["descending"])
    elif total_names:
        flat = flat.sort_values(total_names[0], ascending=False)
    else:
        flat = flat.sort_values(row_columns)

    has_totals = bool(total_names)
    if has_totals:
        total_row = {c: "" for c in row_columns}
        total_row[row_columns[0]] = "Total"
        for column in flat.columns[len(row_columns):]:
            total_row[column] = (
                flat[column].sum()
                if column in total_names
                or any(column == label(n, v) for n in names if additive[n] for v in values)
                else None
            )
        flat = pd.concat(
            [flat.head(spec["limit"]), pd.DataFrame([total_row])],
            ignore_index=True,
        )

    measure = ", ".join(
        f"{m['name']} ({m['func']} of {m['column']})" for m in metrics
    )
    title = (
        f"{measure} by {', '.join(row_columns)} and {pivot_column}"
        + _describe_filters(spec)
    )
    result = _result(
        {**spec, "limit": settings.CSV_MAX_RESULT_ROWS + 1},
        list(flat.columns), flat, title, total_rows, filtered_rows, 0,
        heading=_heading(spec, row_columns + [pivot_column]),
    )
    result["spec"] = spec
    result["pivot"] = {
        "rows": row_columns, "columns": pivot_column, "totals": has_totals,
        "row_label_count": len(row_columns), "metrics": names,
    }
    return result


def _bucket_dates(data: pd.DataFrame, columns: list[str], grain: str):
    """Replace date columns by their day/week/month/quarter/year label."""

    data = data.copy()
    for column in columns:
        parsed = _date_series(data[column])
        if grain == "day":
            labels = parsed.dt.strftime("%Y-%m-%d")
        elif grain == "week":  # week starting Monday
            start = parsed - pd.to_timedelta(parsed.dt.dayofweek, unit="D")
            labels = start.dt.strftime("%Y-%m-%d")
        elif grain == "month":
            labels = parsed.dt.strftime("%Y-%m")
        elif grain == "quarter":
            labels = parsed.dt.year.astype("Int64").astype(str) + (
                "-Q" + parsed.dt.quarter.astype("Int64").astype(str)
            )
        else:
            labels = parsed.dt.strftime("%Y")
        data[column] = labels.where(parsed.notna(), None)
    return data


def run_query(df: pd.DataFrame, spec: Any) -> dict:
    """Validate `spec` and execute it with pandas over the full data."""

    spec = normalize_spec(df, spec)
    total_rows = int(len(df))
    data = apply_filters(df, spec["filters"])
    filtered_rows = int(len(data))
    operation = spec["operation"]
    group_by = spec["group_by"]

    if spec.get("time_grain"):
        data = _bucket_dates(
            data, spec["date_group_columns"], spec["time_grain"]
        )

    pivot_column = spec.get("pivot_column")
    if operation == "pivot":
        group_by = group_by + [pivot_column]

    if operation == "count_rows":
        if group_by:
            frame = (
                data.groupby(group_by, dropna=False)
                .size()
                .reset_index(name="count")
                .sort_values(
                    spec["sort_by"]
                    if spec["sort_by"] in group_by
                    else "count",
                    ascending=not spec["descending"],
                )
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

    if operation in {"aggregate", "pivot"}:
        if group_by:
            frame = data[group_by].drop_duplicates().reset_index(drop=True)
            label_cols = len(group_by)
        else:
            frame = pd.DataFrame(index=[0])
            label_cols = 0

        for metric in spec["metrics"]:
            name = metric["name"]
            metric_data = apply_filters(
                data, spec["metric_filters"].get(name, [])
            )
            if group_by:
                if metric["column"] == "*":
                    values = (
                        metric_data.groupby(group_by, dropna=False)
                        .size()
                        .rename(name)
                        .reset_index()
                    )
                else:
                    values = (
                        metric_data.groupby(group_by, dropna=False)[
                            metric["column"]
                        ]
                        .agg(metric["func"])
                        .rename(name)
                        .reset_index()
                    )
                frame = frame.merge(values, on=group_by, how="left")
                if metric["func"] in {"sum", "count", "nunique"}:
                    frame[name] = frame[name].fillna(0)
                    # a left merge turns integer columns into floats
                    if metric["func"] in {"count", "nunique"} or (
                        metric["column"] != "*"
                        and pd.api.types.is_integer_dtype(df[metric["column"]])
                    ):
                        frame[name] = frame[name].astype("int64")
            else:
                frame[name] = _metric_value(
                    metric_data, metric, len(metric_data)
                )

        if operation == "pivot":
            return _pivot_result(
                spec, frame, group_by[:-1], pivot_column,
                total_rows, filtered_rows,
            )

        for derived in spec["derived_metrics"]:
            name = derived["name"]
            frame[name] = [
                _evaluate_expression(
                    derived["expression"],
                    {column: row[column] for column in frame.columns},
                )
                for _, row in frame.iterrows()
            ]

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

        metric_titles = [
            f"{metric['name']} ({metric['func']} of {metric['column']})"
            for metric in spec["metrics"]
        ]
        metric_titles.extend(
            metric["name"] for metric in spec["derived_metrics"]
        )
        title = ", ".join(metric_titles)
        if group_by:
            title += f" by {', '.join(group_by)}"
        title += _describe_filters(spec)
        for name, filters in spec["metric_filters"].items():
            if filters:
                title += (
                    f"; {name} where "
                    + " and ".join(
                        f"{item['column']} {item['op']} {item['value']}"
                        for item in filters
                    )
                )

        return _result(
            spec, list(frame.columns), frame, title,
            total_rows, filtered_rows, label_cols,
            heading=_heading(spec, group_by),
        )

    if operation == "top_n":
        sort_by = spec["sort_by"]
        columns = spec["columns"] or list(
            df.columns[:settings.CSV_MAX_TABLE_COLUMNS]
        )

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
