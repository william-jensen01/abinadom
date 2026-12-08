"""The checks a talk's answer must pass (docs/talk-metadata/GENERATION_SPEC.md §5).

Everything that decides whether an answer is kept, and what is kept of it,
lives here and nowhere else: `validate` stamps the sha256 of this file into
each record's provenance as `checks_sha256`, and `export` publishes a release
only when every final carries the hash of the file it runs with.
"""

import copy
import re
import unicodedata
from typing import Any, Dict, List

ALWAYS = ["content_type", "likely_questions", "stories", "search_terms"]
OFFICIAL = ["preview", "kicker", "topics"]

PREVIEW_KINDS = ["summary", "pull_quote", "opening_lines", "editorial_note", "missing"]
KICKER_KINDS = ["quote", "editorial_note", "missing"]
PREVIEW_GENERATED_FOR = {"missing", "editorial_note", "opening_lines", "pull_quote"}
KICKER_GENERATED_FOR = {"missing", "editorial_note"}
NO_KICKER_TYPES = {"sustaining", "prayer"}
CONTENT_TYPES = ["sermon", "sustaining", "report", "read_for_speaker", "brief_remarks", "prayer", "other"]
TEXT_PROBLEMS = ["garbled", "truncated", "multiple_speakers", "mostly_quotation"]
STORY_KINDS = ["personal", "family", "historical", "scriptural", "analogy", "other"]
TITLES = ["Elder", "President", "Sister", "Bishop", "Brother"]
GENERIC_TERMS = frozenset(["gospel", "church", "god", "jesus christ", "faith"])

REQUIRED_KEYS = [
    "talk_id", "official_preview_kind", "official_kicker_kind", "content_type",
    "read_for_speaker", "text_problems", "likely_questions", "stories",
    "search_terms", "skipped",
]
OPTIONAL_KEYS = [
    "kicker", "kicker_source", "kicker_paragraphs", "topics", "preview",
    "preview_paragraphs", "content_type_reason", "title",
]
KICKER_GROUP = ["kicker", "kicker_source", "kicker_paragraphs"]
PREVIEW_GROUP = ["preview", "preview_paragraphs"]
UNTITLED = "Untitled"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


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
    out = set()
    for m in re.finditer(r"[A-Za-z0-9’']+", s):
        before = s[: m.start()].rstrip(" \"“‘(")
        if m.group()[0].isupper() and before and before[-1] not in ".!?:":
            out |= set(content(m.group()))
    return out


def score(k: set, p: set) -> float:
    return len(k & p) / len(k) if k else 1.0


KICKER_OVERLAP_MIN = 0.85


def kicker_overlap(kicker: str, source_text: str, talk_text: str) -> float:
    kicker, source_text, talk_text = drop_cf(kicker), drop_cf(source_text), drop_cf(talk_text)
    k = set(content(kicker))
    credit = named(kicker) & set(content(talk_text))
    return score(k, set(content(source_text)) | credit)


def drop_cf(s: str) -> str:
    if s.isascii():
        return s
    return "".join(c for c in s if c < "\x80" or unicodedata.category(c) != "Cf")


def loose(s: str) -> str:
    s = drop_cf(s)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


def words(s: str) -> int:
    return len(s.split())


def surname_forms(surname: str) -> List[str]:
    parts = surname.split()
    return [" ".join(parts[i:]) for i in range(len(parts))] or [surname]


def _is_int_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, int) and not isinstance(x, bool) for x in v)


def check_shape(r: Any) -> List[str]:
    if not isinstance(r, dict):
        return ["result is not a JSON object"]
    errs = []
    for k in REQUIRED_KEYS:
        if k not in r:
            errs.append(f"missing key {k}")
    for k in r:
        if k not in REQUIRED_KEYS and k not in OPTIONAL_KEYS:
            errs.append(f"unknown key {k}")
    if errs:
        return errs
    if not isinstance(r["talk_id"], int) or isinstance(r["talk_id"], bool):
        errs.append("talk_id is not an integer")
    if r["official_preview_kind"] not in PREVIEW_KINDS:
        errs.append(f"official_preview_kind {r['official_preview_kind']!r} not one of {PREVIEW_KINDS}")
    if r["official_kicker_kind"] not in KICKER_KINDS:
        errs.append(f"official_kicker_kind {r['official_kicker_kind']!r} not one of {KICKER_KINDS}")
    if r["content_type"] not in CONTENT_TYPES:
        errs.append(f"content_type {r['content_type']!r} not one of {CONTENT_TYPES}")
    if not isinstance(r["read_for_speaker"], bool):
        errs.append("read_for_speaker is not a boolean")
    tp = r["text_problems"]
    if not isinstance(tp, list) or any(x not in TEXT_PROBLEMS for x in tp) or len(set(tp)) != len(tp):
        errs.append(f"text_problems must be distinct values from {TEXT_PROBLEMS}")
    lq = r["likely_questions"]
    if not isinstance(lq, list) or not all(
        isinstance(q, dict) and set(q) == {"q", "evidence"} and isinstance(q["q"], str)
        and isinstance(q["evidence"], int) and not isinstance(q["evidence"], bool) for q in lq
    ):
        errs.append("likely_questions must be a list of {q: string, evidence: integer}")
    st = r["stories"]
    if not isinstance(st, list) or not all(
        isinstance(s, dict) and set(s) == {"label", "kind", "paragraph", "quote"}
        and isinstance(s["label"], str) and isinstance(s["quote"], str)
        and isinstance(s["paragraph"], int) and not isinstance(s["paragraph"], bool)
        and s["kind"] in STORY_KINDS for s in st
    ):
        errs.append(f"stories must be a list of {{label, kind in {STORY_KINDS}, paragraph, quote}}")
    if not isinstance(r["search_terms"], list) or not all(isinstance(t, str) for t in r["search_terms"]):
        errs.append("search_terms must be a list of strings")
    sk = r["skipped"]
    if not isinstance(sk, dict) or not all(isinstance(v, str) and v.strip() for v in sk.values()):
        errs.append("skipped must map field names to one-line reasons")
    for k, ok in (
        ("title", lambda v: v is None or isinstance(v, str)),
        ("kicker", lambda v: v is None or isinstance(v, str)),
        ("kicker_source", lambda v: v is None or isinstance(v, str)),
        ("kicker_paragraphs", _is_int_list),
        ("topics", lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v)),
        ("preview", lambda v: v is None or isinstance(v, str)),
        ("preview_paragraphs", _is_int_list),
        ("content_type_reason", lambda v: v is None or isinstance(v, str)),
    ):
        if k in r and not ok(r[k]):
            errs.append(f"{k} has the wrong type")
    return errs


LIMITS = {
    "kicker_words": ((12, 28), (8, 40)),
    "preview_words": ((15, 35), (1, 50)),
    "preview_paragraphs": ((1, 3), (1, 5)),
    "likely_questions": ((5, 8), (1, 10)),
    "search_terms": ((5, 15), (3, 18)),
    "term_words": ((1, 5), (1, 8)),
    "topics": ((2, 6), (1, 8)),
}
TITLE_WORDS = (2, 10)
QUOTE_MARKS = "\"'“”‘’«»"
SKIPPABLE = ALWAYS + OFFICIAL + ["read_for_speaker", "text_problems", "title"]


def _in_range(name: str, n: int, what: str, errs: List[str], notes: List[str]) -> None:
    (alo, ahi), (flo, fhi) = LIMITS[name]
    if not flo <= n <= fhi:
        errs.append(f"{what} {n}; it must be {flo}–{fhi} ({alo}–{ahi} asked)")
    elif not alo <= n <= ahi:
        notes.append(f"{what} {n} ({alo}–{ahi} asked)")


def normalize(r: Dict[str, Any], inp: Dict[str, Any]) -> tuple:
    r = copy.deepcopy(r)
    fixes: List[str] = []
    if "preview" in r and r["preview"] is None and "preview_paragraphs" not in r:
        r["preview_paragraphs"] = []
        fixes.append("preview is null: preview_paragraphs taken as []")
    if "kicker" in r and r["kicker"] is None and ("kicker_source" not in r or "kicker_paragraphs" not in r):
        r.setdefault("kicker_source", None)
        r.setdefault("kicker_paragraphs", [])
        fixes.append("kicker is null: kicker_source taken as null and kicker_paragraphs as []")
    if isinstance(r.get("topics"), list):
        by_case = {t.lower(): t for t in inp.get("topic_list") or []}
        out: List[str] = []
        for t in r["topics"]:
            fixed = by_case.get(t.lower(), t) if isinstance(t, str) else t
            if fixed != t:
                fixes.append(f"topic {t!r} spelled as the list has it: {fixed!r}")
            if fixed in out:
                fixes.append(f"duplicate topic {fixed!r} dropped")
            else:
                out.append(fixed)
        r["topics"] = out
    terms: List[str] = []
    for t in r["search_terms"]:
        low = t.strip().lower()
        if low != t and low:
            fixes.append(f"search term {t!r} lowercased: {low!r}")
        if low in terms:
            fixes.append(f"duplicate search term {low!r} dropped")
        else:
            terms.append(low)
    r["search_terms"] = terms
    qs, seen = [], set()
    for q in r["likely_questions"]:
        text = q["q"].strip()
        if not text.rstrip(".!;:,? "):
            qs.append(q)
            continue
        if not text.endswith("?"):
            text = text.rstrip(".!;:, ") + "?"
            fixes.append(f"question {q['q']!r} given its '?'")
        key = norm(text)
        if key in seen:
            fixes.append(f"duplicate question {text!r} dropped")
            continue
        seen.add(key)
        qs.append(dict(q, q=text))
    r["likely_questions"] = qs
    stories, labels = [], set()
    for st in r["stories"]:
        if st["label"] in labels:
            fixes.append(f"story with a duplicate label {st['label']!r} dropped (P{st['paragraph']})")
            continue
        labels.add(st["label"])
        stories.append(st)
    r["stories"] = stories
    return r, fixes


GROUPS = {"preview": PREVIEW_GROUP, "kicker": KICKER_GROUP, "topics": ["topics"], "title": ["title"]}


def kept_fields(r: Dict[str, Any], inp: Dict[str, Any]) -> Dict[str, bool]:
    generate = set(inp["generate"])
    return {
        "preview": r.get("official_preview_kind") in PREVIEW_GENERATED_FOR,
        "kicker": r.get("official_kicker_kind") in KICKER_GENERATED_FOR,
        "topics": "topics" in generate,
        "title": "title" in generate,
    }


def _discard_reason(field: str, r: Dict[str, Any]) -> str:
    if field == "preview":
        return f"official preview labelled {r['official_preview_kind']!r}: the Church's preview stands"
    if field == "kicker":
        return f"official kicker labelled {r['official_kicker_kind']!r}: the Church's kicker stands"
    if field == "topics":
        return "topics isn't in generate: the talk has official topics"
    return f"title isn't in generate: the talk's title isn't {UNTITLED!r}"


def evaluate(raw: Any, inp: Dict[str, Any]) -> Dict[str, Any]:
    errs = check_shape(raw)
    if errs:
        return {"result": raw, "errors": errs, "advisories": [], "fixes": [], "discarded": {}}
    r = copy.deepcopy(raw)
    need = kept_fields(r, inp)
    discarded: Dict[str, Dict[str, Any]] = {}
    dfixes: List[str] = []
    for field, keys in GROUPS.items():
        present = [k for k in keys if k in r]
        if not need[field] and present:
            why = _discard_reason(field, r)
            discarded[field] = {"value": {k: r.pop(k) for k in present}, "reason": why}
            dfixes.append(f"{field} discarded ({why})")
    r, fixes = normalize(r, inp)
    fixes = dfixes + fixes
    notes: List[str] = []
    tid = inp["talk_id"]
    paras = {p["p"]: p["text"] for p in inp["paragraphs"]}
    talk_text = " ".join(paras[n] for n in sorted(paras))
    official = inp["official"]
    skipped = r["skipped"]

    def para_ok(n: int) -> bool:
        return n in paras

    if r["talk_id"] != tid:
        errs.append(f"talk_id {r['talk_id']} is not {tid}")
    for k in skipped:
        if k not in SKIPPABLE:
            errs.append(f"skipped names an unknown field {k!r}")

    for field, kind in (("preview", r["official_preview_kind"]), ("kicker", r["official_kicker_kind"])):
        if not official.get(field) and kind != "missing":
            errs.append(f"official {field} is missing, so official_{field}_kind must be 'missing', not {kind!r}")
        if official.get(field) and kind == "missing":
            errs.append(f"official {field} is present, so official_{field}_kind can't be 'missing'")

    for field, keys in GROUPS.items():
        present = [k for k in keys if k in r]
        if need[field] and len(present) != len(keys):
            errs.append(f"{field} must be returned (fields {keys}; null with a reason in skipped counts); "
                        f"missing {sorted(set(keys) - set(present))}")

    ct = r["content_type"]
    if need["kicker"] and ct in NO_KICKER_TYPES and all(k in r for k in KICKER_GROUP):
        why = f"content_type {ct!r}: a sustaining or a prayer has no kicker"
        if (r["kicker"], r["kicker_source"], r["kicker_paragraphs"]) != (None, None, []):
            discarded["kicker"] = {"value": {k: r[k] for k in KICKER_GROUP}, "reason": why}
            fixes.append(f"kicker discarded ({why})")
            r.update(kicker=None, kicker_source=None, kicker_paragraphs=[])
        if not str(skipped.get("kicker") or "").strip():
            skipped["kicker"] = why
            fixes.append(f"kicker is null: validate gave skipped the reason ({why})")

    if ct == "other" and not (r.get("content_type_reason") or "").strip():
        errs.append("content_type 'other' needs a one-line content_type_reason")
    if ct == "read_for_speaker" and not r["read_for_speaker"]:
        errs.append("content_type read_for_speaker needs read_for_speaker: true")

    if need["kicker"] and "kicker" in r:
        k, src, kp = r["kicker"], r.get("kicker_source"), r.get("kicker_paragraphs") or []
        if k is None:
            if src is not None or kp:
                errs.append("kicker is null, so kicker_source must be null and kicker_paragraphs []")
            if "kicker" not in skipped:
                errs.append("kicker is null but skipped has no reason for it")
        else:
            if not src:
                errs.append("kicker needs kicker_source")
            if not (len(kp) == 1 or (len(kp) == 2 and kp[1] == kp[0] + 1)):
                errs.append(f"kicker_paragraphs must be one paragraph or two consecutive ones, got {kp}")
            elif not all(para_ok(n) for n in kp):
                errs.append(f"kicker_paragraphs {kp} don't all exist (talk has P1–P{len(paras)})")
            elif src:
                source_text = " ".join(paras[n] for n in kp)
                words_only = src.rstrip().rstrip(".,;:!?").rstrip()
                if not words_only or loose(words_only) not in loose(source_text):
                    errs.append(f"kicker_source is not an exact copy of text in P{'+P'.join(map(str, kp))}")
                ov = kicker_overlap(k, source_text, talk_text)
                if ov < KICKER_OVERLAP_MIN:
                    missing_words = sorted(set(content(k)) - set(content(source_text)))
                    errs.append(f"kicker word overlap {ov:.2f} < {KICKER_OVERLAP_MIN} with its source "
                                f"paragraph(s); words not from the source: {missing_words}")
            _in_range("kicker_words", words(k), "kicker words:", errs, notes)
            if "…" in k or "..." in k or "[" in k:
                errs.append("kicker contains an ellipsis or a bracket")

    if need["topics"] and "topics" in r:
        topics = r["topics"]
        allowed = set(inp.get("topic_list") or [])
        bad = [t for t in topics if t not in allowed]
        if bad:
            errs.append(f"topics not on the list (copy names from topic_list): {bad}")
        if topics:
            _in_range("topics", len(topics), "topics:", errs, notes)
        elif "topics" not in skipped:
            errs.append("topics is [] but skipped has no reason for it")

    if need["preview"] and "preview" in r:
        pv, pp = r["preview"], r.get("preview_paragraphs") or []
        if pv is None:
            if pp:
                errs.append("preview is null, so preview_paragraphs must be []")
            if "preview" not in skipped:
                errs.append("preview is null but skipped has no reason for it")
        else:
            _in_range("preview_words", words(pv), "preview words:", errs, notes)
            if "\n" in pv or "\r" in pv:
                errs.append("preview contains a line break")
            surname = inp["speaker_surname"]
            titles = [inp["speaker_title"]] if inp.get("speaker_title") else TITLES
            starts = [f"{t} {sn} " for t in titles for sn in surname_forms(surname)]
            if not inp.get("speaker_title") and inp.get("speaker_name"):
                starts.append(f"{inp['speaker_name']} ")
            if not any(pv.startswith(x) for x in starts):
                want = f"{inp['speaker_title']} {surname}" if inp.get("speaker_title") else \
                    f"one of {TITLES} then {surname!r}, or the full name {inp.get('speaker_name')!r}"
                errs.append(f"preview must start with {want}")
            if not pp:
                errs.append("preview_paragraphs must list 1–3 paragraphs, got none")
            else:
                _in_range("preview_paragraphs", len(pp), "preview_paragraphs count:", errs, notes)
            bad = [n for n in pp if not para_ok(n)]
            if bad:
                errs.append(f"preview_paragraphs {bad} don't exist (talk has P1–P{len(paras)})")

    if need["title"] and "title" in r:
        t = r["title"]
        if t is None:
            if "title" not in skipped:
                errs.append("title is null but skipped has no reason for it")
        else:
            lo, hi = TITLE_WORDS
            if not lo <= words(t) <= hi:
                errs.append(f"title has {words(t)} words; it must have {lo}–{hi}")
            if t.strip().lower() == UNTITLED.lower():
                errs.append("title can't be 'Untitled'")
            if t.strip() and t.strip()[:1] in QUOTE_MARKS and t.strip()[-1:] in QUOTE_MARKS:
                errs.append("title is wrapped in quotation marks")
            if "\n" in t or "\r" in t:
                errs.append("title contains a line break")

    lq = r["likely_questions"]
    if lq:
        _in_range("likely_questions", len(lq), "likely_questions:", errs, notes)
    elif "likely_questions" not in skipped:
        errs.append("likely_questions is [] but skipped has no reason for it")
    for q in lq:
        if not q["q"].rstrip(".!;:,? "):
            errs.append("a question is empty")
        if not para_ok(q["evidence"]):
            errs.append(f"question evidence P{q['evidence']} doesn't exist")

    for st in r["stories"]:
        if not para_ok(st["paragraph"]):
            errs.append(f"story {st['label']!r} paragraph P{st['paragraph']} doesn't exist")
        elif loose(st["quote"]) not in loose(paras[st["paragraph"]]):
            errs.append(f"story {st['label']!r} quote is not copied exactly from P{st['paragraph']}")
        if not 3 <= words(st["label"]) <= 8:
            notes.append(f"story label {st['label']!r} has {words(st['label'])} words (3–8 asked)")
        if not 5 <= words(st["quote"]) <= 20:
            notes.append(f"story {st['label']!r} quote has {words(st['quote'])} words (5–20 asked)")

    terms = r["search_terms"]
    if terms:
        _in_range("search_terms", len(terms), "search_terms:", errs, notes)
    elif "search_terms" not in skipped:
        errs.append("search_terms is [] but skipped has no reason for it")
    for t in terms:
        (alo, ahi), (flo, fhi) = LIMITS["term_words"]
        if words(t) > fhi:
            errs.append(f"search term has {words(t)} words; at most {fhi} ({ahi} asked): {t!r}")
        elif words(t) > ahi:
            notes.append(f"search term has {words(t)} words ({ahi} asked): {t!r}")
        if not t:
            errs.append("search term is empty")
        if t in GENERIC_TERMS:
            errs.append(f"search term is on the generic stop list: {t!r}")
        if names_speaker(t, inp, talk_text):
            errs.append(f"search term names the speaker: {t!r}")
        if YEAR.search(t):
            errs.append(f"search term holds a date: {t!r}")
    return {"result": r, "errors": errs, "advisories": notes, "fixes": fixes, "discarded": discarded}


def check_result(r: Dict[str, Any], inp: Dict[str, Any]) -> List[str]:
    return evaluate(r, inp)["errors"]


YEAR = re.compile(r"\b(18|19|20)\d\d\b")


def names_speaker(term: str, inp: Dict[str, Any], talk_text: str) -> bool:
    term, talk_text = drop_cf(term), drop_cf(talk_text)
    t = f" {norm(term)} "
    sur = norm(inp.get("speaker_surname") or "")
    if not sur or f" {sur} " not in t:
        return False
    given_list = [w for w in norm(inp.get("speaker_name") or "").split() if w not in sur.split()]
    given = set(given_list)
    own_at = max((i for i, w in enumerate(given_list) if len(w) > 1), default=len(given_list))
    own = set(given_list[own_at:])
    titles = {x.lower() for x in TITLES} | ({inp["speaker_title"].lower()} if inp.get("speaker_title") else set())

    def namesake(m: "re.Match[str]") -> str:
        w = m[1]
        if len(w) > 1 and w not in own and w not in titles and re.search(
                rf"(?<![A-Za-z]){re.escape(w)}\s+{re.escape(inp['speaker_surname'])}(?![A-Za-z])", talk_text, re.I):
            return " "
        return m[0]

    t = re.sub(rf" (\S+) {re.escape(sur)}(?= )", namesake, t)
    if f" {sur} " not in t:
        return False
    if any(f" {w} " in t for w in given | titles if len(w) > 1):
        return True
    return any(re.search(rf"(?<![^\W\d_]){w}\.\s*{re.escape(inp['speaker_surname'])}(?![^\W\d_])", term, re.I)
               for w in own if len(w) == 1)
