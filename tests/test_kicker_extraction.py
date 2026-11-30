"""Kicker extraction keeps the spacing around inline elements (backfill_talk_kicker.extract_kicker).

The fixture tests cover each of the four patterns. The real-db sweep runs the old extraction
(get_text(strip=True), frozen below) and the new one over every eligible talk and checks that only
spacing changed.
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
# Real-db sweep: every eligible talk (Corpus E/G), old vs new extraction
# ---------------------------------------------------------------------------

def _no_ws(s):
    return re.sub(r"\s+", "", s) if s is not None else None


def test_real_db_sweep_only_spacing_changes():
    from tests.scripture_world import need_core_db, need_content_db
    core = need_core_db()
    content = need_content_db()

    core_conn = sqlite3.connect(f"file:{core}?mode=ro", uri=True)
    content_conn = sqlite3.connect(f"file:{content}?mode=ro", uri=True)
    try:
        ids = [r[0] for r in core_conn.execute("SELECT ID FROM talk WHERE Corpus IN ('E', 'G') ORDER BY ID")]
        assert ids, "no eligible talks in core db"
        changed, found, checked = [], 0, 0
        for (talk_id, html) in content_conn.execute(
            "SELECT TalkID, TextRaw FROM talkbody WHERE TalkID IN (SELECT value FROM json_each(?)) ORDER BY TalkID",
            (str(ids),),
        ):
            if not html:
                continue
            checked += 1
            old_text, old_name = old_extract_kicker(html)
            new_text, new_name = extract_kicker(html)
            assert new_name == old_name, f"talk {talk_id}: pattern {old_name} -> {new_name}"
            assert _no_ws(new_text) == _no_ws(old_text), f"talk {talk_id}: more than spacing changed"
            if new_text is None:
                continue
            found += 1
            assert new_text == new_text.strip(), f"talk {talk_id}: leading/trailing whitespace"
            assert "  " not in new_text, f"talk {talk_id}: double space"
            assert not re.search(r"\s", new_text.replace(" ", "")), f"talk {talk_id}: non-space whitespace"
            if new_text != old_text:
                changed.append((talk_id, old_text, new_text))
    finally:
        core_conn.close()
        content_conn.close()

    print(f"\nkicker sweep: eligible={len(ids)} with_html={checked} kickers={found} changed={len(changed)}")
    for talk_id, old_text, new_text in changed[:: max(1, len(changed) // 10)][:10]:
        print(f"  {talk_id}\n    old: {old_text}\n    new: {new_text}")
