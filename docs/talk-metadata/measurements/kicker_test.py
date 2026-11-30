"""Test whether official kickers are quotes from their own talk (read-only, live Weaviate).

Usage: pipenv run python docs/talk-metadata/measurements/kicker_test.py OUT.json [--since YYYY]

Prints counts of exact / partial (>=50% of 6-word runs found) / none, by year,
and writes the non-exact cases to OUT.json. Results from 2026-11-29 are in
GENERATION_SPEC.md §2.
"""
import json
import re
import sys
import unicodedata

import weaviate
from weaviate.classes.query import Filter

HOST, PORT, GRPC = "10.0.0.231", 8765, 50051  # live stack; .env overrides WEAVIATE_HOST


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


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
        res = {"exact": 0, "partial": 0, "none": 0}
        by_year: dict = {}
        misses = []
        for r in rows:
            ps = paras.query.fetch_objects(
                filters=Filter.by_property("talk_id").equal(r["talk_id"]),
                limit=500,
                return_properties=["text"],
            ).objects
            body = norm(" ".join(x.properties.get("text") or "" for x in ps))
            k = norm(r["kicker"])
            hit = 1.0
            if k and k in body:
                c = "exact"
            else:
                w = k.split()
                grams = [" ".join(w[i : i + 6]) for i in range(max(1, len(w) - 5))]
                hit = sum(g in body for g in grams) / len(grams) if grams else 0
                c = "partial" if hit >= 0.5 else "none"
                misses.append((r["session_date"], r["talk_id"], c, round(hit, 2), r["kicker"]))
            res[c] += 1
            y = (r["session_date"] or "????")[:4]
            by_year.setdefault(y, {"exact": 0, "partial": 0, "none": 0})[c] += 1
        print(res)
        print(json.dumps(by_year))
        with open(out_path, "w") as f:
            json.dump(misses, f, indent=1)
    finally:
        client.close()


if __name__ == "__main__":
    main()
