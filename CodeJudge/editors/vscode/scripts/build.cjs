// Offline transpilation with Node's built-in TypeScript stripper; no npm install.
const fs = require('node:fs');
const path = require('node:path');
const { stripTypeScriptTypes } = require('node:module');
const root = path.resolve(__dirname, '..');
fs.mkdirSync(path.join(root, 'dist'), { recursive: true });
for (const name of ['protocol', 'extension']) {
  const source = fs.readFileSync(path.join(root, 'src', name + '.ts'), 'utf8');
  fs.writeFileSync(path.join(root, 'dist', name + '.js'), stripTypeScriptTypes(source, { mode: 'strip' }));
}
console.log('Built local CommonJS extension (no publication).');
