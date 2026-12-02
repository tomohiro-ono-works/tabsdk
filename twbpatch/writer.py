from __future__ import annotations

import copy
import os
import zipfile
import hashlib
from pathlib import Path, PurePosixPath, PureWindowsPath
from lxml import etree as ET
from .errors import SaveError
from .xml import tree_to_text, write_text
from .input_limits import copy_limited


def source_digest(source):
    digest = hashlib.sha256()
    if isinstance(source, bytes):
        digest.update(source)
    else:
        with Path(source).open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024**2), b''):
                digest.update(chunk)
    return digest.digest()


def copy_source(source, stream):
    if isinstance(source, bytes):
        stream.write(source)
    else:
        with Path(source).open('rb') as reader:
            copy_limited(reader, stream, Path(source).stat().st_size)


def copy_exclusive(source, target):
    # Only remove a partial file created by this invocation, never an existing one.
    stream = Path(target).open('xb')
    try:
        with stream:
            copy_source(source, stream)
    except BaseException:
        Path(target).unlink(missing_ok=True)
        raise


def validate_attachment_name(name: str) -> None:
    if not isinstance(name, str) or not name or '\\' in name or ':' in name:
        raise ValueError(f"invalid attachment path: {name}")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in {'.', '..'} for part in name.split('/')):
        raise ValueError(f"invalid attachment path: {name}")


def _prepare_attachments(folder: str, attachments, overwrite: bool):
    root = Path(folder).resolve()
    copies = []
    seen = {}
    for name, source in attachments or []:
        validate_attachment_name(name)
        target = (root / name).resolve()
        if not target.is_relative_to(root):
            raise SaveError(f"同梱ファイルが保存領域の外を参照しています: {name}")
        parent = target.parent
        while parent.is_relative_to(root):
            if parent.exists() and not parent.is_dir():
                raise SaveError(f"同梱ファイルの保存先フォルダがファイルです: {parent}")
            if parent == root:
                break
            parent = parent.parent
        digest = source_digest(source)
        if target in seen and seen[target] != digest:
            raise SaveError(f"同梱ファイル名が重複しています: {name}")
        seen[target] = digest
        if target.exists():
            if not target.is_file():
                raise SaveError(f"同梱ファイルの保存先がファイルではありません: {target}")
            if source_digest(target) == digest:
                continue
            if not overwrite:
                raise SaveError(f"同梱ファイルの保存先に別の内容のファイルがあります: {target}")
        copies.append((target, source))
    return copies


def _write_attachments(copies):
    for target, source in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('wb') as stream:
            copy_source(source, stream)


_FILE_CONNECTION_ATTRIBUTES = {
    "excel-direct": "filename", "excel": "filename", "textscan": "filename",
    "json": "filename", "stat-direct": "filename", "spatial": "filename",
    "hyper": "dbname", "sqlite": "dbname",
}


def _prepare_file_references(tree, source_directory, package_directory, attachments):
    attachments = list(attachments or [])
    if source_directory is None:
        return tree, attachments
    updated = copy.deepcopy(tree)
    source_directory = Path(source_directory).resolve()
    package_directory = Path(package_directory).resolve() if package_directory is not None else None
    bundled_names = {name for name, _ in attachments}
    for connection in updated.xpath("//*[local-name()='datasource']//*[local-name()='connection']"):
        attribute = _FILE_CONNECTION_ATTRIBUTES.get(connection.get("class"))
        if attribute is None:
            continue
        value = connection.get(attribute)
        if not value:
            continue
        normalized = value.replace("\\", "/")
        if normalized in bundled_names or Path(value).is_absolute() or PureWindowsPath(value).is_absolute():
            continue
        resource = (source_directory / normalized).resolve()
        if package_directory is not None and not resource.is_relative_to(package_directory):
            raise SaveError(f"同梱データの参照先がパッケージ外です: {value}")
        if not resource.is_file():
            # Keep unresolved/connector-specific values rather than inventing a path.
            continue
        if package_directory is None:
            connection.set(attribute, resource.as_posix())
        else:
            name = resource.relative_to(package_directory).as_posix()
            connection.set(attribute, name)
            attachments.append((name, resource))
    return updated, attachments


def save_twb(
    tree: ET._ElementTree,
    path: str,
    *,
    overwrite: bool = False,
    attachments: list[tuple[str, Path | bytes]] | None = None,
    source_directory: str | Path | None = None,
    package_directory: str | Path | None = None,
) -> None:
    """`attachments` は .twb から相対パス（ファイル名）で参照する同梱ファイル。.twb の隣へ置く。"""
    if os.path.exists(path) and not overwrite:
        raise SaveError(f"保存先ファイルが既に存在します: {path}")
    # 書き込む前に置き場所を確かめる。途中で止まって .twb だけ書かれた状態にしない。
    folder = os.path.dirname(os.path.abspath(path))
    tree, attachments = _prepare_file_references(tree, source_directory, package_directory, attachments)
    copies = _prepare_attachments(folder, attachments, overwrite)
    write_text(path, tree_to_text(tree))
    _write_attachments(copies)


def save_twbx(
    tree: ET._ElementTree,
    path: str,
    *,
    extract_dir: str,
    twb_inner_path: str,
    overwrite: bool = False,
    attachments: list[tuple[str, Path | bytes]] | None = None,
) -> None:
    """`attachments` はパッケージの中の .twb と同じフォルダへ入れる。"""
    if os.path.exists(path) and not overwrite:
        raise SaveError(f"保存先ファイルが既に存在します: {path}")
    twb_abs = os.path.join(extract_dir, twb_inner_path)
    copies = _prepare_attachments(os.path.dirname(twb_abs), attachments, overwrite)
    write_text(twb_abs, tree_to_text(tree))
    _write_attachments(copies)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(extract_dir):
            for file in files:
                abs_path = os.path.join(root, file)
                rel_path = os.path.relpath(abs_path, extract_dir)
                zf.write(abs_path, rel_path)
