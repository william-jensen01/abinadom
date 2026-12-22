"""The Church's "About the Hymns" page of a hymn: found from the hymn's song record, read into its parts.

Pure functions: no database, no network. A page is a header (title, for some a byline with the authors and the
original language), paragraphs of background, and h2 sections. Each part is read as plain paragraphs, a notation icon
as its alt text ("[fermata]"); pictures, recordings and the page's own navigation are left out.

    page_uri(song)     the page an "About this hymn" link of the song record's notes leads to, or None
    without_link(html) a note's HTML without that link
    parse(uri, body)   {url, byline?, background, principles, ..., scriptures: [{link_url, link_text}]}

A section, or text outside a paragraph, that this module does not know raises AboutError: nothing is dropped unseen.
"""
import html
import re
from typing import Optional

from bs4 import BeautifulSoup

SITE = "https://www.churchofjesuschrist.org/study"
LINK = re.compile(r'<a\b[^>]*\bhref="(?P<href>[^"]*)"[^>]*>\s*About this hymn\s*</a>', re.I)
PAGE = re.compile(r"(?:https?://(?:www\.)?churchofjesuschrist\.org)?(?:/study)?(?P<uri>/manual/[^/?#]+/[^/?#]+)")

SECTIONS = {
    "Scriptures": "scriptures",
    "Principles": "principles",
    "Questions to Ponder": "questions",
    "Related Gospel Study Guides": "study_guides",
    "Activities for Families": "family_activities",
    "Music Helps": "music_helps",
}
REQUIRED = ("background", "scriptures", "principles")
# Media, and the page's own boxes: a link to the song and "On This Page"
LEFT_OUT = "figure, audio, video"


class AboutError(ValueError):
    pass


def page_uri(song: dict) -> Optional[str]:
    """The study URI ("/manual/<collection>/<page>"), or None for a song without the link. AboutError when the link
    leads elsewhere, or the song has several."""
    uris = set()
    for verse in song["verses"]:
        for m in LINK.finditer(verse["verseBody"]):
            page = PAGE.match(html.unescape(m["href"]))
            if not page:
                raise AboutError(f"its \"About this hymn\" link is no study page: {m['href']}")
            uris.add(page["uri"])
    if len(uris) > 1:
        raise AboutError(f"it has several \"About this hymn\" pages: {', '.join(sorted(uris))}")
    return uris.pop() if uris else None


def without_link(note: str) -> str:
    return LINK.sub("", note)


def _text(node) -> str:
    return " ".join(node.get_text().split())


def _paragraphs(part, where: str) -> list:
    """The text of each <p> of `part`; AboutError when it holds text outside them."""
    found = [t for p in part.find_all("p") if (t := _text(p))]
    if "".join("".join(found).split()) != "".join(part.get_text().split()):
        raise AboutError(f"{where} holds text outside its paragraphs")
    return found


def _links(part, where: str) -> list:
    links = [(a["href"], _text(a)) for a in part.find_all("a", href=True)]
    if not links:
        raise AboutError(f"{where} holds no link")
    return links


def _absolute(href: str) -> str:
    return SITE + href if href.startswith("/") else href


def parse(uri: str, body: str) -> dict:
    soup = BeautifulSoup(body, "html.parser")
    content = soup.select_one("div.body-block")
    if content is None:
        raise AboutError(f"{uri}: no div.body-block")
    byline = [_text(p) for p in soup.select("header .byline p")]
    for icon in content.select("img.icon"):
        icon.replace_with(f"[{icon.get('alt') or 'icon'}]")
    for node in content.select(LEFT_OUT):
        node.decompose()

    out = {"url": f"{SITE}{uri}?lang=eng"}
    if byline:
        out["byline"] = byline
    parts = {}
    for section in content.find_all("section"):
        heading = section.find("h2")
        name = _text(heading) if heading else None
        if name not in SECTIONS or SECTIONS[name] in parts:
            raise AboutError(f"{uri}: unknown or repeated section {name!r}")
        section.extract()
        (section.find("header") or heading).decompose()
        key, where = SECTIONS[name], f"{uri}: section {name!r}"
        if key == "scriptures":
            parts[key] = [{"link_url": h, "link_text": t} for h, t in _links(section, where)]
        elif key == "study_guides":
            parts[key] = [{"title": t, "url": _absolute(h)} for h, t in _links(section, where)]
        else:
            parts[key] = _paragraphs(section, where)
    parts["background"] = _paragraphs(content, f"{uri}: the text before the sections")
    missing = [k for k in REQUIRED if not parts.get(k)]
    if missing:
        raise AboutError(f"{uri}: no {', '.join(missing)}")
    return {**out, **{k: parts[k] for k in ("background", *SECTIONS.values()) if parts.get(k)}}
