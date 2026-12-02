from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys

import pytest
from openpyxl import load_workbook

from twbpatch.vscode_backend import handle_request


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "日本語 workbook.twb"
    path.write_bytes(Path("tests/sample_minimal.twb").read_bytes())
    return path


def test_render_has_nonce_csp_and_escaped_workbook_data(source):
    result = handle_request({"operation": "render", "workbook": str(source)})
    html = result["html"]
    assert "default-src 'none'" in html
    assert "script-src 'nonce-" in html
    assert "acquireVsCodeApi()" in html
    assert "saveYaml" in html
    assert "unsafe-eval" not in html
    assert '<script nonce="' in html
    assert "__tabsdkConfirm" in html
    assert "var(--vscode-editor-background)" in html


def test_render_does_not_allow_data_to_close_script(source):
    source.write_text('<workbook><datasources><datasource name="x" '
                      'caption="&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;" />'
                      '</datasources><worksheets /></workbook>', encoding="utf-8")
    html = handle_request({"operation": "render", "workbook": str(source)})["html"]
    assert "</script><script>alert(1)" not in html
    blocks = re.findall(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', html, re.S)
    parsed = [json.loads(block) for block in blocks]
    assert parsed[0]["datasources"][0]["name"] == "</script><script>alert(1)</script>"


def test_concurrent_build_does_not_replace_output(source, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from twbpatch import TwbWorkbook

    barrier = Barrier(2)
    save = TwbWorkbook.save

    def synchronized_save(self, *args, **kwargs):
        save(self, *args, **kwargs)
        barrier.wait(timeout=20)

    monkeypatch.setattr(TwbWorkbook, "save", synchronized_save)
    config = tmp_path / "config.yaml"
    config.write_text("datasources: {}\n", encoding="utf-8")
    request = {"operation": "build", "workbook": str(source), "config": str(config),
               "output": str(tmp_path / "output.twb")}

    def build():
        try:
            handle_request(request)
            return "created"
        except FileExistsError:
            return "exists"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: build(), range(2))) == ["created", "exists"]


def test_apply_render_and_build_preserve_source(source, tmp_path):
    original = hashlib.sha256(source.read_bytes()).digest()
    config = tmp_path / "config.yaml"
    config.write_text("datasources: {}\n", encoding="utf-8")
    request = {"workbook": str(source), "config": str(config)}
    assert "html" in handle_request({**request, "operation": "render"})
    output = tmp_path / "output.twb"
    assert handle_request({**request, "operation": "build", "output": str(output)})["output"] == str(output)
    assert output.is_file()
    with pytest.raises(FileExistsError):
        handle_request({**request, "operation": "build", "output": str(output)})
    assert hashlib.sha256(source.read_bytes()).digest() == original


def test_build_from_current_screen_yaml(source, tmp_path):
    output = tmp_path / "screen.twb"
    result = handle_request({"operation": "build", "workbook": str(source),
                             "configText": "datasources: {}\n", "output": str(output)})
    assert result["output"] == str(output)
    assert output.is_file()
    with pytest.raises(ValueError):
        handle_request({"operation": "build", "workbook": str(source),
                        "configText": "[]", "output": str(tmp_path / "bad.twb")})


def test_excel_and_existing_output_protection(source, tmp_path):
    output = tmp_path / "定義.xlsx"
    request = {"operation": "excel", "workbook": str(source), "output": str(output)}
    handle_request(request)
    workbook = load_workbook(output)
    try:
        assert "データソース詳細_SQL" in workbook.sheetnames
    finally:
        workbook.close()
    before = output.read_bytes()
    with pytest.raises(FileExistsError):
        handle_request(request)
    assert output.read_bytes() == before


@pytest.mark.parametrize("packed", [False, True], ids=["twb", "twbx"])
def test_excel_reflects_screen_settings_via_temporary_twb(source, tmp_path, monkeypatch, packed):
    import zipfile
    import yaml
    import twbpatch.vscode_backend as backend

    if packed:
        archive = tmp_path / "日本語 workbook.twbx"
        with zipfile.ZipFile(archive, "w") as package:
            package.write(source, source.name)
        source = archive
    before = source.read_bytes()
    config = {
        "datasources": {"売上データ": {
            "renames": {"Sales": "変更後売上"},
            "calculations": [{"name": "画面の計算", "formula": "[変更後売上] * 2",
                              "datatype": "real", "role": "measure"}],
        }},
        "dashboards": [{"type": "dashboard", "name": "画面のダッシュボード", "rows": [{
            "areas": [{"kind": "worksheet", "chart": "draw_card", "sheet": "画面カード",
                       "datasource": "売上データ", "params": {"main_metric": "画面の計算"}}],
        }]}],
    }
    staged = []
    export = backend.export_excel

    def export_staged(input_path, output_path):
        path = Path(input_path)
        assert path.suffix == ".twb" and path != source
        assert path.is_file()
        staged.append(path)
        return export(input_path, output_path)

    monkeypatch.setattr(backend, "export_excel", export_staged)
    output = tmp_path / "screen-definition.xlsx"
    request = {"operation": "excel", "workbook": str(source), "output": str(output),
               "configText": yaml.safe_dump(config, allow_unicode=True)}
    handle_request(request)
    result = load_workbook(output)
    try:
        values = lambda name: {cell.value for row in result[name] for cell in row}
        assert {"変更後売上", "画面の計算"} <= values("フィールド")
        assert "画面のダッシュボード" in values("ダッシュボード一覧")
        assert "画面カード" in values("シート一覧")
    finally:
        result.close()
    assert len(staged) == 1 and not staged[0].parent.exists()
    assert source.read_bytes() == before
    output_before = output.read_bytes()
    with pytest.raises(FileExistsError):
        handle_request(request)
    assert output.read_bytes() == output_before


def test_excel_removes_internal_twb_when_export_fails(source, tmp_path, monkeypatch):
    import twbpatch.vscode_backend as backend

    staged = []

    def fail_export(input_path, output_path):
        staged.append(Path(input_path))
        assert staged[0].is_file()
        raise RuntimeError("export failed")

    monkeypatch.setattr(backend, "export_excel", fail_export)
    output = tmp_path / "failed.xlsx"
    with pytest.raises(RuntimeError, match="export failed"):
        handle_request({"operation": "excel", "workbook": str(source), "output": str(output),
                        "configText": "datasources: {}\n"})
    assert staged and not staged[0].parent.exists()
    assert not output.exists()


@pytest.mark.parametrize("payload", [None, [], {}, {"operation": "exec"},
    {"operation": "render", "workbook": 42},
    {"operation": "render", "workbook": "missing.py"},
    {"operation": "health", "extra": True}])
def test_rejects_invalid_requests(payload):
    with pytest.raises((ValueError, TypeError, FileNotFoundError)):
        handle_request(payload)


def test_rejects_original_as_output(source):
    with pytest.raises(FileExistsError):
        handle_request({"operation": "build", "workbook": str(source), "output": str(source)})


def test_module_protocol_returns_json_error_without_traceback():
    result = subprocess.run([sys.executable, "-m", "twbpatch.vscode_backend"],
                            input='{"operation":"exec"}', capture_output=True, text=True)
    assert result.returncode == 1
    assert json.loads(result.stdout)["ok"] is False
    assert "Traceback" not in result.stdout


def test_module_health_protocol():
    result = subprocess.run([sys.executable, "-m", "twbpatch.vscode_backend"],
                            input='{"operation":"health"}', capture_output=True, text=True)
    assert result.returncode == 0
    response = json.loads(result.stdout)
    assert response["ok"] is True
    assert response["result"]["protocol"] == 1
