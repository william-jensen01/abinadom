"""prompt_version 3 kicker-source test, the mechanical half of its proof (2026-12-01).

Two read-only passes. Neither opens a database or Weaviate; the hand-read verdicts are in
GENERATION_SPEC.md §4.2 ("Proof of the v3 source test") and §6 ("Gates under prompt_version 3").

    python kicker_v3_proof.py church <talks.json>
        The Church's 268 official 2023+ kickers (kicker_sources_2023plus.json, beside this file).
        <talks.json> is kicker_sources.py's `fetch` output (Weaviate ConferenceTalkParagraphs, the
        same paragraph text `prepare` writes to inputs/). For each kicker: does its located span sit
        inside quotation marks, does its source paragraph hold an inline citation (before or after
        the span), and does the paragraph mention a hymn or song.

    python kicker_v3_proof.py pilot <final dir> <inputs dir> <pilot50.json>
        The v2 answers of the 50 pilot talks: content type, and for each kicker source whether a
        citation follows (or precedes) it in its kicker_paragraphs. "Followed by a citation" is the
        §6 decision-affected criterion.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent

# An inline citation: a parenthetical holding "see", a chapter:verse, "Hymns", "Songbook" or "no. N",
# or "Hymns, no." / "Children's Songbook" outside parentheses.
CIT = re.compile(r"\((?:[^()]*?\b(?:see|See)\b[^()]*|[^()]*\d+:\d+[^()]*|[^()]*(?:Hymns|Songbook|no\. ?\d+)[^()]*)\)"
                 r"|Hymns?,? (?:\d{4}, )?no\.|Children.s Songbook")
SONG = re.compile(r"(?i)\bhymn|\bsong\b|\bsing\b|\bsang\b|Songbook")


def n(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", s)


def church(talks_path: str) -> dict:
    talks = json.load(open(talks_path))
    out = []
    for k in json.load(open(HERE / "kicker_sources_2023plus.json")):
        paras = {p["n"]: p["t"] for p in talks[k["talk_id"]]["paras"]}
        txt = n(" ".join(paras[i] for i in k["source_paragraphs"]))
        span = n(k["source_span"])
        i = txt.lower().find(span.lower())
        row = {"talk_id": k["talk_id"], "category": k["category"], "span_found": i >= 0,
               "inside_quotes": k["source_inside_quote_marks"],
               "citation_after": bool(CIT.search(txt[i + len(span):])) if i >= 0 else None,
               "citation_before": bool(CIT.search(txt[:i])) if i >= 0 else None,
               "song_words": bool(SONG.search(txt))}
        out.append(row)
    return {
        "kickers": len(out),
        "span_not_found": [r["talk_id"] for r in out if not r["span_found"]],
        "inside_quotes": [r["talk_id"] for r in out if r["inside_quotes"]],
        "paragraph_has_citation": [r["talk_id"] for r in out if r["citation_after"] or r["citation_before"]],
        "citation_after_span": [r["talk_id"] for r in out if r["citation_after"]],
        "paragraph_mentions_song": [r["talk_id"] for r in out if r["song_words"]],
        "category_6": [r["talk_id"] for r in out if r["category"] == 6],
        "category_2_or_7": [r["talk_id"] for r in out if r["category"] in (2, 7)],
    }


def pilot(final_dir: str, inputs_dir: str, pilot_path: str) -> dict:
    rows = []
    for tid in json.load(open(pilot_path))["ids"]:
        r = json.load(open(Path(final_dir) / f"{tid}.json"))
        inp = json.load(open(Path(inputs_dir) / f"{tid}.json"))
        row = {"talk_id": tid, "content_type": r["content_type"], "kicker_called_for": "kicker" in r,
               "kicker_null": "kicker" in r and r["kicker"] is None}
        if r.get("kicker_source"):
            txt = n(" ".join(p["text"] for p in inp["paragraphs"] if p["p"] in r["kicker_paragraphs"]))
            src = n(r["kicker_source"]).rstrip(".,;:!?")
            i = txt.find(src)
            row["citation_after"] = CIT.findall(txt[i + len(src):]) if i >= 0 else None
            row["citation_before"] = CIT.findall(txt[:i]) if i >= 0 else None
        rows.append(row)
    return {
        "talks": len(rows),
        "kicker_called_for": sum(r["kicker_called_for"] for r in rows),
        "kicker_null": [r["talk_id"] for r in rows if r["kicker_null"]],
        "sustaining_or_prayer": [r["talk_id"] for r in rows if r["content_type"] in ("sustaining", "prayer")],
        "citation_after_source": {r["talk_id"]: r["citation_after"] for r in rows if r.get("citation_after")},
        "citation_before_source": {r["talk_id"]: r["citation_before"] for r in rows if r.get("citation_before")},
    }


if __name__ == "__main__":
    stage, args = sys.argv[1], sys.argv[2:]
    print(json.dumps(church(*args) if stage == "church" else pilot(*args), indent=1, ensure_ascii=False))
