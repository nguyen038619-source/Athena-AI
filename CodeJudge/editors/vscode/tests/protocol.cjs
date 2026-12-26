const test = require('node:test');
const assert = require('node:assert/strict');
const { StaleGate, parseReport, mapFinding, validateExecutable } = require('../dist/protocol');
const report = { schema_version: '1.0.0', status: 'completed', source_hash: 'a'.repeat(64), findings: [], complexity_claims: [], limitations: [] };
test('versioned JSON protocol', () => assert.equal(parseReport(JSON.stringify(report)).status, 'completed'));
test('schema mismatch and malformed reports', () => {
  for (const text of ['invalid', '{}', JSON.stringify({ ...report, schema_version: '2.0.0' }), JSON.stringify({ ...report, findings: [{}] })])
    assert.throws(() => parseReport(text));
});
test('exact editor coordinate mapping', () => {
  const f = { range: { start_line: 2, start_column: 4, end_line: 3, end_column: 8 }, severity: 'warning', message: 'inspect', rule_id: 'PY.TEST' };
  assert.deepEqual(mapFinding(f), { start: [2, 4], end: [3, 8], severity: 'warning', message: 'inspect', code: 'PY.TEST' });
});
test('Unicode codepoints convert to UTF-16 columns', () => {
  const f = { range: { start_line: 0, start_column: 2, end_line: 0, end_column: 3 }, severity: 'warning', message: 'inspect', rule_id: 'PY.TEST' };
  assert.deepEqual(mapFinding(f, ['a😀b']).start, [0, 3]);
  assert.deepEqual(mapFinding(f, ['a😀b']).end, [0, 4]);
});
test('stale results and cancellation', () => {
  const gate = new StaleGate(); const first = gate.issue('a', 1); const second = gate.issue('a', 2);
  assert.equal(gate.accepts(first, 'a', 1), false); assert.equal(gate.accepts(second, 'a', 2), true);
  assert.equal(gate.accepts(second, 'b', 2), false); gate.invalidate(); assert.equal(gate.accepts(second, 'a', 2), false);
});
test('CLI path validation; shell metacharacters stay literal arguments', () => {
  assert.equal(validateExecutable('/path with spaces/athena-judge'), '/path with spaces/athena-judge');
  for (const value of ['', 'x\nmalicious', 'x.cmd']) assert.throws(() => validateExecutable(value));
});
