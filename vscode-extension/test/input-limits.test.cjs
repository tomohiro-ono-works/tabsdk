const {test} = require('node:test');
const assert = require('node:assert/strict');
const Module = require('node:module');
const path = require('node:path');

test('native input warning retries only after confirmation and forwards machine limits', async () => {
  const commands = new Map(), requests = [], dialogs = [], errors = [];
  const disposable = {dispose() {}};
  let choice = '続行';
  const limits = {xmlWarningMiB: 50, xmlLimitMiB: 100, expandedWarningGiB: 10, expandedLimitGiB: 20};
  const source = {scheme: 'file', fsPath: path.resolve(__dirname, '../../tests/sample_minimal.twb')};
  const panel = {dispose() {}, onDidDispose: () => disposable,
    webview: {html: '', onDidReceiveMessage: () => disposable}};
  const api = {
    workspace: {isTrusted: true, getConfiguration: () => ({get: (key, fallback) =>
      key === 'pythonPath' ? process.execPath : key === 'inputLimits' ? limits : fallback})},
    ViewColumn: {Active: 1}, ProgressLocation: {Notification: 1},
    commands: {registerCommand: (key, handler) => {commands.set(key, handler); return disposable;}},
    window: {createWebviewPanel: () => panel,
      withProgress: (_options, run) => run({}, {isCancellationRequested: false,
        onCancellationRequested: () => disposable}),
      showWarningMessage: async (...args) => {dialogs.push(args); return choice;},
      showErrorMessage: text => {errors.push(text);}}
  };
  const backend = require('../out/backend.js'), original = backend.runBackend, load = Module._load;
  backend.runBackend = async (_python, request) => {
    requests.push(request);
    return request.confirmLargeInput ? {html: '<p>confirmed</p>'}
      : {confirmationRequired: true, warnings: ['定義XMLが警告値を超えています']};
  };
  Module._load = function(name, ...args) {return name === 'vscode' ? api : load.call(this, name, ...args);};
  try {
    require('../out/extension.js').activate({subscriptions: []});
    await commands.get('tabsdk.open')(source);
    assert.equal(requests.length, 2);
    assert.equal(requests[0].confirmLargeInput, undefined);
    assert.equal(requests[1].confirmLargeInput, true);
    assert.deepEqual(requests[1].inputLimits, limits);
    assert.equal(panel.webview.html, '<p>confirmed</p>');
    assert.equal(dialogs[0][1].modal, true);
    requests.length = 0; choice = undefined;
    await commands.get('tabsdk.open')(source);
    assert.equal(requests.length, 1);
    assert.match(errors.at(-1), /キャンセル/);
  } finally {backend.runBackend = original; Module._load = load;}
});
