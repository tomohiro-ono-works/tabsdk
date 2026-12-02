"""Input budgets shared by the native host and Python readers (no UI dependencies)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import math
import stat
import zipfile
import ntpath

MIB = 1024**2
GIB = 1024**3
CHUNK_BYTES = MIB
MAX_ZIP_MEMBERS = 10000


class InputConfirmationRequired(ValueError):
    def __init__(self, warnings):
        super().__init__('\n'.join(warnings))
        self.warnings = warnings


@dataclass(frozen=True)
class InputLimits:
    xml_warning_bytes: int = 50 * MIB
    xml_max_bytes: int = 100 * MIB
    expanded_warning_bytes: int = 10 * GIB
    expanded_max_bytes: int = 20 * GIB
    require_confirmation: bool = False

    def __post_init__(self):
        for name in ('xml_warning_bytes', 'xml_max_bytes', 'expanded_warning_bytes', 'expanded_max_bytes'):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise ValueError(f'{name}: positive byte count required')
        if self.xml_warning_bytes > self.xml_max_bytes or self.expanded_warning_bytes > self.expanded_max_bytes:
            raise ValueError('inputLimits: warning must not exceed hard limit')
        if type(self.require_confirmation) is not bool:
            raise ValueError('require_confirmation must be boolean')

    @classmethod
    def from_settings(cls, settings):
        if settings is None:
            return cls()
        units = {'xmlWarningMiB': ('xml_warning_bytes', MIB),
                 'xmlLimitMiB': ('xml_max_bytes', MIB),
                 'expandedWarningGiB': ('expanded_warning_bytes', GIB),
                 'expandedLimitGiB': ('expanded_max_bytes', GIB)}
        if not isinstance(settings, dict) or settings.keys() - units.keys():
            raise ValueError('inputLimits: unknown settings')
        values = {}
        for key, value in settings.items():
            if type(value) not in (int, float) or not math.isfinite(value) or value < 1 or value != int(value):
                raise ValueError(f'inputLimits.{key}: positive integer required')
            field, unit = units[key]
            values[field] = int(value) * unit
        result = cls(**values)
        if result.xml_warning_bytes > result.xml_max_bytes or result.expanded_warning_bytes > result.expanded_max_bytes:
            raise ValueError('inputLimits: warning must not exceed hard limit')
        return result


def check_limit(size, maximum, label):
    if size > maximum:
        raise ValueError(f'{label}が上限を超えています（{size:,} bytes / 上限 {maximum:,} bytes）。tabsdk.inputLimits を確認してください。')


def read_limited(source, maximum):
    parts = []
    total = 0
    while True:
        chunk = source.read(min(CHUNK_BYTES, maximum - total + 1))
        if not chunk:
            return b''.join(parts)
        total += len(chunk)
        check_limit(total, maximum, 'XML/YAML入力')
        parts.append(chunk)


def copy_limited(source, target, maximum):
    total = 0
    while True:
        chunk = source.read(min(CHUNK_BYTES, maximum - total + 1))
        if not chunk:
            return total
        total += len(chunk)
        check_limit(total, maximum, '展開データ')
        target.write(chunk)


def zip_members(archive):
    members = archive.infolist()
    if len(members) > MAX_ZIP_MEMBERS:
        raise ValueError(f'TWBXの項目数が上限 {MAX_ZIP_MEMBERS:,} 件を超えています')
    seen = set()
    for item in members:
        name = item.filename.rstrip('/')
        parts = name.split('/')
        if (not name or '\\' in name or ':' in name or PurePosixPath(name).is_absolute()
                or any(part in ('', '.', '..') or part.rstrip(' .') != part or ntpath.isreserved(part) for part in parts)
                or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1):
            raise ValueError(f'invalid TWBX member path/type: {item.filename}')
        key = name.casefold()
        if key in seen:
            raise ValueError(f'duplicate TWBX member: {item.filename}')
        seen.add(key)
    workbooks = [item for item in members if item.filename.lower().endswith('.twb') and not item.is_dir()]
    if len(workbooks) != 1:
        raise ValueError('TWBX must contain exactly one TWB')
    return members, workbooks[0]


def inspect_input(path, limits=None, *, extract_data=True):
    limits = limits or InputLimits()
    path = Path(path)
    expanded = 0
    if path.suffix.lower() == '.twbx':
        with zipfile.ZipFile(path) as archive:
            members, workbook = zip_members(archive)
            xml_size = workbook.file_size
            expanded = sum(item.file_size for item in members if not item.is_dir())
    else:
        xml_size = path.stat().st_size
    check_limit(xml_size, limits.xml_max_bytes, '定義XML')
    warnings = []
    if xml_size > limits.xml_warning_bytes:
        warnings.append(f'定義XMLが警告値を超えています（{xml_size / MIB:.1f} MiB）。処理に時間やメモリを使う場合があります。')
    if extract_data:
        check_limit(expanded, limits.expanded_max_bytes, '展開データ合計')
        if expanded > limits.expanded_warning_bytes:
            warnings.append(f'展開データ合計が確認値を超えています（{expanded / GIB:.1f} GiB）。一時領域と出力先の空き容量が必要です。')
    return {'xmlBytes': xml_size, 'expandedBytes': expanded, 'warnings': warnings}


def enforce_input(path, limits, *, extract_data=True):
    result = inspect_input(path, limits, extract_data=extract_data)
    if limits.require_confirmation and result['warnings']:
        raise InputConfirmationRequired(result['warnings'])
    return result
