const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const read = file => fs.readFileSync(path.join(root, file), 'utf8');

test('OPGA standards retain all five module IDs and have index links', () => {
  const index = read('content/opga/standards-index.html');
  const codes = ['opps', 'obas', 'omms', 'ocfs', 'hiens', 'wsts', 'retos', 'scds', 'oass', 'oais', 'oobs', 'ocrs'];
  for (const [i, code] of codes.entries()) {
    const number = String(i + 1).padStart(2, '0');
    const file = `content/opga/${number}-${code}.html`;
    const html = read(file);
    assert.ok(index.includes(file), file);
    for (let n = 1; n <= 5; n++) {
      assert.ok(html.includes(`OPGA-PS${number}-M0${n}`), `${file} M0${n}`);
      assert.ok(html.includes(`id="opga-module-${n}"`), `${file} anchor M0${n}`);
      assert.ok(index.includes(`${file}#opga-module-${n}`), `${file} index link M0${n}`);
    }
  }
});

test('EOIR uses the original image name and is in the site navigation', () => {
  const image = 'assets/images/OOF-EOIR-End-to-End-Operational-Integrity-Reference-Model.png';
  const page = 'content/e/eoir-end-to-end-operational-integrity-reference-model.html';
  assert.ok(fs.existsSync(path.join(root, image)));
  assert.ok(read(page).includes(image));
  assert.ok(read('header.html').includes(page));
  assert.ok(read('sitemap.xml').includes(page));
});
