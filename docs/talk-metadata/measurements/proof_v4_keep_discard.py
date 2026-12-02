"""Usage: proof_v4_keep_discard.py <dir holding tm_v3.py> <repo> [--json OUT]

prompt_version 4 (William, 2026-12-02: one fixed shape, code decides what to keep), proven read-only on every
stored v1, v2 and v3 pilot answer before locking (spec §6, "Gates under prompt_version 4").

tm_v3.py is the v3 validate: `git show 0fd50b6:scripts/talk_metadata.py > <dir>/tm_v3.py`.

Part 1, every stored answer through the v3 and the v4 validate, each against its own input:
  final records (the answer as v3's validate kept it), `provenance.earlier_attempts`, and failed/ records.
  Expected: every v3 pass passes under v4 with identical kept fields (only discard and fix records added),
  except a sustaining or prayer kicker (the v3 rule, now enforced in code); 2009 r2 a2 (unasked title: null)
  passes; the 4 preview-missing answers still fail; and the per-talk `returns` schema rejects all of those.
  The schema column mirrors the workflow's rule in Python: every key of REQUIRED_KEYS and both groups, plus
  `topics`/`title` exactly when `generate` lists them; `content_type_reason` optional; nothing else.

Part 2, mutation proof (as mutate_v1_checks.py): each hard content check's defect, injected into every answer
whose field v4 keeps, must fail; the same defects in a field v4 discards must not fail the talk, and must
leave the kept fields as they were.
"""
import copy
import importlib.util
import json
import sys
from pathlib import Path

SP, REPO = Path(sys.argv[1]), Path(sys.argv[2])
OUT = Path(sys.argv[sys.argv.index("--json") + 1]) if "--json" in sys.argv else None


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


v3 = load("tm_v3", SP / "tm_v3.py")
v4 = load("tm_v4", REPO / "scripts" / "talk_metadata.py")
assert (v3.PROMPT_VERSION, v4.PROMPT_VERSION) == (3, 4)

H = Path("/srv/projects/talk-metadata-history")
WORK_INPUTS = Path("/srv/projects/talk-metadata-work/inputs")
CONTROL_INPUTS = Path("/srv/projects/talk-metadata-control/inputs")
SOURCES = [  # (label, folder, inputs)
    ("v1", H / "pv1", WORK_INPUTS),
    ("v1 control", H / "pv1-control", CONTROL_INPUTS),
    ("v2", H / "pv2", WORK_INPUTS),
    ("v3 r1", H / "pv3-run1", WORK_INPUTS),
    ("v3 r2", H / "pv3-run2", WORK_INPUTS),
]
EXTRAS = ("provenance", "advisories", "fixes")  # what v1–v3 added to a final record


def sha(p):
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()


answers = []  # (source, talk, attempt, stored verdict, answer, input)
for label, folder, inputs in SOURCES:
    for d in ("final", "failed"):
        for p in sorted((folder / d).glob("*.json"), key=lambda p: int(p.stem)) if (folder / d).is_dir() else []:
            t = int(p.stem)
            rec = json.loads(p.read_text())
            prov = rec.get("provenance") or {}
            ip = inputs / f"{t}.json"
            assert prov.get("input_sha256") == sha(ip), (label, t, "answer made from another input")
            inp = json.loads(ip.read_text())
            for e in prov.get("earlier_attempts") or []:
                answers.append((label, t, e["attempt"], "fail", e["raw"], inp))
            if d == "final":
                answers.append((label, t, prov.get("attempt"), "pass", {k: v for k, v in rec.items() if k not in EXTRAS}, inp))
            else:
                answers.append((label, t, rec["attempt"], "fail", rec["raw"], inp))


def schema_fits(r, inp):
    """The workflow's per-talk `returns` rule (talkResult in talk-meta.ts), keys only; T3's submit tool checks it
    as a closed JSON Schema, so a missing required key or a key it doesn't list is rejected in the session."""
    if not isinstance(r, dict):
        return False, ["not an object"]
    gen = set(inp["generate"])
    required = set(v4.REQUIRED_KEYS) | set(v4.KICKER_GROUP) | set(v4.PREVIEW_GROUP)
    required |= {k for k in ("topics", "title") if k in gen}
    allowed = required | {"content_type_reason"}
    why = [f"missing {k}" for k in sorted(required - set(r))] + [f"not listed: {k}" for k in sorted(set(r) - allowed)]
    return not why, why


rows = []
for src, t, a, stored, raw, inp in answers:
    e3 = v3.evaluate(raw, inp)
    e4 = v4.evaluate(raw, inp)
    fits, why = schema_fits(raw, inp)
    same_kept = None
    if not e3["errors"] and not e4["errors"]:
        same_kept = e3["result"] == e4["result"]
    kept_diff = sorted(k for k in set(e3["result"]) | set(e4["result"])
                       if e3["result"].get(k, "<absent>") != e4["result"].get(k, "<absent>")) if same_kept is False else []
    rows.append({
        "source": src, "talk": t, "attempt": a, "stored": stored,
        "v3": "pass" if not e3["errors"] else "fail", "v4": "pass" if not e4["errors"] else "fail",
        "v3_errors": e3["errors"], "v4_errors": e4["errors"],
        "same_kept": same_kept, "kept_diff": kept_diff,
        "discarded": {f: d["reason"] for f, d in e4.get("discarded", {}).items()},
        "discarded_nonnull": sorted(f for f, d in e4.get("discarded", {}).items()
                                    if any(v not in (None, []) for v in d["value"].values())),
        "new_fixes": [f for f in e4["fixes"] if f not in e3["fixes"]],
        "schema_fits": fits, "schema_why": why, "content_type": raw.get("content_type") if isinstance(raw, dict) else None,
    })

# ---------------------------------------------------------------------------------------------------------
print(f"Part 1: {len(rows)} stored answers")
for src in [s[0] for s in SOURCES]:
    rs = [r for r in rows if r["source"] == src]
    print(f"  {src:10} answers {len(rs):3}  v3 pass {sum(r['v3'] == 'pass' for r in rs):3}  v4 pass {sum(r['v4'] == 'pass' for r in rs):3}"
          f"  kept identical {sum(r['same_kept'] is True for r in rs):3}  kept changed {sum(r['same_kept'] is False for r in rs)}"
          f"  schema fits {sum(r['schema_fits'] for r in rs):3}")
assert all(r["v3"] == r["stored"] for r in rows), [(r["source"], r["talk"], r["attempt"]) for r in rows if r["v3"] != r["stored"]]
print("  v3 re-run agrees with every stored verdict")
print("\n  Verdict changes and kept-field changes:")
print("  | Source, talk, try | v3 | v4 | Schema | Why |")
for r in rows:
    if r["v3"] != r["v4"] or r["same_kept"] is False or r["stored"] == "fail":
        why = "; ".join(r["v4_errors"] or [f"{k} discarded: {v}" for k, v in r["discarded"].items()])
        print(f"  | {r['source']} {r['talk']} a{r['attempt']} | {r['v3']} | {r['v4']} | "
              f"{'fits' if r['schema_fits'] else 'rejected: ' + ', '.join(r['schema_why'])} | "
              f"{('kept changed: ' + ', '.join(r['kept_diff']) + '; ') if r['kept_diff'] else ''}{why[:200]} |")
assert not [r for r in rows if r["v3"] == "pass" and r["v4"] == "fail"], "a v3 pass fails under v4"
# The only kept-field change allowed: a sustaining or prayer kicker, discarded (and its reason in skipped).
odd = [r for r in rows if r["same_kept"] is False
       and not (r["content_type"] in v4.NO_KICKER_TYPES and set(r["kept_diff"]) <= {"kicker", "kicker_paragraphs", "kicker_source", "skipped"})]
assert not odd, odd
print("\n  Discards on answers that pass under v4, by field (non-null in brackets):")
from collections import Counter
c, nn = Counter(), Counter()
for r in rows:
    if r["v4"] == "pass":
        for f, why in r["discarded"].items():
            c[(f, why)] += 1
            nn[(f, why)] += f in r["discarded_nonnull"]
for (f, why), n in sorted(c.items()):
    print(f"    {n:3} ({nn[(f, why)]}) {f}: {why}")
print(f"\n  Schema: {sum(r['schema_fits'] for r in rows)} of {len(rows)} stored answers fit the v4 per-talk schema "
      "(pre-v4 answers leave out the groups the labels didn't call for, which v4 asks of every talk)")
for r in rows:
    if r["stored"] == "fail":
        print(f"    {r['source']} {r['talk']} a{r['attempt']}: {'fits' if r['schema_fits'] else 'REJECTED (' + ', '.join(r['schema_why']) + ')'}")

# ---------------------------------------------------------------------------------------------------------
# Part 2: mutations


def swap_word(s):
    w = s.split()
    i = len(w) // 2
    w[i] = w[i] + "x"
    return " ".join(w)


def keeps(r, inp, field):
    k = v4.kept_fields(r, inp)[field]
    if field == "kicker" and r.get("content_type") in v4.NO_KICKER_TYPES:
        return False
    return k


HARD = {}  # name -> (applies(r, inp), mutate(r, inp)); the defect is in a kept field, so it must fail


def hard(name, applies):
    def deco(f):
        HARD[name] = (applies, f)
        return f
    return deco


def kept_kicker(r, i): return keeps(r, i, "kicker") and bool(r.get("kicker"))
def kept_preview(r, i): return keeps(r, i, "preview") and bool(r.get("preview"))
def kept_topics(r, i): return keeps(r, i, "topics") and bool(r.get("topics"))
def has_stories(r, i): return bool(r["stories"])
def has_questions(r, i): return bool(r["likely_questions"])
def always(r, i): return True


@hard("story quote word changed", has_stories)
def _(r, i): r["stories"][0]["quote"] = swap_word(r["stories"][0]["quote"])
@hard("story paragraph missing", has_stories)
def _(r, i): r["stories"][0]["paragraph"] = 999
@hard("kicker_source word changed", kept_kicker)
def _(r, i): r["kicker_source"] = swap_word(r["kicker_source"])
@hard("kicker overlap < 85% (3 new words)", kept_kicker)
def _(r, i): r["kicker"] = r["kicker"].rstrip(".") + " zebra quantum marmalade."
@hard("kicker > 40 words", kept_kicker)
def _(r, i): r["kicker"] = " ".join([r["kicker"]] * 6)
@hard("topic not on the list", kept_topics)
def _(r, i): r["topics"][0] = "Zebras"
@hard("> 8 topics", lambda r, i: keeps(r, i, "topics") and "topics" in r)
def _(r, i): r["topics"] = i["topic_list"][:9]
@hard("question evidence missing", has_questions)
def _(r, i): r["likely_questions"][0]["evidence"] = 999
@hard("> 10 questions", has_questions)
def _(r, i): r["likely_questions"] = [dict(r["likely_questions"][0], q=f"How can I do thing {k}?") for k in range(11)]
@hard("preview paragraph missing", kept_preview)
def _(r, i): r["preview_paragraphs"] = [999]
@hard("preview wrong surname", kept_preview)
def _(r, i):
    w = r["preview"].split(" ", 2)
    r["preview"] = f"{w[0]} Smithson {w[2]}"
@hard("preview > 50 words", kept_preview)
def _(r, i): r["preview"] = r["preview"] + " and" + " more" * 50
@hard("preview > 5 paragraphs", lambda r, i: kept_preview(r, i) and len(i["paragraphs"]) >= 6)
def _(r, i): r["preview_paragraphs"] = list(range(1, 7))
@hard("official label contradicts official_missing", always)
def _(r, i): r["official_preview_kind"] = "missing" if r["official_preview_kind"] != "missing" else "pull_quote"
@hard("term names the speaker", always)
def _(r, i): r["search_terms"][0] = f"{(i['speaker_title'] or 'elder').lower()} {i['speaker_surname'].lower()} counsel"
@hard("term holds a year", always)
def _(r, i): r["search_terms"][0] = r["search_terms"][0] + " 1975"
@hard("generic term ('Gospel')", always)
def _(r, i): r["search_terms"][0] = "Gospel"
@hard("term of 9 words", always)
def _(r, i): r["search_terms"][0] = "one two three four five six seven eight nine"
@hard("> 18 terms", always)
def _(r, i): r["search_terms"] = [f"term {k}" for k in range(19)]
@hard("kept preview group dropped", lambda r, i: keeps(r, i, "preview") and "preview" in r)
def _(r, i):
    r.pop("preview")
    r.pop("preview_paragraphs", None)
@hard("kept kicker group dropped", lambda r, i: v4.kept_fields(r, i)["kicker"] and "kicker" in r)
def _(r, i):
    for k in v4.KICKER_GROUP:
        r.pop(k, None)
@hard("null kept kicker without a reason (not sustaining/prayer)", lambda r, i: keeps(r, i, "kicker") and "kicker" in r)
def _(r, i):
    r.update(kicker=None, kicker_source=None, kicker_paragraphs=[])
    r["skipped"].pop("kicker", None)
@hard("null kept preview without a reason", lambda r, i: keeps(r, i, "preview") and "preview" in r)
def _(r, i):
    r.update(preview=None, preview_paragraphs=[])
    r["skipped"].pop("preview", None)
@hard("read_for_speaker type without the flag", always)
def _(r, i):
    r["content_type"] = "read_for_speaker"
    r["read_for_speaker"] = False
@hard("other without a reason", always)
def _(r, i):
    r["content_type"] = "other"
    r.pop("content_type_reason", None)
@hard("bad generated title (1 word) on an Untitled talk", lambda r, i: "title" in i["generate"] and "title" in r)
def _(r, i): r["title"] = "Prayer"


SOFT = {}  # name -> (applies, mutate): a defect in a field v4 discards; must pass, kept fields unchanged


def soft(name, applies):
    def deco(f):
        SOFT[name] = (applies, f)
        return f
    return deco


BAD_KICKER = {"kicker": "Zebra quantum … [marmalade]", "kicker_source": "words that are in no paragraph", "kicker_paragraphs": [998, 999]}
BAD_PREVIEW = {"preview": "Mr. Nobody " + "rambles " * 60, "preview_paragraphs": [999, 1, 2, 3, 4, 5, 6]}


@soft("bad preview where the official is a summary",
      lambda r, i: r["official_preview_kind"] == "summary")
def _(r, i): r.update(BAD_PREVIEW)
@soft("bad kicker where the official is a quote", lambda r, i: r["official_kicker_kind"] == "quote")
def _(r, i): r.update(BAD_KICKER)
@soft("bad kicker on a sustaining or prayer (label keeps a kicker)",
      lambda r, i: r["content_type"] in v4.NO_KICKER_TYPES and v4.kept_fields(r, i)["kicker"])
def _(r, i): r.update(BAD_KICKER)
@soft("bad kicker after relabelling content_type sustaining", lambda r, i: v4.kept_fields(r, i)["kicker"])
def _(r, i):
    r["content_type"] = "sustaining"
    r.update(BAD_KICKER)
@soft("unasked title (null, or 40 words)", lambda r, i: "title" not in i["generate"])
def _(r, i): r["title"] = None if i["talk_id"] % 2 else "word " * 40
@soft("unasked topics, off the list, > 8", lambda r, i: "topics" not in i["generate"])
def _(r, i): r["topics"] = ["Zebras"] * 9
@soft("null kicker without a reason on a sustaining or prayer",
      lambda r, i: r["content_type"] in v4.NO_KICKER_TYPES and v4.kept_fields(r, i)["kicker"])
def _(r, i):
    r.update(kicker=None, kicker_source=None, kicker_paragraphs=[])
    r["skipped"].pop("kicker", None)


passing = [(src, t, a, raw, inp) for (src, t, a, stored, raw, inp) in answers if not v4.evaluate(raw, inp)["errors"]]
print(f"\nPart 2: mutations on the {len(passing)} answers that pass under v4")
mut = {"hard": {}, "soft": {}}
total = caught = 0
for name, (applies, f) in HARD.items():
    n = c_ = 0
    missed = []
    for src, t, a, raw, inp in passing:
        r = copy.deepcopy(raw)
        if not applies(r, inp):
            continue
        f(r, inp)
        n += 1
        if v4.evaluate(r, inp)["errors"]:
            c_ += 1
        else:
            missed.append(f"{src} {t} a{a}")
    mut["hard"][name] = {"answers": n, "failed": c_, "missed": missed}
    total += n
    caught += c_
    print(f"  hard {name:58} {c_:3}/{n:3} fail{'  MISSED ' + str(missed) if missed else ''}")
print(f"  hard total: {caught}/{total} fail")
s_total = s_ok = 0
for name, (applies, f) in SOFT.items():
    n = ok = 0
    bad = []
    for src, t, a, raw, inp in passing:
        r = copy.deepcopy(raw)
        if not applies(r, inp):
            continue
        clean = v4.evaluate(raw, inp)["result"]
        f(r, inp)
        n += 1
        ev = v4.evaluate(r, inp)
        same = ev["result"] == clean
        if name.startswith("bad kicker after relabelling"):
            same = {k: v for k, v in ev["result"].items() if k not in v4.KICKER_GROUP + ["content_type", "skipped"]} == \
                {k: v for k, v in clean.items() if k not in v4.KICKER_GROUP + ["content_type", "skipped"]} and ev["result"]["kicker"] is None
        if name.startswith("null kicker without a reason"):
            same = {k: v for k, v in ev["result"].items() if k != "skipped"} == {k: v for k, v in clean.items() if k != "skipped"}
        if not ev["errors"] and same:
            ok += 1
        else:
            bad.append((f"{src} {t} a{a}", ev["errors"][:2]))
    mut["soft"][name] = {"answers": n, "passed_kept_unchanged": ok, "bad": bad}
    s_total += n
    s_ok += ok
    print(f"  soft {name:58} {ok:3}/{n:3} pass, kept fields unchanged{'  BAD ' + str(bad[:3]) if bad else ''}")
print(f"  soft total: {s_ok}/{s_total}")
assert caught == total and s_ok == s_total
if OUT:
    OUT.write_text(json.dumps({"rows": rows, "mutations": mut}, ensure_ascii=False, indent=1))
print("\nOK")
