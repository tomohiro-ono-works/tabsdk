from dataclasses import replace
from io import BytesIO
from pathlib import Path
import zipfile

import pytest

from twbpatch.input_limits import InputLimits, inspect_input, read_limited, copy_limited
from twbpatch.parser import open_workbook_file
from twbpatch.vscode_backend import handle_request


def package(tmp_path, *, data=b"extract data", xml=None):
    path = tmp_path / "source.twbx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("source.twb", xml or Path("tests/sample_minimal.twb").read_bytes())
        archive.writestr("Data/source.hyper", data)
    return path


def test_approved_defaults_and_config_validation():
    limits = InputLimits.from_settings(None)
    assert (limits.xml_warning_bytes, limits.xml_max_bytes) == (50 * 1024**2, 100 * 1024**2)
    assert (limits.expanded_warning_bytes, limits.expanded_max_bytes) == (10 * 1024**3, 20 * 1024**3)
    assert InputLimits.from_settings({"xmlWarningMiB": 60, "xmlLimitMiB": 120}).xml_max_bytes == 120 * 1024**2
    for value in [{"xmlLimitMiB": 0}, {"xmlLimitMiB": True}, {"xmlLimitMiB": float("inf")},
                  {"xmlWarningMiB": 101}, {"unknown": 1}, []]:
        with pytest.raises((TypeError, ValueError)):
            InputLimits.from_settings(value)


def test_xml_boundary_and_actual_read_limit(tmp_path):
    path = tmp_path / "source.twb"
    path.write_bytes(b"x" * 10)
    limits = replace(InputLimits(), xml_warning_bytes=5, xml_max_bytes=10)
    assert inspect_input(path, limits)["warnings"]
    assert read_limited(BytesIO(b"x" * 10), 10) == b"x" * 10
    with pytest.raises(ValueError, match="上限"):
        read_limited(BytesIO(b"x" * 11), 10)
    path.write_bytes(b"x" * 11)
    with pytest.raises(ValueError, match="上限"):
        inspect_input(path, limits)


def test_streaming_copy_measures_actual_bytes():
    class BoundedRead(BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 1024 * 1024
            return super().read(size)
    output = BytesIO()
    assert copy_limited(BoundedRead(b"abc"), output, 3) == 3
    assert output.getvalue() == b"abc"
    with pytest.raises(ValueError, match="上限"):
        copy_limited(BoundedRead(b"abcd"), BytesIO(), 3)


def test_render_and_excel_do_not_expand_data(tmp_path, monkeypatch):
    source = package(tmp_path, data=b"x" * 10000)
    limits = replace(InputLimits(), expanded_warning_bytes=1, expanded_max_bytes=2)
    parsed = open_workbook_file(str(source), limits=limits, extract_data=False)
    assert parsed.extract_dir is None and parsed.is_twbx
    assert not inspect_input(source, limits, extract_data=False)["warnings"]
    with pytest.raises(ValueError, match="上限"):
        open_workbook_file(str(source), limits=limits)
    def forbidden(*args, **kwargs):
        raise AssertionError("data extraction is unnecessary for render/excel")
    monkeypatch.setattr(zipfile.ZipFile, "extractall", forbidden)
    # Reading the package member as a stream is allowed; data must not be read.
    original_open = zipfile.ZipFile.open
    def xml_only(self, name, *args, **kwargs):
        filename = name.filename if isinstance(name, zipfile.ZipInfo) else name
        assert not filename.endswith(".hyper")
        return original_open(self, name, *args, **kwargs)
    monkeypatch.setattr(zipfile.ZipFile, "open", xml_only)
    assert "html" in handle_request({"operation": "render", "workbook": str(source)})
    assert "output" in handle_request({"operation": "excel", "workbook": str(source),
                                       "output": str(tmp_path / "result.xlsx")})


@pytest.mark.parametrize("name", ["../escape.txt", "C:/escape.txt", "a/../escape.txt", "NUL", "Data/CON.hyper"])
def test_unsafe_zip_names_rejected_before_extraction(tmp_path, name):
    source = package(tmp_path)
    with zipfile.ZipFile(source, "a") as archive:
        archive.writestr(name, b"x")
    with pytest.raises(ValueError):
        open_workbook_file(str(source))
    assert not (tmp_path / "escape.txt").exists()


def test_failed_extraction_is_cleaned(tmp_path, monkeypatch):
    import twbpatch.parser as parser
    source = package(tmp_path)
    def fail(source, target, maximum):
        target.write(b"partial")
        raise ValueError("simulated read failure")
    monkeypatch.setattr(parser, "copy_limited", fail)
    monkeypatch.setattr(parser.tempfile, "tempdir", str(tmp_path))
    with pytest.raises(ValueError, match="simulated"):
        open_workbook_file(str(source))
    assert not list(tmp_path.glob("twbpatch_*"))


def test_confirmation_precedes_processing_and_cannot_bypass_hard_limit(tmp_path):
    source = tmp_path / "large.twb"
    source.write_text('<workbook><!--' + 'x' * (1024**2) + '--></workbook>', encoding="utf-8")
    request = {"operation": "build", "workbook": str(source), "output": str(tmp_path / "result.twb"),
               "configText": "datasources: {}\n", "inputLimits": {"xmlWarningMiB": 1, "xmlLimitMiB": 2}}
    result = handle_request(request)
    assert result["confirmationRequired"] and result["warnings"]
    assert not Path(request["output"]).exists()
    assert "output" in handle_request({**request, "confirmLargeInput": True})


def test_confirmation_flag_does_not_bypass_hard_limit(tmp_path):
    source = tmp_path / "large.twb"
    source.write_bytes(b"x" * (1024**2 + 1))
    with pytest.raises(ValueError, match="上限"):
        handle_request({"operation": "render", "workbook": str(source), "confirmLargeInput": True,
                        "inputLimits": {"xmlWarningMiB": 1, "xmlLimitMiB": 1}})


def test_dtd_is_rejected_without_resolving_entities(tmp_path):
    source = tmp_path / "entity.twb"
    source.write_text('<!DOCTYPE workbook [<!ENTITY value "benign">]><workbook>&value;</workbook>')
    with pytest.raises(ValueError, match="DTD"):
        open_workbook_file(str(source))


def test_metadata_only_package_cannot_silently_save_broken_references(tmp_path):
    from twbpatch import TwbWorkbook
    from twbpatch.errors import SaveError
    workbook = TwbWorkbook.open(str(package(tmp_path)), extract_data=False)
    workbook.reload()
    assert workbook._parsed.extract_dir is None
    with pytest.raises(SaveError, match='extract_data=True'):
        workbook.save(str(tmp_path / 'broken.twb'))
    assert not (tmp_path / 'broken.twb').exists()


def test_backend_copies_packaged_data_without_read_bytes(tmp_path, monkeypatch):
    from lxml import etree as ET
    tree = ET.parse('tests/sample_minimal.twb')
    extract = ET.SubElement(tree.find('./datasources/datasource'), 'extract')
    ET.SubElement(extract, 'connection', {'class': 'hyper', 'dbname': 'Data/source.hyper'})
    source = package(tmp_path, xml=ET.tostring(tree))
    output = tmp_path / 'result.twb'
    original = Path.read_bytes
    def bounded_only(path):
        if path.suffix == '.hyper':
            raise AssertionError('whole-data read is forbidden')
        return original(path)
    monkeypatch.setattr(Path, 'read_bytes', bounded_only)
    handle_request({'operation': 'build', 'workbook': str(source), 'output': str(output),
                    'configText': 'datasources: {}\n'})
    with (tmp_path / 'Data/source.hyper').open('rb') as stream:
        assert stream.read() == b'extract data'
    from twbpatch.writer import save_twb
    data = tmp_path / 'source.hyper'
    data.write_bytes(b'contents')
    save_twb(ET.parse('tests/sample_minimal.twb'), str(tmp_path / 'with-data.twb'),
             attachments=[('nested/target.hyper', data)])
    with (tmp_path / 'nested/target.hyper').open('rb') as stream:
        assert stream.read() == b'contents'


def test_space_failure_stops_before_extraction_or_output(tmp_path, monkeypatch):
    import shutil
    from collections import namedtuple
    source = package(tmp_path)
    usage = namedtuple('usage', 'total used free')
    monkeypatch.setattr(shutil, 'disk_usage', lambda _: usage(100, 100, 0))
    output = tmp_path / 'result.twb'
    with pytest.raises(ValueError, match='空き容量'):
        handle_request({'operation': 'build', 'workbook': str(source), 'output': str(output),
                        'configText': 'datasources: {}\n'})
    assert not output.exists()


def test_partial_publication_is_removed_but_existing_target_is_preserved(tmp_path, monkeypatch):
    import twbpatch.writer as writer
    def fail(source, stream):
        stream.write(b'partial')
        raise OSError('simulated interrupted copy')
    monkeypatch.setattr(writer, 'copy_source', fail)
    target = tmp_path / 'output.hyper'
    with pytest.raises(OSError, match='simulated'):
        writer.copy_exclusive(b'data', target)
    assert not target.exists()
    target.write_bytes(b'original')
    with pytest.raises(FileExistsError):
        writer.copy_exclusive(b'data', target)
    assert target.read_bytes() == b'original'


def test_template_warning_uses_host_limits_and_confirmation(tmp_path):
    source = tmp_path / 'source.twb'
    source.write_bytes(Path('tests/sample_minimal.twb').read_bytes())
    folder = tmp_path / 'templates/large'
    folder.mkdir(parents=True)
    template = folder / 'template.twb'
    template.write_text('<workbook><!--' + 'x' * 1024**2 + '--></workbook>')
    request = {'operation': 'render', 'workbook': str(source), 'templateRoot': str(folder.parent),
               'inputLimits': {'xmlWarningMiB': 1, 'xmlLimitMiB': 2}}
    assert handle_request(request)['confirmationRequired']
    assert 'html' in handle_request({**request, 'confirmLargeInput': True})
