#!/usr/bin/env python3
"""Talk metadata generation driver (docs/talk-metadata/GENERATION_SPEC.md §3–§5).

Haiku agents, started by the T3 workflow `~/.t3/workflows/talk-meta.ts`, fill in
talk metadata that is missing. This script is the file side of that loop. It
never writes a database and never talks to an agent.

Commands (the work folder is --work, default /srv/projects/talk-metadata-work):

  prepare --ids 1158 2459 ...   read the dbs with the pipeline's extractors and
                                write inputs/<id>.json, the prompt copy and
                                manifest.json. Run by hand, from the shell. In a
                                git worktree point SCI_DB_DIR at the real dbs.
  next [--ids ...]              print the pending talk ids (JSON list); an
                                empty --ids means none, not all
  claim --run R <ids>           validate any raw/ left waiting, then write
                                claims/<id> for talks this run may start; gives
                                each one's attempt (2 after one failure, with the
                                errors and the previous answer) and the input's
                                `generate` (the workflow's per-talk schema)
  release --run R [--run R2 ...] <ids> [--count-failure ids --reason R --attempt N] [--with-raw]
                                drop this run's claims on talks with no raw/
                                (with --with-raw, on these talks regardless);
                                count outright agent failures (parked at 2)
  validate <ids>                move raw/<id>.json to final/ (with provenance)
                                or failed/ (with the reasons); prints a JSON list.
                                a group the labels or `generate` don't call for
                                is discarded (final/ `discarded`), not failed
  report [--ids ...]            progress counts, failures by reason, agent
                                failures (runs/*.json), time, agents in flight,
                                usage and each session's tools (T3's provider
                                logs), stories sharing a paragraph
  hash [--skip-written <ids>] [--without-outputs]
                                one sha256 over every file in the work folder;
                                --without-outputs leaves out the folders the
                                workflow writes (raw, final, failed, claims,
                                runs, agent_failures)
  labels                        measure the official preview/kicker kinds of
                                every GC talk (§1) into <measured>/labels.json
                                (--measured, default /srv/projects/talk-metadata-measured,
                                must be outside the work folder: the agents run
                                in the work folder with full access)
  testwork --out DIR            a throwaway work folder for the fake-agent
                                workflow tests (talk-meta-test)
  version                       the api the workflow checks before it starts
                                (and whether surname_words.json is there)
  usage-reset [--provider-logs DIR]
                                when the usage block ends: the latest resetsAt
                                of a window the newest rate_limit_info in T3's
                                provider logs shows at or over its limit
  revalidate <ids>              validate a failed/ record's stored answer again
                                under today's checks (keeps its provenance)
  restore-earlier <ids>         put back a final's earlier answer that failed only
                                the speaker check and passes today, when it differs
                                from the final only in search_terms (keeps the
                                replaced final under provenance `superseded`)

labels and prepare read the dbs (set SCI_DB_DIR in a worktree); the
other commands touch only the work folder.

Every write goes to a temp file that is then renamed into place, and running
any command again is harmless.
"""

import argparse
import copy
import hashlib
import html
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

REPO = Path(__file__).resolve().parent.parent
DEFAULT_WORK = Path("/srv/projects/talk-metadata-work")

# Production v1. Any change to what Haiku is told is a new prompt version (the skip rule compares it).
PROMPT_VERSION = 1
SCHEMA_VERSION = 1
PROMPT_SRC = REPO / "docs" / "talk-metadata" / f"prompt_v{PROMPT_VERSION}.md"
PROMPT_NAME = f"prompt_v{PROMPT_VERSION}.md"
MODEL = "claude-haiku-5-5"
EFFORT = "high"
CLAIM_STALE_SECONDS = 30 * 60  # twice the 15-minute agent timeout (§7)
MAX_ATTEMPTS = 2  # one try plus one retry with the errors in the brief (§3)
# Outright agent failures (timeout, session error; not usage limits) before a talk
# is parked: `next` and `claim` leave it out until agent_failures/<id>.json is removed.
MAX_AGENT_FAILURES = 2
DEFAULT_MEASURED = Path("/srv/projects/talk-metadata-measured")  # labels: outside the agents' folder

ALWAYS = ["content_type", "likely_questions", "stories", "search_terms"]
OFFICIAL = ["preview", "kicker", "topics"]

PREVIEW_KINDS = ["summary", "pull_quote", "opening_lines", "editorial_note", "missing"]
KICKER_KINDS = ["quote", "editorial_note", "missing"]
# The official kinds whose generated value is kept (§5: every talk returns both groups,
# and validate keeps or discards them by these labels; a discarded value is stored under `discarded`).
PREVIEW_GENERATED_FOR = {"missing", "editorial_note", "opening_lines", "pull_quote"}
KICKER_GENERATED_FOR = {"missing", "editorial_note"}
# §4.2: a sustaining or a prayer has no kicker.
NO_KICKER_TYPES = {"sustaining", "prayer"}
CONTENT_TYPES = ["sermon", "sustaining", "report", "read_for_speaker", "brief_remarks", "prayer", "other"]
TEXT_PROBLEMS = ["garbled", "truncated", "multiple_speakers", "mostly_quotation"]
STORY_KINDS = ["personal", "family", "historical", "scriptural", "analogy", "other"]
TITLES = ["Elder", "President", "Sister", "Bishop", "Brother"]
# §4.7 "the generic stop list": the generic terms the spec names.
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
# §4.8: a title is generated only for talks whose official title is exactly this (188 talks, 1942–1969).
UNTITLED = "Untitled"
# Keys validate adds to a final/ record beside the agent's answer.
RECORD_EXTRAS = ("provenance", "advisories", "fixes", "discarded")
# Paragraphs that are leftover page markup, not talk text (8037, 8100, 8128, 8130, 8132; 2014–2015).
JUNK_PARAGRAPH = re.compile(r"^\s*end #(primary|secondary)\s*$", re.I)


# ---------------------------------------------------------------------------
# Kicker overlap (§4.2). Copied verbatim from
# docs/talk-metadata/measurements/kicker_test.py (norm) and kicker_overlap.py
# (STOPWORDS, content, named, score); tests/test_talk_metadata_gen.py fails if
# the copies drift apart.
# ---------------------------------------------------------------------------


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


KICKER_OVERLAP_MIN = 0.85


def kicker_overlap(kicker: str, source_text: str, talk_text: str) -> float:
    """|K ∩ (P ∪ (N ∩ T))| / |K| (§4.2), P = the kicker_paragraphs text. Invisible
    format characters are dropped first (drop_cf): norm would turn one inside a
    word into a space."""
    kicker, source_text, talk_text = drop_cf(kicker), drop_cf(source_text), drop_cf(talk_text)
    k = set(content(kicker))
    credit = named(kicker) & set(content(talk_text))
    return score(k, set(content(source_text)) | credit)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def drop_cf(s: str) -> str:
    """s without Unicode format characters (category Cf: U+FEFF, U+00AD soft hyphen,
    zero-width and bidi marks). They're invisible, so a quote copied from the talk
    as it reads can't hold them, while some inputs do: 8452 P2 has "Sacred
    Grove\ufeff\ufeff—namely" (v9 review S3)."""
    if s.isascii():
        return s
    return "".join(c for c in s if c < "\x80" or unicodedata.category(c) != "Cf")


def loose(s: str) -> str:
    """Whitespace and quote marks normalized and invisible format characters
    dropped, nothing else (§4.2 / §4.6 substring checks)."""
    s = drop_cf(s)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


def words(s: str) -> int:
    return len(s.split())


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def dump(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=False) + "\n").encode("utf-8")


_UMASK = os.umask(0)
os.umask(_UMASK)


def write_atomic(path: Path, data: bytes) -> bool:
    """Write via a temp file and rename. Returns False when the file already held exactly data."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == data:
        return False
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o666 & ~_UMASK)  # mkstemp makes 0600; give the file a normal write's mode
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return True


def read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def unescape(s: Optional[str]) -> Optional[str]:
    """§4.4: some names and official fields arrive HTML-escaped (`G&eacute;rald`, `&quot;`)."""
    if s is None:
        return None
    s = html.unescape(s).strip()
    return s or None


# From April 2022 the Church's previews call an auxiliary's general president
# "President" (President Bingham, 8586); before that "Sister"/"Brother" (Sister
# Johnson, 8554, October 2021). Measured on the 2014+ official summaries.
AUX_PRESIDENT_TITLE_FROM = "2022-04"


def speaker_title(role: Optional[str], date: Optional[str] = None) -> Optional[str]:
    """The title a preview opens with (§4.4), from the speaker's role at the time.

    None when the role doesn't decide it (no role, or a local calling); the
    agent then picks one of TITLES from the talk itself.
    """
    if not role:
        return None
    r = role.lower()
    aux_president = bool(re.search(r"(relief society|young women|primary|young men|sunday school) general president\b", r)
                         or "general president of the" in r or r == "general primary president")
    if aux_president and (date or "") >= AUX_PRESIDENT_TITLE_FROM:
        return "President"
    if any(x in r for x in ("relief society", "young women", "primary")):
        return "Sister"
    if any(x in r for x in ("sunday school", "young men")):
        return "Brother"
    if "presiding bishop" in r:  # Presiding Bishop and the Presiding Bishopric
        return "Bishop"
    if (
        "first presidency" in r
        or "counselor to president" in r
        or r.startswith(("president of the church", "president of the council of the twelve",
                         "president of the quorum of the twelve", "acting president of the"))
    ):
        return "President"
    if any(x in r for x in ("twelve", "seventy", "apostle", "patriarch to the church")):
        return "Elder"
    return None


SURNAME_SUFFIX = re.compile(r",?\s+(jr\.?|sr\.?|ii|iii|iv)$", re.IGNORECASE)


def preview_surname(last_names: str) -> str:
    """LastNames without a generational suffix: "Pingree, Jr." -> "Pingree", "McConkie III" -> "McConkie"."""
    return SURNAME_SUFFIX.sub("", last_names.strip()).strip()


def surname_forms(surname: str) -> List[str]:
    """The surname as a preview may give it: whole, or its trailing words
    ("de Paula Parrella" -> also "Paula Parrella", "Parrella")."""
    parts = surname.split()
    return [" ".join(parts[i:]) for i in range(len(parts))] or [surname]


# ---------------------------------------------------------------------------
# Work folder layout
# ---------------------------------------------------------------------------


class Work:
    def __init__(self, root: Path):
        self.root = Path(root)

    def input(self, tid: int) -> Path:
        return self.root / "inputs" / f"{tid}.json"

    def raw(self, tid: int) -> Path:
        return self.root / "raw" / f"{tid}.json"

    def raw_meta(self, tid: int) -> Path:
        return self.root / "raw" / f"{tid}.meta.json"

    def final(self, tid: int) -> Path:
        return self.root / "final" / f"{tid}.json"

    def failed(self, tid: int) -> Path:
        return self.root / "failed" / f"{tid}.json"

    def claim(self, tid: int) -> Path:
        return self.root / "claims" / str(tid)

    def agent_failures(self, tid: int) -> Path:
        return self.root / "agent_failures" / f"{tid}.json"

    def agent_failure_count(self, tid: int) -> int:
        """Outright agent failures counted against the talk's current input."""
        p = self.agent_failures(tid)
        if not p.exists():
            return 0
        rec = read_json(p)
        return int(rec.get("count", 0)) if rec.get("input_sha256") == self.input_sha(tid) else 0

    @property
    def manifest(self) -> Path:
        return self.root / "manifest.json"

    def input_ids(self) -> List[int]:
        d = self.root / "inputs"
        return sorted(int(p.stem) for p in d.glob("*.json")) if d.is_dir() else []

    def input_sha(self, tid: int) -> str:
        return sha256_bytes(self.input(tid).read_bytes())

    def is_current(self, record: Dict[str, Any], tid: int) -> bool:
        prov = record.get("provenance") or {}
        return (
            prov.get("input_sha256") == self.input_sha(tid)
            and prov.get("prompt_version") == PROMPT_VERSION
            and prov.get("schema_version") == SCHEMA_VERSION
        )

    def status(self, tid: int) -> str:
        """final | exhausted (failed after its retry) | parked (its agent failed
        outright MAX_AGENT_FAILURES times) | failed | pending (§3 skip rule)."""
        if self.final(tid).exists() and self.is_current(read_json(self.final(tid)), tid):
            return "final"
        st = "pending"
        if self.failed(tid).exists():
            rec = read_json(self.failed(tid))
            if self.is_current(rec, tid):
                if rec.get("attempt", 1) >= MAX_ATTEMPTS:
                    return "exhausted"
                st = "failed"
        if self.agent_failure_count(tid) >= MAX_AGENT_FAILURES:
            return "parked"
        return st


# ---------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------


def is_junk_paragraph(text: str) -> bool:
    return bool(JUNK_PARAGRAPH.match(text))


def build_input(tid: int, row: Dict[str, Any], role: Optional[str], paragraphs: List[str],
                topic_list: List[str]) -> Dict[str, Any]:
    """The input for one talk."""
    preview = unescape(row.get("talk_preview"))
    kicker = unescape(row.get("kicker"))
    topics = [unescape(t) for t in (row.get("topics_str") or "").split("|") if t.strip()]
    official = {"preview": preview, "kicker": kicker, "topics": topics}
    missing = [f for f in OFFICIAL if not official[f]]
    given = unescape(row.get("speaker_given_names")) or ""
    surname = unescape(row.get("speaker_last_names")) or ""
    title = unescape(row.get("title"))
    # Leftover page markup ("end #primary"), not talk text; only ever at the end, so no paragraph is renumbered.
    paragraphs = [t for t in paragraphs if not is_junk_paragraph(t)]
    out = {
        "talk_id": tid,
        "title": title,
        "speaker_name": " ".join(x for x in (given, surname) if x),
        "speaker_surname": preview_surname(surname),
        "speaker_title": speaker_title(role, row.get("session_date") or row.get("talk_date")),
        "speaker_calling": role,
        "date": row.get("session_date") or row.get("talk_date"),
        "session": unescape(row.get("session_description")),
        "conference": unescape(row.get("conference_description")),
        "official": official,
        "official_missing": missing,
        "generate": ALWAYS + missing + (["title"] if title == UNTITLED else []),
        "paragraphs": [{"p": i + 1, "text": t} for i, t in enumerate(paragraphs)],
    }
    if "topics" in missing:
        out["topic_list"] = topic_list
    return out


def gc_talk_ids() -> List[int]:
    """Every General Conference talk id (the 5,911 the pipeline embeds, INNER JOIN conference_talk)."""
    sys.path.insert(0, str(REPO))
    from db import core_db
    return [r["TalkID"] for r in core_db.select("SELECT DISTINCT TalkID FROM conference_talk ORDER BY TalkID")]


def topic_names() -> List[str]:
    sys.path.insert(0, str(REPO))
    from db import core_db
    return sorted(unescape(r["name"]) for r in core_db.select("SELECT name FROM conference_topic"))


def build_inputs(ids: Iterable[int], topic_list: Optional[List[str]] = None):
    """Yield (talk_id, input dict or None, error or None): exactly what `prepare`
    writes to inputs/<id>.json. `labels` reads talks through this
    too, so the measurement sees the same text Haiku does."""
    # The dbs are read only here, through the pipeline's own read-only Database
    # instances and extractors (fetch_talk_by_id, process_talk_paragraphs).
    sys.path.insert(0, str(REPO))
    from config.schemas import PARAGRAPH_CONFIG
    from db import content_db, core_db
    from extractors.paragraphs import process_talk_paragraphs
    from extractors.talk_metadata import fetch_talk_by_id

    if topic_list is None:
        topic_list = topic_names()
    for tid in ids:
        row = fetch_talk_by_id(core_db, tid)  # INNER JOIN conference_talk: GC talks only
        if row is None:
            yield tid, None, "not a General Conference talk in core db"
            continue
        role_row = (
            core_db.select_one("SELECT role FROM speaker_role WHERE id = ?", (row["speaker_role_id"],))
            if row.get("speaker_role_id") is not None else None
        )
        tp, warnings = process_talk_paragraphs(content_db, tid, PARAGRAPH_CONFIG)
        if tp is None or not tp.paragraphs:
            yield tid, None, "no paragraphs: " + "; ".join(warnings)
            continue
        yield tid, build_input(tid, row, unescape(role_row["role"]) if role_row else None,
                               [p.text for p in tp.paragraphs], topic_list), None


def cmd_prepare(work: Work, ids: List[int]) -> Dict[str, Any]:
    topic_list = topic_names()
    prompt = PROMPT_SRC.read_bytes()
    written, unchanged, errors = [], [], {}
    for tid, data, err in build_inputs(ids, topic_list):
        if err:
            errors[tid] = err
            continue
        (written if write_atomic(work.input(tid), dump(data)) else unchanged).append(tid)
    write_atomic(work.root / PROMPT_NAME, prompt)
    manifest = {
        "prompt_version": PROMPT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "model": MODEL,
        "effort": EFFORT,
        "prompt_file": PROMPT_NAME,
        "prompt_sha256": sha256_bytes(prompt),
        "topic_list_sha256": sha256_bytes("\n".join(topic_list).encode("utf-8")),
        "topic_count": len(topic_list),
    }
    write_atomic(work.manifest, dump(manifest))
    return {"written": written, "unchanged": unchanged, "errors": errors, "manifest": manifest}


# ---------------------------------------------------------------------------
# validate: every check in §4 and §5
# ---------------------------------------------------------------------------


def _is_int_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, int) and not isinstance(x, bool) for x in v)


def check_shape(r: Any) -> List[str]:
    """The §5 shape; the workflow's Effect Schema checks the same before we see it."""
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


# §4 ranges. Each is (asked, hard limit): a value
# inside `asked` passes quietly, one between the two passes with an advisory recorded in
# final/, and one outside the hard limit fails the talk. A count of 0 is a separate rule:
# fine whenever `skipped` gives a reason.
LIMITS = {
    "kicker_words": ((12, 28), (8, 40)),
    "preview_words": ((15, 35), (1, 50)),
    "preview_paragraphs": ((1, 3), (1, 5)),
    "likely_questions": ((5, 8), (1, 10)),
    "search_terms": ((5, 15), (3, 18)),
    "term_words": ((1, 5), (1, 8)),
    "topics": ((2, 6), (1, 8)),
}
TITLE_WORDS = (2, 10)  # §4.8, a hard check
QUOTE_MARKS = "\"'“”‘’«»"
SKIPPABLE = ALWAYS + OFFICIAL + ["read_for_speaker", "text_problems", "title"]


def _in_range(name: str, n: int, what: str, errs: List[str], notes: List[str]) -> None:
    (alo, ahi), (flo, fhi) = LIMITS[name]
    if not flo <= n <= fhi:
        errs.append(f"{what} {n}; it must be {flo}–{fhi} ({alo}–{ahi} asked)")
    elif not alo <= n <= ahi:
        notes.append(f"{what} {n} ({alo}–{ahi} asked)")


def normalize(r: Dict[str, Any], inp: Dict[str, Any]) -> tuple:
    """What validate fixes itself instead of failing the talk (§4).
    Takes a result that passed check_shape; returns (a fixed copy, what was fixed)."""
    r = copy.deepcopy(r)
    fixes: List[str] = []
    # A skipped group may come back as just its first key set to null (5266: "preview": null, no preview_paragraphs).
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
            qs.append(q)  # an empty question isn't fixed; evaluate fails it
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
    """§5: which field groups validate keeps. The preview and
    kicker by the agent's own label of the official one, topics and title by
    `generate`. A group returned where this is False is discarded, not kept."""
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
    """Every §4 check and the §5 presence and label rules, on the answer as
    normalize() fixes it. {result: the kept answer (or raw when its shape is
    wrong), errors: [] = pass, advisories, fixes, discarded}.

    §5: every talk returns the preview and kicker groups, and
    code decides what to keep. A group the labels or `generate` don't call for
    is discarded (taken out of the result, stored under `discarded` with the
    reason, and listed in `fixes`), never failed and never content-checked; so
    is the kicker of a sustaining or a prayer, whose kept kicker is null."""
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

    # §5: the labels agree with the input.
    for field, kind in (("preview", r["official_preview_kind"]), ("kicker", r["official_kicker_kind"])):
        if not official.get(field) and kind != "missing":
            errs.append(f"official {field} is missing, so official_{field}_kind must be 'missing', not {kind!r}")
        if official.get(field) and kind == "missing":
            errs.append(f"official {field} is present, so official_{field}_kind can't be 'missing'")

    # §5: a group that is kept must be returned. Null with a reason counts as returned. (One that isn't kept
    # was discarded above.)
    for field, keys in GROUPS.items():
        present = [k for k in keys if k in r]
        if need[field] and len(present) != len(keys):
            errs.append(f"{field} must be returned (fields {keys}; null with a reason in skipped counts); "
                        f"missing {sorted(set(keys) - set(present))}")

    # §4.2: a sustaining or a prayer has no kicker. A kicker it
    # returns is discarded, and the kept kicker is null with the reason in skipped.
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

    # §4.1
    if ct == "other" and not (r.get("content_type_reason") or "").strip():
        errs.append("content_type 'other' needs a one-line content_type_reason")
    if ct == "read_for_speaker" and not r["read_for_speaker"]:
        errs.append("content_type read_for_speaker needs read_for_speaker: true")

    # §4.2 kicker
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
                # Trailing punctuation is ignored: a trimmed sentence may end on "." where the talk has "," (4806, 2301).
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

    # §4.3 topics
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

    # §4.4 preview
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
            # A null title with none shown in the talk: the speaker's full name instead (5266).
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

    # §4.8 title (only for talks titled "Untitled")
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

    # §4.5 likely_questions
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

    # §4.6 stories
    for st in r["stories"]:
        if not para_ok(st["paragraph"]):
            errs.append(f"story {st['label']!r} paragraph P{st['paragraph']} doesn't exist")
        elif loose(st["quote"]) not in loose(paras[st["paragraph"]]):
            errs.append(f"story {st['label']!r} quote is not copied exactly from P{st['paragraph']}")
        if not 3 <= words(st["label"]) <= 8:
            notes.append(f"story label {st['label']!r} has {words(st['label'])} words (3–8 asked)")
        if not 5 <= words(st["quote"]) <= 20:
            notes.append(f"story {st['label']!r} quote has {words(st['quote'])} words (5–20 asked)")

    # §4.7 search_terms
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
    """The errors evaluate() finds. Empty list = pass."""
    return evaluate(r, inp)["errors"]


YEAR = re.compile(r"\b(18|19|20)\d\d\b")


SURNAME_WORDS = REPO / "docs" / "talk-metadata" / "measurements" / "surname_words.json"
# A surname counts as an ordinary word when at least this many GC talks use it in lowercase. Measured
# (PILOT_V5, all 5,911 talks): the words in 1–2 talks are typos, URLs and one-offs ("teh", "facebook.com/
# russell.m.nelson", "the tanner's vat", "smith" misprinted for "saith"); from 3 on they're real words
# ("oaks", "hawk", "mason", "young" 3,469). gong and jack (2 each) fall below: the bare surname still counts.
ORDINARY_WORD_MIN_TALKS = 3


class SurnameWordsMissing(RuntimeError):
    pass


_surname_words: Optional[Dict[str, int]] = None


def surname_key(surname: str) -> str:
    """The surname's last word, lowercased, accents kept ("González" -> "gonzález")."""
    parts = (surname or "").split()
    return parts[-1].lower() if parts else ""


def surname_words() -> Dict[str, int]:
    """surname_key -> how many GC talks use that word in lowercase ("young" 3,469,
    "tanner" 1). Built once from every talk's prepared text by `surname-words`
    (§4.7, PILOT_V5). A missing file is an error, never {}: without it the speaker
    check would quietly get stricter (v9 review S5). `version` reports it, and the
    workflow's pick step refuses to start without it."""
    global _surname_words
    if _surname_words is None:
        if not SURNAME_WORDS.exists():
            raise SurnameWordsMissing(f"{SURNAME_WORDS} is missing: run `talk_metadata.py surname-words` "
                                      f"(the speaker check needs it, §4.7)")
        _surname_words = read_json(SURNAME_WORDS)["talks_lowercase"]
    return _surname_words


def lowercase_use(word: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


def names_speaker(term: str, inp: Dict[str, Any], talk_text: str) -> bool:
    """§4.7 "leave out speaker names". A term holding the surname with one of the
    speaker's given names or a title names the speaker. The bare surname does
    too, except (PILOT_V5, 325/1386/8006; full run 2120/2196):
    (a) "<word> <surname>" is another person when the talk itself writes that
        pair and it isn't the speaker's own short name (the last given name
        that isn't an initial, or an initial after it): "john tanner" in N. Eldon
        Tanner's talk about his great-great-grandfather, "heinrich eyring" in
        Henry B. Eyring's, "joseph smith" (the Prophet) in Joseph Fielding
        Smith's. Such pairs are taken out of the term before the checks below,
        so "joseph smith and fielding smith" still names him;
    (b) when the surname is also an ordinary lowercase word, in this talk or in
        at least ORDINARY_WORD_MIN_TALKS GC talks (surname_words): "temptation for
        young people" (Elder Young), Elder Child, Elder Strong."""
    term, talk_text = drop_cf(term), drop_cf(talk_text)
    t = f" {norm(term)} "
    sur = norm(inp.get("speaker_surname") or "")
    if not sur or f" {sur} " not in t:
        return False
    given_list = [w for w in norm(inp.get("speaker_name") or "").split() if w not in sur.split()]
    given = set(given_list)
    # The speaker's own short name: the last given name that isn't an initial, and any initials after it
    # ("stephen l richards", "henry b eyring"; norm turns "María" into "mar a").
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
    key = surname_key(inp.get("speaker_surname") or "")
    return not (lowercase_use(key, talk_text) or surname_words().get(key, 0) >= ORDINARY_WORD_MIN_TALKS)


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def validate_one(work: Work, tid: int, manifest: Dict[str, Any],
                 revalidated_from: Optional[Dict[str, Any]] = None,
                 superseded: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    inp_path = work.input(tid)
    if not inp_path.exists():
        return {"talk_id": tid, "status": "error", "errors": [f"no input {inp_path}"]}
    status = work.status(tid)
    raw_path, meta_path = work.raw(tid), work.raw_meta(tid)
    if status == "final":
        # Already done for this input/prompt/schema: a leftover raw file is a re-run step's copy.
        # `run_id`, `attempt`, `thread_id` (api 7): who wrote the stored record. The workflow takes an `already`
        # verdict written by its own run and attempt as its own: the engine ran this save step again after the first
        # run had already validated (PILOT_V5, 1386), so this is that first run's verdict, not an old record.
        _remove(raw_path); _remove(meta_path); _remove(work.claim(tid))
        prov = read_json(work.final(tid)).get("provenance") or {}
        return {"talk_id": tid, "status": "final", "errors": [], "already": True, "attempt": prov.get("attempt", 1),
                "run_id": prov.get("run_id"), "thread_id": prov.get("thread_id")}
    if not raw_path.exists():
        if status in ("failed", "exhausted"):
            rec = read_json(work.failed(tid))
            return {"talk_id": tid, "status": "failed", "errors": rec["reasons"],
                    "attempt": rec.get("attempt", 1), "retry": status == "failed", "already": True,
                    "run_id": (rec.get("provenance") or {}).get("run_id"),
                    "thread_id": (rec.get("provenance") or {}).get("thread_id")}
        return {"talk_id": tid, "status": "pending", "errors": ["no raw result"]}

    try:
        meta = read_json(meta_path) if meta_path.exists() else {}
        attempt = int(meta.get("attempt") or 1)
    except (ValueError, TypeError, AttributeError, UnicodeDecodeError):  # a damaged meta file: attempt 1, no thread
        meta, attempt = {}, 1
    ev: Dict[str, Any] = {"advisories": [], "fixes": [], "discarded": {}}
    try:
        raw = read_json(raw_path)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raw, errors = raw_path.read_text(encoding="utf-8", errors="replace"), [f"raw is not JSON: {e}"]
    else:
        # A check that crashes must never stop validate: the talk goes to failed/ and keeps its retry (save-9, 5266).
        # A missing surname_words.json is not the talk's fault: it fails the command (the save step), outside the try.
        surname_words()
        try:
            ev = evaluate(raw, read_json(inp_path))
            errors = ev["errors"]
        except Exception as e:  # noqa: BLE001
            ev = {"advisories": [], "fixes": [], "discarded": {}}
            errors = [f"check crashed: {type(e).__name__}: {e}"]
    prov = {
        "input_sha256": work.input_sha(tid),
        "prompt_version": PROMPT_VERSION,
        "schema_version": SCHEMA_VERSION,
        "prompt_sha256": manifest.get("prompt_sha256"),
        "model": MODEL,
        "effort": EFFORT,
        "model_actual": meta.get("model_actual"),
        "thread_id": meta.get("thread_id"),
        "run_id": meta.get("run_id"),
        "started_at": meta.get("started_at"),
        "generated_at": meta.get("ended_at") or now_iso(),
        "validated_at": now_iso(),
        "attempt": attempt,
    }
    if revalidated_from is not None:
        # `revalidate`: the same answer checked again; its old verdict is kept here, not as an earlier attempt.
        prov["validated_at_first"] = (revalidated_from.get("provenance") or {}).get("validated_at")
        prov["revalidated"] = {"at": now_iso(), "earlier_reasons": revalidated_from.get("reasons")}
        for k in ("earlier_attempts", "model", "effort", "prompt_sha256"):
            if k in (revalidated_from.get("provenance") or {}):
                prov[k] = revalidated_from["provenance"][k]
    if superseded is not None:
        # `restore-earlier`: the final this answer replaces, kept whole (its answer and provenance).
        prov["superseded"] = superseded
    if not errors:
        record = dict(ev["result"])  # the answer as validate fixed it; `fixes` says what changed
        if ev["advisories"]:
            record["advisories"] = ev["advisories"]
        if ev["fixes"]:
            record["fixes"] = ev["fixes"]
        if ev.get("discarded"):
            # Generated values validate didn't keep (§5): stored, never loaded as anyone's data.
            record["discarded"] = ev["discarded"]
        if work.failed(tid).exists() and revalidated_from is None:
            # Keep the answers that failed (§6 label check and pilot review read them); failed/ is for talks still failing.
            prev = read_json(work.failed(tid))
            if work.is_current(prev, tid):
                prov["earlier_attempts"] = (prev.get("provenance") or {}).get("earlier_attempts", []) + [
                    {"attempt": prev.get("attempt"), "reasons": prev.get("reasons"), "raw": prev.get("raw"),
                     "thread_id": (prev.get("provenance") or {}).get("thread_id")}]
        record["provenance"] = prov
        write_atomic(work.final(tid), dump(record))
        _remove(work.failed(tid))
        result = {"talk_id": tid, "status": "final", "errors": [], "attempt": attempt}
    else:
        if work.failed(tid).exists() and revalidated_from is None:
            prev = read_json(work.failed(tid))
            if work.is_current(prev, tid) and prev.get("attempt") != attempt:
                prov["earlier_attempts"] = (prev.get("provenance") or {}).get("earlier_attempts", []) + [
                    {"attempt": prev.get("attempt"), "reasons": prev.get("reasons"), "raw": prev.get("raw"),
                     "thread_id": (prev.get("provenance") or {}).get("thread_id")}]
        record = {"talk_id": tid, "reasons": errors, "attempt": attempt, "raw": raw, "provenance": prov}
        write_atomic(work.failed(tid), dump(record))
        result = {"talk_id": tid, "status": "failed", "errors": errors, "attempt": attempt,
                  "retry": attempt < MAX_ATTEMPTS}
    _remove(raw_path); _remove(meta_path); _remove(work.claim(tid))
    return result


def cmd_validate(work: Work, ids: List[int]) -> List[Dict[str, Any]]:
    manifest = read_json(work.manifest) if work.manifest.exists() else {}
    return [validate_one(work, tid, manifest) for tid in ids]


def cmd_revalidate(work: Work, ids: List[int]) -> List[Dict[str, Any]]:
    """Validate a failed/ record's stored answer again under today's checks (v9
    review S2): 1386's first answer failed a speaker check that v9 fixed, so
    `next` would send it to Haiku for a retry told to drop a correct term. The
    record's raw and its provenance (run, thread, attempt, times, model) go back
    into raw/ and validate runs as it would on the agent's answer: a pass moves it
    to final/ as that attempt (provenance `revalidated` keeps the old reasons), a
    fail rewrites failed/ with today's reasons and the same retry.

    Only a current failed/ record (failed or exhausted) is taken; a talk with raw/
    waiting or a claim held is left alone (a run may be working on it)."""
    out = []
    manifest = read_json(work.manifest) if work.manifest.exists() else {}
    surname_words()  # loud before anything moves
    for tid in ids:
        st = work.status(tid) if work.input(tid).exists() else "no input"
        if st not in ("failed", "exhausted"):
            out.append({"talk_id": tid, "status": st, "errors": [], "revalidated": False,
                        "why": "only a current failed/ record is revalidated"})
            continue
        if work.raw(tid).exists() or work.claim(tid).exists():
            out.append({"talk_id": tid, "status": st, "errors": [], "revalidated": False,
                        "why": "raw/ or a claim is waiting: a run may be working on this talk"})
            continue
        rec = read_json(work.failed(tid))
        prov = rec.get("provenance") or {}
        raw = rec.get("raw")
        meta = {"attempt": rec.get("attempt", 1), "thread_id": prov.get("thread_id"), "run_id": prov.get("run_id"),
                "started_at": prov.get("started_at"), "ended_at": prov.get("generated_at"),
                "model_actual": prov.get("model_actual")}
        write_atomic(work.raw_meta(tid), dump(meta))
        write_atomic(work.raw(tid), raw.encode("utf-8") if isinstance(raw, str) else dump(raw))
        res = validate_one(work, tid, manifest, revalidated_from=rec)
        out.append(dict(res, revalidated=True, earlier_reasons=rec.get("reasons")))
    return out


RESTORABLE_REASON = "search term names the speaker: "


def cmd_restore_earlier(work: Work, ids: List[int]) -> List[Dict[str, Any]]:
    """Put back a final's earlier answer that failed only the speaker check, now
    that the check is fixed (full run: 325 and 8006 failed the v8 check v9 fixed,
    2120 and 2196 the v9 check that took "joseph smith" in Joseph Fielding Smith's
    talk for him). The retry was told to drop a correct term, so the first answer
    is the better one.

    Taken only when: the talk is final (no raw/ or claim waiting); its last earlier
    attempt failed with speaker-check reasons only; that answer passes every check
    today; and, as validate fixes it, it differs from the final only in
    search_terms. Then it goes through `validate_one` as `revalidate` does, with
    that attempt's run, thread, model and times read back from runs/; provenance
    `revalidated` keeps the old reasons and `superseded` keeps the replaced final
    whole. Anything else is left alone, with the reason why."""
    out = []
    manifest = read_json(work.manifest) if work.manifest.exists() else {}
    surname_words()  # loud before anything moves
    runs = [read_json(f) for f in sorted((work.root / "runs").glob("*.json"))]
    skip = {"provenance", "advisories", "fixes", "discarded"}
    for tid in ids:
        def leave(why: str) -> None:
            out.append({"talk_id": tid, "restored": False, "why": why})
        if not work.input(tid).exists() or work.status(tid) != "final":
            leave("only a current final/ record is restored"); continue
        if work.raw(tid).exists() or work.claim(tid).exists():
            leave("raw/ or a claim is waiting: a run may be working on this talk"); continue
        final = read_json(work.final(tid))
        fprov = final.get("provenance") or {}
        earlier = fprov.get("earlier_attempts") or []
        if not earlier:
            leave("no earlier attempt"); continue
        e = earlier[-1]
        if not e.get("reasons") or not all(str(r).startswith(RESTORABLE_REASON) for r in e["reasons"]):
            leave(f"the earlier attempt failed more than the speaker check: {e.get('reasons')}"); continue
        if not isinstance(e.get("raw"), dict):
            leave("the earlier answer is not JSON"); continue
        ev = evaluate(e["raw"], read_json(work.input(tid)))
        if ev["errors"]:
            leave(f"the earlier answer still fails: {ev['errors']}"); continue
        answer = {k: v for k, v in final.items() if k not in skip}
        other = sorted(k for k in set(ev["result"]) | set(answer) if k != "search_terms"
                       and ev["result"].get(k) != answer.get(k))
        if other:
            leave(f"the earlier answer differs from the final in more than search_terms: {other}"); continue
        entry = next((t for r in runs for t in r.get("talks") or []
                      if t.get("id") == tid and t.get("attempt") == e.get("attempt")
                      and t.get("thread") == e.get("thread_id")), None)
        if entry is None:
            leave("the earlier attempt's run entry is not in runs/"); continue
        run_id = next(r["run_id"] for r in runs if entry in (r.get("talks") or []))
        rec = {"talk_id": tid, "reasons": e["reasons"], "attempt": e.get("attempt", 1), "raw": e["raw"],
               "provenance": {"validated_at": None, "earlier_attempts": earlier[:-1],
                              **{k: fprov[k] for k in ("model", "effort", "prompt_sha256") if k in fprov}}}
        meta = {"attempt": rec["attempt"], "thread_id": e.get("thread_id"), "run_id": run_id,
                "started_at": entry.get("started_at"), "ended_at": entry.get("ended_at"),
                "model_actual": entry.get("model_actual")}
        if not rec["provenance"]["earlier_attempts"]:
            del rec["provenance"]["earlier_attempts"]
        write_atomic(work.raw_meta(tid), dump(meta))
        write_atomic(work.raw(tid), dump(e["raw"]))
        _remove(work.final(tid))  # validate_one takes a final talk as done; `superseded` keeps it
        res = validate_one(work, tid, manifest, revalidated_from=rec, superseded=final)
        if res["status"] != "final":  # can't happen (checked above); never lose the final
            write_atomic(work.final(tid), dump(final))
            _remove(work.failed(tid))
            leave(f"validate did not pass it: {res['errors']}"); continue
        old_t, new_t = final["search_terms"], ev["result"]["search_terms"]
        out.append({"talk_id": tid, "restored": True, "attempt": rec["attempt"], "earlier_reasons": e["reasons"],
                    "removed": [x for x in old_t if x not in new_t], "added": [x for x in new_t if x not in old_t]})
    return out


# ---------------------------------------------------------------------------
# Measured labels (§1, §6 label check)
# ---------------------------------------------------------------------------

# Raise when the rules below change; labels.json records it.
LABEL_HEURISTIC_VERSION = 2

# A scripture citation in parentheses, or glued on at the end ("good”Isaiah 7:15",
# "(see 3 Nephi 27:21)"). Talk paragraphs carry these as footnotes, so they're
# ignored when matching official text against the talk. Matching only: nothing
# is ever stripped from stored data or inputs.
_REF = r"(?:see\s*)?(?:[1-4]\s*)?[A-Z][A-Za-z&.]*(?:\s+(?:of\s+)?[A-Z][A-Za-z&.]*)*\s*\d+:\d+(?:[-–,]\s*\d+)*"
# Any parenthetical holding a chapter:verse counts, so "(see 3 Nephi 27:21; Mosiah 26:22; 27:13)" (8738) goes whole.
CITATION = re.compile(rf"\([^()]{{0,200}}?\d+:\d+[^()]{{0,200}}?\)|(?<=\S){_REF}\s*\.?$|\(\s*\.?\s*\)|\[\s*\]")


def strip_citations(s: str) -> str:
    return CITATION.sub(" ", s)


def sixgram_hit(text: str, body: str) -> float:
    """Share of the text's 6-word runs found in body, both normalized: the
    kicker_test.py measure (docs/talk-metadata/measurements/kicker_test.py)."""
    w = text.split()
    grams = [" ".join(w[i:i + 6]) for i in range(max(1, len(w) - 5))]
    return sum(g in body for g in grams) / len(grams) if grams else 0.0


def found_in(official: str, body_norm: str) -> Dict[str, Any]:
    """exact (whole normalized text is a span of body), prefix80 (its first 80
    normalized chars are), partial (>= half its 6-word runs are) or none."""
    n = norm(strip_citations(official))
    if n and n in body_norm:
        return {"how": "exact", "hit": 1.0}
    if n[:80] and n[:80] in body_norm:
        return {"how": "prefix80", "hit": 1.0}
    hit = sixgram_hit(n, body_norm)
    return {"how": "partial" if hit >= 0.5 else "none", "hit": round(hit, 2)}


# Notes about the address rather than its content (§1 editorial_note). Each is
# matched only together with "not found in the talk".
EDITORIAL_PATTERNS = [
    ("address_delivered", re.compile(r"^address delivered\b", re.I)),
    ("read_by", re.compile(r"^\(?read by\b", re.I)),
    ("the_following", re.compile(r"^the following (sermon|is|address|talk|remarks)\b", re.I)),
    ("this_address", re.compile(r"^(this|part of this) address\b", re.I)),
    ("videotape", re.compile(r"\bvideotape presentation\b", re.I)),
    ("broadcast", re.compile(r"^from a satellite broadcast\b", re.I)),
    ("prepared_this", re.compile(r"\bprepared this (article|address|talk|message)\b", re.I)),
    ("special_message", re.compile(r"^special message\b", re.I)),
    ("s_address_at", re.compile(r"’?'?s address at the\b", re.I)),  # "Elder L. Tom Perry's address at the October 2014 General Conference."
    ("give_us_glimpses", re.compile(r"\bgive us glimpses of\b", re.I)),  # 1992 Relief Society broadcast
    # 1991–1997: "Dallin H. Oaks delivers a message titled "Tithing."" says nothing of the content.
    ("message_titled", re.compile(r"\bdelivers a message titled\b|^[A-Z][\w.]*(?: [A-Z][\w.]*){1,3} [A-Z][^.]*\.\"$")),
]
NAME_ONLY = re.compile(r"^(?:(?:Elder|President|Sister|Bishop|Brother) )?[A-Z][\w.’'-]*(?: [A-Z][\w.’'()-]*){1,4}$")
def summary_form(text: str, inp: Dict[str, Any]) -> bool:
    """The third-person form of a Church summary: the speaker's surname (with
    any title, given names, or "of the Seventy") followed by a verb, near the
    start. "Elder Lynn G. Robbins of the Seventy teaches…", "Using imagery
    from the hymn …, Elder Holland gives…", "Chi Hong (Sam) Wong uses…"."""
    head = text[:140]
    # Any title and name works too: the Church's own summaries misspell some
    # surnames ("Bishop Causée", "Elder Bowens") and credit 8880 to another speaker.
    if re.search(r"^(?:[^,]{0,90}, )?(?:Elder|President|Sister|Bishop|Brother) (?:[A-Z][\w.()’'-]* ){0,4}"
                 r"[A-Z][\w’'-]*(?:,? (?:of|in) the [A-Z][\w ]*?)?,? [a-z]+s\b", head):
        return True
    for sn in surname_forms(inp.get("speaker_surname") or ""):
        if sn and re.search(rf"\b{re.escape(sn)}\b(?:,? (?:of|in) the [A-Z][\w ]*?)?,? [a-z]+s\b", head):
            return True
    return False


def editorial_pattern(text: str) -> Optional[str]:
    t = text.strip()
    for name, rx in EDITORIAL_PATTERNS:
        if rx.search(t):
            return name
    if NAME_ONLY.match(t):
        return "name_only"
    return None


def measure_labels(inp: Dict[str, Any]) -> Dict[str, Any]:
    """The measured official_preview_kind / official_kicker_kind for one input
    (§1 heuristics and method notes), from exactly the text `prepare` writes.
    None for a field with no official value."""
    paras = [p["text"] for p in inp["paragraphs"]]
    body = norm(strip_citations(" ".join(paras)))
    first2 = norm(strip_citations(" ".join(paras[:2])))
    out: Dict[str, Any] = {"talk_id": inp["talk_id"], "date": inp.get("date"),
                           "preview_kind": None, "kicker_kind": None, "ambiguous": []}
    pv = inp["official"].get("preview")
    if pv:
        f, f2 = found_in(pv, body), found_in(pv, first2)
        pat = editorial_pattern(pv)
        third = summary_form(pv, inp)
        if f["how"] == "none" and pat:
            kind, basis = "editorial_note", f"pattern {pat}, not found in talk"
        elif f2["how"] in ("exact", "prefix80") or (f2["how"] == "partial" and not third):
            kind, basis = "opening_lines", f"{f2['how']} in P1–P2"
        elif f["how"] in ("exact", "prefix80") or (f["how"] == "partial" and not third):
            kind, basis = "pull_quote", f"{f['how']} later in talk"
        elif third:
            kind, basis = "summary", "third person, " + ("not found in talk" if f["how"] == "none"
                                                         else f"only partly found ({f['hit']})")
        else:
            kind, basis = "pull_quote", "not found in talk, not third person: a paraphrase in the speaker's voice"
            out["ambiguous"].append("preview not found in talk and not a third-person summary")
        if pat and kind != "editorial_note":
            out["ambiguous"].append(f"preview matches editorial pattern {pat} but is found in the talk")
        if kind in ("opening_lines", "pull_quote") and f["how"] == "partial" and f["hit"] < 0.6:
            out["ambiguous"].append(f"preview only partly found ({f['hit']} of 6-word runs)")
        out.update(preview_kind=kind, preview_basis=basis, preview_hit=f["hit"],
                   preview_pattern=pat if kind == "editorial_note" else None)
    k = inp["official"].get("kicker")
    if k:
        f = found_in(k, body)
        pat = editorial_pattern(k)
        year = (inp.get("date") or "")[:4]
        if f["how"] == "none" and (pat or "1971" <= year <= "1993"):
            kind = "editorial_note"
            basis = f"pattern {pat}, not found in talk" if pat else "not found in talk, 1971–1993"
        else:
            kind = "quote"
            basis = f"{f['how']} in talk" if f["how"] != "none" else "not found in talk: a paraphrase in the speaker's voice"
        if pat and kind != "editorial_note":
            out["ambiguous"].append(f"kicker matches editorial pattern {pat} but is found in the talk")
        out.update(kicker_kind=kind, kicker_basis=basis, kicker_hit=f["hit"],
                   kicker_pattern=pat if kind == "editorial_note" else None)
    return out


# ---------------------------------------------------------------------------
# next / claim / report / hash
# ---------------------------------------------------------------------------


def cmd_next(work: Work, ids: Optional[List[int]] = None) -> List[int]:
    """Pending talks (and talks that failed once, with their retry left).
    ids=None means every input; an empty list means none."""
    pool = work.input_ids() if ids is None else ids
    return [t for t in pool if work.input(t).exists() and work.status(t) in ("pending", "failed")]


def read_claim(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def cmd_claim(work: Work, run: str, ids: List[int]) -> Dict[str, Any]:
    """Claim the talks this run may start (§7 Avoiding clashes). A claim from
    another run younger than CLAIM_STALE_SECONDS is respected; an older one is
    stale and taken over. `jobs` gives each claimed talk's attempt: 2, with the
    stored errors and the previous answer, for a talk that failed once and
    still has its retry.

    A raw/ answer left waiting (a run whose `save` failed) is validated first,
    unless another run holds a fresh claim on the talk, so a finished agent's
    answer is never thrown away and redone."""
    claimed, skipped, jobs, validated = [], {}, [], []
    manifest = read_json(work.manifest) if work.manifest.exists() else {}

    def held_by_other(path: Path) -> Optional[str]:
        if not path.exists():
            return None
        c = read_claim(path)
        if c.get("run") != run and time.time() - float(c.get("at_epoch", 0)) < CLAIM_STALE_SECONDS:
            return str(c.get("run"))
        return None

    for tid in ids:
        if not work.input(tid).exists():
            skipped[tid] = "no input"
            continue
        path = work.claim(tid)
        holder = held_by_other(path)
        if holder is None and work.raw(tid).exists():
            validated.append(validate_one(work, tid, manifest))
        st = work.status(tid)
        if st in ("final", "exhausted", "parked"):
            skipped[tid] = st
            continue
        if holder is not None:
            skipped[tid] = f"claimed by {holder}"
            continue
        write_atomic(path, dump({"run": run, "at": now_iso(), "at_epoch": time.time()}))
        claimed.append(tid)
        # `generate` tells the workflow which talk-specific keys its `returns` schema requires (title, topics; §5).
        generate = list(read_json(work.input(tid)).get("generate") or [])
        if st == "failed":
            rec = read_json(work.failed(tid))
            jobs.append({"id": tid, "attempt": int(rec.get("attempt", 1)) + 1, "errors": rec.get("reasons", []),
                         "previous": rec.get("raw"), "generate": generate})
        else:
            jobs.append({"id": tid, "attempt": 1, "errors": [], "generate": generate})
    return {"claimed": claimed, "skipped": skipped, "jobs": jobs, "validated": validated}


def cmd_release(work: Work, run, ids: List[int], count_failure: Iterable[int] = (),
                reason: str = "", with_raw: bool = False, attempt: Optional[int] = None) -> Dict[str, Any]:
    """Drop this run's claims on talks with no raw/ file (the agent failed
    outright, or writing raw/ failed), so the next attempt of the batch, a new
    run, can take them at once instead of waiting for the claim to go stale.
    Claims held by other runs are left alone. `run` may be a list of run ids
    (the parent's final pass drops every one of its children's claims, v9).

    Talks in count_failure get one more outright agent failure recorded; at
    MAX_AGENT_FAILURES they're parked. A failure is recorded once per (run,
    attempt): the engine can run an interrupted step again, and a re-run
    `release-` must not count the same failure twice and park the talk on one
    real failure.

    with_raw: drop this run's claims even where raw/ is waiting. A child whose
    `save` failed does this, so the next attempt's claim validates those
    answers instead of skipping talks this run still holds."""
    runs = [run] if isinstance(run, str) else list(run)
    released, kept, parked, duplicate = [], {}, [], []
    for tid in count_failure:
        if not work.input(tid).exists():
            continue
        have = work.agent_failure_count(tid)
        prev = read_json(work.agent_failures(tid)) if have else {}
        if attempt is not None and any(f.get("run") == runs[0] and f.get("attempt") == attempt
                                       for f in prev.get("failures") or []):
            duplicate.append(tid)
            n = have
        else:
            n = have + 1
            entry = {"run": runs[0], "attempt": attempt, "at": now_iso(), "reason": reason[:500]}
            write_atomic(work.agent_failures(tid), dump({
                "input_sha256": work.input_sha(tid), "count": n, "failures": (prev.get("failures") or []) + [entry]}))
        if n >= MAX_AGENT_FAILURES:
            parked.append(tid)
    for tid in ids:
        path = work.claim(tid)
        if not path.exists():
            continue
        holder = read_claim(path).get("run")
        if holder not in runs:
            kept[tid] = f"held by {holder}"
        elif work.raw(tid).exists() and not with_raw:
            kept[tid] = "raw waiting for validate"
        else:
            _remove(path)
            released.append(tid)
    out: Dict[str, Any] = {"released": released, "kept": kept, "parked": parked}
    if duplicate:
        out["duplicate"] = duplicate
    return out


def reason_key(reason: str) -> str:
    """A failure reason with its specifics taken out, so reports can count kinds:
    "kicker has 31 words; it must have 12–28" -> "kicker has N words; it must have N–N"."""
    s = re.sub(r"'[^']*'|\"[^\"]*\"", "…", reason)
    s = re.sub(r"\[[^\]]*\]", "[…]", s)
    s = re.sub(r"\bP\d+(\+P\d+)*", "P#", s)
    return re.sub(r"\d+(\.\d+)?", "N", s).strip()


DEFAULT_PROVIDER_LOGS = Path.home() / ".t3" / "userdata" / "logs" / "provider"


def thread_usage(thread_id: Optional[str], logs: Path) -> Optional[Dict[str, Any]]:
    """Time and usage of one agent session, from T3's provider log for its thread
    (events.<thread id, ':' as '-'>.log). None when there's no log."""
    if not thread_id:
        return None
    path = logs / f"events.{thread_id.replace(':', '-')}.log"
    if not path.is_file():
        return None
    out: Dict[str, Any] = {"requests": 0, "largest_request_tokens": 0, "duration_ms": None,
                           "output_tokens": None, "cost_usd": None, "five_hour_utilization": [],
                           "tools": [], "mentions_measured": False}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if str(DEFAULT_MEASURED) in line:
                out["mentions_measured"] = True
            i = line.find("{")
            if i < 0 or ('"message_start"' not in line and '"result"' not in line and "rate_limit_info" not in line
                         and '"tool_use"' not in line):
                continue
            try:
                payload = (json.loads(line[i:]).get("event") or {}).get("payload") or {}
            except json.JSONDecodeError:
                continue
            ev = payload.get("event") or {}
            if payload.get("type") == "assistant":
                # Every tool the session called (§7 unknown 5): name, and the path for a Read.
                for c in (payload.get("message") or {}).get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "tool_use":
                        out["tools"].append({"name": c.get("name"), "path": (c.get("input") or {}).get("file_path")})
            if ev.get("type") == "message_start":
                u = (ev.get("message") or {}).get("usage") or {}
                size = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                out["requests"] += 1
                out["largest_request_tokens"] = max(out["largest_request_tokens"], size)
            if payload.get("type") == "result":
                out["duration_ms"] = payload.get("duration_ms")
                out["output_tokens"] = (payload.get("usage") or {}).get("output_tokens")
                out["cost_usd"] = payload.get("total_cost_usd")
            rl = payload.get("rate_limit_info") or {}
            five = ((rl.get("unifiedWindows") or {}).get("five_hour") or {}).get("utilization")
            if five is not None:
                out["five_hour_utilization"].append(five)
    return out


LOG_STAMP = re.compile(r"^\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)\]")
USAGE_LOG_LOOKBACK_SECONDS = 6 * 3600  # provider logs written in the last 6 hours (a usage block is recent)


def _blocked_until(info: Dict[str, Any]) -> Optional[int]:
    """The latest resetsAt (unix seconds) of a window this rate_limit_info shows at
    or over its limit, or rejected; None when none is."""
    resets = []
    for w in (info.get("unifiedWindows") or {}).values():
        if isinstance(w, dict) and w.get("resetsAt") and (
                w.get("status") == "rejected" or float(w.get("utilization") or 0) >= 1):
            resets.append(int(w["resetsAt"]))
    if info.get("resetsAt") and (info.get("status") == "rejected" or float(info.get("utilization") or 0) >= 1):
        resets.append(int(info["resetsAt"]))
    return max(resets) if resets else None


def _rate_limit_infos(obj: Any) -> List[Dict[str, Any]]:
    """Every `rate_limit_info` object anywhere in one logged event: at the top of a
    rate_limit_event's payload, or inside an assistant message's
    `api_error_params` (T3's isClaudeBlockedAssistantRateLimit reads that one)."""
    out: List[Dict[str, Any]] = []
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "rate_limit_info" and isinstance(v, dict):
                    out.append(v)
                stack.append(v)
        elif isinstance(o, list):
            stack.extend(o)
    return out


def _merged_info(infos: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One logged event's infos as one: the blocked one (latest reset) when any is."""
    blocked = [i for i in infos if _blocked_until(i) is not None]
    return max(blocked, key=_blocked_until) if blocked else infos[0]


def cmd_usage_reset(logs: Optional[Path] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """When the subscription's usage block ends (§7 usage waits, v9 review B3).
    Reads the newest `rate_limit_info` in T3's provider logs, found at any depth of a
    logged event (a rate_limit_event's payload, or an assistant message's
    `api_error_params`; every session runs on
    the same account, so the newest one says where the account stands) and gives
    the latest `resetsAt` of any window that is at or over its limit or
    `rejected`. `reset_at` is null when the newest info shows no window blocked,
    when it's older than the lookback, or when there's none: the workflow then
    waits its fixed time."""
    logs = logs or DEFAULT_PROVIDER_LOGS
    now = time.time() if now is None else now
    newest: Optional[tuple] = None  # (stamp, info, file)
    if logs.is_dir():
        for path in logs.glob("events.*.log"):
            try:
                if path.stat().st_mtime < now - USAGE_LOG_LOOKBACK_SECONDS:
                    continue
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if "rate_limit_info" not in line:
                            continue
                        m = LOG_STAMP.match(line)
                        i = line.find("{")
                        if not m or i < 0 or (newest and m[1] <= newest[0]):
                            continue
                        try:
                            infos = _rate_limit_infos(json.loads(line[i:]))
                        except (json.JSONDecodeError, RecursionError):
                            continue
                        if infos:
                            newest = (m[1], _merged_info(infos), path.name)
            except OSError:
                continue
    out: Dict[str, Any] = {"now": int(now), "reset_at": None, "seen_at": None, "blocked": [], "source": None}
    if not newest:
        return out
    stamp, info, name = newest
    out.update(seen_at=stamp, source=name)
    seen = datetime.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    if seen < now - USAGE_LOG_LOOKBACK_SECONDS:
        return out
    windows = dict(info.get("unifiedWindows") or {})
    out["blocked"] = sorted(k for k, w in windows.items()
                            if isinstance(w, dict) and (_blocked_until({"unifiedWindows": {k: w}}) or 0) > now)
    until = _blocked_until(info)
    if until is not None and until > now:
        out["reset_at"] = until
    return out


def answer_of(record: Dict[str, Any]) -> Dict[str, Any]:
    """The agent's answer behind a final/ record: the kept fields with the
    discarded values put back (as validate's fixes left them)."""
    out = copy.deepcopy({k: v for k, v in record.items() if k not in RECORD_EXTRAS})
    for field, d in (record.get("discarded") or {}).items():
        out.update(copy.deepcopy(d.get("value") or {}))
        if isinstance(out.get("skipped"), dict) and out["skipped"].get(field) == d.get("reason"):
            out["skipped"].pop(field)  # the reason validate wrote when it nulled the kicker (sustaining/prayer)
    return out


def _attempts(work: Work, tid: int) -> List[Dict[str, Any]]:
    """Every validated answer for a talk: {attempt, status, reasons, raw, thread_id, provenance}."""
    out = []
    for path, status in ((work.final(tid), "final"), (work.failed(tid), "failed")):
        if not path.exists():
            continue
        rec = read_json(path)
        if not work.is_current(rec, tid):
            continue
        prov = rec.get("provenance") or {}
        for e in prov.get("earlier_attempts") or []:
            out.append({"attempt": e.get("attempt"), "status": "failed", "reasons": e.get("reasons") or [],
                        "raw": e.get("raw"), "thread_id": e.get("thread_id"), "provenance": None})
        if status == "final":
            raw = answer_of(rec)
            out.append({"attempt": prov.get("attempt"), "status": "final", "reasons": [], "raw": raw,
                        "thread_id": prov.get("thread_id"), "provenance": prov})
        else:
            out.append({"attempt": rec.get("attempt"), "status": "failed", "reasons": rec.get("reasons") or [],
                        "raw": rec.get("raw"), "thread_id": prov.get("thread_id"), "provenance": prov})
    return out


def _quantiles(xs: List[float]) -> Optional[Dict[str, float]]:
    if not xs:
        return None
    xs = sorted(xs)
    return {"n": len(xs), "min": xs[0], "median": xs[len(xs) // 2], "max": xs[-1]}


def cmd_report(work: Work, ids: Optional[List[int]] = None, provider_logs: Optional[Path] = None) -> Dict[str, Any]:
    """Progress counts, failures by reason, agent failures from the workflow's run
    logs (runs/*.json), and time and usage per agent session from T3's provider logs."""
    pool = work.input_ids() if ids is None else [t for t in ids if work.input(t).exists()]
    counts: Dict[str, int] = {}
    for tid in pool:
        st = work.status(tid)
        counts[st] = counts.get(st, 0) + 1
    raw_dir = work.root / "raw"
    counts["raw_waiting"] = sum(work.raw(t).exists() for t in pool)
    counts["inputs"] = len(pool)

    by_reason: Dict[str, Dict[str, Any]] = {}
    attempts_all: Dict[int, List[Dict[str, Any]]] = {}
    for tid in pool:
        atts = _attempts(work, tid)
        attempts_all[tid] = atts
        for a in atts:
            for r in a["reasons"]:
                k = reason_key(r)
                e = by_reason.setdefault(k, {"count": 0, "talks": []})
                e["count"] += 1
                if tid not in e["talks"]:
                    e["talks"].append(tid)
    first_try = [a for atts in attempts_all.values() for a in atts if a["attempt"] == 1]
    # What validate discarded from the final answers, by field and reason, with the talks.
    discards: Dict[str, Dict[str, Any]] = {}
    for tid in pool:
        if work.status(tid) != "final":
            continue
        for field, d in sorted((read_json(work.final(tid)).get("discarded") or {}).items()):
            nonnull = any(v not in (None, []) for v in (d.get("value") or {}).values())
            e = discards.setdefault(f"{field}: {d.get('reason')}", {"count": 0, "non_null": 0, "talks": []})
            e["count"] += 1
            e["non_null"] += nonnull
            e["talks"].append(tid)

    # Stories (§4.6): a story that shares its starting paragraph with an earlier story of the same answer
    # counts once per extra story (7 stories in 3 paragraphs = 4).
    stories = {"total": 0, "talks": 0, "sharing_a_paragraph": 0, "by_talk": {}}
    for tid in pool:
        if work.status(tid) != "final":
            continue
        st = read_json(work.final(tid)).get("stories") or []
        stories["total"] += len(st)
        stories["talks"] += 1
        paras = [s.get("paragraph") for s in st if isinstance(s, dict)]
        extra = len(paras) - len(set(paras))
        if extra:
            stories["sharing_a_paragraph"] += extra
            stories["by_talk"][tid] = extra

    agent_failures: Dict[str, Dict[str, Any]] = {}
    walls: List[float] = []
    spans: List[tuple] = []
    runs_dir = work.root / "runs"
    pool_set = set(pool)
    for p in sorted(runs_dir.glob("*.json")) if runs_dir.is_dir() else []:
        for t in read_json(p).get("talks") or []:
            if t.get("id") not in pool_set:
                continue
            if t.get("agent") == "failed":
                k = reason_key(str(t.get("reason") or ""))[:200]
                e = agent_failures.setdefault(k, {"count": 0, "talks": []})
                e["count"] += 1
                e["talks"].append(t.get("id"))
            if t.get("started_at") and t.get("ended_at"):
                try:
                    a = datetime.fromisoformat(t["started_at"].replace("Z", "+00:00"))
                    b = datetime.fromisoformat(t["ended_at"].replace("Z", "+00:00"))
                    walls.append((b - a).total_seconds())
                    spans.append((a.timestamp(), b.timestamp()))
                except ValueError:
                    pass

    logs = provider_logs or DEFAULT_PROVIDER_LOGS
    sessions = []
    for tid, atts in attempts_all.items():
        for a in atts:
            u = thread_usage(a["thread_id"], logs)
            if u:
                sessions.append({"talk_id": tid, "attempt": a["attempt"], **u})
    util = [x for s in sessions for x in s["five_hour_utilization"]]
    biggest = max(sessions, key=lambda s: s["largest_request_tokens"], default=None)
    # §7 unknown 5, per session: only Read (of its own input), ToolSearch and the submit tool; never the
    # measured folder. With overlapping agents (workflow v8) this is the per-talk check; the hash is per batch.
    allowed = {"Read", "ToolSearch"}
    patterns: Dict[str, int] = {}
    unexpected = []
    for s in sessions:
        names = sorted(x["name"] or "" for x in s["tools"])
        key = " + ".join(names) or "(none)"
        patterns[key] = patterns.get(key, 0) + 1
        own = {str(work.root / "inputs" / f"{s['talk_id']}.json")}
        other = [n for n in names if n not in allowed and not n.endswith("t3_submit_output")]
        reads = [x["path"] for x in s["tools"] if x["name"] == "Read"]
        if other or any(r not in own for r in reads) or s["mentions_measured"]:
            unexpected.append({"talk_id": s["talk_id"], "attempt": s["attempt"], "tools": names, "reads": reads,
                               "mentions_measured": s["mentions_measured"]})
    # Agents in flight (workflow v8's pool): the most at once, and the mean over the time any was running.
    events = sorted([(a, 1) for a, _ in spans] + [(b, -1) for _, b in spans])
    cur = peak = 0
    busy = weighted = 0.0
    last = None
    for x, d in events:
        if last is not None and cur > 0:
            busy += x - last
            weighted += cur * (x - last)
        cur += d
        peak = max(peak, cur)
        last = x
    return {
        "counts": counts,
        "parked": {t: read_json(work.agent_failures(t)).get("failures") for t in pool if work.status(t) == "parked"},
        "first_try": {"answers": len(first_try), "passed": sum(a["status"] == "final" for a in first_try)},
        "failures_by_reason": dict(sorted(by_reason.items(), key=lambda kv: -kv[1]["count"])),
        "discards": dict(sorted(discards.items(), key=lambda kv: -kv[1]["count"])),
        "agent_failures": dict(sorted(agent_failures.items(), key=lambda kv: -kv[1]["count"])),
        "stories": stories,
        "time": {"agent_s": _quantiles([s["duration_ms"] / 1000 for s in sessions if s["duration_ms"]]),
                 # from the talk's start (v8: its claim; v7 and before: its group's start) to its raw/ file
                 "wall_s_start_to_raw": _quantiles(walls),
                 "in_flight": {"max": peak, "mean": round(weighted / busy, 2) if busy else None,
                               "span_s": round(events[-1][0] - events[0][0], 1) if events else None}},
        "tools": {"patterns": dict(sorted(patterns.items(), key=lambda kv: -kv[1])), "unexpected": unexpected},
        "usage": {
            "sessions_with_logs": len(sessions),
            "largest_request_tokens": biggest["largest_request_tokens"] if biggest else None,
            "largest_request_talk": biggest["talk_id"] if biggest else None,
            "output_tokens": _quantiles([s["output_tokens"] for s in sessions if s["output_tokens"] is not None]),
            "cost_usd_api_equivalent": round(sum(s["cost_usd"] or 0 for s in sessions), 4),
            "five_hour_utilization_seen": [min(util), max(util)] if util else None,
        },
    }


# The top-level folders the workflow and this script write during a run (§7). An agent changes none of them
# without it showing in its provider log's tool calls (`report`'s `tools`), which are the check there.
WORKFLOW_OUTPUT_DIRS = ("raw", "final", "failed", "claims", "runs", "agent_failures")


def cmd_hash(work: Work, skip_written: Iterable[int] = (), without_outputs: bool = False) -> Dict[str, Any]:
    """sha256 over (path, content) of every file under the work folder, minus the
    files the workflow itself writes for skip_written talks (raw, raw meta, claim).
    without_outputs: minus the whole WORKFLOW_OUTPUT_DIRS too, so the hash can be
    taken before and after a batch whose agents overlap (workflow v8, §7)."""
    skip = set()
    for tid in skip_written:
        skip |= {work.raw(tid), work.raw_meta(tid), work.claim(tid)}
    h = hashlib.sha256()
    files = 0
    for dirpath, dirnames, filenames in os.walk(work.root):
        if without_outputs and Path(dirpath) == work.root:
            dirnames[:] = [d for d in dirnames if d not in WORKFLOW_OUTPUT_DIRS]
        dirnames.sort()
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p in skip:
                continue
            h.update(str(p.relative_to(work.root)).encode() + b"\0")
            h.update(p.read_bytes() if p.is_file() else b"<not a file>")
            h.update(b"\0")
            files += 1
    return {"sha256": h.hexdigest(), "files": files}


# ---------------------------------------------------------------------------
# labels / testwork / version
# ---------------------------------------------------------------------------

# Raised when the workflow needs a command or output this script didn't have
# before; the workflow refuses to start against an older script.
# 4: claim validates a waiting raw/ first and gives a retry its previous answer.
# 5: claim's jobs carry `generate` (the workflow builds each talk's `returns` schema from it).
# 6: `hash --without-outputs` (workflow v8's batch-wide hash check, §7).
SCRIPT_API = 8  # 7: validate's `already` verdicts carry the stored record's `run_id`, `attempt`, `thread_id` (workflow v9)
# 8: `usage-reset`; release takes several --run and --attempt (a failure counted once per run and attempt);
#    `version` reports surname_words (workflow v9)

LABELS_TEXT_SOURCE = (
    "build_inputs(): exactly the text `prepare` writes to inputs/<id>.json, so Haiku and the measurement "
    "read the same thing. Official preview and kicker come from core db talk_metadata (html-unescaped), "
    "paragraphs from content db via process_talk_paragraphs. The stored kickers still have the glued-text "
    "extraction bug that PR #29 fixed in code (and #32's footnote fix is pending): they change only when the "
    "build reruns. After that, rerun `labels` and `prepare`. Matching ignores parenthetical or glued scripture citations "
    "(strip_citations); nothing is stripped from stored data or inputs."
)


def spec_method(inp: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """The §1/§2 measurements as first run (method notes, kicker_test.py), with
    no citation handling: used only to reproduce the spec's counts."""
    paras = [p["text"] for p in inp["paragraphs"]]
    body, first2 = norm(" ".join(paras)), norm(" ".join(paras[:2]))
    out: Dict[str, Optional[str]] = {"preview": None, "kicker": None}
    pv = inp["official"].get("preview")
    if pv:
        n80 = norm(pv)[:80]
        out["preview"] = "opening_lines" if n80 in first2 else "later_in_talk" if n80 in body else "not_found"
    k = inp["official"].get("kicker")
    if k:
        nk = norm(k)
        out["kicker"] = "exact" if nk and nk in body else "partial" if sixgram_hit(nk, body) >= 0.5 else "none"
    return out


def survey(ids: Optional[Iterable[int]] = None):
    """Every GC talk (or ids) through build_inputs, with its measured labels
    and the input's sha256."""
    for tid, inp, err in build_inputs(gc_talk_ids() if ids is None else ids):
        if err:
            yield {"talk_id": tid, "error": err}
            continue
        yield {
            "talk_id": tid, "inp": inp, "labels": measure_labels(inp), "input_sha256": sha256_bytes(dump(inp)),
            "spec": spec_method(inp),
        }


def _db_paths() -> Dict[str, str]:
    sys.path.insert(0, str(REPO))
    import db
    return {"core": db.CORE_DB_PATH, "content": db.CONTENT_DB_PATH}


def cmd_surname_words(out: Path = SURNAME_WORDS, ids: Optional[List[int]] = None) -> Dict[str, Any]:
    """For every GC speaker surname (surname_key), how many GC talks use that word
    in lowercase, from exactly the text `prepare` writes (build_inputs).
    names_speaker reads it (rule (b), PILOT_V5). Run by hand once; the result is
    committed, and the corpus doesn't change during a run."""
    ids = ids or gc_talk_ids()
    per_talk: List[set] = []
    keys: set = set()
    errors: Dict[int, str] = {}
    for tid, data, err in build_inputs(ids):
        if err:
            errors[tid] = err
            continue
        text = " ".join(p["text"] for p in data["paragraphs"])
        per_talk.append({w for w in re.findall(r"[^\W\d_]+", text) if w.islower()})
        if surname_key(data.get("speaker_surname") or ""):
            keys.add(surname_key(data["speaker_surname"]))
    counts = {k: sum(1 for t in per_talk if k in t) for k in sorted(keys)}
    result = {
        "source": "talk_metadata.py surname-words: build_inputs() text of every GC talk (gc_talk_ids); "
                  "a word counts once per talk that uses it in lowercase",
        "built_at": now_iso(),
        "talks": len(per_talk),
        "errors": errors,
        "min_talks": ORDINARY_WORD_MIN_TALKS,
        "talks_lowercase": {k: n for k, n in counts.items() if n},
    }
    write_atomic(out, dump(result))
    return {"out": str(out), "talks": len(per_talk), "errors": len(errors), "surnames": len(keys),
            "ordinary_words": sorted(k for k, n in counts.items() if n >= ORDINARY_WORD_MIN_TALKS),
            "below_min": sorted(k for k, n in counts.items() if 0 < n < ORDINARY_WORD_MIN_TALKS)}


def outside_work(work: Work, path: Path) -> Path:
    """Measured labels stay out of the agents' project folder,
    where a full-access agent could read them and bias the label check."""
    p, root = Path(path).resolve(), work.root.resolve()
    if p == root or root in p.parents:
        raise SystemExit(f"{path} is inside the work folder {work.root}; measured labels go outside it "
                         f"(default {DEFAULT_MEASURED})")
    return Path(path)


def cmd_labels(work: Work, measured: Path = DEFAULT_MEASURED, out_path: Optional[Path] = None,
               ids: Optional[List[int]] = None) -> Dict[str, Any]:
    """Measure official_preview_kind / official_kicker_kind for every GC talk
    with an official value and write <measured>/labels.json, outside the work folder."""
    from collections import Counter
    out_path = outside_work(work, out_path or Path(measured) / "labels.json")
    labels, ambiguous, errors = {}, [], {}
    kinds = {"preview": Counter(), "kicker": Counter()}
    by_decade: Dict[str, Counter] = {}
    spec = {"preview": Counter(), "kicker": Counter()}
    measured = 0
    for t in survey(ids):
        tid = t["talk_id"]
        if "error" in t:
            errors[tid] = t["error"]
            continue
        measured += 1
        lab, inp = t["labels"], t["inp"]
        decade = (inp.get("date") or "????")[:3] + "0s"
        for f in ("preview", "kicker"):
            kinds[f][lab[f"{f}_kind"] or "missing"] += 1
            sm = t["spec"][f] or "missing"
            if f == "kicker" and sm == "none":
                year = (inp.get("date") or "")[:4]
                sm = "none_1971_1993" if "1971" <= year <= "1993" else "none_other_years"
            spec[f][sm] += 1
        by_decade.setdefault(decade, Counter())[lab["preview_kind"] or "missing"] += 1
        if not (lab["preview_kind"] or lab["kicker_kind"]):
            continue
        rec = {k: v for k, v in lab.items() if k not in ("talk_id", "ambiguous")}
        rec.update(official_preview=inp["official"]["preview"], official_kicker=inp["official"]["kicker"],
                   input_sha256=t["input_sha256"])
        if lab["ambiguous"]:
            rec["ambiguous"] = lab["ambiguous"]
            ambiguous.append({"talk_id": tid, "date": inp.get("date"), "notes": lab["ambiguous"]})
        labels[str(tid)] = rec
    doc = {
        "heuristic_version": LABEL_HEURISTIC_VERSION,
        "generated_at": now_iso(),
        "text_source": LABELS_TEXT_SOURCE,
        "db": _db_paths(),
        "talks_measured": measured,
        "with_official_value": len(labels),
        "counts": {f: dict(sorted(c.items())) for f, c in kinds.items()},
        "preview_by_decade": {d: dict(sorted(c.items())) for d, c in sorted(by_decade.items())},
        "spec_method": {f: dict(sorted(c.items())) for f, c in spec.items()},
        "ambiguous": ambiguous,
        "errors": {str(k): v for k, v in errors.items()},
        "labels": labels,
    }
    write_atomic(out_path, dump(doc))
    return {k: v for k, v in doc.items() if k not in ("labels", "text_source")} | {"path": str(out_path)}


def cmd_testwork(src: Work, out: Work, copies: int, ids: Optional[List[int]] = None) -> Dict[str, Any]:
    """A synthetic work folder for plumbing tests with a fake agent: for each
    current final/ record in src, `copies` new talks (id 900000 + 10000*k + id)
    with the same input under the new id, and fake/<id>.json holding the
    recorded answer, which passes every check. No db, no agent.

    The fake answer has the shape the workflow's `returns` schema asks of a
    real agent (§5): the discarded values put back, and a preview or kicker
    group the record never had returned as null with a reason, which validate
    then discards."""
    made = []
    pool = src.input_ids() if ids is None else ids
    for tid in pool:
        if src.status(tid) != "final":
            continue
        inp = read_json(src.input(tid))
        answer = answer_of(read_json(src.final(tid)))
        for field, keys in (("preview", PREVIEW_GROUP), ("kicker", KICKER_GROUP)):
            if not any(k in answer for k in keys):
                answer.update({k: [] if k.endswith("_paragraphs") else None for k in keys})
                answer["skipped"] = dict(answer.get("skipped") or {}, **{field: "testwork: not in the recorded answer"})
        for k in range(copies):
            new = 900000 + 10000 * k + tid
            write_atomic(out.input(new), dump(dict(inp, talk_id=new)))
            write_atomic(out.root / "fake" / f"{new}.json", dump(dict(answer, talk_id=new)))
            made.append(new)
    for name in ("manifest.json", PROMPT_NAME):
        if (src.root / name).exists():
            write_atomic(out.root / name, (src.root / name).read_bytes())
    return {"work": str(out.root), "ids": sorted(made)}


def cmd_version() -> Dict[str, Any]:
    """`surname_words`: the talks in surname_words.json, or null when the file is
    missing (the workflow's pick step refuses to start then, v9 review S5)."""
    try:
        sw: Optional[int] = len(surname_words())
    except SurnameWordsMissing:
        sw = None
    return {"api": SCRIPT_API, "prompt_version": PROMPT_VERSION, "schema_version": SCHEMA_VERSION,
            "label_heuristic_version": LABEL_HEURISTIC_VERSION, "surname_words": sw}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--work", type=Path, default=DEFAULT_WORK, help=f"work folder (default {DEFAULT_WORK})")
    ap.add_argument("--measured", type=Path, default=DEFAULT_MEASURED,
                    help=f"measured labels, outside the work folder (default {DEFAULT_MEASURED})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--ids", type=int, nargs="+", required=True)
    p = sub.add_parser("next")
    p.add_argument("--ids", type=int, nargs="*")
    p = sub.add_parser("claim")
    p.add_argument("--run", required=True)
    p.add_argument("ids", type=int, nargs="+")
    p = sub.add_parser("release")
    p.add_argument("--run", required=True, action="append", help="this run; repeat it to release several runs' claims")
    p.add_argument("--attempt", type=int, help="the talk attempt whose failure --count-failure records (once per run and attempt)")
    p.add_argument("--count-failure", type=int, nargs="*", default=[])
    p.add_argument("--reason", default="")
    p.add_argument("--with-raw", action="store_true")
    p.add_argument("ids", type=int, nargs="*")
    p = sub.add_parser("validate")
    p.add_argument("ids", type=int, nargs="+")
    p = sub.add_parser("report")
    p.add_argument("--ids", type=int, nargs="*")
    p.add_argument("--provider-logs", type=Path)
    p = sub.add_parser("hash")
    p.add_argument("--skip-written", type=int, nargs="*", default=[])
    p.add_argument("--without-outputs", action="store_true")
    p = sub.add_parser("labels")
    p.add_argument("--out", type=Path)
    p.add_argument("--ids", type=int, nargs="*")
    p = sub.add_parser("testwork")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--copies", type=int, default=1)
    p.add_argument("--ids", type=int, nargs="*")
    p = sub.add_parser("surname-words")
    p.add_argument("--out", type=Path, default=SURNAME_WORDS)
    p.add_argument("--ids", type=int, nargs="*")
    sub.add_parser("version")
    p = sub.add_parser("usage-reset")
    p.add_argument("--provider-logs", type=Path)
    p = sub.add_parser("revalidate")
    p.add_argument("ids", type=int, nargs="+")
    p = sub.add_parser("restore-earlier")
    p.add_argument("ids", type=int, nargs="+")
    a = ap.parse_args(argv)
    work = Work(a.work)
    if a.cmd == "prepare":
        out: Any = cmd_prepare(work, a.ids)
    elif a.cmd == "next":
        out = cmd_next(work, a.ids)
    elif a.cmd == "claim":
        out = cmd_claim(work, a.run, a.ids)
    elif a.cmd == "release":
        out = cmd_release(work, a.run, a.ids, a.count_failure, a.reason, a.with_raw, a.attempt)
    elif a.cmd == "validate":
        out = cmd_validate(work, a.ids)
    elif a.cmd == "report":
        out = cmd_report(work, a.ids, a.provider_logs)
    elif a.cmd == "labels":
        out = cmd_labels(work, a.measured, a.out, a.ids)
    elif a.cmd == "testwork":
        out = cmd_testwork(work, Work(a.out), a.copies, a.ids)
    elif a.cmd == "surname-words":
        out = cmd_surname_words(a.out, a.ids)
    elif a.cmd == "version":
        out = cmd_version()
    elif a.cmd == "usage-reset":
        out = cmd_usage_reset(a.provider_logs)
    elif a.cmd == "revalidate":
        out = cmd_revalidate(work, a.ids)
    elif a.cmd == "restore-earlier":
        out = cmd_restore_earlier(work, a.ids)
    else:
        out = cmd_hash(work, a.skip_written, a.without_outputs)
    print(json.dumps(out, ensure_ascii=False))
    return 1 if a.cmd == "prepare" and out["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
