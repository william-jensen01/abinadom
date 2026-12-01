"""Usage: mutate_v1_checks.py <dir holding proof.json from proof_v1_checks.py> <repo>. Inject each hard-check defect into every stored pilot answer it applies to; v1 must fail every one."""
import json, sys, copy, importlib.util
from pathlib import Path
SP = Path(sys.argv[1]); REPO = Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("tm", REPO / "scripts" / "talk_metadata.py"); tm = importlib.util.module_from_spec(spec); spec.loader.exec_module(tm)
W = Path("/srv/projects/talk-metadata-work")
rows = json.load(open(SP / "proof.json"))
ids = json.load(open("/srv/projects/talk-metadata-measured/sample/pilot50.json"))["ids"]
# Reload the answers in the same order as proof.py
answers = []
for t in ids:
    inp = json.load(open(W / "inputs" / f"{t}.json"))
    for d in ("final", "failed"):
        p = W / d / f"{t}.json"
        if not p.exists(): continue
        rec = json.load(open(p)); prov = rec.get("provenance") or {}
        for e in prov.get("earlier_attempts") or []: answers.append((t, e["attempt"], e["raw"], inp))
        answers.append((t, prov.get("attempt") if d == "final" else rec["attempt"],
                        {k: v for k, v in rec.items() if k not in ("provenance", "advisories")} if d == "final" else rec["raw"], inp))
    if (W / "raw" / f"{t}.json").exists(): answers.append((t, 1, json.load(open(W / "raw" / f"{t}.json")), inp))

def swap_word(s):
    w = s.split(); i = len(w) // 2; w[i] = w[i] + "x"; return " ".join(w)
M = {}
def mut(name):
    def deco(f): M[name] = f; return f
    return deco
@mut("story quote changed")
def _(r, i):
    if not r["stories"]: return None
    r["stories"][0]["quote"] = swap_word(r["stories"][0]["quote"]); return r
@mut("kicker_source word changed")
def _(r, i):
    if not r.get("kicker"): return None
    r["kicker_source"] = swap_word(r["kicker_source"]); return r
@mut("kicker overlap < 85% (3 new words)")
def _(r, i):
    if not r.get("kicker"): return None
    r["kicker"] = r["kicker"].rstrip(".") + " zebra quantum marmalade."; return r
@mut("topic not on the list")
def _(r, i):
    if "topics" not in r or not r["topics"]: return None
    r["topics"][0] = r["topics"][0] + "s"
    if r["topics"][0].lower() in {x.lower() for x in i["topic_list"]}: r["topics"][0] = "Zebras"
    return r
@mut("question evidence paragraph missing")
def _(r, i):
    if not r["likely_questions"]: return None
    r["likely_questions"][0]["evidence"] = 999; return r
@mut("story paragraph missing")
def _(r, i):
    if not r["stories"]: return None
    r["stories"][0]["paragraph"] = 999; return r
@mut("preview_paragraphs missing paragraph")
def _(r, i):
    if not r.get("preview"): return None
    r["preview_paragraphs"] = [999]; return r
@mut("official label contradicts official_missing")
def _(r, i):
    r["official_preview_kind"] = "missing" if r["official_preview_kind"] != "missing" else "pull_quote"; return r
@mut("preview wrong surname")
def _(r, i):
    if not r.get("preview"): return None
    w = r["preview"].split(" ", 2); r["preview"] = f"{w[0]} Smithson {w[2]}"; return r
@mut("term names the speaker")
def _(r, i):
    r["search_terms"][0] = f"{(i['speaker_title'] or 'elder').lower()} {i['speaker_surname'].lower()} counsel"; return r
@mut("term holds a year")
def _(r, i):
    r["search_terms"][0] = r["search_terms"][0] + " 1975"; return r
@mut("generic term")
def _(r, i):
    r["search_terms"][0] = "Gospel"; return r
@mut("called-for preview group dropped")
def _(r, i):
    if "preview" not in r: return None
    r.pop("preview"); r.pop("preview_paragraphs", None); return r
@mut("called-for kicker group dropped")
def _(r, i):
    if "kicker" not in r: return None
    for k in tm.KICKER_GROUP: r.pop(k, None)
    return r
@mut("null kicker without a reason")
def _(r, i):
    if "kicker" not in r: return None
    r.update(kicker=None, kicker_source=None, kicker_paragraphs=[]); r["skipped"].pop("kicker", None); return r
@mut("read_for_speaker type without the flag")
def _(r, i):
    r["content_type"] = "read_for_speaker"; r["read_for_speaker"] = False; return r
@mut("other without a reason")
def _(r, i):
    r["content_type"] = "other"; r.pop("content_type_reason", None); return r
@mut("kicker over 40 words")
def _(r, i):
    if not r.get("kicker"): return None
    r["kicker"] = " ".join([r["kicker"]] * 6); return r
@mut("preview over 50 words")
def _(r, i):
    if not r.get("preview"): return None
    r["preview"] = r["preview"] + " and" + " more" * 50; return r
@mut("over 10 questions")
def _(r, i):
    if not r["likely_questions"]: return None
    q = r["likely_questions"][0]; r["likely_questions"] = [dict(q, q=f"How can I do thing {k}?") for k in range(11)]; return r
@mut("over 18 terms")
def _(r, i):
    r["search_terms"] = [f"term {k}" for k in range(19)]; return r
@mut("term of 9 words")
def _(r, i):
    r["search_terms"][0] = "one two three four five six seven eight nine"; return r
@mut("over 8 topics")
def _(r, i):
    if "topics" not in r: return None
    r["topics"] = i["topic_list"][:9]; return r
@mut("unasked topics returned")
def _(r, i):
    if "topics" in r: return None
    r["topics"] = ["faith", "prayer"]; return r
@mut("preview_paragraphs over 5")
def _(r, i):
    if not r.get("preview"): return None
    r["preview_paragraphs"] = list(range(1, min(7, len(i["paragraphs"]) + 1))); return r if len(r["preview_paragraphs"]) == 6 else None
out = {}
for name, f in M.items():
    applied = caught = 0; missed = []
    for t, a, raw, inp in answers:
        r = f(copy.deepcopy(raw), inp)
        if r is None: continue
        applied += 1
        if tm.evaluate(r, inp)["errors"]: caught += 1
        else: missed.append((t, a))
    out[name] = (applied, caught, missed)
for k, (a, c, m) in out.items(): print(f"{k:45} {c}/{a} fail{'  MISSED ' + str(m) if m else ''}")
