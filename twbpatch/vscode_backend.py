"""External VS Code backend: one JSON request per process, no HTTP server."""
from __future__ import annotations

from contextlib import redirect_stdout
import json
from pathlib import Path
import re
import secrets
import shutil
import sys
from tempfile import TemporaryDirectory

from . import TwbWorkbook, export_excel
from .dashboard_template import list_dashboard_templates
from .html_export import render_workbook_html

MAX_REQUEST_BYTES = 8 * 1024 * 1024

_BRIDGE = r"""
(() => {
  const api = acquireVsCodeApi();
  window.__tabsdkSave = (name, text) => api.postMessage({type: 'saveYaml', name, text});
  window.__tabsdkExport = (text, errors, operation) => api.postMessage({
    type: operation === 'excel' ? 'excelYaml' : 'buildYaml', text,
    ...(errors.length ? {validationError: errors.join('\n').slice(0, 20000)} : {})});
  window.alert = message => api.postMessage({type: 'notice', text: String(message)});
  window.__tabsdkConfirm = message => new Promise(resolve => {
    const dialog = document.createElement('dialog');
    const text = document.createElement('p');
    text.textContent = message;
    const yes = document.createElement('button'); yes.textContent = 'はい';
    const no = document.createElement('button'); no.textContent = 'キャンセル';
    let finished = false;
    const finish = value => { if (finished) return; finished = true;
      dialog.close(); dialog.remove(); resolve(value); };
    yes.addEventListener('click', () => finish(true));
    no.addEventListener('click', () => finish(false));
    dialog.addEventListener('cancel', event => { event.preventDefault(); finish(false); });
    dialog.append(text, yes, no); document.body.append(dialog); dialog.showModal();
  });
  document.addEventListener('click', event => {
    const menus = document.querySelectorAll('#tabsdk-actions details');
    const summary = event.target.closest('#tabsdk-actions summary');
    if (summary) {
      menus.forEach(menu => { if (menu !== summary.parentElement) menu.open = false; });
      return;
    }
    const button = event.target.closest('[data-tabsdk-action]');
    menus.forEach(menu => { menu.open = false; });
    if (!button) return;
    const action = button.dataset.tabsdkAction;
    if (action === 'downloadYaml' || action === 'downloadTwb' || action === 'excel') {
      window.__tabsdkDownloadDefinitions(action === 'excel' ? 'excel' : action === 'downloadTwb' ? 'build' : '');
      return;
    }
    api.postMessage({type: button.dataset.tabsdkAction});
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') document.querySelectorAll('#tabsdk-actions details')
      .forEach(menu => { menu.open = false; });
  });
})();
"""

_THEME = """
body, nav button.active { color: var(--vscode-editor-foreground);
  background: var(--vscode-editor-background); font-family: var(--vscode-font-family); }
nav { background: #fff; flex-wrap: wrap; overflow: visible; gap: 4px;
  padding: 8px 10px; align-items: center; box-shadow: none; }
nav button, nav button.active { flex-shrink: 0; margin: 0; padding: 6px 9px;
  border: 0; border-radius: 4px; background: #7614d8;
  color: #fff; white-space: nowrap; font-size: 12px; }
nav button:hover { background: #6410b8; }
nav button[data-tab] { background: #192235; }
nav button[data-tab]:hover { background: #29354a; }
nav button[data-tab].active { background: #7614d8; }
.panel, dialog, .row-card { background: var(--vscode-editor-background);
  color: var(--vscode-editor-foreground); border-color: var(--vscode-panel-border); }
input, select, textarea { color: var(--vscode-input-foreground);
  background: var(--vscode-input-background); border-color: var(--vscode-input-border); }
/* Select-like controls keep a matched text/background pair; action/nav buttons
   below have their own purple/white pair. VS Code's white button foreground on
   the original white mini/combo backgrounds would make their glyphs disappear. */
button { color: #203b60; background: #fff; }
.note, .tag { color: var(--vscode-descriptionForeground); }
#tabsdk-actions { display: flex; gap: 6px; margin-left: auto; flex-shrink: 0; }
.tabsdk-menu { position: relative; }
.tabsdk-menu summary { list-style: none; cursor: pointer; border: 0;
  border-radius: 4px; background: #7614d8; color: #fff; padding: 6px 12px;
  white-space: nowrap; font-size: 12px; }
.tabsdk-menu summary::after { content: ' ▾'; }
.tabsdk-menu summary:hover, .tabsdk-menu[open] summary { background: #6410b8; }
.tabsdk-menu-items { position: absolute; top: calc(100% + 5px); right: 0; z-index: 30;
  padding: 4px; min-width: 250px; border: 0; border-radius: 4px;
  background: #fff; box-shadow: 0 4px 12px #0003; }
nav .tabsdk-menu-items button { display: block; width: 100%; text-align: left;
  border: 0; padding: 9px 12px; margin: 3px 0; }
.tab-actions { display: none; }
#yaml-download-definitions { display: none; }
button.act, button.dl, button.mini, button.mini.danger, .kt-edge-add,
.modal-item button.display-pick, .modal-item button.display-pick.on,
.kt-seg button, .kt-seg button.on, .kt-seg button + button, dialog button {
  background: #7614d8; color: #fff; border: 0;
}
button.act:hover, button.dl:hover, button.mini:hover, .kt-edge-add:hover,
.kt-seg button:hover, dialog button:hover { background: #6410b8; }
.kt-seg { border: 0; }
#prompt-open, #calc-prompt-open { background: #192235; }
#prompt-open:hover, #calc-prompt-open:hover { background: #29354a; }
#row-preset-kpi, #row-preset-graph, #row-preset-report, #row-preset-filter, .row-head button.act {
  background: #192235; color: #fff;
}
#row-preset-kpi:hover, #row-preset-graph:hover, #row-preset-report:hover,
#row-preset-filter:hover, .row-head button.act:hover { background: #29354a; }
button.mini.danger, button.mini[title="閉じる"] {
  background: #fa4e84; color: #192235;
}
button.mini.danger:hover, button.mini[title="閉じる"]:hover { background: #e54477; }
button.mini[title*="畳む"] {
  background: #b895e5; color: #192235;
}
button.mini[title*="畳む"]:hover { background: #a27acf; }
button.mini[title="上へ"], button.mini[title="下へ"],
button.mini[title$="シート名を生成"], button.mini[title*="複製"] {
  background: #dce1e9; color: #192235;
}
button.mini[title="上へ"]:hover, button.mini[title="下へ"]:hover,
button.mini[title$="シート名を生成"]:hover, button.mini[title*="複製"]:hover { background: #ccd3df; }
#tabsdk-actions summary { background: #10d19d; color: #fff; font-weight: 700; }
#tabsdk-actions summary:hover, #tabsdk-actions details[open] summary { background: #0db68a; }
nav .tabsdk-menu-items button { background: #fff; color: #000; font-weight: 400; }
nav .tabsdk-menu-items button:hover { background: #eef1f6; }
dialog button { margin-right: 8px; }
"""


def _webview_html(html: str) -> str:
    nonce = secrets.token_urlsafe(24)
    # Scripts use a nonce. Existing grids use inline style properties/col widths.
    csp = ("default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
           f"script-src 'nonce-{nonce}'; base-uri 'none'; form-action 'none'")
    toolbar = ('<div id="tabsdk-actions" role="toolbar" aria-label="Workbook操作">'
               '<details class="tabsdk-menu"><summary>インポート</summary><div class="tabsdk-menu-items">'
               '<button data-tabsdk-action="importWorkbook">twb/twbxファイルをインポート</button>'
               '<button data-tabsdk-action="applyConfig">YAML定義ファイルをインポート</button></div></details>'
               '<details class="tabsdk-menu"><summary>ダウンロード</summary><div class="tabsdk-menu-items">'
               '<button data-tabsdk-action="downloadYaml">定義ファイルをダウンロード</button>'
               '<button data-tabsdk-action="downloadTwb">twbファイルをダウンロード</button>'
               '<button data-tabsdk-action="excel">Excel定義書をダウンロード</button></div></details></div>')
    html = re.sub(r'<span class="meta">.*?</span>', '', html, count=1, flags=re.S)
    html = html.replace('</nav>', toolbar + '</nav>', 1)
    # A final override takes precedence over the original page CSS.
    html += '<style>' + _THEME + '</style>'
    html = '<script>' + _BRIDGE + '</script>' + html
    # Match whole script elements, so script-like text inside JSON is not rewritten.
    html = re.sub(r'<script([^>]*)>(.*?)</script>',
                  lambda match: f'<script nonce="{nonce}"{match[1]}>{match[2]}</script>',
                  html, flags=re.S)
    return ('<!DOCTYPE html><html><head><meta charset="utf-8">'
            f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
            '</head><body>' + html + '</body></html>')


def _path(request: dict, key: str, suffixes: set[str], *, existing: bool = True) -> Path:
    value = request.get(key)
    if not isinstance(value, str) or not value or '\x00' in value:
        raise ValueError(f'{key}: a file path is required')
    path = Path(value).resolve()
    if path.suffix.lower() not in suffixes:
        raise ValueError(f'{key}: expected {", ".join(sorted(suffixes))}')
    if existing and not path.is_file():
        raise FileNotFoundError(f'{key}: file not found: {path}')
    if not existing and path.exists():
        raise FileExistsError(f'出力先は既に存在します: {path}')
    return path


def _handle_request(request: object) -> dict:
    if not isinstance(request, dict):
        raise TypeError('request must be a JSON object')
    operation = request.get('operation')
    allowed = {
        'health': {'operation'},
        'render': {'operation', 'workbook', 'config', 'templateRoot'},
        'build': {'operation', 'workbook', 'config', 'configText', 'output', 'templateRoot'},
        'excel': {'operation', 'workbook', 'config', 'configText', 'output', 'templateRoot'},
    }
    for name in ('render', 'build', 'excel'):
        allowed[name] |= {'inputLimits', 'confirmLargeInput'}
    if not isinstance(operation, str) or operation not in allowed:
        raise ValueError('unknown operation')
    if request.keys() - allowed[operation]:
        raise ValueError('unknown request properties')
    if sys.version_info < (3, 14, 10):
        raise RuntimeError('Python 3.14.10 以上を指定してください')
    if operation == 'health':
        return {'protocol': 1, 'python': sys.version.split()[0]}
    source = _path(request, 'workbook', {'.twb', '.twbx'})
    from .input_limits import InputLimits, inspect_input, read_limited, MIB
    from .writer import copy_exclusive, source_digest, _prepare_attachments
    from .xml import tree_to_text
    limits = InputLimits.from_settings(request.get('inputLimits'))
    confirmed = request.get('confirmLargeInput', False)
    if type(confirmed) is not bool:
        raise ValueError('confirmLargeInput must be boolean')
    from dataclasses import replace
    limits = replace(limits, require_confirmation=not confirmed)
    output = _path(request, 'output', {'.twb' if operation == 'build' else '.xlsx'}, existing=False) if operation in ('build', 'excel') else None
    inspection = inspect_input(source, limits, extract_data=operation == 'build')
    if inspection['warnings'] and not confirmed:
        return {'confirmationRequired': True, 'warnings': inspection['warnings']}
    if operation in ('build', 'excel'):
        import os
        import tempfile
        # Extraction + staged data, plus final copies; group shared drives.
        budgets = {}
        base = inspection['expandedBytes'] if operation == 'build' and inspection['expandedBytes'] else inspection['xmlBytes']
        for folder, amount in ((Path(tempfile.gettempdir()), 2 * base), (output.parent, base)):
            device = os.stat(folder).st_dev
            previous = budgets.get(device, (folder, 0))
            budgets[device] = (folder, previous[1] + amount)
        for folder, required in budgets.values():
            if required > shutil.disk_usage(folder).free:
                raise ValueError('一時領域または出力先の空き容量が不足しています')
    if operation == 'excel':
        with TemporaryDirectory(prefix='tabsdk-excel-') as folder:
            root = Path(folder)
            # Configuration may generate sidecars next to its source. Copy the
            # input too, so all intermediates stay in this disposable directory.
            copied_source = root / 'input' / (source.stem + '.twb')
            copied_source.parent.mkdir()
            xml_only = TwbWorkbook.open(str(source), limits=limits, extract_data=False)
            copied_source.write_text(tree_to_text(xml_only.tree), encoding='utf-8')
            staged = root / 'configured.twb'
            build_request = {'operation': 'build', 'workbook': str(copied_source), 'output': str(staged)}
            for key in ('config', 'configText', 'templateRoot', 'inputLimits'):
                if key in request:
                    build_request[key] = request[key]
            build_request['confirmLargeInput'] = confirmed
            if 'config' not in request and 'configText' not in request:
                build_request['configText'] = 'datasources: {}\n'
            built = handle_request(build_request)
            if built.get('confirmationRequired'):
                return built
            export_excel(str(staged), str(output))
        return {'output': str(output)}
    # Check output before parsing/applying config, including accidental source reuse.
    template_root = request.get('templateRoot')
    if template_root is not None:
        if not isinstance(template_root, str) or not Path(template_root).is_dir():
            raise ValueError('templateRoot must be an existing directory')
        template_root = Path(template_root).resolve()
    config = _path(request, 'config', {'.yaml', '.yml'}) if request.get('config') is not None else None
    config_text = request.get('configText')
    if config_text is not None and (not isinstance(config_text, str) or len(config_text.encode('utf-8')) > 4 * 1024 * 1024):
        raise ValueError('configText must be YAML text within 4 MiB')
    if config is not None and config_text is not None:
        raise ValueError('specify config or configText, not both')
    if operation == 'build' and config is None and config_text is None:
        raise ValueError('config is required for build')
    workbook = TwbWorkbook.open(str(source), limits=limits, extract_data=operation == 'build')
    config_data = None
    if config is not None or config_text is not None:
        import yaml

        if config:
            with config.open('rb') as stream:
                config_text = read_limited(stream, 4 * MIB).decode('utf-8')
        config_data = yaml.safe_load(config_text)
        if not isinstance(config_data, dict):
            raise ValueError('YAML must contain a mapping')
        workbook.apply_config(config_data, template_root=template_root)
    if output:
        # Stage the TWB and any generated sidecars; exclusive final creation also
        # protects against two commands choosing the same destination concurrently.
        with TemporaryDirectory(prefix='tabsdk-build-') as folder:
            staged = Path(folder) / output.name
            workbook.save(str(staged), validate=True, overwrite=False)
            assets = [(asset.relative_to(folder).as_posix(), asset) for asset in Path(folder).rglob('*')
                      if asset.is_file() and asset != staged]
            copies = _prepare_attachments(str(output.parent), assets, overwrite=False)
            required = staged.stat().st_size + sum(asset.stat().st_size for _, asset in copies)
            if required > shutil.disk_usage(output.parent).free:
                raise ValueError('出力先の空き容量が不足しています')
            for target, asset in copies:
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    copy_exclusive(asset, target)
                except FileExistsError:
                    if source_digest(target) != source_digest(asset):
                        raise
            copy_exclusive(staged, output)
        return {'output': str(output)}
    html = render_workbook_html(workbook.export_json(), config=config_data,
                               template_catalog=list_dashboard_templates(template_root, limits=limits))
    return {'html': _webview_html(html)}


def handle_request(request: object) -> dict:
    from .input_limits import InputConfirmationRequired
    try:
        return _handle_request(request)
    except InputConfirmationRequired as confirmation:
        return {'confirmationRequired': True, 'warnings': confirmation.warnings}


def main() -> int:
    try:
        raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
        if len(raw) > MAX_REQUEST_BYTES:
            raise ValueError('request exceeds 8 MiB')
        request = json.loads(raw.decode('utf-8'))
        # Existing operations may print diagnostics: stdout is exclusively JSON.
        with redirect_stdout(sys.stderr):
            result = handle_request(request)
        response = {'ok': True, 'result': result}
        code = 0
    except Exception as error:
        response = {'ok': False, 'error': str(error)}
        code = 1
    sys.stdout.buffer.write(json.dumps(response, ensure_ascii=False).encode('utf-8'))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
