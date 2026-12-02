from __future__ import annotations

import hashlib
import zipfile
from xml.sax.saxutils import escape

from openpyxl import load_workbook
import pytest

from twbpatch import export_excel, get_definitions


SQL_SHEET = "データソース詳細_SQL"
SQL_COLUMNS = ["データソース名", "カスタムSQL　行番号", "カスタムSQL　行本文"]


def _write_workbook(tmp_path, datasources):
    path = tmp_path / "custom_sql.twb"
    path.write_text(
        f"<workbook><datasources>{datasources}</datasources><worksheets /></workbook>",
        encoding="utf-8",
    )
    return path


def _sql_relation(sql):
    return '<relation type="text">' + escape(sql).replace("\r", "&#13;") + '</relation>'


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_sql_definition_preserves_lines_blanks_and_indentation(tmp_path, newline):
    source = _write_workbook(
        tmp_path,
        '<datasource name="ds" caption="売上">'
        '<connection class="federated">'
        + _sql_relation(newline.join(["SELECT", "  '日本語' AS label,", "", "  amount", "FROM orders"]))
        + '</connection></datasource>',
    )

    frame = get_definitions(str(source))[SQL_SHEET]

    assert list(frame.columns) == SQL_COLUMNS
    assert list(frame.itertuples(index=False, name=None)) == [
        ("売上", 1, "SELECT"),
        ("売上", 2, "  '日本語' AS label,"),
        ("売上", 3, ""),
        ("売上", 4, "  amount"),
        ("売上", 5, "FROM orders"),
    ]


def test_sql_definition_includes_nested_queries_and_resets_number_per_datasource(tmp_path):
    source = _write_workbook(
        tmp_path,
        '<datasource name="z" caption="Z"><connection class="federated">'
        '<relation type="join"><relation type="table" name="orders" />'
        '<relation type="union">'
        + _sql_relation("SELECT 1\nFROM one")
        + _sql_relation("SELECT 2\nFROM two")
        + '</relation></relation></connection></datasource>'
        '<datasource name="a" caption="A"><object-graph><objects><object id="logical">'
        '<properties>' + _sql_relation("SELECT 3\nFROM three")
        + '</properties></object></objects></object-graph></datasource>',
    )

    rows = list(get_definitions(str(source))[SQL_SHEET].itertuples(index=False, name=None))

    assert rows == [
        ("A", 1, "SELECT 3"), ("A", 2, "FROM three"),
        ("Z", 1, "SELECT 1"), ("Z", 2, "FROM one"),
        ("Z", 3, "SELECT 2"), ("Z", 4, "FROM two"),
    ]


def test_sql_definition_without_custom_sql_keeps_empty_schema(tmp_path):
    source = _write_workbook(
        tmp_path,
        '<datasource name="ds"><connection><relation type="table" name="orders" />'
        '</connection></datasource>',
    )

    frame = get_definitions(str(source))[SQL_SHEET]

    assert frame.empty
    assert list(frame.columns) == SQL_COLUMNS


@pytest.mark.parametrize("packed", [False, True], ids=["twb", "twbx"])
def test_excel_sql_sheet_preserves_numeric_order_and_does_not_overwrite(tmp_path, packed):
    source = _write_workbook(
        tmp_path,
        '<datasource name="ds" caption="売上"><connection>'
        + _sql_relation("\n".join(["SELECT 1", "", *[f"-- line {number}" for number in range(3, 13)]]))
        + '</connection></datasource>',
    )
    if packed:
        package = tmp_path / "custom_sql.twbx"
        with zipfile.ZipFile(package, "w") as archive:
            archive.write(source, source.name)
        source = package
    source_hash = hashlib.sha256(source.read_bytes()).digest()
    output = tmp_path / "definition.xlsx"

    export_excel(str(source), str(output))

    workbook = load_workbook(output)
    try:
        assert len(workbook.sheetnames) == 8
        sheet = workbook[SQL_SHEET]
        assert [cell.value for cell in sheet[1]] == SQL_COLUMNS
        assert list(sheet.iter_rows(min_row=2, values_only=True)) == [
            ("売上", 1, "SELECT 1"), ("売上", 2, None),
            *[("売上", number, f"-- line {number}") for number in range(3, 13)],
        ]
    finally:
        workbook.close()
    output_hash = hashlib.sha256(output.read_bytes()).digest()
    with pytest.raises(FileExistsError):
        export_excel(str(source), str(output))
    assert hashlib.sha256(output.read_bytes()).digest() == output_hash
    assert hashlib.sha256(source.read_bytes()).digest() == source_hash
