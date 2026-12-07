"""Kicker word-overlap check, measured on official kickers (read-only, live Weaviate).

Usage: pipenv run python scripts/talk_metadata/kicker_overlap.py OUT.json [--since YYYY]

Prints the distribution, a 5% histogram and the 15 lowest kickers; writes
everything to OUT.json.
"""
import json
import sys

import weaviate
from weaviate.classes.query import Filter

from driver import content, named, score
from kicker_test import GRPC, HOST, PORT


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
