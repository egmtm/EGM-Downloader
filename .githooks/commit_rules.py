"""EGM Downloader: the commit rules shared by the commit-msg hook and the pre-push check.

One list and one set of checks, so the two hooks can never drift apart.
The blocked words are stored as SHA-256 hashes so this file does not itself name anything.
"""
import hashlib
import re
import subprocess

BLOCKED = {
    "8f36fa180f96592a562cce0876be408c412aa002148f7cce1db1d98e95a312ae",
    "e117fc61b613553c380b34b0ed4f7afe087008fab3d56bb7d08b825353a55d5c",
    "3ea125d0bff386e6754b3782b300016fc79a9cf8f8669c0a5c3db64467ddb681",
    "eb1f4da5bd0093657e8234b1e58ae94453a0c383cc01c57435799f3965eafc74",
    "c857d09db23e6822e3600bc06ad8d58f92ed62bc8efd81c753f77048662cb97d",
    "c70eca6b0f88f44d81a41311647e50fda1ac454ec04ffd442b0eb4743a993131",
    "09cf980b5ff304ac11b7f6d2c5c263da2a867425798ef5cc5d2ebcf55c4fcd23",
    "c9ad8f2cc1294afa0ef22fc2c019ff7243cdd272b2147ddca3f34c5036b05768",
    "aba15524b2897bcdfa5b456ea2b9408ae840d5e2987312d138429b7a61bc3a70",
    "60965168ce762e949600281ba6d01fee136e5b6e8257b1f216f9025ed324474c",
    "7d3194f79e645c42e4396dda38be04766810ec6a00d00aced3ffc2a0a1f1a9ef",
    "a9e4c73e92d629bf3d7c17ae511275c45f21b9fbf1b81ae9769d0ce83dc37c7b",
    "053ea4804ef1bb33d4a3d6fb024a614b6d257cebc2bc7cd915da9c9522f37ffc",
    "5d72436256ada53828b51895a94bb8489e9f1ac4fe937a8024ef1594e7045ff6",
    "553133ea03bb73bd9d747281fdfc7d1164d8cb59f4d638d198c7443c681c6848",
    "b5cf43ae07a7364e0c0ca9e838f01f278fc6a71c207a6f8c3de8d908608b2db1",
    "65872389ee6b3b5032637e412acdded56cafc1f71f39abc5e68f93e31da0cd86",
}

IDENTITY = ("egmtm", "enrique@egerena.com")

SIGNING_FIX = "git config commit.gpgsign false"
IDENTITY_FIX = "git config user.name egmtm && git config user.email enrique@egerena.com"


def signing_on(cwd=None):
    """True when commit.gpgsign is on for this clone."""
    r = subprocess.run(["git", "config", "--type=bool", "--get", "commit.gpgsign"],
                       capture_output=True, text=True, cwd=cwd)
    return r.stdout.strip() == "true"


def identity_problem(name, email):
    """None when name and email are egmtm's, otherwise who it is."""
    if (name, email) == IDENTITY:
        return None
    return f"{name} <{email}>"


def message_problems(lines):
    """The message rules: no Co-Authored-By line and no blocked word."""
    problems = []
    if any(re.match(r"\s*co-authored-by\s*:", l, re.I) for l in lines):
        problems.append("its message has a Co-Authored-By trailer")
    bad = sorted({w for l in lines for w in re.findall(r"[A-Za-z]+", l)
                  if hashlib.sha256(w.lower().encode()).hexdigest() in BLOCKED})
    if bad:
        problems.append("its message mentions internal agent/tool names: " + ", ".join(bad))
    return problems
