"""Every session the shells make clears its spellchecker languages right where it is made.

A new session has a spellchecker of its own with the system language (en-US); it does not take the default
session's empty list. The thumbnail session had nothing cleared, and on Linux it downloaded a dictionary
after the first finished download. So every session.fromPartition in the three shells is kept in a name,
and the next statement clears that name's languages. The statement is also run under node with a stand in
session: it clears the list, and a refused call writes one warning line and the work goes on."""
import json
import re
import subprocess

import pytest

from conftest import read_source

MAIN_JS = ("windows/electron/main.js", "mac/electron/main.js", "linux/electron/main.js")
MADE = re.compile(r"^\s*(?:(?:const|let|var)\s+)?(\w+)\s*=\s*session\.fromPartition\(.*\);\s*$")


def _made(rel):
    """For each session.fromPartition: the name it is kept in, and the next statement (comments skipped)."""
    lines = read_source(rel).splitlines()
    found = []
    for i, line in enumerate(lines):
        if "fromPartition(" not in line or line.strip().startswith("//"):
            continue
        m = MADE.match(line)
        assert m, f"{rel}:{i + 1}: a session made without being kept in a name, so nothing can clear its languages: {line.strip()}"
        rest = [l.strip() for l in lines[i + 1:] if l.strip() and not l.strip().startswith("//")]
        found.append((m.group(1), rest[0] if rest else "", i + 1))
    return found


@pytest.mark.parametrize("rel", MAIN_JS)
def test_the_shell_makes_a_session_of_its_own(rel):
    assert _made(rel), f"{rel}: no session.fromPartition, so the checks below check nothing"


@pytest.mark.parametrize("rel", MAIN_JS)
def test_no_session_is_made_in_a_way_the_checks_here_do_not_see(rel):
    """The checks here find a session by the text session.fromPartition( on one line. Electron has other ways to a
    session of its own: session.fromPath, a partition named for a window (webPreferences) or for a request
    (net.request), and fromPartition reached some other way (its bracket on the next line, session['fromPartition']).
    The shells use none of them; one that appears would bring a spellchecker nothing here looks at."""
    code = re.sub(r"(?m)(^|\s)//[^\n]*", "", read_source(rel))     # comments out; the // of an address in a string stays
    assert not re.search(r"\bfromPath\b", code), f"{rel}: a session made with fromPath"
    assert not re.search(r"\bpartition\b\s*:|['\"]partition['\"]", code), f"{rel}: a partition named for a window or a request"
    assert len(re.findall(r"\bfromPartition\b", code)) == len(re.findall(r"\bsession\.fromPartition\(", code)), \
        f"{rel}: fromPartition reached in a way the checks here do not read"


@pytest.mark.parametrize("rel", MAIN_JS)
def test_every_session_made_clears_its_languages_in_the_next_statement(rel):
    for name, nxt, at in _made(rel):
        assert nxt.startswith(f"try {{ {name}.setSpellCheckerLanguages([]); }}"), \
            f"{rel}:{at}: the session kept in {name} does not clear its spellchecker languages right where it is made"


def _run(statement, name, throws):
    body = "throw new Error('spellchecker unavailable')" if throws else "calls.push(langs)"
    script = ("const calls = [];\n"
              f"const {name} = {{ setSpellCheckerLanguages: (langs) => {{ {body}; }} }};\n"
              f"{statement}\n"
              "console.log('WORK GOES ON ' + JSON.stringify(calls));")
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr[-1500:]
    return r.stdout, r.stderr


@pytest.mark.parametrize("rel", MAIN_JS)
def test_the_statement_clears_the_list_and_writes_nothing(rel):
    for name, nxt, _ in _made(rel):
        out, err = _run(nxt, name, throws=False)
        assert "WORK GOES ON " + json.dumps([[]]) in out and err.strip() == ""


@pytest.mark.parametrize("rel", MAIN_JS)
def test_a_refused_call_writes_one_warning_line_and_the_work_goes_on(rel):
    for name, nxt, _ in _made(rel):
        out, err = _run(nxt, name, throws=True)
        assert "WORK GOES ON []" in out
        warn = [l for l in err.splitlines() if l.strip()]
        assert len(warn) == 1 and warn[0].startswith("[EGM] ") and "spellchecker unavailable" in warn[0], err
