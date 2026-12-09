import json

import pytest

from holosim.csv_converter import MAX_CSV_BYTES, CsvConversionError, csv_to_json


def test_csv_preserves_strings_quotes_newlines_and_unicode():
    output = csv_to_json(
        '\ufeffid,name,note\r\n001,Zoë,"Hello, ""world""\r\nsecond line"\r\n'
        '\r\n002,,\r\n'
    )
    assert json.loads(output) == [
        {"id": "001", "name": "Zoë", "note": 'Hello, "world"\r\nsecond line'},
        {"id": "002", "name": "", "note": ""},
    ]
    assert json.loads(csv_to_json("id,name\n")) == []


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "header row"),
        ("id, \n1,2", "non-empty"),
        ("id,id\n1,2", "unique"),
        ("id,name\n001", "2 fields"),
        ("id\n1,2", "1 fields"),
        ('id\n"unterminated', "Invalid CSV"),
        ("\ud800", "valid UTF-8"),
        ("é" * MAX_CSV_BYTES, "8 KiB"),
        ("key" + "a" * 1000 + "\n" + "x\n" * 280, "256 KiB"),
        (None, "must be text"),
    ],
    ids=[
        "missing-header",
        "blank-header-name",
        "duplicate-header",
        "short-row",
        "long-row",
        "unterminated-quote",
        "invalid-utf8",
        "csv-byte-limit",
        "json-byte-limit",
        "non-text-input",
    ],
)
def test_csv_rejects_invalid_or_oversized_input(text, reason):
    with pytest.raises(CsvConversionError, match=reason):
        csv_to_json(text)
