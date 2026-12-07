"""The repo's git hooks: commit-msg refuses a commit while signing is on, and the pre-push check
refuses any outgoing commit that is signed, not egmtm's, or breaks a commit-msg rule.

Every case runs in a temporary repo with the global and system git config ignored, so the
machine's own settings never change the result.
"""
import hashlib
import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parent.parent / ".githooks"
EGMTM = "egmtm <enrique@egerena.com>"
# A made up word, never a real blocked one: its hash is added to the list only while a test runs.
TEST_WORD = "zorblaxquent"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def _env():
    env = dict(os.environ)
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL",
              "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(k, None)
    return env


def _git(repo, *args, stdin=None):
    return subprocess.run(["git", *args], cwd=repo, env=_env(), input=stdin, capture_output=True,
                          text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for k, v in _env().items():
        monkeypatch.setenv(k, v)
    for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        monkeypatch.delenv(k, raising=False)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.name", "egmtm")
    _git(tmp_path, "config", "user.email", "enrique@egerena.com")
    return tmp_path


@pytest.fixture
def hooks(monkeypatch):
    monkeypatch.syspath_prepend(str(HOOKS))
    rules = importlib.import_module("commit_rules")
    outgoing = importlib.import_module("check_outgoing")
    monkeypatch.setattr(rules, "BLOCKED", set(rules.BLOCKED) | {hashlib.sha256(TEST_WORD.encode()).hexdigest()})
    return outgoing


def _commit(repo, parent=None, author=EGMTM, committer=EGMTM, message="chore: a change", signed=False):
    """Write a commit object by hand, so a signature header needs no key."""
    tree = _git(repo, "mktree", stdin="")
    head = [f"tree {tree}"] + ([f"parent {parent}"] if parent else [])
    head += [f"author {author} 1700000000 +0000", f"committer {committer} 1700000000 +0000"]
    if signed:
        head += ["gpgsig -----BEGIN SSH SIGNATURE-----", " bm90IGEgcmVhbCBzaWduYXR1cmU=", " -----END SSH SIGNATURE-----"]
    return _git(repo, "hash-object", "-t", "commit", "-w", "--stdin", stdin="\n".join(head) + "\n\n" + message + "\n")


def _push_line(sha):
    return [f"refs/heads/main {sha} refs/heads/main {'0' * 40}"]


# commit-msg: signing


def _run_commit_msg(repo, tmp_path):
    msg = tmp_path / "msg.txt"
    msg.write_text("chore: a change\n", encoding="utf-8")
    return subprocess.run(["bash", str(HOOKS / "commit-msg"), str(msg)], cwd=repo, env=_env(),
                          capture_output=True, text=True)


def test_commit_msg_refuses_a_commit_while_signing_is_on(repo, tmp_path_factory):
    _git(repo, "config", "commit.gpgsign", "true")
    r = _run_commit_msg(repo, tmp_path_factory.mktemp("m"))
    assert r.returncode == 1
    assert "git config commit.gpgsign false" in r.stdout


@pytest.mark.parametrize("setting", ["false", None])
def test_commit_msg_lets_a_commit_through_when_signing_is_off_or_unset(repo, tmp_path_factory, setting):
    if setting:
        _git(repo, "config", "commit.gpgsign", setting)
    r = _run_commit_msg(repo, tmp_path_factory.mktemp("m"))
    assert r.returncode == 0, r.stdout


# pre-push: every outgoing commit


@pytest.mark.parametrize("kwargs, rule", [
    ({"signed": True}, "it is signed"),
    ({"author": "someone <someone@example.com>"}, "its author is someone <someone@example.com>"),
    ({"committer": "someone <someone@example.com>"}, "its committer is someone <someone@example.com>"),
    ({"message": "chore: a change\n\nCo-Authored-By: someone <someone@example.com>"}, "Co-Authored-By"),
    ({"message": f"chore: a change from {TEST_WORD}"}, f"internal agent/tool names: {TEST_WORD}"),
])
def test_the_push_check_refuses_and_names_a_bad_commit(repo, hooks, capsys, kwargs, rule):
    good = _commit(repo)
    bad = _commit(repo, parent=good, **kwargs)
    top = _commit(repo, parent=bad, message="chore: another change")
    assert hooks.check(_push_line(top), cwd=repo) == 1
    out = capsys.readouterr().out
    assert bad[:8] in out and rule in out
    assert good[:8] not in out and top[:8] not in out


def test_the_push_check_lets_a_clean_range_through(repo, hooks, capsys):
    first = _commit(repo)
    second = _commit(repo, parent=first, message="chore: another change")
    assert hooks.check(_push_line(second), cwd=repo) == 0
    assert capsys.readouterr().out == ""


def test_the_push_check_skips_commits_already_on_a_remote(repo, hooks):
    old = _commit(repo, signed=True, author="someone <someone@example.com>")
    _git(repo, "update-ref", "refs/remotes/origin/main", old)
    new = _commit(repo, parent=old)
    assert hooks.check(_push_line(new), cwd=repo) == 0


def test_the_push_check_skips_a_branch_delete(repo, hooks):
    assert hooks.check([f"(delete) {'0' * 40} refs/heads/old {'1' * 40}"], cwd=repo) == 0


def test_pre_push_runs_the_commit_check_before_the_suite():
    lines = (HOOKS / "pre-push").read_text(encoding="utf-8").splitlines()
    check = lines.index('python3 "$(dirname "$0")/check_outgoing.py"')
    suite = next(i for i, l in enumerate(lines) if l.startswith("python3 scripts/validate-version-sync.py"))
    assert lines.index("set -e") < check < suite
