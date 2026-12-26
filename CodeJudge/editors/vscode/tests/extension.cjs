// Exercise host activation and missing CLI handling without requiring a VS Code installation.
const test = require('node:test');
const assert = require('node:assert/strict');
const Module = require('node:module');
const disposable = () => ({ dispose() {} });
test('untrusted workspace refuses invocation and trusted missing CLI is surfaced', async () => {
  const commands = new Map(), messages = [], logs = [];
  const document = { languageId: 'python', version: 1, uri: { toString: () => 'file:///fixture.py' } };
  const mock = {
    languages: { createDiagnosticCollection: () => ({ ...disposable(), delete() {} }) },
    commands: { registerCommand: (name, fn) => { commands.set(name, fn); return disposable(); } },
    workspace: { isTrusted: false, getConfiguration: () => ({ get: () => '/nonexistent/codejudge/athena-judge' }),
      onDidChangeTextDocument: disposable, onDidCloseTextDocument: disposable },
    window: { activeTextEditor: { document }, createOutputChannel: () => ({ ...disposable(), appendLine: s => logs.push(s) }),
      showWarningMessage: s => messages.push(s), showErrorMessage: s => messages.push(s) }
  };
  const original = Module._load;
  Module._load = function(request, ...rest) { return request === 'vscode' ? mock : original.call(this, request, ...rest); };
  const context = { subscriptions: [] };
  try { require('../dist/extension').activate(context); } finally { Module._load = original; }
  commands.get('codejudge.analyze')();
  assert.match(messages[0], /trusted workspace/);
  mock.workspace.isTrusted = true;
  commands.get('codejudge.analyze')();
  const deadline = Date.now()+2000;
  while (!logs.length && Date.now()<deadline) await new Promise(resolve => setTimeout(resolve, 10));
  assert.match(logs[0], /CLI_NOT_FOUND/);
  for (const d of context.subscriptions) d.dispose();
});
