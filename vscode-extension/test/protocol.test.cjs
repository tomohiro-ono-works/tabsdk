const {test} = require('node:test');
const assert = require('node:assert/strict');
const {parseMessage, runBackend} = require('../out/backend.js');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const {spawnSync} = require('node:child_process');

test('accept only known actions and fixed YAML names, never paths from Webview', () => {
  assert.deepEqual(parseMessage({type: 'build'}), {type: 'build'});
  assert.deepEqual(parseMessage({type: 'importWorkbook'}), {type: 'importWorkbook'});
  assert.ok(parseMessage({type: 'buildYaml', text: 'dashboards: []'}));
  assert.ok(parseMessage({type: 'buildYaml', text: 'dashboards: []', validationError: '段がありません'}));
  assert.ok(parseMessage({type: 'excelYaml', text: 'dashboards: []'}));
  assert.ok(parseMessage({type: 'excelYaml', text: 'dashboards: []', validationError: '段がありません'}));
  assert.ok(parseMessage({type: 'saveYaml', name: 'twbpatch_dashboard.yaml', text: 'dashboard: {}'}));
  for (const value of [null, [], {type: 'exec'}, {type: 'build', output: 'C:/secret'},
    {type: 'saveYaml', name: '../config.yaml', text: ''},
    {type: 'saveYaml', name: 'twbpatch_dashboard.yaml', text: 2},
    {type: 'notice', text: 'x'.repeat(10001)}, {type: 'build', inputLimits: {xmlLimitMiB: 999}},
    {type: 'buildYaml', text: 'a', output: 'C:/secret'}, {type: 'buildYaml', text: 3},
    {type: 'buildYaml', text: 'a', validationError: 3},
    {type: 'buildYaml', text: 'a', validationError: 'x'.repeat(20001)},
    {type: 'excelYaml', text: 'a', output: 'C:/secret'},
    {type: 'excelYaml', text: 3}, {type: 'excelYaml', text: 'a', validationError: 3}]) {
    assert.equal(parseMessage(value), undefined);
  }
});

test('require an absolute Python executable rather than a shell command', async () => {
  await assert.rejects(runBackend('python && echo injected', {operation: 'health'}), /絶対パス/);
});

test('external isolated Python supports health and JSON errors', {
  skip: !process.env.TABSDK_TEST_PYTHON
}, async () => {
  const python = process.env.TABSDK_TEST_PYTHON;
  assert.equal((await runBackend(python, {operation: 'health'})).protocol, 1);
  await assert.rejects(runBackend(python, {operation: 'unknown'}), /unknown operation/);
});

test('separate installed backend renders, applies YAML, builds and exports Excel', {
  skip: !process.env.TABSDK_TEST_PYTHON
}, async () => {
  const python = process.env.TABSDK_TEST_PYTHON;
  const root = path.resolve(__dirname, '../../tmp');
  const folder = await fs.mkdtemp(path.join(root, 'vscode-protocol-'));
  const workbook = path.join(folder, '日本語 workbook.twb');
  await fs.copyFile(path.resolve(__dirname, '../../tests/sample_minimal.twb'), workbook);
  const config = path.join(folder, 'config.yaml');
  await fs.writeFile(config, 'datasources: {}\n');
  const before = await fs.readFile(workbook);
  assert.match((await runBackend(python, {operation: 'render', workbook})).html, /nonce-/);
  assert.match((await runBackend(python, {operation: 'render', workbook, config})).html, /wb-data/);
  for (const [operation, name] of [['build', 'output.twb'], ['excel', 'output.xlsx']]) {
    const request = {operation, workbook, output: path.join(folder, name), ...(operation === 'build' ? {config} : {})};
    await runBackend(python, request);
    assert.ok((await fs.stat(request.output)).size > 0);
    await assert.rejects(runBackend(python, request), /既に存在/);
  }
  assert.deepEqual(await fs.readFile(workbook), before);
  const screenOutput = path.join(folder, 'from-screen.twb');
  await runBackend(python, {operation: 'build', workbook, output: screenOutput,
    configText: 'datasources: {}\n'});
  assert.ok((await fs.stat(screenOutput)).size > 0);
  const screenExcel = path.join(folder, 'from-screen.xlsx');
  await runBackend(python, {operation: 'excel', workbook, output: screenExcel,
    configText: 'datasources: {}\n'});
  assert.ok((await fs.stat(screenExcel)).size > 0);
});

test('TWBX extracts and cancelled processes leave no request directories', {
  skip: !process.env.TABSDK_TEST_PYTHON
}, async () => {
  const python = process.env.TABSDK_TEST_PYTHON;
  const folder = await fs.mkdtemp(path.resolve(__dirname, '../../tmp/vscode-twbx-'));
  const workbook = path.join(folder, 'sample.twbx');
  const archive = spawnSync(python, ['-I', '-X', 'utf8', '-c',
    'import zipfile,sys; z=zipfile.ZipFile(sys.argv[1], "w"); z.write(sys.argv[2], "sample.twb"); z.close()',
    workbook, path.resolve(__dirname, '../../tests/sample_minimal.twb')]);
  assert.equal(archive.status, 0, String(archive.stderr));
  const directories = async () => (await fs.readdir(os.tmpdir())).filter(name => name.startsWith('tabsdk-')).sort();
  const before = await directories();
  const earlyController = new AbortController();
  const earlyRequest = runBackend(python, {operation: 'render', workbook}, earlyController.signal);
  earlyController.abort();
  await assert.rejects(earlyRequest, /キャンセル/);
  assert.deepEqual(await directories(), before);
  await runBackend(python, {operation: 'render', workbook});
  assert.deepEqual(await directories(), before);
  const config = path.join(folder, 'bad.yaml');
  await fs.writeFile(config, '[]');
  await assert.rejects(runBackend(python, {operation: 'render', workbook, config}), /mapping/);
  assert.deepEqual(await directories(), before);
  await runBackend(python, {operation: 'excel', workbook, configText: 'datasources: {}\n',
    output: path.join(folder, 'screen.xlsx')});
  assert.deepEqual(await directories(), before);
  await assert.rejects(runBackend(python, {operation: 'excel', workbook, configText: '[]',
    output: path.join(folder, 'invalid.xlsx')}), /mapping/);
  assert.deepEqual(await directories(), before);
  const controller = new AbortController();
  const request = runBackend(python, {operation: 'render', workbook}, controller.signal);
  const timer = setTimeout(() => controller.abort(), 100);
  try { await assert.rejects(request, /キャンセル/); }
  finally { clearTimeout(timer); }
  assert.deepEqual(await directories(), before);
});

test('installed backend enforces native confirmation and hard input budgets', {
  skip: !process.env.TABSDK_TEST_PYTHON
}, async () => {
  const folder = await fs.mkdtemp(path.resolve(__dirname, '../../tmp/vscode-limits-'));
  const workbook = path.join(folder, 'large.twb'), output = path.join(folder, 'result.twb');
  const xml = await fs.readFile(path.resolve(__dirname, '../../tests/sample_minimal.twb'), 'utf8');
  await fs.writeFile(workbook, xml.replace('</workbook>', '<!--' + 'x'.repeat(1024 ** 2) + '--></workbook>'));
  const request = {operation: 'build', workbook, output, configText: 'datasources: {}\n',
    inputLimits: {xmlWarningMiB: 1, xmlLimitMiB: 2}};
  const result = await runBackend(process.env.TABSDK_TEST_PYTHON, request);
  assert.equal(result.confirmationRequired, true);
  await assert.rejects(fs.access(output));
  assert.equal((await runBackend(process.env.TABSDK_TEST_PYTHON, {...request, confirmLargeInput: true})).output, output);
  await assert.rejects(runBackend(process.env.TABSDK_TEST_PYTHON,
    {operation: 'render', workbook, confirmLargeInput: true, inputLimits: {xmlWarningMiB: 1, xmlLimitMiB: 1}}), /上限/);
});
