"""Our own release data, held to what every installed app demands of a later feed.

An installed app keeps the update check it shipped with. The link each feed carries comes from version.json.
An installed Windows app downloads its update only from a link that starts with https://egerena.com/ and
refuses any other; the Mac and Linux apps put their download page in any other link's place. No tool or test
compared the links in version.json with that start.

The start is held twice: as shipped (written out below, because installed copies keep that form whatever the
routes say later) and as the three routes have it today (read from their source, so this test and the routes
cannot drift apart).
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_FILES = ("app.py", "mac/app.py", "linux/app.py")
# The start every link must have, as the installed apps hold it. Never change this line: apps already
# installed do not follow the repository.
LINK_START_AS_SHIPPED = "https://egerena.com/"


def _source(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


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
