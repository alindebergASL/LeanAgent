// Runs LeanAgent and Agent Memory inside the page, in place of the server.
{
  const say = text => { const e = document.getElementById('wait'); if (e) e.textContent = text; };

  // Python wants its library as one zip file. This makes one, without compression.
  function zip(files) {
    const table = Uint32Array.from({length: 256}, (_, n) => { for (let k = 8; k--;) n = n & 1 ? n >>> 1 ^ 0xEDB88320 : n >>> 1; return n; });
    const bytes = new TextEncoder(), parts = [], index = [];
    let at = 0;
    const head = (size, ...fields) => {
      const view = new DataView(new ArrayBuffer(size));
      for (const [where, value, wide] of fields) wide ? view.setUint32(where, value, true) : view.setUint16(where, value, true);
      return new Uint8Array(view.buffer);
    };
    for (const [path, text] of Object.entries(files)) {
      const name = bytes.encode(path), data = bytes.encode(text);
      let crc = -1;
      for (const b of data) crc = table[(crc ^ b) & 255] ^ crc >>> 8;
      crc = ~crc >>> 0;
      parts.push(head(30, [0, 0x04034b50, 1], [4, 20], [12, 0x21], [14, crc, 1], [18, data.length, 1], [22, data.length, 1], [26, name.length]), name, data);
      index.push(head(46, [0, 0x02014b50, 1], [4, 20], [6, 20], [14, 0x21], [16, crc, 1], [20, data.length, 1], [24, data.length, 1], [28, name.length], [42, at, 1]), name);
      at += 30 + name.length + data.length;
    }
    const size = index.reduce((n, p) => n + p.length, 0), count = index.length / 2;
    return new Blob([...parts, ...index, head(22, [0, 0x06054b50, 1], [8, count], [10, count], [12, size, 1], [16, at, 1])]);
  }

  (async () => {
    const files = await (await fetch('code.json')).json();
    const {loadPyodide} = window.loadPyodide ? window : await new Promise((yes, no) => document.head.append(
      Object.assign(document.createElement('script'),
        {src: 'pyodide/pyodide.js', onload: () => yes(window), onerror: () => no(Error('pyodide.js did not load'))})));
    const library = URL.createObjectURL(zip(await (await fetch('python.json')).json()));
    const python = await loadPyodide({indexURL: new URL('pyodide/', document.baseURI).href, stdLibURL: library});
    for (const [name, text] of Object.entries(files)) {
      python.FS.mkdirTree('/app/' + name.split('/').slice(0, -1).join('/'));
      python.FS.writeFile('/app/' + name, text);
    }
    const run = python.runPython(`
import json, sys
sys.path.insert(0, "/app")
from pathlib import Path
from screen.demo.bakery import start
screen = start(Path("/desk"), background=False)
def run(action, given):
    try:
        return json.dumps(getattr(screen, action)(**json.loads(given)))
    except Exception as error:
        return json.dumps({"error": str(error)})
run`);
    window.leanagent = async (action, given) => JSON.parse(run(action, JSON.stringify(given)));
    await window.startScreen();
  })().catch(error => say(`The demo could not start on this device. (${error.message ?? error})`));
}
