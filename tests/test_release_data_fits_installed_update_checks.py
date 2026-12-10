"""Our own release data, held to what every installed app demands of a later feed.

An installed app keeps the update check it shipped with. The link each feed carries comes from version.json.
An installed Windows app downloads its update only from a link that starts with https://egerena.com/ and
refuses any other; the Mac and Linux apps put their download page in any other link's place. No tool or test
compared the links in version.json with that start.

The start is held twice: as shipped (written out below, because installed copies keep that form whatever the
routes say later) and as the three routes have it today (read from their source, so this test and the routes
cannot drift apart).

The same for the version. An installed app refuses whole a feed whose `version` is not ASCII digits and dots,
two to five numbers. bump-version.py takes any text as a version, and the validator only compares the copies of
it with each other. What stops a version of another shape today is the Windows installer build and its tests,
which demand four numbers for the exe: a rule of that build, which says nothing of the installed apps. Here the
installed apps' own rule is stated, so a later change to that build meets it.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_FILES = ("app.py", "mac/app.py", "linux/app.py")
# The start every link must have, as the installed apps hold it. Never change this line: apps already
# installed do not follow the repository.
LINK_START_AS_SHIPPED = "https://egerena.com/"
# The version rule as first shipped. The same warning: never loosen this line.
VERSION_RULE_AS_FIRST_SHIPPED = r"[0-9]+(\.[0-9]+){1,4}"


def _source(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _rule_in_the_route(rel):
    found = re.findall(r'if not _re\.fullmatch\(r"([^"]+)", latest_ver\):', _source(rel))
    assert len(found) == 1, f"{rel}: the version rule was not found in its update check"
    return found[0]


def _versions_this_tree_releases():
    versions = {"version.json": json.loads(_source("version.json"))["version"]}
    for rel in APP_FILES:
        found = re.findall(r'^APP_VERSION\s*=\s*"([^"]*)"', _source(rel), re.M)
        assert len(found) == 1, f"{rel}: APP_VERSION was not found"
        versions[rel] = found[0]
    return versions


def test_the_version_this_tree_releases_passes_the_version_rule_of_the_installed_apps():
    rules = {"as first shipped": VERSION_RULE_AS_FIRST_SHIPPED}
    rules.update({rel: _rule_in_the_route(rel) for rel in APP_FILES})
    for where, version in _versions_this_tree_releases().items():
        assert isinstance(version, str), (where, version)
        for whose, rule in rules.items():
            assert re.fullmatch(rule, version), (
                f"{where} says version {version!r}: an installed app refuses every feed with that version "
                f"(the rule {whose}: digits and dots, two to five numbers)")


def test_the_links_this_tree_puts_into_its_feeds_start_where_the_installed_apps_demand():
    starts = {"as shipped": LINK_START_AS_SHIPPED}
    for rel in APP_FILES:
        found = set(re.findall(r'if (?:download and )?not (?:zip_url|download_url|download)\.startswith\("([^"]+)"\):',
                               _source(rel)))
        assert len(found) == 1, f"{rel}: its link guards do not all name one start: {sorted(found)}"
        starts[rel] = found.pop()
    platforms = json.loads(_source("version.json"))["platforms"]
    for name in ("windows", "mac", "linux"):
        link = platforms[name]["downloadUrl"]
        for whose, start in starts.items():
            assert isinstance(link, str) and link.startswith(start), (
                f"version.json gives the {name} feed the link {link!r}: it does not start with {start!r} ({whose})")
