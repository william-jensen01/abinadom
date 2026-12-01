"""Usage: proof_v1_checks.py <dir holding tm_v0.py (git show 11c796e:scripts/talk_metadata.py)> <repo>. Run v0 and v1 checks over every stored pilot answer (final/, failed/, earlier attempts, raw/5266)."""
import json, sys, importlib.util
from pathlib import Path
SP = Path(sys.argv[1]); REPO = Path(sys.argv[2])
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
v0 = load("tm_v0", SP / "tm_v0.py"); v1 = load("tm_v1", REPO / "scripts" / "talk_metadata.py")
W = Path("/srv/projects/talk-metadata-work")
ids = json.load(open("/srv/projects/talk-metadata-measured/sample/pilot50.json"))["ids"]
answers = []
for t in ids:
    inp = json.load(open(W / "inputs" / f"{t}.json"))
    for d, st in (("final", "final"), ("failed", "failed")):
        p = W / d / f"{t}.json"
        if not p.exists(): continue
        rec = json.load(open(p)); prov = rec.get("provenance") or {}
        for e in prov.get("earlier_attempts") or []:
            answers.append((t, e["attempt"], e["raw"], inp))
        if st == "final":
            answers.append((t, prov.get("attempt"), {k: v for k, v in rec.items() if k not in ("provenance", "advisories")}, inp))
        else:
            answers.append((t, rec["attempt"], rec["raw"], inp))
    if (W / "raw" / f"{t}.json").exists():
        answers.append((t, 1, json.load(open(W / "raw" / f"{t}.json")), inp))
rows = []
for t, a, raw, inp in answers:
    try:
        e0 = v0.check_result(raw, inp)
    except Exception as ex:
        e0 = [f"CRASH {type(ex).__name__}: {ex}"]
    ev = v1.evaluate(raw, inp)
    rows.append({"talk": t, "attempt": a, "v0": e0, "v1": ev["errors"], "adv": ev["advisories"], "fixes": ev["fixes"]})
print(json.dumps(rows, ensure_ascii=False))
