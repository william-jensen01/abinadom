"""Kicker word-overlap check, measured on official kickers (read-only, live Weaviate).

Usage: pipenv run python docs/talk-metadata/measurements/kicker_overlap.py OUT.json [--since YYYY]

Sets X for the GENERATION_SPEC.md §4.2 check "At least X% of the kicker's
content words come from the source paragraph". The check, exactly as
`validate` runs it:

1. Normalize the kicker and the source paragraph with `norm` (NFKC, lower
   case, curly quotes straightened, every char outside [a-z0-9 ] becomes a
   space, whitespace collapsed). "Father's" -> "father s", "self-reliance"
   -> "self reliance", "D&C" -> "d c".
2. Content words = tokens of the normalized text not in STOPWORDS (below,
   fixed; any 1-character token is also dropped, which covers the "s" left by
   possessives).
3. Count as a SET: score = |K & P| / |K|, where K is the set of the kicker's
   content words and P the set of the paragraph's content words. A set, not
   multiplicity, because the question is "did this word come from the
   source": a word the paragraph contains once can legitimately appear twice
   in a kicker that joins two lines, and a word the kicker repeats should not
   weigh twice. A kicker with no content words scores 1.0.
4. Name credit (for the "replace a pronoun with what it refers to, as named
   in the talk" edit): content words of kicker words that are capitalized and
   do not start a sentence (see `named`) also count as found if they occur
   anywhere in the talk: score = |K & (P | (N & T))| / |K|, N = named words,
   T = the talk's content words. Without it, "As we reach out to Him in
   faith" -> "As we reach out to Jesus Christ in faith" (talk 8744) scores
   3/5 against its real source paragraph.
5. Pass iff score >= X (recommended X = 85%, measured 2026-11-30).

For real kickers the source paragraph is unknown, so each kicker is scored
against every paragraph of its talk and the best is kept ("single"). Also
reported ("named" is the check above; the rest for information): the
best over two consecutive paragraphs
joined ("pair"; generated kickers may only join lines within one paragraph),
and the share of K found anywhere in the talk ("talk"; how named-referent
replacements such as "He" -> "Jesus Christ" would score if the check allowed
words from anywhere in the talk).

Prints the distribution, a 5% histogram and the 15 lowest kickers; writes
everything to OUT.json.
"""
import json
import re
import sys

import weaviate
from weaviate.classes.query import Filter

from kicker_test import GRPC, HOST, PORT, norm

STOPWORDS = frozenset(
    """
a about above after again against all am an and any are as at be because been
before being below between both but by can could did do does doing down during
each few for from further had has have having he her here hers herself him
himself his how i if in into is it its itself just let me more most my myself
no nor not now of off on once only or other ought our ours ourselves out over
own same shall she should so some such than that the their theirs them
themselves then there these they this those through to too under until up upon
us very was we were what when where which while who whom whose why will with
would you your yours yourself yourselves also may might must one ll re ve don
didn doesn isn aren wasn weren won wouldn couldn shouldn hasn haven hadn can't
""".split()
)


def content(s: str) -> list[str]:
    return [w for w in norm(s).split() if len(w) > 1 and w not in STOPWORDS]


def named(s: str) -> set:
    """Content words of capitalized kicker words that do not start a sentence
    (proper names such as "Jesus Christ", "the Lord", "Atonement")."""
    out = set()
    for m in re.finditer(r"[A-Za-z0-9’']+", s):
        before = s[: m.start()].rstrip(" \"“‘(")
        if m.group()[0].isupper() and before and before[-1] not in ".!?:":
            out |= set(content(m.group()))
    return out


def score(k: set, p: set) -> float:
    return len(k & p) / len(k) if k else 1.0


def pct(vals: list, q: float) -> float:
    v = sorted(vals)
    return v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))]


def main() -> None:
    out_path = sys.argv[1]
    since = sys.argv[sys.argv.index("--since") + 1] if "--since" in sys.argv else ""
    client = weaviate.connect_to_local(host=HOST, port=PORT, grpc_port=GRPC)
    try:
        talks = client.collections.get("ConferenceTalks")
        paras = client.collections.get("ConferenceTalkParagraphs")
        rows = [
            o.properties
            for o in talks.iterator(return_properties=["talk_id", "kicker", "session_date"])
            if o.properties.get("kicker") and (o.properties.get("session_date") or "") >= since
        ]
        rows.sort(key=lambda r: r["session_date"] or "")
        results = []
        for r in rows:
            ps = paras.query.fetch_objects(
                filters=Filter.by_property("talk_id").equal(r["talk_id"]),
                limit=500,
                return_properties=["text", "paragraph_number"],
            ).objects
            ps = sorted(
                (x.properties for x in ps), key=lambda p: p.get("paragraph_number") or 0
            )
            texts = [p.get("text") or "" for p in ps]
            sets = [set(content(t)) for t in texts]
            k = set(content(r["kicker"]))
            singles = [score(k, s) for s in sets] or [0.0]
            bi = max(range(len(singles)), key=singles.__getitem__)
            pairs = [score(k, sets[i] | sets[i + 1]) for i in range(len(sets) - 1)] or [singles[bi]]
            talk = set().union(*sets) if sets else set()
            credit = named(r["kicker"]) & talk
            nameds = [score(k, s | credit) for s in sets] or [0.0]
            best_set = sets[bi] if sets else set()
            results.append(
                {
                    "single": round(singles[bi], 4),
                    "pair": round(max(pairs), 4),
                    "talk": round(score(k, talk), 4),
                    "named": round(max(nameds), 4),
                    "date": r["session_date"],
                    "talk_id": r["talk_id"],
                    "kicker": r["kicker"],
                    "n_content": len(k),
                    "best_paragraph": texts[bi] if texts else "",
                    "missing": sorted(k - best_set),
                    "missing_in_talk": sorted((k - best_set) & talk),
                }
            )
        vals = [x["single"] for x in results]
        dist = {q: pct(vals, p) for q, p in
                [("min", 0), ("p1", .01), ("p5", .05), ("p10", .10), ("median", .5)]}
        hist = {}
        for v in vals:
            b = min(19, int(v * 20 + 1e-9)) * 5
            hist[f"{b}-{b + 5}%"] = hist.get(f"{b}-{b + 5}%", 0) + 1
        hist = dict(sorted(hist.items(), key=lambda kv: int(kv[0].split("-")[0])))
        changed = [x for x in results if x["pair"] > x["single"]]
        lowest = sorted(results, key=lambda x: x["single"])[:15]
        print(f"n={len(results)}")
        print("single", json.dumps(dist))
        print("pair  ", json.dumps({q: pct([x['pair'] for x in results], p) for q, p in
                                    [("min", 0), ("p1", .01), ("p5", .05), ("p10", .10), ("median", .5)]}))
        print("named ", json.dumps({q: pct([x['named'] for x in results], p) for q, p in
                                    [("min", 0), ("p1", .01), ("p5", .05), ("p10", .10), ("median", .5)]}))
        print("hist", json.dumps(hist))
        print(f"pair > single in {len(changed)} kickers")
        for x in lowest:
            print(f"\n{x['single']:.3f} pair={x['pair']:.3f} talk={x['talk']:.3f} "
                  f"{x['date'][:10]} {x['talk_id']}\n  K: {x['kicker']}\n  P: {x['best_paragraph']}\n"
                  f"  missing: {x['missing']}  (in talk: {x['missing_in_talk']})")
        with open(out_path, "w") as f:
            json.dump({"n": len(results), "distribution": dist, "histogram": hist,
                       "pair_changes": changed,
                       "named_below_1": sorted([x for x in results if x["named"] < 1],
                                               key=lambda x: x["named"]), "lowest": lowest, "all": results}, f, indent=1)
    finally:
        client.close()


if __name__ == "__main__":
    main()
