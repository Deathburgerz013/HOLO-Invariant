"""Bounded CSV-to-JSON conversion without file or network access."""

from __future__ import annotations

import csv
from io import StringIO
import json


MAX_CSV_BYTES = 8 * 1024
MAX_JSON_BYTES = 256 * 1024


class CsvConversionError(ValueError):
    """The CSV cannot be converted within the supported input contract."""


def csv_to_json(text: str) -> str:
    """Convert comma-separated UTF-8 text with one header row to JSON.

    Cells remain strings. Blank data lines are ignored. Repeated or empty
    header names and rows with a different width are rejected.
    """
    if not isinstance(text, str):
        raise CsvConversionError("CSV input must be text.")
    try:
        if len(text.encode("utf-8")) > MAX_CSV_BYTES:
            raise CsvConversionError("Choose a CSV file no larger than 8 KiB.")
    except UnicodeEncodeError as exc:
        raise CsvConversionError("CSV input must be valid UTF-8.") from exc

    reader = csv.reader(StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    rows = []
    size = len("[\n\n]\n")
    try:
        headers = next(reader, [])
        if not headers or any(not name.strip() for name in headers):
            raise CsvConversionError("CSV requires a header row with non-empty names.")
        if len(set(headers)) != len(headers):
            raise CsvConversionError("CSV column names must be unique.")

        for row in reader:
            if not row:
                continue
            if len(row) != len(headers):
                raise CsvConversionError(
                    f"CSV row ending at line {reader.line_num} must have "
                    f"{len(headers)} fields."
                )
            line = "  " + json.dumps(dict(zip(headers, row)), ensure_ascii=False)
            size += len(line.encode("utf-8")) + (2 if rows else 0)
            if size > MAX_JSON_BYTES:
                raise CsvConversionError("Converted JSON exceeds 256 KiB.")
            rows.append(line)
    except csv.Error as exc:
        raise CsvConversionError(f"Invalid CSV near line {reader.line_num}.") from exc

    return "[\n" + ",\n".join(rows) + "\n]\n" if rows else "[]\n"
