const {test} = require('node:test');
const assert = require('node:assert/strict');
const Module = require('node:module');
const path = require('node:path');

test('TWB and Excel save dialogs precede validation and forward current screen settings', {timeout: 5000}, async () => {
  const commands = new Map();
  const events = [];
  const disposable = {dispose() {}};
  let receive;
  let finish;
  const requests = [];
  const uri = fsPath => ({scheme: 'file', fsPath});
  const source = uri(path.resolve(__dirname, '../../tests/sample_minimal.twb'));
  const panel = {title: '', dispose() {}, onDidDispose: () => disposable,
    webview: {html: '', onDidReceiveMessage: handler => {receive = handler; return disposable;}}};
  const api = {
    workspace: {isTrusted: true, getConfiguration: () => ({
      get: key => key === 'pythonPath' ? process.execPath : ''
    })},
    Uri: {file: uri}, ViewColumn: {Active: 1}, ProgressLocation: {Notification: 1},
    commands: {registerCommand: (name, handler) => {commands.set(name, handler); return disposable;}},
    window: {
      createWebviewPanel: () => panel,
      withProgress: (_options, run) => run({}, {isCancellationRequested: false,
        onCancellationRequested: () => disposable}),
      showSaveDialog: async options => {
        events.push('save-dialog');
        return uri(path.resolve('tmp/dialog-test.' + Object.values(options.filters)[0][0]));
      },
      showErrorMessage: text => {events.push('error'); finish(text);},
      showInformationMessage: text => {events.push('saved'); setImmediate(() => finish(text));}
    }
  };
  const load = Module._load;
  const backend = require('../out/backend.js');
  const originalBackend = backend.runBackend;
  backend.runBackend = async (_python, request) => {
    events.push(request.operation);
    requests.push(request);
    return request.operation === 'render' ? {html: '<p>settings</p>'} : {output: request.output};
  };
  Module._load = function(name, ...args) {
    return name === 'vscode' ? api : load.call(this, name, ...args);
  };
  try {
    const {activate} = require('../out/extension.js');
    activate({subscriptions: []});
    await commands.get('tabsdk.open')(source);
    events.length = 0;
    const failed = new Promise(resolve => {finish = resolve;});
    receive({type: 'buildYaml', text: 'dashboards: []', validationError: '段がありません'});
    assert.match(await failed, /段がありません/);
    assert.deepEqual(events, ['save-dialog', 'error']);
    events.length = 0;
    const saved = new Promise(resolve => {finish = resolve;});
    receive({type: 'buildYaml', text: 'dashboards: []'});
    assert.match(await saved, /保存しました/);
    assert.deepEqual(events, ['save-dialog', 'build', 'saved']);
    events.length = 0;
    const invalidExcel = new Promise(resolve => {finish = resolve;});
    receive({type: 'excelYaml', text: 'dashboards: []', validationError: '段がありません'});
    assert.match(await invalidExcel, /段がありません/);
    assert.deepEqual(events, ['save-dialog', 'error']);
    events.length = 0;
    const excel = new Promise(resolve => {finish = resolve;});
    receive({type: 'excelYaml', text: 'dashboards: []'});
    assert.match(await excel, /保存しました/);
    assert.deepEqual(events, ['save-dialog', 'excel', 'saved']);
    assert.equal(requests.at(-1).configText, 'dashboards: []');
    assert.match(requests.at(-1).output, /\.xlsx$/);
  } finally {
    Module._load = load;
    backend.runBackend = originalBackend;
  }
});
