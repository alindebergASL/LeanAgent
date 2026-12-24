"""Put the demo in a folder that any web host can serve, with no server behind it. The page runs
this same Python in the browser, with Pyodide.

    python -m screen.demo.build FOLDER PYODIDE     PYODIDE: the unpacked npm package "pyodide"
"""
import json
import shutil
import sys
import zipfile
from pathlib import Path

import agent_memory
import leanagent

HERE = Path(__file__).parent
STATIC = HERE.parent / "static"
ENGINE = ("pyodide.js", "pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json")
ABOUT = ("A working demo of a phone screen for an assistant that keeps the agenda of a meeting. Play the owner "
         "through a made-up week: read and edit the agenda, chat, answer questions about changed facts, and approve "
         "or redo drafts. The assistant is scripted. Plain app layout with Meeting, Chat, For you and Facts tabs.")

# The SQLite in Pyodide is 3.39, and Agent Memory asks for 3.42 so that erasing also wipes the search
# index. The demo cannot erase, so only its copy goes without. Never do this to a real memory.
OLD_SQLITE = (("if sqlite3.sqlite_version_info < (3, 42):", "if False:"),
              ("if not self.db.execute(\"select 1 from words_config where k = 'secure-delete'\").fetchone():",
               "if False:"))


def sources():
    files = {}
    for root in (Path(agent_memory.__file__).parent, Path(leanagent.__file__).parent, HERE.parent):
        for path in sorted([*root.rglob("*.py"), *root.rglob("*.txt")]):
            files[str(path.relative_to(root.parent))] = path.read_text(encoding="utf-8")
    for name in ("experiments/__init__.py", "experiments/meeting_week.py", "tests/__init__.py", "tests/scripted.py"):
        files[name] = (HERE.parents[1] / name).read_text(encoding="utf-8")      # the week itself
    store = files["agent_memory/store.py"]
    for was, now in OLD_SQLITE:
        if store.count(was) != 1:
            raise SystemExit("Agent Memory has changed. Look at OLD_SQLITE again.")
        store = store.replace(was, now)
    return {**files, "agent_memory/store.py": store}


def build(folder, pyodide):
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("style.css", "app.js"):
        shutil.copy(STATIC / name, folder)
    shutil.copy(HERE / "demo.js", folder)
    (folder / "pyodide").mkdir(exist_ok=True)
    for name in ENGINE:
        shutil.copy(pyodide / name, folder / "pyodide")
    # Artifacts take no archives, so Python's own library goes along as the plain text it is made of,
    # and only the files the demo loads.
    with zipfile.ZipFile(pyodide / "python_stdlib.zip") as library:
        wanted = (HERE / "stdlib.txt").read_text().split()
        (folder / "python.json").write_text(json.dumps(
            {name: library.read(name).decode() for name in wanted}), encoding="utf-8")
    (folder / "code.json").write_text(json.dumps(sources()), encoding="utf-8")
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for was, now in (
            ("</title>", f'</title>\n<meta name="claude:search" content="{ABOUT}">'),
            ('<div id="talk"></div>', '<div id="talk"><p class="dim" id="wait">Starting. The first time, this '
                                      'downloads about 5 MB.</p></div>'),
            ('<script src="app.js"></script>', '<script src="app.js" data-demo></script>\n<script src="demo.js"></script>')):
        assert page.count(was) == 1, was
        page = page.replace(was, now)
    (folder / "index.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
