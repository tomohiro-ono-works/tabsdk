from __future__ import annotations

import tempfile
import zipfile
import shutil
from pathlib import Path
from dataclasses import dataclass
from lxml import etree as ET
from .xml import parse_xml_text
from .input_limits import InputLimits, enforce_input, read_limited, copy_limited, zip_members


@dataclass
class ParsedWorkbook:
    tree: ET._ElementTree
    source_path: str
    is_twbx: bool
    twb_inner_path: str | None = None
    extract_dir: str | None = None
    limits: InputLimits | None = None
    extract_data: bool = True


def open_template_workbook_file(path: str, *, limits=None) -> ParsedWorkbook:
    """Read only the workbook member, without extracting template packages."""
    from pathlib import PurePosixPath
    limits = limits or InputLimits()
    enforce_input(path, limits, extract_data=False)

    if path.lower().endswith('.twb'):
        with open(path, 'rb') as source:
            return ParsedWorkbook(_parse_template_xml(read_limited(source, limits.xml_max_bytes).decode('utf-8')), path, False, limits=limits)
    if not path.lower().endswith('.twbx'):
        raise ValueError('template must be TWB or TWBX')
    with zipfile.ZipFile(path) as package:
        names = package.namelist()
        workbooks = [name for name in names if name.lower().endswith('.twb')]
        if len(workbooks) != 1:
            raise ValueError('template TWBX must contain exactly one TWB')
        member = workbooks[0]
        if PurePosixPath(member).is_absolute() or '\\' in member or ':' in member or '..' in member.split('/'):
            raise ValueError('invalid template workbook member path')
        with package.open(member) as stream:
            return ParsedWorkbook(_parse_template_xml(read_limited(stream, limits.xml_max_bytes).decode('utf-8')), path, True, member, limits=limits)


def _parse_template_xml(text: str) -> ET._ElementTree:
    parser = ET.XMLParser(remove_blank_text=True, resolve_entities=False, no_network=True)
    root = ET.fromstring(text.encode('utf-8'), parser=parser)
    if root.tag != 'workbook' or root.getroottree().docinfo.doctype:
        raise ValueError('template must contain a workbook without a DTD')
    return root.getroottree()


def open_workbook_file(path: str, *, limits: InputLimits | None = None, extract_data: bool = True) -> ParsedWorkbook:
    limits = limits or InputLimits()
    enforce_input(path, limits, extract_data=extract_data)
    lower = path.lower()
    if lower.endswith(".twb"):
        with open(path, "rb") as f:
            return ParsedWorkbook(parse_xml_text(read_limited(f, limits.xml_max_bytes).decode('utf-8')), path, False,
                                  limits=limits, extract_data=extract_data)
    if lower.endswith(".twbx"):
        with zipfile.ZipFile(path, "r") as zf:
            members, workbook = zip_members(zf)
            with zf.open(workbook) as stream:
                tree = parse_xml_text(read_limited(stream, limits.xml_max_bytes).decode('utf-8'))
            if not extract_data:
                return ParsedWorkbook(tree, path, True, workbook.filename, limits=limits, extract_data=False)
            total = sum(item.file_size for item in members)
            if total > shutil.disk_usage(tempfile.gettempdir()).free:
                raise ValueError('TWBX展開先の空き容量が不足しています')
            extract_dir = tempfile.mkdtemp(prefix="twbpatch_")
            try:
                written = 0
                for item in members:
                    target = Path(extract_dir) / item.filename
                    if item.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(item) as stream, target.open('xb') as output:
                        written += copy_limited(stream, output, limits.expanded_max_bytes - written)
                return ParsedWorkbook(tree, path, True, workbook.filename, extract_dir, limits, True)
            except BaseException:
                cleanup = Path(extract_dir).resolve()
                if cleanup.parent != Path(tempfile.gettempdir()).resolve() or not cleanup.name.startswith('twbpatch_'):
                    raise RuntimeError('invalid extraction cleanup directory')
                shutil.rmtree(cleanup)
                raise
    raise ValueError("対応している拡張子は .twb / .twbx です。")
