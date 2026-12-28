"""Every language file has exactly English's keys, the same placeholders, and a real translation.

The app falls back to English for a missing key, so a key added to en.json alone would ship as an
English string in nine languages with nothing failing. Together with test_i18n_keys_exist_in_en_locale
(test_parity.py: every key a template uses exists in en.json) these tests make "the app uses a key"
mean "all ten files carry it, translated".

A value identical to English fails unless it is on the allowlist below. Most identical values are
right as they are (brand and tool names, Audio, Video, LIVE, Intro). Adding a key to the allowlist
is a deliberate decision, made with the translator, not a way to silence the test. An entry that
stops being identical, or whose key is gone, fails too, so the list cannot rot.
"""
import glob
import json
import os
import re
import unicodedata
from collections import Counter

from conftest import ROOT

PLACEHOLDER = re.compile(r"\{[^{}]*\}")


def _locales():
    out = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "languages", "*.json"))):
        with open(f, encoding="utf-8") as fh:
            out[os.path.basename(f)[:-5]] = json.load(fh)["strings"]
    assert len(out) == 10 and "en" in out, f"expected ten language files with en.json, found {sorted(out)}"
    return out


LOCALES = _locales()
EN = LOCALES["en"]
OTHERS = {code: strings for code, strings in LOCALES.items() if code != "en"}

# Identical to English in every language, including Arabic, Japanese and Russian.
COMMON = {
    "advanced.channel.nightly",
    "app.subtitle.more_sites",
    "app.title",
    "card.format.video.h264",
    "card.format.video.h265",
    "console.toggle.ffmpeg.label",
    "console.toggle.flask.label",
    "console.toggle.ytdlp.label",
    "cookies.browser.chrome",
    "cookies.browser.firefox",
    "face.label",
    "face.option.v2",
    "fetch.error.prefix",
    "footer.link.github",
    "footer.link.website",
    "history.filter.flac",
    "plugins.deno.label",
    "plugins.ffmpeg.label",
    "plugins.ytdlp.label",
    "settings.toggle.sponsorblock",
    "themes.cat.dc",
}

# Identical to English in this language only (a cognate or a term the language keeps).
EXTRA = {
    "de": {
        "advanced.section.plugins",
        "advanced.section.system",
        "card.badge.live",
        "card.format.audio",
        "card.format.video",
        "card.label.format",
        "creator.live_badge",
        "creator.picker.text",
        "creator.title",
        "help.shortcut.creator",
        "help.shortcut.themes",
        "history.col.format",
        "history.filter.audio",
        "history.filter.video",
        "panel.tab.themes",
        "quality.section.standard",
        "settings.toggle.sponsorblock_intro",
        "settings.toggle.sponsorblock_outro",
        "settings.toggle.sponsorblock_sponsor",
        "subscriptions.label.format",
        "themes.cat.memes",
        "themes.cat.modern",
        "themes.cat.puerto_rico",
        "themes.cat.retro",
        "themes.window.title",
    },
    "es": {
        "advanced.section.general",
        "advanced.section.plugins",
        "card.format.audio",
        "card.format.video",
        "card.status.error",
        "history.filter.audio",
        "history.filter.video",
        "settings.toggle.sponsorblock_intro",
        "settings.toggle.sponsorblock_outro",
        "subscriptions.detail.videos_count",
        "themes.cat.experimental",
        "themes.cat.memes",
        "themes.cat.puerto_rico",
        "themes.cat.retro",
        "themes.cat.sneakers",
        "toast.plugins.error_prefix",
    },
    "fr": {
        "advanced.channel.stable",
        "advanced.section.plugins",
        "app.tagline.sites",
        "card.btn.pause",
        "card.format.audio",
        "card.label.format",
        "console.title",
        "creator.picker.acc",
        "creator.picker.red",
        "creator.picker.surf",
        "creator.picker.surf2",
        "footer.btn.diagnostics",
        "history.col.actions",
        "history.col.date",
        "history.col.format",
        "history.filter.audio",
        "quality.section.standard",
        "settings.toggle.sponsorblock_intro",
        "settings.toggle.sponsorblock_outro",
        "settings.toggle.sponsorblock_sponsor",
        "subscriptions.label.format",
        "themes.cat.architecture",
        "themes.cat.nature",
        "themes.section.style",
        "url.label.fragments",
    },
    "it": {
        "card.badge.live",
        "card.format.audio",
        "card.format.video",
        "creator.live_badge",
        "footer.toggle.label",
        "history.filter.audio",
        "history.filter.video",
        "quality.section.standard",
        "settings.toggle.sponsorblock_intro",
        "settings.toggle.sponsorblock_outro",
        "settings.toggle.sponsorblock_sponsor",
        "themes.cat.sneakers",
    },
    "nl": {
        "advanced.section.plugins",
        "app.tagline.sites",
        "card.badge.live",
        "card.format.audio",
        "card.format.video",
        "creator.live_badge",
        "creator.picker.acc",
        "creator.picker.acc_h",
        "footer.btn.help",
        "help.section.tips",
        "help.title",
        "history.filter.audio",
        "history.filter.video",
        "panel.history.downloads",
        "panel.section.recent",
        "plugins.badge.updates_many",
        "plugins.badge.updates_one",
        "settings.toggle.sponsorblock_intro",
        "settings.toggle.sponsorblock_outro",
        "settings.toggle.sponsorblock_sponsor",
        "status.bar.count",
        "themes.cat.browsers",
        "themes.cat.comfort",
        "themes.cat.memes",
        "themes.cat.modern",
        "themes.cat.puerto_rico",
        "themes.cat.retro",
        "themes.cat.sneakers",
        "update.available.btn.later",
    },
    "pt": {
        "advanced.section.plugins",
        "app.tagline.sites",
        "panel.history.downloads",
        "settings.toggle.sponsorblock_intro",
        "settings.toggle.sponsorblock_outro",
        "status.bar.count",
        "themes.cat.experimental",
        "themes.cat.memes",
    },
}

# New keys waiting for the translator pass: English in the nine other files until then. The pass
# translates them and takes them out of this set; a key here that is no longer an English copy in
# any language fails, so the set cannot rot.
AWAITING_TRANSLATION = set()



def test_every_language_file_has_exactly_the_english_keys():
    problems = []
    for code, strings in OTHERS.items():
        missing, extra = sorted(set(EN) - set(strings)), sorted(set(strings) - set(EN))
        if missing:
            problems.append(f"{code}: missing {missing}")
        if extra:
            problems.append(f"{code}: not in en.json {extra}")
    assert not problems, "language files differ from en.json: " + "; ".join(problems)


def test_every_value_is_a_non_empty_string_with_the_english_placeholders():
    problems = []
    for code, strings in LOCALES.items():
        for key in EN:
            value = strings.get(key)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{code}: {key} is empty or not a string")
            elif Counter(PLACEHOLDER.findall(value)) != Counter(PLACEHOLDER.findall(EN[key])):
                problems.append(f"{code}: {key} has placeholders {PLACEHOLDER.findall(value)}, "
                                f"English has {PLACEHOLDER.findall(EN[key])}")
    assert not problems, "\n".join(problems)


def _identical(code):
    return {key for key in EN if OTHERS[code].get(key) == EN[key]}


def test_no_value_is_an_english_copy_unless_it_is_on_the_allowlist():
    problems = []
    for code in OTHERS:
        copies = sorted(_identical(code) - COMMON - EXTRA.get(code, set()) - AWAITING_TRANSLATION)
        if copies:
            problems.append(f"{code}: {copies}")
    assert not problems, (
        "identical to English and not on the allowlist (translate it; if English is right in that "
        "language, add it to EXTRA with the translator's okay): " + "; ".join(problems))


def test_the_allowlist_has_no_stale_entries():
    assert set(EXTRA) <= set(OTHERS), f"EXTRA names a language that has no file: {sorted(set(EXTRA) - set(OTHERS))}"
    problems = []
    for code, keys in EXTRA.items():
        stale = sorted(keys - _identical(code))
        if stale:
            problems.append(f"{code}: {stale}")
    gone = sorted(COMMON - set(EN))
    translated_everywhere = sorted(key for key in COMMON if not any(key in _identical(code) for code in OTHERS))
    waited = sorted(key for key in AWAITING_TRANSLATION if not any(key in _identical(code) for code in OTHERS))
    assert not problems and not gone and not translated_everywhere and not waited, (
        f"remove from the allowlist: EXTRA {problems}; COMMON keys not in en.json {gone}; "
        f"COMMON keys translated in every language {translated_everywhere}; "
        f"AWAITING_TRANSLATION keys translated (or gone) {waited}")



# Keys that replaced English text written straight into a template, with how many places read each.
# Without the template reading the key, ten files carry a translation that never shows (the other
# direction is covered by test_i18n_keys_exist_in_en_locale).
READ_IN_TEMPLATES = {"audio.option.128.desc": 1, "audio.option.192.desc": 1, "audio.option.320.desc": 1,
                     "card.status.eta": 2, "subscriptions.title_short": 1, "subscriptions.detail.videos_total": 1,
                     "url.btn.download_all_videos": 1, "url.btn.download_all_audio": 1, "bulk.btn.cancel_all": 1,
                     "themes.filter.all": 1, "url.btn.paste_fetch": 2,
                     "subscriptions.detail.fetching": 1, "subscriptions.label.unknown": 2, "toast.plugins.error_prefix": 3,
                     "whatsnew.loading": 1,
                     "bulk.progress.videos": 1, "bulk.progress.audio": 1, "bulk.progress.mixed": 1,
                     "toast.bulk.done_videos": 1, "toast.bulk.done_audio": 1, "toast.bulk.done_mixed": 1,
                     "themes.section.style": 1, "themes.section.vibe": 1, "themes.section.pop_culture": 1,
                     "themes.section.heritage": 1, "themes.section.other": 1,
                     "themes.filter.imported": 1, "themes.filter.seasonal": 1,
                     # The Footer switch and its confirm box (new texts, listed so a lost hook is seen too).
                     "footer.toggle.label": 1, "footer.modal.hide.title": 1, "footer.modal.hide.body": 1,
                     # The Face dropdown in the Themes tab and the question after What's New (the two Face
                     # names are read twice: as the dropdown's options and as the question's buttons).
                     "face.label": 1, "face.option.v2": 2, "face.option.classic": 2,
                     "face.prompt.title": 1, "face.prompt.body": 1}


def test_the_keys_that_replaced_hardcoded_english_are_read_by_the_templates():
    templates = ""
    for dirpath, _, files in os.walk(os.path.join(ROOT, "templates")):
        for name in files:
            if name.endswith(".html"):
                with open(os.path.join(dirpath, name), encoding="utf-8") as fh:
                    templates += fh.read()
    short = {key: templates.count(f"'{key}'") + templates.count(f'"{key}"') for key in READ_IN_TEMPLATES}
    short = {key: n for key, n in short.items() if n < READ_IN_TEMPLATES[key]}
    assert not short, f"read in fewer templates places than expected, so some text shows in English: {short}"


def test_every_themes_category_is_named_by_the_language_file():
    """The Themes sidebar builds a category's key as themes.cat.<id>, so no template text carries the key
    for the reading test above to count. This reads the category ids from the page instead: each one
    (Seasonal and Imported use the filter chips' keys) has its name in the language file, and each sidebar
    section is read by its own key."""
    with open(os.path.join(ROOT, "templates", "themes.html"), encoding="utf-8") as fh:
        page = fh.read()
    labels = re.search(r"const CAT_LABELS = \{(.*?)\n\};", page, re.S).group(1)
    ids = set(re.findall(r"\b(\w+):\s*'", labels)) - {"seasonal", "custom"}
    sections = re.findall(r"key: '([^']+)'", re.search(r"const SECTIONS = \[(.*?)\n\];", page, re.S).group(1))
    assert len(ids) == 34 and len(sections) == 6, f"expected 34 categories and 6 sections, found {len(ids)} and {len(sections)}"
    missing = sorted({f"themes.cat.{i}" for i in ids} - set(EN)) + sorted(set(sections) - set(EN))
    assert not missing, f"the Themes sidebar names these in a language file, but en.json lacks them: {missing}"
    assert "'themes.cat.' + id" in page, "the sidebar no longer reads themes.cat.<id>, so the 34 translations never show"
    unused = sorted(k for k in EN if k.startswith("themes.cat.") and k[len("themes.cat."):] not in ids)
    assert not unused, f"language keys for categories the page does not have: {unused}"


def test_every_theme_category_has_a_sidebar_tab_and_a_name():
    """The sidebar draws a tab only for the categories in a section's cats, and names them from CAT_LABELS.
    A theme whose category is in neither still loads and shows under All, but has no tab of its own, and the
    test above reads its ids from CAT_LABELS, so it never sees that category. Seasonal has its own tab."""
    with open(os.path.join(ROOT, "templates", "theme_data.html"), encoding="utf-8") as fh:
        used = set(re.findall(r"\bcat:'(\w+)'", fh.read()))
    with open(os.path.join(ROOT, "templates", "themes.html"), encoding="utf-8") as fh:
        page = fh.read()
    sections = re.search(r"const SECTIONS = \[(.*?)\n\];", page, re.S).group(1)
    tabs = set(re.findall(r"'(\w+)'", " ".join(re.findall(r"cats: \[([^\]]*)\]", sections))))
    labels = set(re.findall(r"\b(\w+):\s*'", re.search(r"const CAT_LABELS = \{(.*?)\n\};", page, re.S).group(1)))
    assert len(used) > 30, f"read only {len(used)} categories from theme_data.html"
    no_tab = sorted(used - tabs - {"seasonal"})
    assert not no_tab, f"themes in these categories have no sidebar tab (add them to a section's cats): {no_tab}"
    no_name = sorted(used - labels)
    assert not no_name, f"these categories have no English name in CAT_LABELS: {no_name}"


def test_the_themes_sidebar_breaks_a_long_name_and_keeps_its_count_whole():
    """The sidebar is 135px wide. Measured in Chromium, the Russian Experimental and Imported and the Dutch
    Operating Systems names are one long word each: without these two rules the word pushes the count out of
    the sidebar (or the sidebar scrolls sideways), with them the word breaks and the number stays at the edge."""
    folder = "templates"
    with open(os.path.join(ROOT, folder, "themes.html"), encoding="utf-8") as fh:
        page = fh.read()
    tab = re.search(r"\.cat-tab \{(.*?)\}", page, re.S).group(1)
    count = re.search(r"\.cat-count \{(.*?)\}", page, re.S).group(1)
    assert "overflow-wrap:anywhere" in tab, f"{folder}/themes.html: .cat-tab no longer breaks a name longer than the sidebar"
    assert "flex-shrink:0" in count and "white-space:nowrap" in count, f"{folder}/themes.html: .cat-count can shrink and wrap again"


def test_no_translation_contains_markup():
    """A translated string is text. Some of them are placed into HTML by the page (the card ETA, the
    queue lines, the videos total), so a '<' or '>' inside one would become markup that runs in the page
    that holds the API token. No value has either character today. A translator who needs a comparison
    sign writes the word instead."""
    markup = {f"{code}.json: {key}": value for code, strings in LOCALES.items()
              for key, value in strings.items() if "<" in value or ">" in value}
    assert not markup, f"these translations contain < or >: {markup}"


def test_the_h265_notice_is_the_h264_notice_with_only_the_codec_changed():
    """The two conversion notices say the same thing about two codecs. In every language the H.265
    notice is the H.264 notice with the codec name changed, so one that names the other codec, or
    drifts from its twin, fails."""
    wrong = [code for code, strings in LOCALES.items()
             if strings["download.warning.source_codec"].count("H.264") != 1
             or strings["download.warning.source_codec_h265"]
             != strings["download.warning.source_codec"].replace("H.264", "H.265")]
    assert not wrong, f"the H.265 notice is not the H.264 notice with the codec changed: {wrong}"


def test_face_and_v2_are_not_translated_in_any_language():
    """Face, the name of the setting, and v2, the name of the new layout, read the same in every
    language. COMMON only fails once every language has changed a key, so one language translating
    either of them would pass it; this does not."""
    wrong = {f"{code}.json: {key}": strings[key] for code, strings in OTHERS.items()
             for key in ("face.label", "face.option.v2") if strings[key] != EN[key]}
    assert not wrong, f"Face and v2 stay as they are in every language: {wrong}"


def _script(ch):
    """The Unicode script of a letter (LATIN, CYRILLIC, ARABIC, KATAKANA...), None for anything else."""
    return unicodedata.name(ch, "").split(" ")[0] if ch.isalpha() else None


def _stands_alone(word, text):
    """word is in text and not part of a longer word: the character on each side is not a letter of
    the same script (so クラシックに counts, a shortened كلاسيك inside كلاسيكي does not), and no mark is
    written on its last letter (كلاسيكيّة, with a shadda, is a longer word too)."""
    start = text.find(word)
    while start != -1:
        before = text[start - 1] if start else ""
        after = text[start + len(word)] if start + len(word) < len(text) else ""
        marked = after and unicodedata.category(after).startswith("M")   # a mark written on the last letter: the word goes on
        if (not before or _script(before) != _script(word[0])) and (not after or _script(after) != _script(word[-1])) and not marked:
            return True
        start = text.find(word, start + 1)
    return False


def test_the_face_question_names_face_v2_and_the_classic_button_as_written():
    """The question after What's New repeats the names of the dropdown: its title says Face and its
    text says v2, as written in every language, and the text names Classic with the same word as the
    Classic button. The test above guards only the two labels, so a translated Face in the title or
    another word for Classic in the text would pass it; this does not."""
    wrong = {}
    for code, strings in LOCALES.items():
        if not _stands_alone(EN["face.label"], strings["face.prompt.title"]):   # Faceta or Faces is not Face
            wrong[f"{code}.json: face.prompt.title"] = strings["face.prompt.title"]
        body = strings["face.prompt.body"]
        if EN["face.option.v2"] not in body or not _stands_alone(strings["face.option.classic"], body):
            wrong[f"{code}.json: face.prompt.body"] = body
    assert not wrong, f"the Face question names Face, v2 and the Classic button as written: {wrong}"
