// Run by an isolated VS Code Extension Development Host, not shipped in VSIX.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const vscode = require('vscode');

exports.run = async () => {
  const extension = vscode.extensions.getExtension('tomohiro-ono-works.tabsdk');
  assert.ok(extension, 'extension discovered');
  await extension.activate();
  assert.ok(extension.isActive);
  const commands = await vscode.commands.getCommands(true);
  for (const command of ['tabsdk.open', 'tabsdk.apply', 'tabsdk.build', 'tabsdk.excel', 'tabsdk.selectPython']) {
    assert.ok(commands.includes(command), command);
  }
  await vscode.workspace.getConfiguration('tabsdk').update('pythonPath', process.env.TABSDK_TEST_PYTHON,
    vscode.ConfigurationTarget.Global);
  await vscode.commands.executeCommand('tabsdk.open', vscode.Uri.file(process.env.TABSDK_TEST_WORKBOOK));
  const tab = vscode.window.tabGroups.all.flatMap(group => group.tabs)
    .find(tab => tab.label.startsWith('tabsdk:'));
  assert.ok(tab, 'settings Webview opened');
  await vscode.window.tabGroups.close(tab);
  await fs.writeFile(process.env.TABSDK_HOST_RESULT, 'VS Code extension activation, commands and Webview open/close passed.\n');
};
