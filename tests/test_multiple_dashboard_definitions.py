from __future__ import annotations

import copy
import json
import re

import pytest

from twbpatch import TwbWorkbook
from twbpatch.html_export import render_workbook_html


def dashboard(name, sheet):
    return {"type": "dashboard", "name": name, "rows": [{"areas": [{
        "kind": "worksheet", "chart": "draw_card", "sheet": sheet,
        "datasource": "売上データ", "params": {"main_metric": "売上"},
    }]}]}


def tree(name, sheet):
    return {"type": "kpi_tree", "name": name, "datasource": "売上データ", "align": "center",
            "root": {"sheet": sheet, "params": {"main_metric": "粗利"}}}


def test_multiple_normal_and_kpi_definitions_generate_one_workbook(tmp_path):
    workbook = TwbWorkbook.open("tests/sample_minimal.twb")
    config = {"dashboards": [dashboard("売上", "売上カード"), tree("利益ツリー", "利益カード"),
                             dashboard("比較", "比較カード")]}
    before = copy.deepcopy(config)
    workbook.apply_config(config)
    assert [item.name for item in workbook.get_dashboards()] == ["売上", "利益ツリー", "比較"]
    assert config == before
    output = tmp_path / "multiple.twb"
    workbook.save(str(output))
    assert len(TwbWorkbook.open(str(output)).get_dashboards()) == 3


@pytest.mark.parametrize("definitions", [None, {}, [None], [{"type": "unknown", "name": "X"}],
    [dashboard("重複", "A"), tree("重複", "B")],
    [dashboard("A", "同じシート"), tree("B", "同じシート")],
    [dashboard(" ", "A")]])
def test_invalid_definitions_do_not_change_workbook(definitions):
    workbook = TwbWorkbook.open("tests/sample_minimal.twb")
    before = workbook.export_json()
    with pytest.raises((TypeError, ValueError)):
        workbook.apply_config({"design": {"font": "Arial"}, "dashboards": definitions})
    assert workbook.export_json() == before


def test_legacy_and_new_sections_cannot_be_combined():
    workbook = TwbWorkbook.open("tests/sample_minimal.twb")
    with pytest.raises(ValueError):
        workbook.apply_config({"dashboards": [], "dashboard": {"name": "old"}})


def test_html_preserves_all_definition_configs():
    config = {"dashboards": [dashboard("A", "Aカード"), tree("B", "Bカード")]}
    html = render_workbook_html(TwbWorkbook.open("tests/sample_minimal.twb").export_json(), config=config)
    match = re.search(r'id="config-data">(.*?)</script>', html, re.S)
    assert json.loads(match[1])["dashboards"] == config["dashboards"]
    assert 'id="dashboard-definition-select"' in html
