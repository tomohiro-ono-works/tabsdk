import * as vscode from 'vscode';
import {access, writeFile} from 'node:fs/promises';
import {isAbsolute, join, dirname, basename, extname} from 'node:path';
import {parseMessage, runBackend} from './backend';

type PanelState = {panel: vscode.WebviewPanel; source: vscode.Uri; config?: vscode.Uri;
  abort: AbortController; busy: boolean};

async function pickFile(kind: 'workbook' | 'config', initial?: vscode.Uri): Promise<vscode.Uri | undefined> {
  const result = await vscode.window.showOpenDialog({canSelectMany: false, defaultUri: initial,
    title: kind === 'workbook' ? '元のWorkbookを選択' : '設定YAMLを選択',
    filters: kind === 'workbook' ? {'Tableau Workbook': ['twb', 'twbx']} : {'YAML': ['yaml', 'yml']}});
  if (result?.[0]?.scheme !== 'file') return;
  return result[0];
}

async function saveAs(source: vscode.Uri, suffix: string, extension: string): Promise<vscode.Uri | undefined> {
  const stem = basename(source.fsPath, extname(source.fsPath));
  return vscode.window.showSaveDialog({defaultUri: vscode.Uri.file(join(dirname(source.fsPath), stem + suffix)),
    filters: {[extension.toUpperCase()]: [extension]}});
}

async function pythonPath(): Promise<string> {
  let executable = vscode.workspace.getConfiguration('tabsdk').get<string>('pythonPath', '');
  if (!executable) {
    await selectPython();
    executable = vscode.workspace.getConfiguration('tabsdk').get<string>('pythonPath', '');
  }
  if (!isAbsolute(executable) || extname(executable).toLowerCase() !== '.exe') {
    throw new Error('Python 3.14.10以上のpython.exeを絶対パスで指定してください。');
  }
  await access(executable);
  return executable;
}

async function selectPython(): Promise<void> {
  const result = await vscode.window.showOpenDialog({canSelectMany: false,
    title: 'twbpatchをpip導入した仮想環境のpython.exeを選択', filters: {'Python executable': ['exe']}});
  if (result?.[0]?.scheme === 'file') {
    await vscode.workspace.getConfiguration('tabsdk').update('pythonPath', result[0].fsPath, vscode.ConfigurationTarget.Global);
  }
}

async function invoke(request: Record<string, unknown>, parent?: AbortSignal): Promise<Record<string, unknown>> {
  if (!vscode.workspace.isTrusted) throw new Error('信頼済みのワークスペースで実行してください。');
  const executable = await pythonPath();
  const inputLimits = vscode.workspace.getConfiguration('tabsdk').get('inputLimits', {});
  request = {...request, inputLimits};
  const root = vscode.workspace.getConfiguration('tabsdk').get<string>('templateRoot', '');
  if (root && ['render', 'build', 'excel'].includes(String(request.operation))) {
    if (!isAbsolute(root)) throw new Error('テンプレートフォルダーは絶対パスで指定してください。');
    request = {...request, templateRoot: root};
  }
  return vscode.window.withProgress({location: vscode.ProgressLocation.Notification,
    title: 'tabsdk: Pythonで処理中', cancellable: true}, async (_progress, token) => {
    const controller = new AbortController();
    const cancel = () => controller.abort();
    const subscription = token.onCancellationRequested(cancel);
    parent?.addEventListener('abort', cancel, {once: true});
    if (parent?.aborted || token.isCancellationRequested) cancel();
    try {
      let result = await runBackend(executable, request, controller.signal);
      if (result.confirmationRequired === true) {
        const warnings = result.warnings;
        if (!Array.isArray(warnings) || !warnings.length || !warnings.every(item => typeof item === 'string')) {
          throw new Error('大容量入力の確認応答が不正です。');
        }
        const selected = await vscode.window.showWarningMessage(warnings.join('\n'), {modal: true}, '続行');
        if (selected !== '続行' || controller.signal.aborted) throw new Error('大容量入力の処理をキャンセルしました。');
        result = await runBackend(executable, {...request, confirmLargeInput: true}, controller.signal);
        if (result.confirmationRequired === true) throw new Error('入力確認の応答が不正です。');
      }
      return result;
    }
    finally { subscription.dispose(); parent?.removeEventListener('abort', cancel); }
  });
}

async function render(state: PanelState, config?: vscode.Uri, source = state.source): Promise<void> {
  const result = await invoke({operation: 'render', workbook: source.fsPath,
    ...(config ? {config: config.fsPath} : {})}, state.abort.signal);
  if (typeof result.html !== 'string') throw new Error('設定画面の応答が不正です。');
  if (!state.abort.signal.aborted) {
    state.source = source; state.config = config;
    state.panel.title = `tabsdk: ${basename(source.fsPath)}`;
    state.panel.webview.html = result.html;
  }
}

async function exportFile(operation: 'build' | 'excel', source: vscode.Uri, config?: vscode.Uri,
  signal?: AbortSignal, configText?: string, validationError?: string): Promise<void> {
  const output = await saveAs(source, operation === 'build' ? '_dashboard.twb' : '_definition.xlsx',
    operation === 'build' ? 'twb' : 'xlsx');
  if (!output || output.scheme !== 'file') return;
  if (validationError) throw new Error(validationError);
  await invoke({operation, workbook: source.fsPath, output: output.fsPath,
    ...(config ? {config: config.fsPath} : {}), ...(configText !== undefined ? {configText} : {})}, signal);
  void vscode.window.showInformationMessage(`保存しました: ${output.fsPath}`);
}

async function onMessage(state: PanelState, value: unknown): Promise<void> {
  const message = parseMessage(value);
  if (!message || state.busy || state.abort.signal.aborted) return;
  state.busy = true;
  try {
    if (message.type === 'notice') { void vscode.window.showWarningMessage(message.text); }
    else if (message.type === 'importWorkbook') {
      const source = await pickFile('workbook', state.source);
      if (source) await render(state, undefined, source);
    } else if (message.type === 'buildYaml' || message.type === 'excelYaml') {
      await exportFile(message.type === 'excelYaml' ? 'excel' : 'build', state.source,
        undefined, state.abort.signal, message.text, message.validationError);
    }
    else if (message.type === 'saveYaml') {
      const output = await vscode.window.showSaveDialog({
        defaultUri: vscode.Uri.file(join(dirname(state.source.fsPath), message.name)), filters: {'YAML': ['yaml', 'yml']}});
      if (!output || output.scheme !== 'file') return;
      // Exclusive creation protects existing configurations and the source Workbook.
      if (!['.yaml', '.yml'].includes(extname(output.fsPath).toLowerCase())) throw new Error('YAMLの保存先を指定してください。');
      await writeFile(output.fsPath, message.text, {encoding: 'utf8', flag: 'wx'});
      state.config = output;
      void vscode.window.showInformationMessage(`YAMLを保存しました: ${output.fsPath}`);
    } else if (message.type === 'excel') {
      await exportFile('excel', state.source, undefined, state.abort.signal);
    } else {
      const config = await pickFile('config', state.config);
      if (!config) return;
      if (message.type === 'applyConfig') await render(state, config);
      else await exportFile('build', state.source, config, state.abort.signal);
    }
  } catch (error) { report(error); }
  finally { state.busy = false; }
}

function report(error: unknown): void {
  void vscode.window.showErrorMessage(`tabsdk: ${error instanceof Error ? error.message : String(error)}`);
}

export function activate(context: vscode.ExtensionContext): void {
  const states = new Set<PanelState>();
  context.subscriptions.push({dispose: () => { for (const state of states) state.abort.abort(); }});
  for (const [command, action] of [
    ['tabsdk.open', 'open'], ['tabsdk.apply', 'apply'], ['tabsdk.build', 'build'], ['tabsdk.excel', 'excel']
  ] as const) {
    context.subscriptions.push(vscode.commands.registerCommand(command, async (uri?: vscode.Uri) => {
      try {
        if (!vscode.workspace.isTrusted) throw new Error('信頼済みのワークスペースで実行してください。');
        const source = uri?.scheme === 'file' && ['.twb', '.twbx'].includes(extname(uri.fsPath).toLowerCase())
          ? uri : await pickFile('workbook');
        if (!source) return;
        const config = action === 'apply' || action === 'build' ? await pickFile('config') : undefined;
        if ((action === 'apply' || action === 'build') && !config) return;
        if (action === 'excel' || action === 'build') { await exportFile(action, source, config); return; }
        const panel = vscode.window.createWebviewPanel('tabsdk.settings', `tabsdk: ${basename(source.fsPath)}`,
          vscode.ViewColumn.Active, {enableScripts: true, localResourceRoots: [], retainContextWhenHidden: true});
        const state: PanelState = {panel, source, config, abort: new AbortController(), busy: true};
        states.add(state);
        const messages = panel.webview.onDidReceiveMessage(value => { void onMessage(state, value); });
        panel.onDidDispose(() => { state.abort.abort(); messages.dispose(); states.delete(state); });
        try { await render(state, config); }
        catch (error) { panel.dispose(); throw error; }
        finally { state.busy = false; }
      } catch (error) { report(error); }
    }));
  }
  context.subscriptions.push(vscode.commands.registerCommand('tabsdk.selectPython', selectPython));
}
