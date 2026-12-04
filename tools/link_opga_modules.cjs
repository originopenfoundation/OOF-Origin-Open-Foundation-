const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..', 'content', 'opga');
const files = fs.readdirSync(root).filter(file => /^\d{2}-[a-z]+\.html$/.test(file)).sort();
if (files.length !== 12) throw new Error('Expected twelve OPGA standards');

for (const file of files) {
  const filename = path.join(root, file);
  let html = fs.readFileSync(filename, 'utf8');
  html = html.replace(/(<h2 id="module-[^"]+")(?= role=)/g, '$1 data-oof-section-id="true"');
  const standard = file.slice(0, 2);
  for (let number = 1; number <= 5; number++) {
    const id = `OPGA-PS${standard}-M0${number}`;
    const needle = `<strong>Module ID:</strong> ${id}`;
    const anchor = `<span id="opga-module-${number}"></span>`;
    html = html.replace(anchor, '');
    let position = -1;
    let search = 0;
    while ((search = html.indexOf(needle, search)) !== -1) {
      const start = html.lastIndexOf('<p', search);
      if (start >= 0 && html.slice(start, search).includes('<strong>Type:</strong> Core Module')) {
        position = search;
        break;
      }
      search += needle.length;
    }
    if (position < 0) throw new Error(`Missing ${id}`);
    const paragraph = html.lastIndexOf('<p', position);
    const close = html.indexOf('>', paragraph);
    if (paragraph < 0 || close > position) throw new Error(`Missing paragraph for ${id}`);
    html = html.slice(0, paragraph) + anchor + html.slice(paragraph);
  }
  fs.writeFileSync(filename, html);
}

for (const index of ['index.html', 'standards-index.html']) {
  const filename = path.join(root, index);
  let html = fs.readFileSync(filename, 'utf8');
  for (const file of files) {
    let number = 0;
    const prefix = `<li><a href="/content/opga/${file}`;
    const pattern = new RegExp(prefix.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?:#opga-module-[1-5])?"', 'g');
    html = html.replace(pattern, () => {
      number++;
      return prefix + (number <= 5 ? `#opga-module-${number}` : '') + '"';
    });
    if (number !== 5) throw new Error(`Expected five module links for ${file} in ${index}, found ${number}`);
  }
  fs.writeFileSync(filename, html);
}
