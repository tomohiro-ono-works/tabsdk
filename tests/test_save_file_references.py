from __future__ import annotations

from pathlib import Path
import zipfile

from lxml import etree as ET

from twbpatch import TwbWorkbook
from twbpatch.vscode_backend import handle_request
from twbpatch.writer import save_twb


def _source(folder):
    folder.mkdir()
    tree = ET.parse("tests/sample_minimal.twb")
    datasource = tree.find("./datasources/datasource")
    datasource.insert(0, ET.Element("connection", {"class": "excel-direct", "filename": "source.xlsx"}))
    extract = ET.SubElement(datasource, "extract")
    ET.SubElement(extract, "connection", {"class": "hyper", "dbname": "source.hyper"})
    path = folder / "source.twb"
    path.write_bytes(ET.tostring(tree, encoding="utf-8"))
    (folder / "source.xlsx").write_bytes(b"source Excel data")
    (folder / "source.hyper").write_bytes(b"source extract data")
    return path


def test_save_as_keeps_existing_local_data_references_reachable(tmp_path):
    source = _source(tmp_path / "input")
    output = tmp_path / "downloads" / "result.twb"
    output.parent.mkdir()
    before = source.read_bytes()
    workbook = TwbWorkbook.open(str(source))
    model_before = ET.tostring(workbook.tree)
    workbook.save(str(output))
    result = ET.parse(str(output))
    for key, filename in (("filename", "source.xlsx"), ("dbname", "source.hyper")):
        reference = result.xpath(f"string(//connection/@{key})")
        assert Path(reference).is_absolute()
        assert Path(reference).resolve() == (source.parent / filename).resolve()
    assert source.read_bytes() == before
    assert ET.tostring(workbook.tree) == model_before


def test_staged_webview_export_resolves_against_original_workbook(tmp_path):
    source = _source(tmp_path / "input")
    output = tmp_path / "downloads" / "result.twb"
    output.parent.mkdir()
    handle_request({"operation": "build", "workbook": str(source), "output": str(output),
                    "configText": "datasources: {}\n"})
    result = ET.parse(str(output))
    assert Path(result.xpath("string(//connection[@class='hyper']/@dbname)")) == source.parent / "source.hyper"


def test_twbx_export_copies_packaged_extract_out_of_temporary_directory(tmp_path, monkeypatch):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    source = _source(tmp_path / "input")
    package = tmp_path / "source.twbx"
    with zipfile.ZipFile(package, "w") as archive:
        for path in source.parent.iterdir():
            archive.write(path, path.name)
    output = tmp_path / "downloads" / "result.twb"
    output.parent.mkdir()
    handle_request({"operation": "build", "workbook": str(package), "output": str(output),
                    "configText": "datasources: {}\n"})
    result = ET.parse(str(output))
    reference = result.xpath("string(//connection[@class='hyper']/@dbname)")
    assert not Path(reference).is_absolute()
    assert (output.parent / reference).read_bytes() == b"source extract data"
    assert (output.parent / "source.xlsx").read_bytes() == b"source Excel data"


def test_remote_database_names_and_bundled_assets_are_unchanged(tmp_path):
    source = _source(tmp_path / "input")
    tree = ET.parse(str(source))
    datasource = tree.find("./datasources/datasource")
    ET.SubElement(datasource, "connection", {"class": "postgres", "dbname": "remote_database"})
    (source.parent / "remote_database").write_bytes(b"not a local database reference")
    output = tmp_path / "downloads" / "result.twb"
    output.parent.mkdir()
    save_twb(tree, str(output), source_directory=source.parent,
             attachments=[("source.hyper", b"bundled extract")])
    result = ET.parse(str(output))
    assert result.xpath("string(//connection[@class='postgres']/@dbname)") == "remote_database"
    assert result.xpath("string(//connection[@class='hyper']/@dbname)") == "source.hyper"
    assert (output.parent / "source.hyper").read_bytes() == b"bundled extract"
