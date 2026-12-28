"""Linux: a start by a link of the browser extension takes the link off its own command line.

The system log keeps a process's command line next to every line it prints, and the link holds the
page's whole address. The real line is run in Node here; that the log then has no link in it was seen
with the packaged app and a real journal."""
import json
import re
import subprocess

import pytest

from conftest import read_source

REL = "linux/electron/main.js"
LINK = "egmdownloader://add?url=https%3A%2F%2Fexample.com%2Fprivate"


def _line(src):
    lines = [x for x in src.split("\n") if "process.title" in x]
    assert len(lines) == 1
    return lines[0]


@pytest.mark.parametrize("argv, title", [
    (["egm-downloader", LINK], "egm-downloader"),
    (["egm-downloader", "--", LINK.upper()], "egm-downloader"),
    (["egm-downloader", "--hidden"], "as it was"),
])
def test_only_a_start_with_a_link_gets_a_plain_command_line(argv, title):
    script = (f"const process = {{ argv: {json.dumps(argv)}, title: 'as it was' }};\n{_line(read_source(REL))}\n"
              "console.log(JSON.stringify([process.title, process.argv]));")
    r = subprocess.run(["node", "-e", f"(() => {{\n{script}\n}})()"], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr[-1500:]
    assert json.loads(r.stdout) == [title, argv], "the link itself is still there for the app to read"


def test_it_comes_before_anything_the_app_prints_or_does():
    src = read_source(REL)
    before = src[:src.index(_line(src))]
    code = [x for x in before.split("\n") if x.strip() and not x.startswith(("//", "/*"))]
    assert code and all(re.fullmatch(r"const .* = +require\('[\w]+'\);", x) for x in code), code
