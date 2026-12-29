"""Kicker extraction (backfill_talk_kicker.extract_kicker).

#29: spacing around inline elements is kept. #32: sup.noteMarker is dropped with its footnote text,
and ccontainer citations get their CSS punctuation ("(Isaiah 7:15)."). Inline citations stay: they are
the Church's printed kicker text.

The fixture tests cover each of the four patterns and the real HTML of the 4 talks #32 is about. The
real-db sweep runs the frozen pre-#29 and #29 extractions and the current one over every eligible talk.
"""
import importlib.util
import re
import sqlite3
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "backfill_talk_kicker", ROOT / "db" / "one-off-migration" / "backfill_talk_kicker.py"
)
kicker_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kicker_mod)
extract_kicker = kicker_mod.extract_kicker


def old_extract_kicker(html: str):
    """The extraction before the fix, kept verbatim except for its name: text nodes stripped and glued."""
    soup = BeautifulSoup(html, "html.parser")
    header = soup.find("header")
    if header:
        p = header.find("p", class_="kicker")
        if p:
            text = p.get_text(strip=True)
            if text:
                return text, "kicker_p_header"
    blockquote_intro = soup.find("blockquote", class_="intro")
    if blockquote_intro:
        p = blockquote_intro.find("p", class_="intro")
        if p:
            text = p.get_text(strip=True)
            if text:
                return text, "blockquote_intro_p"
    if blockquote_intro:
        div = blockquote_intro.find("div", class_="kicker")
        if div:
            text = div.get_text(strip=True)
            if text:
                return text, "blockquote_intro_div"
    for div in soup.find_all("div", class_="kicker"):
        if div.find_parent("blockquote", class_="intro"):
            continue
        text = div.get_text(strip=True)
        if text:
            return text, "div_kicker_body"
    return None, "not_found"


def _extract_kicker_29(html: str):
    """The #29 extraction: extract_kicker with _element_text = whitespace-collapsed get_text()."""
    saved = kicker_mod._element_text
    kicker_mod._element_text = lambda el: " ".join(el.get_text().split())
    try:
        return extract_kicker(html)
    finally:
        kicker_mod._element_text = saved


# Inner HTML used in every pattern: inline <a>, <em>, <sup>, leading/trailing whitespace, newlines.
INNER = (
    "\n   Sisters, you must graduate from <em>thinking</em> that you only\n"
    "  <a href=\"x\">attend</a> Relief Society, as taught.<sup>1</sup> See\t<a>3 Nephi 27:21</a>.  \n"
)
EXPECTED = "Sisters, you must graduate from thinking that you only attend Relief Society, as taught.1 See 3 Nephi 27:21."

PATTERN_HTML = {
    "kicker_p_header": f'<header><h1>T</h1><p class="kicker">{INNER}</p></header><p>body</p>',
    "blockquote_intro_p": f'<blockquote class="intro"><p class="intro">{INNER}</p></blockquote>',
    "blockquote_intro_div": f'<blockquote class="intro"><div class="kicker">{INNER}</div></blockquote>',
    "div_kicker_body": f'<div class="body"><div class="kicker">{INNER}</div><p>body</p></div>',
}


@pytest.mark.parametrize("pattern", list(PATTERN_HTML))
def test_each_pattern_keeps_spacing(pattern):
    text, name = extract_kicker(PATTERN_HTML[pattern])
    assert name == pattern
    assert text == EXPECTED
    old_text, old_name = old_extract_kicker(PATTERN_HTML[pattern])
    assert old_name == pattern
    assert "fromthinkingthat" in old_text  # the bug this fixes


def test_whitespace_only_kicker_falls_through_to_next_pattern():
    html = (
        '<header><p class="kicker"> \n <em> </em> </p></header>'
        '<div class="kicker"> <a>Real</a>  kicker </div>'
    )
    assert extract_kicker(html) == ("Real kicker", "div_kicker_body")
    assert old_extract_kicker(html) == ("Realkicker", "div_kicker_body")


def test_div_kicker_inside_blockquote_intro_is_not_pattern_4():
    html = '<blockquote class="intro"><p class="intro"> </p><div class="kicker"> </div></blockquote>'
    assert extract_kicker(html) == (None, "not_found")


def test_not_found():
    assert extract_kicker("<p>no kicker here</p>") == (None, "not_found")


# ---------------------------------------------------------------------------
# #32: footnote markers and inline citations, real kicker HTML from the release (content.55.db)
# ---------------------------------------------------------------------------

ISSUE_32_HTML = {
    7498: '<div class="kicker" id="">“O remember, remember,” Book of Mormon prophets often implored.<sup class="noteMarker">\n<a href="#footnote1-00611_000_025">1</a>\n<span class="footnote"><span class="ccontainer lbrack rsemi"><span class="citation" id="51311"><a href="javascript:void(0)" onclick="sx(this, 51311)">\xa0</a><a href="javascript:void(0)" onclick="gs(51311)">Mosiah 2:41</a></span></span> <span class="ccontainer rsemi"><span class="citation" id="51355"><a href="javascript:void(0)" onclick="sx(this, 51355)">\xa0</a><a href="javascript:void(0)" onclick="gs(51355)">Alma 37:13</a></span></span> <span class="ccontainer rdotbrack"><span class="citation" id="51366"><a href="javascript:void(0)" onclick="sx(this, 51366)">\xa0</a><a href="javascript:void(0)" onclick="gs(51366)">Helaman 5:9</a></span></span></span></sup> My point is to urge you to find ways to recognize and remember God’s kindness.</div>',
    8051: '<div class="kicker">“Refuse the evil, and choose the good” <span class="ccontainer lparen rparendot"><span class="citation" id="130100"><a href="javascript:void(0)" onclick="sx(this, 130100)">\xa0</a><a href="javascript:void(0)" onclick="gs(130100)">Isaiah 7:15</a></span></span></div>',
    8652: '<p class="kicker" data-aid="154444046" id="kicker1">“And he arose, and rebuked the wind, and said unto the sea, Peace, be still. And the wind ceased, and there was a great calm” <span class="ccontainer lparen rparendot"><span class="citation" id="140109"><a href="javascript:void(0)" onclick="sx(this, 140109)">\xa0</a><a href="javascript:void(0)" onclick="gs(140109)">Mark 4:39</a></span></span></p>',
    8738: '<p class="kicker" data-aid="162704667" id="p_oCnBB">This is the Savior’s gospel, and this is His Church (see <span class="ccontainer rsemi"><span class="citation" id="143438"><a href="javascript:void(0)" onclick="sx(this, 143438)">\xa0</a><a href="javascript:void(0)" onclick="gs(143438)">3 Nephi 27:21</a></span></span> <span class="ccontainer rsemi"><span class="citation" id="143439"><a href="javascript:void(0)" onclick="sx(this, 143439)">\xa0</a><a href="javascript:void(0)" onclick="gs(143439)">Mosiah 26:22</a></span></span> <span class="ccontainer rparendot"><span class="citation" id="143440"><a href="javascript:void(0)" onclick="sx(this, 143440)">\xa0</a><a href="javascript:void(0)" onclick="gs(143440)">27:13</a></span></span> The combination of the two is powerful and transformative.</p>',
}

ISSUE_32_EXPECTED = {
    7498: (
        "“O remember, remember,” Book of Mormon prophets often implored. My point is to urge you to find "
        "ways to recognize and remember God’s kindness.",
        "div_kicker_body",
    ),
    8051: ("“Refuse the evil, and choose the good” (Isaiah 7:15).", "div_kicker_body"),
    8652: (
        "“And he arose, and rebuked the wind, and said unto the sea, Peace, be still. And the wind ceased, "
        "and there was a great calm” (Mark 4:39).",
        "kicker_p_header",
    ),
    8738: (
        "This is the Savior’s gospel, and this is His Church (see 3 Nephi 27:21; Mosiah 26:22; 27:13). "
        "The combination of the two is powerful and transformative.",
        "kicker_p_header",
    ),
}


def _wrap(talk_id, kicker_html):
    """Put the kicker element where its pattern finds it: p.kicker in <header>, div.kicker in the body."""
    if kicker_html.startswith("<p"):
        return f"<header><h1>T</h1>{kicker_html}</header><p>body</p>"
    return f'<div class="body">{kicker_html}<p>body</p></div>'


@pytest.mark.parametrize("talk_id", list(ISSUE_32_HTML))
def test_issue_32_real_kickers(talk_id):
    assert extract_kicker(_wrap(talk_id, ISSUE_32_HTML[talk_id])) == ISSUE_32_EXPECTED[talk_id]


def test_issue_32_footnote_text_dropped_inline_citations_kept():
    text, _ = extract_kicker(_wrap(7498, ISSUE_32_HTML[7498]))
    assert "implored. My point is" in text
    for ref in ("Mosiah 2:41", "Alma 37:13", "Helaman 5:9"):
        assert ref not in text
    # the #29 extraction leaked the footnote marker and text
    assert "implored. 1 Mosiah 2:41 Alma 37:13 Helaman 5:9 My point" in _extract_kicker_29(_wrap(7498, ISSUE_32_HTML[7498]))[0]
    text, _ = extract_kicker(_wrap(8652, ISSUE_32_HTML[8652]))
    assert text.endswith("(Mark 4:39).")
    assert _extract_kicker_29(_wrap(8652, ISSUE_32_HTML[8652]))[0].endswith("great calm” Mark 4:39")


# ---------------------------------------------------------------------------
# Real-db sweep: every eligible talk (Corpus E/G), old vs new extraction
# ---------------------------------------------------------------------------

def _no_ws(s):
    return re.sub(r"\s+", "", s) if s is not None else None


# #32 changes exactly these talks, and only by marker removal and citation punctuation.
ISSUE_32_IDS = set(ISSUE_32_EXPECTED)


SHARDS = 8  # the sweep takes 3 minutes in one piece; in pieces, `pytest -n auto` runs them side by side


@pytest.mark.parametrize("shard", [pytest.param(i, marks=pytest.mark.xdist_group(f"kicker_sweep_{i}"))
                                   for i in range(SHARDS)])
def test_real_db_sweep(shard):
    """Pre-#29 -> #29 changes only spacing; #29 -> now changes only the 4 #32 talks, to the expected text."""
    from tests.scripture_world import need_core_db, need_content_db
    core = need_core_db()
    content = need_content_db()

    core_conn = sqlite3.connect(f"file:{core}?mode=ro", uri=True)
    content_conn = sqlite3.connect(f"file:{content}?mode=ro", uri=True)
    try:
        ids = [r[0] for r in core_conn.execute("SELECT ID FROM talk WHERE Corpus IN ('E', 'G') ORDER BY ID")]
        assert ids, "no eligible talks in core db"
        ids = [i for i in ids if i % SHARDS == shard]
        spacing_changed, changed_32, found, checked = [], {}, 0, 0
        for (talk_id, html) in content_conn.execute(
            "SELECT TalkID, TextRaw FROM talkbody WHERE TalkID IN (SELECT value FROM json_each(?)) ORDER BY TalkID",
            (str(ids),),
        ):
            if not html:
                continue
            checked += 1
            old_text, old_name = old_extract_kicker(html)
            t29_text, t29_name = _extract_kicker_29(html)
            new_text, new_name = extract_kicker(html)
            assert t29_name == old_name == new_name, f"talk {talk_id}: pattern {old_name}/{t29_name}/{new_name}"
            assert _no_ws(t29_text) == _no_ws(old_text), f"talk {talk_id}: #29 changed more than spacing"
            if new_text is None:
                continue
            found += 1
            assert new_text == new_text.strip(), f"talk {talk_id}: leading/trailing whitespace"
            assert "  " not in new_text, f"talk {talk_id}: double space"
            assert not re.search(r"\s", new_text.replace(" ", "")), f"talk {talk_id}: non-space whitespace"
            if t29_text != old_text:
                spacing_changed.append(talk_id)
            if new_text != t29_text:
                changed_32[talk_id] = (t29_text, new_text)
    finally:
        core_conn.close()
        content_conn.close()

    print(
        f"\nkicker sweep: eligible={len(ids)} with_html={checked} kickers={found} "
        f"spacing_changed(#29)={len(spacing_changed)} changed(#32)={sorted(changed_32)}"
    )
    assert set(changed_32) == {i for i in ISSUE_32_IDS if i % SHARDS == shard}
    for talk_id, (t29_text, new_text) in changed_32.items():
        assert new_text == ISSUE_32_EXPECTED[talk_id][0], f"talk {talk_id}: {new_text!r}"
        print(f"  {talk_id}\n    #29: {t29_text}\n    now: {new_text}")
