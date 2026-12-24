// Lists the files of Python's own library that the demo loads, for stdlib.txt. Needed when an import changes:
//   node screen/demo/library.mjs SITE PYODIDE > screen/demo/stdlib.txt
// SITE is a built demo, for its code.json. PYODIDE is the unpacked npm package.
import fs from 'node:fs';
import path from 'node:path';

const [site, pyodide] = process.argv.slice(2).map(p => path.resolve(p));
const {loadPyodide} = await import(pyodide + '/pyodide.mjs');
const python = await loadPyodide({indexURL: pyodide + '/'});
for (const [name, text] of Object.entries(JSON.parse(fs.readFileSync(site + '/code.json')))) {
  python.FS.mkdirTree('/app/' + path.dirname(name));
  python.FS.writeFile('/app/' + name, text);
}
console.log(python.runPython(`
import sys
sys.path.insert(0, "/app")
from pathlib import Path
from screen.demo.week import STEPS, start
demo = start(Path("/week"), background=False)
for _ in STEPS:
    demo.next()
demo.say("make it shorter")
import ast, traceback, encodings.ascii, encodings.cp437, encodings.latin_1, encodings.utf_8_sig
library = next(p for p in sys.path if p.endswith(".zip")) + "/"
"\\n".join(sorted({m.__file__.removeprefix(library) for m in [*sys.modules.values()]
                  if (getattr(m, "__file__", None) or "").startswith(library)}))`));
