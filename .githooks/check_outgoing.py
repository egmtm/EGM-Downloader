"""EGM Downloader: the pre-push check of every commit being pushed.

Reads the lines git gives pre-push on stdin (local_ref local_sha remote_ref remote_sha) and checks
only the commits that are not on any remote yet, so commits already on GitHub never block a push.
A commit is refused when it is signed, when its author or committer is not egmtm, or when its
message breaks a commit-msg rule (the same rules, from commit_rules.py).
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import commit_rules  # noqa: E402

ZERO = re.compile(r"^0+$")


def _git(args, cwd=None):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True, cwd=cwd).stdout


def commit_problems(sha, cwd=None):
    """The rules one commit breaks, read from the commit object itself."""
    raw = _git(["cat-file", "-p", sha], cwd)
    head, _, message = raw.partition("\n\n")
    problems = []
    if any(l.startswith("gpgsig") for l in head.splitlines()):
        problems.append("it is signed")
    for l in head.splitlines():
        m = re.match(r"(author|committer) (.*) <(.*)> \d+ [+-]\d{4}$", l)
        if m:
            who = commit_rules.identity_problem(m.group(2), m.group(3))
            if who:
                problems.append(f"its {m.group(1)} is {who}")
    problems += commit_rules.message_problems(message.splitlines())
    return problems


def check(stdin_lines, cwd=None):
    """Print each refused commit and return 1, or return 0 when every outgoing commit is clean."""
    refused = []
    seen = set()
    for line in stdin_lines:
        parts = line.split()
        if len(parts) != 4 or ZERO.match(parts[1]):
            continue
        for sha in _git(["rev-list", parts[1], "--not", "--remotes"], cwd).split():
            if sha in seen:
                continue
            seen.add(sha)
            problems = commit_problems(sha, cwd)
            if problems:
                subject = _git(["log", "-1", "--format=%s", sha], cwd).strip()
                refused.append((sha[:8], subject, problems))
    if not refused:
        return 0
    print("❌ Push refused: these commits break the repo's commit rules.")
    for short, subject, problems in refused:
        print(f"   {short} {subject}")
        for p in problems:
            print(f"      - {p}")
    print("   They are not on GitHub yet, so make them again: unsigned (" + commit_rules.SIGNING_FIX + "),")
    print("   as egmtm (" + commit_rules.IDENTITY_FIX + "), or reworded generically.")
    return 1


if __name__ == "__main__":
    sys.exit(check(sys.stdin.read().splitlines()))
