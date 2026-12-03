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
                                --topics-control hides the official topics (§6),
                                for the control's own --work folder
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
                                v4: a group the labels or `generate` don't call
                                for is discarded (final/ `discarded`), not failed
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
  sample [--seed N]             draw the §6 pilot sample into
                                <measured>/sample/pilot50.json
  sample --base pilot50.json --per-group 30 --seed N --out pilot200.json
                                draw more talks the same way, leaving out the
                                base sample and --exclude-from files, and write
                                both sets, marked
  score-labels                  compare Haiku's labels with <measured>/labels.json
  sample-topics-control         draw the §6 topics control (20 talks, 2010+, seed
                                20261201) into <measured>/sample/topics_control.json
  score-topics                  the control's generated topics against the official
                                ones (run with --work /srv/projects/talk-metadata-control)

--measured (default /srv/projects/talk-metadata-measured) must be outside the
work folder: the agents run in the work folder with full access.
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
  cf-scan [--ids ...]           count invisible format characters (Unicode Cf)
                                in the inputs; the checks drop them

labels, sample and prepare read the dbs (set SCI_DB_DIR in a worktree); the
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

PROMPT_VERSION = 5  # 5: the stories line: one story is one event told as a whole (William, 2026-12-02)
# 4: every talk returns the preview and kicker groups; validate keeps or discards them (§5)
# 3: positive kicker-source test with real Church examples; no lyric or sustaining/prayer kickers
# 2: kicker source rules from 2023+ Church evidence, no dated-fact questions, rules renumbered
SCHEMA_VERSION = 3  # 3: preview and kicker groups always returned; final/ records what validate discarded
# 2: content_type `prayer`, the generated `title`
PROMPT_SRC = REPO / "docs" / "talk-metadata" / f"prompt_v{PROMPT_VERSION}.md"
PROMPT_NAME = f"prompt_v{PROMPT_VERSION}.md"
MODEL = "claude-haiku-5-5"
EFFORT = "high"
CLAIM_STALE_SECONDS = 30 * 60  # twice the 15-minute agent timeout (§7)
MAX_ATTEMPTS = 2  # one try plus one retry with the errors in the brief (§3)
# Outright agent failures (timeout, session error; not usage limits) before a talk
# is parked: `next` and `claim` leave it out until agent_failures/<id>.json is removed.
MAX_AGENT_FAILURES = 2
DEFAULT_MEASURED = Path("/srv/projects/talk-metadata-measured")  # labels and sample: outside the agents' folder
# §6 topics control: its own work folder, so its answers never sit in the real final/ that the loader copies.
DEFAULT_CONTROL_WORK = Path("/srv/projects/talk-metadata-control")

ALWAYS = ["content_type", "likely_questions", "stories", "search_terms"]
OFFICIAL = ["preview", "kicker", "topics"]

PREVIEW_KINDS = ["summary", "pull_quote", "opening_lines", "editorial_note", "missing"]
KICKER_KINDS = ["quote", "editorial_note", "missing"]
# The official kinds whose generated value is kept (§5, prompt_version 4: every talk returns both groups,
# and validate keeps or discards them by these labels; a discarded value is stored under `discarded`).
PREVIEW_GENERATED_FOR = {"missing", "editorial_note", "opening_lines", "pull_quote"}
KICKER_GENERATED_FOR = {"missing", "editorial_note"}
# §4.2 (v3, William 2026-12-01; enforced in code from v4): a sustaining or a prayer has no kicker.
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
    Grove\ufeff\ufeff—namely" (v9 review S3; `cf-scan` counts them)."""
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
                topic_list: List[str], topics_control: bool = False) -> Dict[str, Any]:
    """The input for one talk. topics_control (§6): the official topics are
    hidden (official.topics [] and "topics" in official_missing, exactly as for
    a talk that has none), so the generated ones can be scored against them."""
    preview = unescape(row.get("talk_preview"))
    kicker = unescape(row.get("kicker"))
    topics = [] if topics_control else [unescape(t) for t in (row.get("topics_str") or "").split("|") if t.strip()]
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


def build_inputs(ids: Iterable[int], topic_list: Optional[List[str]] = None, topics_control: bool = False):
    """Yield (talk_id, input dict or None, error or None): exactly what `prepare`
    writes to inputs/<id>.json. `labels` and `sample` read talks through this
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
                               [p.text for p in tp.paragraphs], topic_list, topics_control), None


def cmd_prepare(work: Work, ids: List[int], topics_control: bool = False) -> Dict[str, Any]:
    """topics_control (§6): inputs with the official topics hidden, for the
    control's own work folder. Refused for the real work folder, and a folder
    is either a control folder or not (manifest `topics_control`)."""
    if topics_control and work.root.resolve() == DEFAULT_WORK.resolve():
        raise SystemExit(f"--topics-control refuses the real work folder {DEFAULT_WORK}; use {DEFAULT_CONTROL_WORK}")
    if work.manifest.exists() and bool(read_json(work.manifest).get("topics_control")) != topics_control:
        raise SystemExit(f"{work.root} is {'not ' if topics_control else ''}a topics-control folder per its manifest; "
                         f"{'drop' if topics_control else 'add'} --topics-control or use another --work")
    topic_list = topic_names()
    prompt = PROMPT_SRC.read_bytes()
    written, unchanged, errors = [], [], {}
    for tid, data, err in build_inputs(ids, topic_list, topics_control):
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
        "topics_control": topics_control,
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


# §4 ranges (prompt_version 1, William 2026-12-01). Each is (asked, hard limit): a value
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
    """What validate fixes itself instead of failing the talk (§4, prompt_version 1).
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
    """§5 (prompt_version 4): which field groups validate keeps. The preview and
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

    prompt_version 4 (§5): every talk returns the preview and kicker groups, and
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
    # was discarded above; v1–v3 failed it as "must be absent".)
    for field, keys in GROUPS.items():
        present = [k for k in keys if k in r]
        if need[field] and len(present) != len(keys):
            errs.append(f"{field} must be returned (fields {keys}; null with a reason in skipped counts); "
                        f"missing {sorted(set(keys) - set(present))}")

    # §4.2 (v3, William 2026-12-01; enforced here from v4): a sustaining or a prayer has no kicker. A kicker it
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
    too, except (PILOT_V5, 325/1386/8006):
    (a) after another given name that the talk itself puts before that surname:
        "john tanner" in N. Eldon Tanner's talk about his great-great-grandfather,
        "heinrich eyring" in Henry B. Eyring's;
    (b) when the surname is also an ordinary lowercase word, in this talk or in
        at least ORDINARY_WORD_MIN_TALKS GC talks (surname_words): "temptation for
        young people" (Elder Young), Elder Child, Elder Strong."""
    term, talk_text = drop_cf(term), drop_cf(talk_text)
    t = f" {norm(term)} "
    sur = norm(inp.get("speaker_surname") or "")
    if not sur or f" {sur} " not in t:
        return False
    given = set(norm(inp.get("speaker_name") or "").split()) - set(sur.split())
    titles = {x.lower() for x in TITLES} | ({inp["speaker_title"].lower()} if inp.get("speaker_title") else set())
    if any(f" {w} " in t for w in given | titles if len(w) > 1):
        return True
    before = re.search(rf" (\S+) {re.escape(sur)} ", t)
    if (before and before[1] not in given and before[1] not in titles and re.search(
            rf"(?<![A-Za-z]){re.escape(before[1])}\s+{re.escape(inp['speaker_surname'])}(?![A-Za-z])", talk_text, re.I)):
        return False
    key = surname_key(inp.get("speaker_surname") or "")
    return not (lowercase_use(key, talk_text) or surname_words().get(key, 0) >= ORDINARY_WORD_MIN_TALKS)


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def validate_one(work: Work, tid: int, manifest: Dict[str, Any],
                 revalidated_from: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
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
        "effort": session_effort(work, meta.get("thread_id")) or EFFORT,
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
    if not errors:
        record = dict(ev["result"])  # the answer as validate fixed it; `fixes` says what changed
        if ev["advisories"]:
            record["advisories"] = ev["advisories"]
        if ev["fixes"]:
            record["fixes"] = ev["fixes"]
        if ev.get("discarded"):
            # Generated values validate didn't keep (§5, v4): stored, never loaded as anyone's data.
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


def cmd_cf_scan(work: Work, ids: Optional[List[int]] = None) -> Dict[str, Any]:
    """Unicode format characters (category Cf) in the inputs, by character and by
    talk (v9 review S3: U+FEFF in 4 of the 203 pilot inputs). The checks drop
    them (drop_cf); run this after the full `prepare` to see what's there."""
    by_char: Dict[str, int] = {}
    talks: Dict[int, Dict[str, int]] = {}

    def walk(v: Any, tid: int) -> None:
        if isinstance(v, str):
            for c in v:
                if c >= "\x80" and unicodedata.category(c) == "Cf":
                    k = f"U+{ord(c):04X} {unicodedata.name(c, '?')}"
                    by_char[k] = by_char.get(k, 0) + 1
                    talks.setdefault(tid, {})[k] = talks.setdefault(tid, {}).get(k, 0) + 1
        elif isinstance(v, dict):
            for x in v.values():
                walk(x, tid)
        elif isinstance(v, list):
            for x in v:
                walk(x, tid)

    pool = work.input_ids() if ids is None else [t for t in ids if work.input(t).exists()]
    for tid in pool:
        walk(read_json(work.input(tid)), tid)
    return {"inputs": len(pool), "talks_with_cf": len(talks), "by_char": by_char, "talks": talks}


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
# The pilot sample (§6)
# ---------------------------------------------------------------------------

SAMPLE_SEED = 20261130
SAMPLE_PER_GROUP = 10
SMOKE_TEST_IDS = (1158, 2459, 8844)
LONGEST_N = 10  # "the longest talks": the 10 longest GC talks by words

# Non-sermons (§4.1 content types other than sermon), detected from the input.
# Proven against all 5,911 GC talks: `sample` writes everything it finds to
# sample/nonsermons.json.
# Vote wording; a talk with 2 or more of these presents names for a vote (one
# alone is a sermon that mentions or embeds a vote: 7025, 3125).
SUSTAIN_VOTE = re.compile(
    r"(?:signify|manifest(?: it)?)(?: your [a-z]+)? by (?:the )?uplifted hand|by raising (?:your|the) right hand"
    r"|it is proposed that .{0,160}?be sustained|(?:all|those) (?:who are )?in favor,? (?:please |may |will )?"
    r"(?:manifest|signify|indicate|show)|any (?:who (?:may )?be )?opposed,? (?:may|by the same sign|please)"
    r"|those opposed,? (?:if any,? )?(?:may|by the same sign|please)|we propose that .{0,120}?(?:be sustained|sustain)", re.I)
SUSTAIN_MIN_VOTES = 2
PROCEDURE_TITLE = re.compile(r"^(solemn assembly|hosanna shout)$", re.I)
REPORT_TITLE = re.compile(r"^(a )?report (from|of|on)\b|: a report$|auditing|statistical report", re.I)
REPORT_TEXT = re.compile(r"auditing department|audit(ing)? committee|church auditing|following statistical report", re.I)
READ_FOR_TEXT = re.compile(r"\b(his|her|this) (message|address|remarks) (was|were|is|will be) read by\b", re.I)
REMARKS_TITLE = re.compile(
    r"^(welcome( to conference| message)?|(opening|closing|concluding|introductory) (remarks|message|address)"
    r"|introduction|(a word of )?benediction|invocation|remarks|(until|till) (we meet again|again we meet)"
    r"|a word at closing)$", re.I)
BRIEF_MAX_WORDS = 1000


def talk_words(inp: Dict[str, Any]) -> int:
    return sum(words(p["text"]) for p in inp["paragraphs"])


def nonsermon_kind(inp: Dict[str, Any], labels: Dict[str, Any]) -> Optional[str]:
    """sustaining | report | read_for_speaker | brief_remarks | None (§4.1), first match wins."""
    title = inp.get("title") or ""
    text = " ".join(p["text"] for p in inp["paragraphs"])
    first2 = " ".join(p["text"] for p in inp["paragraphs"][:2])
    n = talk_words(inp)
    official = " ".join(x for x in (inp["official"].get("preview"), inp["official"].get("kicker")) if x)
    if PROCEDURE_TITLE.match(title) or len(SUSTAIN_VOTE.findall(text)) >= SUSTAIN_MIN_VOTES:
        return "sustaining"
    if REPORT_TITLE.search(title) or REPORT_TEXT.search(first2):
        return "report"
    if re.search(r"^\(?read by\b", official, re.I) or READ_FOR_TEXT.search(first2):
        return "read_for_speaker"
    if REMARKS_TITLE.match(title.strip()) and n < BRIEF_MAX_WORDS:
        return "brief_remarks"
    return None


SAMPLE_GROUPS = [
    ("pre1971", "1942–1970, no Church data: session year 1970 or earlier and the official preview, kicker and topics all missing"),
    ("opening_lines", "1970s–80s, opening-line previews: session year 1971–1989 and the measured official preview kind is opening_lines"),
    ("1990s", "1990s: session year 1990–1999"),
    ("2010plus", "2010+, the control: session year 2010 or later"),
    ("nonsermon", "Non-sermons: a detected non-sermon kind (sustaining, report, read_for_speaker, brief_remarks) "
                  "or a measured editorial_note preview or kicker (except the 1991–1997 \"delivers a message titled\" "
                  "previews, which stay in their year group); any year. Drawn round-robin over the five "
                  "sub-kinds (sustaining, report, read_for_speaker, brief_remarks, editorial_note), at random "
                  "within each, so the 10 cover them all."),
]
NONSERMON_SUBKINDS = ["sustaining", "report", "read_for_speaker", "brief_remarks", "editorial_note"]


def group_editorial(lab: Dict[str, Any]) -> bool:
    """An editorial note that puts a talk in the non-sermon group: any measured
    editorial_note preview or kicker except the 1991–1997 "X delivers a message
    titled …" line. That line is the decade's normal preview (442 talks), so
    those talks stay in their year group; taking them out would leave the
    1990s group with 282 talks that don't represent the decade."""
    return (lab.get("kicker_kind") == "editorial_note"
            or (lab.get("preview_kind") == "editorial_note" and lab.get("preview_pattern") != "message_titled"))


def sample_group(inp: Dict[str, Any], lab: Dict[str, Any], ns: Optional[str]) -> Optional[str]:
    """The one group a talk belongs to, or None. The non-sermon group is tested
    first, and the year ranges don't overlap, so the groups are disjoint."""
    year = int((inp.get("date") or "0")[:4])
    if ns or group_editorial(lab):
        return "nonsermon"
    if year <= 1970 and len(inp["official_missing"]) == len(OFFICIAL):
        return "pre1971"
    if 1971 <= year <= 1989 and lab.get("preview_kind") == "opening_lines":
        return "opening_lines"
    if 1990 <= year <= 1999:
        return "1990s"
    if year >= 2010:
        return "2010plus"
    return None


def draw_sample(talks: Dict[int, Dict[str, Any]], seed: int = SAMPLE_SEED, per_group: int = SAMPLE_PER_GROUP,
                exclude: Iterable[int] = SMOKE_TEST_IDS, min_untitled: int = 0) -> Dict[str, Any]:
    """talks: {id: {group, subkind, words, editorial[, untitled]}}. Deterministic for a seed.
    min_untitled: force in "Untitled" talks (§4.8, the generated title) until the draw holds that many;
    0 (pilot50's draw) leaves the random sequence as it was."""
    import random
    rng = random.Random(seed)
    excluded = set(exclude)
    pools: Dict[str, List[int]] = {g: [] for g, _ in SAMPLE_GROUPS}
    for tid in sorted(talks):
        g = talks[tid]["group"]
        if g and tid not in excluded:
            pools[g].append(tid)
    chosen: Dict[str, List[int]] = {}
    for g, _ in SAMPLE_GROUPS:
        if g != "nonsermon":
            chosen[g] = sorted(rng.sample(pools[g], per_group))
            continue
        sub = {k: [t for t in pools[g] if talks[t]["subkind"] == k] for k in NONSERMON_SUBKINDS}
        for k in sub:
            rng.shuffle(sub[k])
        picked: List[int] = []
        while len(picked) < per_group and any(sub.values()):
            for k in NONSERMON_SUBKINDS:
                if sub[k] and len(picked) < per_group:
                    picked.append(sub[k].pop())
        chosen[g] = sorted(picked)

    forced: List[Dict[str, Any]] = []
    everyone = [t for ts in chosen.values() for t in ts]
    # At least one of the longest talks (§2 max 6,859 words; the §6 100k-token gate).
    by_len = sorted((t for t in talks if t not in excluded), key=lambda t: (-talks[t]["words"], t))
    longest = by_len[:LONGEST_N]
    if not set(longest) & set(everyone):
        pick = next(t for t in by_len if talks[t]["group"])  # the longest talk that is in a group
        forced.append(_force(chosen, talks, pick, rng, "one of the longest talks" if pick in longest
                             else f"the longest talk in any group ({talks[pick]['words']} words)", forced))
        everyone = [t for ts in chosen.values() for t in ts]
    # At least one official preview or kicker that is an editorial note.
    if not any(talks[t]["editorial"] for t in everyone):
        pick = rng.choice(sorted(t for t in talks if talks[t]["editorial"] and talks[t]["group"] and t not in excluded))
        forced.append(_force(chosen, talks, pick, rng, "an editorial-note preview or kicker", forced))
    # At least min_untitled "Untitled" talks (pilot200, 2026-12-02): a drawn Untitled talk is never swapped out.
    while min_untitled:
        everyone = [t for ts in chosen.values() for t in ts]
        have = [t for t in everyone if talks[t].get("untitled")]
        if len(have) >= min_untitled:
            break
        cands = sorted(t for t in talks if talks[t].get("untitled") and talks[t]["group"] and t not in excluded
                       and t not in everyone)
        if not cands:
            break
        forced.append(_force(chosen, talks, rng.choice(cands), rng, f"at least {min_untitled} Untitled talks", forced,
                             protect=set(have)))
    return {"chosen": chosen, "forced": forced, "longest": longest,
            "pool_sizes": {g: len(p) for g, p in pools.items()}}


def _force(chosen: Dict[str, List[int]], talks: Dict[int, Dict[str, Any]], pick: int, rng, why: str,
           already: List[Dict[str, Any]], protect: Iterable[int] = ()) -> Dict[str, Any]:
    """Put pick in its group in place of a drawn talk. Never swaps out a talk
    forced in earlier; in the non-sermon group it replaces a talk of the same
    sub-kind when there is one, so the round-robin's spread stays as it was."""
    g = talks[pick]["group"]
    keep = {f["talk_id"] for f in already} | set(protect)
    cands = [t for t in chosen[g] if t not in keep]
    if g == "nonsermon":
        same = [t for t in cands if talks[t]["subkind"] == talks[pick]["subkind"]]
        cands = same or cands
    out = rng.choice(cands)
    chosen[g] = sorted([t for t in chosen[g] if t != out] + [pick])
    return {"talk_id": pick, "group": g, "replaced": out, "why": why}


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
    attempt): the engine runs an interrupted step again (PILOT_V5: 48 raw-,
    8 save-, 1 claim- re-runs), and a re-run `release-` must not count the same
    failure twice and park the talk on one real failure (v9 review S1).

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


def thread_usage(thread_id: Optional[str], logs: Path, sessions: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Time and usage of one agent session, from T3's provider log for its thread
    (events.<thread id, ':' as '-'>.log), or (v10) the minimal agent's own log in the
    work folder's sessions/ (events.<session>.log, the same line format; its requests
    are counted from the assistant messages, as it has no stream events). None when
    there's no log."""
    if not thread_id:
        return None
    name = f"events.{thread_id.replace(':', '-')}.log"
    path = next((d / name for d in (logs, sessions) if d is not None and (d / name).is_file()), None)
    if path is None:
        return None
    out: Dict[str, Any] = {"requests": 0, "largest_request_tokens": 0, "duration_ms": None,
                           "output_tokens": None, "cost_usd": None, "five_hour_utilization": [],
                           "tools": [], "mentions_measured": False, "cache_creation_input_tokens": None,
                           "cache_read_input_tokens": None, "input_tokens": None, "thinking_tokens": None}
    by_message: Dict[str, int] = {}  # assistant message id -> request size (logs without stream events)
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if str(DEFAULT_MEASURED) in line:
                out["mentions_measured"] = True
            i = line.find("{")
            if i < 0 or ('"message_start"' not in line and '"result"' not in line and "rate_limit_info" not in line
                         and '"tool_use"' not in line and '"usage"' not in line):
                continue
            try:
                payload = (json.loads(line[i:]).get("event") or {}).get("payload") or {}
            except json.JSONDecodeError:
                continue
            ev = payload.get("event") or {}
            if payload.get("type") == "assistant":
                msg = payload.get("message") or {}
                u = msg.get("usage") or {}
                if u and not payload.get("parent_tool_use_id"):
                    by_message[msg.get("id") or str(len(by_message))] = sum(
                        int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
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
                ru = payload.get("usage") or {}
                out["duration_ms"] = payload.get("duration_ms")
                out["output_tokens"] = ru.get("output_tokens")
                out["cost_usd"] = payload.get("total_cost_usd")
                for k in ("cache_creation_input_tokens", "cache_read_input_tokens", "input_tokens"):
                    out[k] = ru.get(k)
                out["thinking_tokens"] = (ru.get("output_tokens_details") or {}).get("thinking_tokens")
            rl = payload.get("rate_limit_info") or {}
            five = ((rl.get("unifiedWindows") or {}).get("five_hour") or {}).get("utilization")
            if five is not None:
                out["five_hour_utilization"].append(five)
    if out["requests"] == 0 and by_message:
        out["requests"] = len(by_message)
        out["largest_request_tokens"] = max(by_message.values())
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


def cmd_usage_reset(logs: Optional[Path] = None, now: Optional[float] = None,
                    sessions: Optional[Path] = None) -> Dict[str, Any]:
    """When the subscription's usage block ends (§7 usage waits, v9 review B3).
    v10: `sessions` (the work folder's sessions/, where the `agent` command logs
    each `claude -p` stream in the same line format) is read too: the minimal
    agent's calls never reach T3's provider logs.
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
    paths = [p for d in (logs, sessions) if d is not None and d.is_dir() for p in d.glob("events.*.log")]
    if paths:
        for path in paths:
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


# ---------------------------------------------------------------------------
# The minimal agent step (workflow v10): one `claude -p` call per talk
# ---------------------------------------------------------------------------
# v9 ran each talk as a T3 agent session: the full Claude Code harness (~25k tokens of system prompt and tools),
# a Read of the input, a ToolSearch for the submit tool and the submit, about 4 requests and ~270k tokens per talk.
# From v10 the workflow's agent step runs `talk_metadata.py agent`, which makes one `claude -p` call on the Pro
# login: prompt_vN.md as the whole system prompt (it replaces Claude Code's), the talk's input file in the user
# message, no tools but the structured-output one, no MCP, no settings, no slash commands, and the talk's §5 schema
# as `--json-schema` (the same per-talk shape the workflow's `returns` checks). Never `--bare` (API keys only) and
# never ANTHROPIC_API_KEY: the call runs in a clean environment that has neither.

CLAUDE_BIN = Path.home() / ".local" / "bin" / "claude"
AGENT_TIMEOUT_SECONDS = 15 * 60  # the v9 agent timeout (§7)
SESSIONS = "sessions"  # <work>/sessions/events.<session>.log: each call's stream-json, one `[stamp] MINIMAL: …` line per message
# The environment the call gets, and nothing else from the caller's (a T3 server, or a Claude session, sets
# CLAUDE_CODE_* and T3CODE_* variables that change what claude does: a session-title request, the entrypoint).
CLAUDE_ENV_KEEP = ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TZ", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME")
CLAUDE_ENV_SET = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",  # no CLAUDE.md from the cwd or its parents
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",  # no memory index
    "DISABLE_AUTOUPDATER": "1",  # the binary doesn't change under a running batch
}
# Where the prompt goes (--framing; PILOT_MINIMAL.md "Fallback framing"):
# - system (the default, PR #48): prompt_vN.md is the whole system prompt; the user message is the talk.
# - user: v9's brief as the user message (the prompt, "---", the talk line, as T3's agents got it), with the
#   input file in full where v9 said to Read it; the system prompt is one neutral line (the CLI still puts its
#   identity line before it).
FRAMINGS = ("system", "user")
# The thinking effort (--effort; PILOT_MINIMAL.md "Effort max"): EFFORT (high, PR #48) unless the run asks for max.
# The level used is in each call's sessions/ log (`minimal.start`), and validate records it in provenance.effort.
EFFORTS = ("high", "max")
USER_FRAMING_SYSTEM_PROMPT = "You fill in metadata for General Conference talks."


def _js_nullable(t: Dict[str, Any]) -> Dict[str, Any]:
    return {"anyOf": [t, {"type": "null"}]}


def talk_json_schema(generate: Iterable[str]) -> Dict[str, Any]:
    """The §5 result for one talk as a closed JSON Schema: the shape of the workflow's
    `talkResult(generate)` (v4), field for field. The preview and kicker groups are
    required for every talk; `topics` and `title` only when `generate` lists them;
    `content_type_reason` is optional; no other key is allowed, here or in a
    question or a story."""
    gen = set(generate)
    s = {"type": "string"}
    num = {"type": "number"}
    props: Dict[str, Any] = {
        "talk_id": num,
        "official_preview_kind": {"type": "string", "enum": PREVIEW_KINDS},
        "official_kicker_kind": {"type": "string", "enum": KICKER_KINDS},
        "content_type": {"type": "string", "enum": CONTENT_TYPES},
        "content_type_reason": _js_nullable(s),
        "read_for_speaker": {"type": "boolean"},
        "text_problems": {"type": "array", "items": {"type": "string", "enum": TEXT_PROBLEMS}},
        "kicker": _js_nullable(s),
        "kicker_source": _js_nullable(s),
        "kicker_paragraphs": {"type": "array", "items": num},
    }
    if "topics" in gen:
        props["topics"] = {"type": "array", "items": s}
    if "title" in gen:
        props["title"] = _js_nullable(s)
    props.update({
        "preview": _js_nullable(s),
        "preview_paragraphs": {"type": "array", "items": num},
        "likely_questions": {"type": "array", "items": {
            "type": "object", "properties": {"q": s, "evidence": num}, "required": ["q", "evidence"],
            "additionalProperties": False}},
        "stories": {"type": "array", "items": {
            "type": "object",
            "properties": {"label": s, "kind": {"type": "string", "enum": STORY_KINDS}, "paragraph": num, "quote": s},
            "required": ["label", "kind", "paragraph", "quote"], "additionalProperties": False}},
        "search_terms": {"type": "array", "items": s},
        "skipped": {"type": "object", "additionalProperties": s},
    })
    return {"type": "object", "properties": props,
            "required": [k for k in props if k != "content_type_reason"], "additionalProperties": False}


def agent_message(input_text: str, tid: int, errors: Iterable[str] = (), previous: Any = None,
                  framing: str = "system", prompt: Optional[str] = None) -> str:
    """The user message: the talk's input file in full (the prompt's "the end of this
    brief names it"), then, on a retry, the errors and the previous answer exactly as
    v9's brief gave them (§3 Retries). With framing `user` it is v9's brief: the
    prompt, "---", then v9's talk line with "Read <work>/inputs/<id>.json … and submit
    the result" turned into "here is inputs/<id>.json in full" and the submit tool named."""
    errors = list(errors)
    if framing == "user":
        if prompt is None:
            raise ValueError("framing user needs the prompt")
        lines = [
            prompt.rstrip(),
            "",
            "---",
            "",
            f"Your talk: talk_id {tid}. Here is inputs/{tid}.json in full; submit the result with StructuredOutput.",
            "",
            "```json",
            input_text.rstrip("\n"),
            "```",
        ]
    elif framing == "system":
        lines = [
            f"Your talk: talk_id {tid}. Its input file, inputs/{tid}.json, is below in full; it is your only source. "
            "There is no file to read and no tool but StructuredOutput: submit the result with it.",
            "",
            "```json",
            input_text.rstrip("\n"),
            "```",
        ]
    else:
        raise ValueError(f"unknown framing {framing!r}")
    if errors:
        lines += ["", "This is a retry. Your previous answer for this talk failed these checks:"]
        lines += [f"- {e}" for e in errors]
        if previous is not None:
            lines += ["", "Your previous answer:", "```json",
                      previous if isinstance(previous, str) else json.dumps(previous, indent=1, ensure_ascii=False),
                      "```", "", "Keep every field that passed; change only what these errors name. "
                      "Submit the whole answer again."]
        else:
            lines += ["", "Fix every one."]
    return "\n".join(lines)


def claude_env(environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    environ = os.environ if environ is None else environ
    env = {k: environ[k] for k in CLAUDE_ENV_KEEP if k in environ}
    env.update(CLAUDE_ENV_SET)
    return env


def claude_args(claude: Path, prompt_file: Path, schema: Dict[str, Any], framing: str = "system",
                effort: str = EFFORT) -> List[str]:
    """The call (every flag checked against `claude --help`, 2.1.332; `--system-prompt-file`
    is accepted though the help lists only `--system-prompt`; `--effort` takes low, medium,
    high, xhigh, max). The message goes on stdin.
    Framing `user`: the prompt is in the message, the system prompt one neutral line."""
    system = (["--system-prompt", USER_FRAMING_SYSTEM_PROMPT] if framing == "user"
              else ["--system-prompt-file", str(prompt_file)])
    return [str(claude), "-p",
            "--model", MODEL, "--effort", effort,
            *system,
            "--tools", "",
            "--strict-mcp-config",
            "--setting-sources", "",
            "--disable-slash-commands",
            "--no-session-persistence",
            "--output-format", "stream-json", "--verbose",
            "--json-schema", json.dumps(schema, separators=(",", ":"))]


def _text_of(msg: Dict[str, Any]) -> str:
    content = (msg.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    return " ".join(c.get("text", "") for c in content or [] if isinstance(c, dict) and c.get("type") == "text")


def _clip(s: str, n: int = 300) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def classify_call(msgs: List[Dict[str, Any]], returncode: Optional[int], stderr: str, timed_out: bool,
                  timeout: int) -> Dict[str, Any]:
    """One call's outcome from its stream-json messages. `done` with the structured
    output, or `failed` with a reason worded like T3's agent reasons, so the
    workflow's v9 classification reads it unchanged (USAGE_RE, TALK_FAILURE_RE):

    - usage: a `rate_limit_event` or an `api_error_params.rate_limit_info` showing
      a window `rejected`, `api_error` usage_limit_reached, or `error` rate_limit
      (the CLI's own usage-limit message; a 429 throttle reads the same and is
      waited out the same way): "…cut short: Claude usage limit reached …"
    - overloaded / server errors: "…cut short: API Error: … (overloaded)"
    - the timeout: "…stopped: it was not done after 15m" (counted against the talk)
    - no valid structured output after the CLI's retries
      (error_max_structured_output_retries): "the agent's result did not fit: …"
    - context overflow: "…cut short: … context window …"
    - a success with no structured output: "the agent did not return a result: …"
    - claude never started (no init): "the agent could not be started: …"
    - anything else (connection errors, login): "…cut short: <text>" (an outage)."""
    result = next((m for m in reversed(msgs) if m.get("type") == "result"), None)
    init = next((m for m in msgs if m.get("type") == "system" and m.get("subtype") == "init"), None)
    errs = [m for m in msgs if m.get("type") == "assistant"
            and (m.get("error") or m.get("api_error") or m.get("is_api_error_message"))]
    rejected = [i for m in msgs for i in _rate_limit_infos(m)
                if i.get("status") == "rejected" or _blocked_until(i) is not None]
    err_text = _clip(" ".join(_text_of(m) for m in errs)) or ""
    res_text = _clip((result or {}).get("result") or "") if (result or {}).get("is_error") else ""
    text = err_text or res_text or _clip(stderr[-600:]) or (f"claude exited with code {returncode}" if returncode else "")
    info = max(rejected, key=lambda i: _blocked_until(i) or 0) if rejected else None
    if (result and result.get("subtype") == "success" and not result.get("is_error")
            and isinstance(result.get("structured_output"), dict)):
        return {"outcome": "done", "value": result["structured_output"]}
    if info or any(m.get("api_error") == "usage_limit_reached" or m.get("error") == "rate_limit" for m in errs):
        reset = _blocked_until(info) if info else None
        return {"outcome": "failed", "kind": "usage", "rate_limit_info": info,
                "reason": f"the agent's turn was cut short: Claude usage limit reached: {text or 'rate limit'}"
                          + (f" (resets at {reset})" if reset else "")}
    if timed_out:
        span = f"{timeout // 60}m" if timeout % 60 == 0 else f"{timeout}s"
        return {"outcome": "failed", "kind": "timeout", "reason": f"the agent's turn was stopped: it was not done after {span}"}
    if result and result.get("subtype") == "error_max_structured_output_retries":
        why = _clip("; ".join(map(str, result.get("errors") or [])) or res_text or "no valid structured output")
        return {"outcome": "failed", "kind": "talk", "reason": f"the agent's result did not fit: {why}"}
    kinds = {m.get("error") for m in errs} | {m.get("api_error") for m in errs}
    low = text.lower()
    if "message_over_context_limit" in kinds or "context window" in low or "prompt is too long" in low:
        return {"outcome": "failed", "kind": "talk", "reason": f"the agent's turn was cut short: {text} (context window)"}
    if kinds & {"overloaded", "server_error"} or "overloaded" in low or "529" in low:
        return {"outcome": "failed", "kind": "outage", "reason": f"the agent's turn was cut short: API Error: {text} (overloaded)"}
    if result and result.get("subtype") == "success" and not result.get("is_error"):
        return {"outcome": "failed", "kind": "talk",
                "reason": "the agent did not return a result: its turn ended with no StructuredOutput call"}
    if init is None:
        return {"outcome": "failed", "kind": "outage",
                "reason": f"the agent could not be started: {text or 'claude printed nothing'}"}
    return {"outcome": "failed", "kind": "outage", "reason": f"the agent's turn was cut short: {text or 'no result'}"}


def _log_line(f, payload: Dict[str, Any]) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    f.write(f"[{stamp}] MINIMAL: {json.dumps({'event': {'payload': payload}}, ensure_ascii=False)}\n")
    f.flush()


def session_usage(msgs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Tokens of one call, from its stream: each request's size (by message id) and the
    result's totals. List price is the CLI's own `total_cost_usd` (Haiku 5.5: input
    $0.10/M, 1-hour cache write $0.20/M, cache read $0.01/M, output $0.50/M)."""
    sizes: Dict[str, int] = {}
    for m in msgs:
        if m.get("type") == "assistant":
            msg = m.get("message") or {}
            u = msg.get("usage") or {}
            sizes[msg.get("id") or str(len(sizes))] = sum(
                int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    result = next((m for m in reversed(msgs) if m.get("type") == "result"), None) or {}
    u = result.get("usage") or {}
    return {"requests": len(sizes), "largest_request_tokens": max(sizes.values(), default=0),
            "input_tokens": u.get("input_tokens"), "cache_creation_input_tokens": u.get("cache_creation_input_tokens"),
            "cache_read_input_tokens": u.get("cache_read_input_tokens"), "output_tokens": u.get("output_tokens"),
            "thinking_tokens": (u.get("output_tokens_details") or {}).get("thinking_tokens"),
            "cost_usd": result.get("total_cost_usd"), "duration_ms": result.get("duration_ms"),
            "num_turns": result.get("num_turns")}


def session_effort(work: "Work", thread_id: Optional[str]) -> Optional[str]:
    """The effort an agent step's call used, from its sessions/ log's `minimal.start` (api 11); None for a
    v9 harness thread, a log from before api 11 (those calls all ran at EFFORT), or no log."""
    if not thread_id or not str(thread_id).startswith("minimal-"):
        return None
    log = work.root / SESSIONS / f"events.{thread_id}.log"
    try:
        with open(log, encoding="utf-8") as f:
            first = f.readline()
        payload = json.loads(first.split(" MINIMAL: ", 1)[1])["event"]["payload"]
    except (OSError, IndexError, ValueError, KeyError, TypeError):
        return None
    eff = payload.get("effort") if payload.get("type") == "minimal.start" else None
    return eff if isinstance(eff, str) else None


def cmd_agent(work: Work, run: str, attempt: int, tid: int, errors: Iterable[str] = (), previous: Any = None,
              claude: Optional[Path] = None, timeout: int = AGENT_TIMEOUT_SECONDS,
              framing: str = "system", effort: str = EFFORT) -> Dict[str, Any]:
    """One talk, one `claude -p` call (workflow v10's agent step). Prints
    {outcome: done, value, session, model_actual, usage} or {outcome: failed,
    reason, kind, session, rate_limit_info, usage}; it fails as a command only on a
    missing input or a prompt that doesn't match the manifest. The stream goes to
    sessions/events.<session>.log as it arrives (usage-reset reads the rate-limit
    events there, report the tokens), and the call is stopped at `timeout`."""
    import signal
    import subprocess
    import threading

    manifest = read_json(work.manifest)
    prompt_file = work.root / manifest["prompt_file"]
    sha = sha256_bytes(prompt_file.read_bytes())
    if sha != manifest.get("prompt_sha256"):
        raise SystemExit(f"prompt hash {sha} != manifest {manifest.get('prompt_sha256')}")
    input_text = work.input(tid).read_text(encoding="utf-8")
    generate = json.loads(input_text).get("generate") or []
    if framing not in FRAMINGS:
        raise SystemExit(f"unknown framing {framing!r}")
    if effort not in EFFORTS:
        raise SystemExit(f"unknown effort {effort!r}")
    message = agent_message(input_text, tid, errors, previous, framing,
                            prompt_file.read_text(encoding="utf-8") if framing == "user" else None)
    sessions = work.root / SESSIONS
    sessions.mkdir(parents=True, exist_ok=True)
    session = f"minimal-{run}-{tid}-a{attempt}-{int(time.time() * 1000)}"
    args = claude_args(claude or CLAUDE_BIN, prompt_file, talk_json_schema(generate), framing, effort)
    msgs: List[Dict[str, Any]] = []
    err_chunks: List[str] = []
    started = time.time()
    with open(sessions / f"events.{session}.log", "a", encoding="utf-8") as log:
        _log_line(log, {"type": "minimal.start", "talk_id": tid, "run": run, "attempt": attempt,
                        "args": args[:-1] + ["<schema>"], "message_sha256": sha256_bytes(message.encode("utf-8")),
                        "message_chars": len(message), "prompt_sha256": sha, "framing": framing,
                        "effort": effort})
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=str(sessions), env=claude_env(), start_new_session=True)

        def kill() -> None:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                except (ProcessLookupError, PermissionError):
                    return
                try:
                    proc.wait(5)
                    return
                except subprocess.TimeoutExpired:
                    continue

        def on_term(signum, frame):  # the workflow's execFile timeout: never leave claude running
            kill()
            raise SystemExit(f"stopped by signal {signum}")

        old = signal.signal(signal.SIGTERM, on_term)

        def read_out() -> None:
            for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    m = json.loads(line)
                except json.JSONDecodeError:
                    m = {"type": "minimal.unparsed", "line": line[:2000]}
                msgs.append(m)
                _log_line(log, m)

        def read_err() -> None:
            for raw in proc.stderr:
                err_chunks.append(raw.decode("utf-8", "replace"))
                del err_chunks[:-50]

        readers = [threading.Thread(target=read_out, daemon=True), threading.Thread(target=read_err, daemon=True)]
        for t in readers:
            t.start()
        timed_out = False
        try:
            try:
                proc.stdin.write(message.encode("utf-8"))
                proc.stdin.close()
            except BrokenPipeError:
                pass
            try:
                proc.wait(timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                kill()
        finally:
            if proc.poll() is None:
                kill()
            signal.signal(signal.SIGTERM, old)
        for t in readers:
            t.join(10)
        out = classify_call(msgs, proc.returncode, "".join(err_chunks), timed_out, timeout)
        init = next((m for m in msgs if m.get("type") == "system" and m.get("subtype") == "init"), {})
        models = [((m.get("message") or {}).get("model")) for m in msgs if m.get("type") == "assistant"]
        out.update(session=session, model_actual=next((x for x in reversed(models) if x), None) or init.get("model"),
                   api_key_source=init.get("apiKeySource"), usage=session_usage(msgs),
                   wall_s=round(time.time() - started, 1), returncode=proc.returncode)
        _log_line(log, {"type": "minimal.end", **{k: v for k, v in out.items() if k != "value"}})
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
    # §6 (v4): what validate discarded from the final answers, by field and reason, with the talks.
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

    # Stories (§6, prompt_version 5): a story that shares its starting paragraph with an earlier story of the
    # same answer counts once per extra story (119 in v4: 7 stories in 3 paragraphs = 4). v4 had 11 on the 50,
    # v3 run 1 2, run 2 6, v2 6.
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
            u = thread_usage(a["thread_id"], logs, work.root / SESSIONS)
            if u:
                sessions.append({"talk_id": tid, "attempt": a["attempt"], **u})
    util = [x for s in sessions for x in s["five_hour_utilization"]]
    biggest = max(sessions, key=lambda s: s["largest_request_tokens"], default=None)
    # §7 unknown 5, per session: only Read (of its own input), ToolSearch and the submit tool; never the
    # measured folder. With overlapping agents (workflow v8) this is the per-talk check; the hash is per batch.
    allowed = {"Read", "ToolSearch", "StructuredOutput"}  # StructuredOutput: the minimal agent's only tool (v10)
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
            # v10: token totals per session (the result's usage), for the cost per talk
            "tokens_per_session": {k: _quantiles([s[k] for s in sessions if s.get(k) is not None])
                                   for k in ("cache_creation_input_tokens", "cache_read_input_tokens",
                                             "input_tokens", "output_tokens", "thinking_tokens")},
            "five_hour_utilization_seen": [min(util), max(util)] if util else None,
        },
    }


# The top-level folders the workflow and this script write during a run (§7). An agent changes none of them
# without it showing in its provider log's tool calls (`report`'s `tools`), which are the check there.
WORKFLOW_OUTPUT_DIRS = ("raw", "final", "failed", "claims", "runs", "agent_failures", "sessions")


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
# labels / sample / score-labels / testwork / version
# ---------------------------------------------------------------------------

# Raised when the workflow needs a command or output this script didn't have
# before; the workflow refuses to start against an older script.
# 4: claim validates a waiting raw/ first and gives a retry its previous answer; prompt_version 1.
# 5: claim's jobs carry `generate` (the workflow builds each talk's `returns` schema from it).
# 6: `hash --without-outputs` (workflow v8's batch-wide hash check, §7).
# 9: `agent` (workflow v10's minimal agent step: one `claude -p` call per talk); usage-reset and report read
#    the work folder's sessions/ logs; hash --without-outputs leaves out sessions/
# 10: `agent --framing system|user` (where the prompt goes; PILOT_MINIMAL.md "Fallback framing")
# 11: `agent --effort high|max` (PILOT_MINIMAL.md "Effort max"); validate's provenance.effort is the call's own
SCRIPT_API = 11  # 7: validate's `already` verdicts carry the stored record's `run_id`, `attempt`, `thread_id` (workflow v9, PILOT_V5 1386)
# 8: `usage-reset`; release takes several --run and --attempt (a failure counted once per run and attempt);
#    `version` reports surname_words (workflow v9, the v9 review)

LABELS_TEXT_SOURCE = (
    "build_inputs(): exactly the text `prepare` writes to inputs/<id>.json, so Haiku and the measurement "
    "read the same thing. Official preview and kicker come from core db talk_metadata (html-unescaped), "
    "paragraphs from content db via process_talk_paragraphs. The stored kickers still have the glued-text "
    "extraction bug that PR #29 fixed in code (and #32's footnote fix is pending): they change only when the "
    "build reruns. After that, rerun `labels` and `prepare`; score-labels flags a label whose input_sha256 "
    "no longer matches the talk's input. Matching ignores parenthetical or glued scripture citations "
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
    """Every GC talk (or ids) through build_inputs, with its measured labels,
    the input's sha256, words, non-sermon kind and sample group."""
    for tid, inp, err in build_inputs(gc_talk_ids() if ids is None else ids):
        if err:
            yield {"talk_id": tid, "error": err}
            continue
        lab = measure_labels(inp)
        ns = nonsermon_kind(inp, lab)
        yield {
            "talk_id": tid, "inp": inp, "labels": lab, "input_sha256": sha256_bytes(dump(inp)),
            "words": talk_words(inp), "nonsermon": ns, "group": sample_group(inp, lab, ns),
            "subkind": ns or ("editorial_note" if group_editorial(lab) else None),
            "editorial": "editorial_note" in (lab.get("preview_kind"), lab.get("kicker_kind")),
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
    """Measured labels and the sample stay out of the agents' project folder,
    where a full-access agent could read them and bias the label check."""
    p, root = Path(path).resolve(), work.root.resolve()
    if p == root or root in p.parents:
        raise SystemExit(f"{path} is inside the work folder {work.root}; measured labels and the sample go outside it "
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


def cmd_sample(work: Work, measured: Path = DEFAULT_MEASURED, seed: int = SAMPLE_SEED,
               out_path: Optional[Path] = None, per_group: int = SAMPLE_PER_GROUP,
               base: Optional[Path] = None, exclude_from: Iterable[Path] = (), min_untitled: int = 0) -> Dict[str, Any]:
    """Draw the §6 pilot sample (10 talks per group) and write <measured>/sample/pilot50.json,
    plus nonsermons.json beside it with every talk the non-sermon heuristic found.

    With `base` (an earlier sample, e.g. pilot50.json): draw `per_group` more per group the same way
    (draw_sample, same groups, round-robin and forcing), leaving out the base's talks, the smoke-test
    talks and every talk in the `exclude_from` files, and write both sets to out_path, each row marked
    with its `set` (the base file's stem, or "new"). nonsermons.json is left as it is."""
    if base is not None and out_path is None:
        raise SystemExit("sample --base needs --out (the base sample is never overwritten)")
    out_path = outside_work(work, out_path or Path(measured) / "sample" / "pilot50.json")
    base_doc = read_json(Path(base)) if base is not None else None
    if base_doc is not None and Path(base).resolve() == Path(out_path).resolve():
        raise SystemExit("sample --out must differ from --base")
    base_ids = list(base_doc["ids"]) if base_doc else []
    other_ids: Dict[str, List[int]] = {str(f): list(read_json(Path(f))["ids"]) for f in exclude_from}
    excluded = sorted(set(SMOKE_TEST_IDS) | set(base_ids) | {t for ids in other_ids.values() for t in ids})
    talks, info = {}, {}
    for t in survey():
        if "error" in t:
            continue
        tid, inp = t["talk_id"], t["inp"]
        talks[tid] = {k: t[k] for k in ("group", "subkind", "words", "editorial")}
        if inp.get("title") == UNTITLED:
            talks[tid]["untitled"] = True
        info[tid] = {"date": inp.get("date"), "title": inp.get("title"), "speaker": inp.get("speaker_name"),
                     "words": t["words"], "nonsermon": t["nonsermon"], "group": t["group"], "subkind": t["subkind"],
                     "preview_kind": t["labels"]["preview_kind"], "kicker_kind": t["labels"]["kicker_kind"],
                     "preview_pattern": t["labels"].get("preview_pattern"),
                     "official_missing": inp["official_missing"]}
    drawn = draw_sample(talks, seed, per_group, exclude=excluded, min_untitled=min_untitled)
    rows = [{"talk_id": tid, **info[tid]} for g, _ in SAMPLE_GROUPS for tid in drawn["chosen"][g]]
    from collections import Counter
    doc = {
        "seed": seed,
        "generated_at": now_iso(),
        "label_heuristic_version": LABEL_HEURISTIC_VERSION,
        "per_group": per_group,
        "excluded": list(SMOKE_TEST_IDS) if base_doc is None and not other_ids else excluded,
        "groups": [{"group": g, "definition": d, "pool": drawn["pool_sizes"][g], "ids": drawn["chosen"][g]}
                   for g, d in SAMPLE_GROUPS],
        "no_group": sum(1 for t in talks.values() if not t["group"]),
        "forced": drawn["forced"],
        "longest_talks": [{"talk_id": t, "words": talks[t]["words"], "group": talks[t]["group"]} for t in drawn["longest"]],
        "ids": [r["talk_id"] for r in rows],
        "talks": rows,
    }
    if base_doc is not None:
        name = Path(base).stem
        new_ids = doc["ids"]
        doc = {
            "seed": seed,
            "generated_at": doc["generated_at"],
            "label_heuristic_version": LABEL_HEURISTIC_VERSION,
            "method": f"the {name} talks, plus {per_group} new talks per group drawn by draw_sample (the §6 groups, "
                      f"round-robin over the non-sermon sub-kinds, forcing; at least {min_untitled} Untitled talks) "
                      f"with seed {seed}, leaving out "
                      f"the {name} talks, the smoke-test talks and every talk in: {', '.join(other_ids) or 'nothing else'}",
            "sets": {name: base_ids, "new": new_ids},
            "base": {"path": str(base), "seed": base_doc.get("seed"), "per_group": base_doc.get("per_group"),
                     "groups": base_doc.get("groups")},
            "new": dict({k: doc[k] for k in ("per_group", "excluded", "groups", "no_group", "forced", "longest_talks")},
                        min_untitled=min_untitled),
            "untitled": {name: [r["talk_id"] for r in base_doc["talks"] if r.get("title") == UNTITLED],
                         "new": [r["talk_id"] for r in rows if r.get("title") == UNTITLED]},
            "ids": base_ids + new_ids,
            "talks": [dict(r, set=name) for r in base_doc["talks"]] + [dict(r, set="new") for r in rows],
        }
        write_atomic(out_path, dump(doc))
        return {"path": str(out_path), "seed": seed, "ids": new_ids, "forced": drawn["forced"],
                "groups": {g["group"]: g["ids"] for g in doc["new"]["groups"]}, "untitled": doc["untitled"]}
    write_atomic(out_path, dump(doc))
    ns = [{"talk_id": tid, **i} for tid, i in sorted(info.items()) if i["nonsermon"]]
    write_atomic(out_path.parent / "nonsermons.json", dump({
        "definition": "nonsermon_kind() in scripts/talk_metadata.py; first match of sustaining, report, "
                      "read_for_speaker, brief_remarks",
        "counts": dict(Counter(i["nonsermon"] for i in ns)), "talks": ns}))
    return {"path": str(out_path), "seed": seed, "ids": doc["ids"], "forced": drawn["forced"],
            "groups": {g["group"]: g["ids"] for g in doc["groups"]}}


def cmd_score_labels(work: Work, measured: Path = DEFAULT_MEASURED, labels_path: Optional[Path] = None,
                     ids: Optional[List[int]] = None) -> Dict[str, Any]:
    """Compare Haiku's official_*_kind labels in final/ and failed/ (every attempt,
    provenance.earlier_attempts included) with the measured labels (§6 label
    check) and list every disagreement for hand reading."""
    labels_path = labels_path or Path(measured) / "labels.json"
    doc = read_json(labels_path)
    labels = doc["labels"]
    pool = work.input_ids() if ids is None else ids
    tally = {f: {"final": {"agree": 0, "disagree": 0}, "all_attempts": {"agree": 0, "disagree": 0}}
             for f in ("preview", "kicker")}
    confusion: Dict[str, Dict[str, int]] = {"preview": {}, "kicker": {}}
    disagreements, unlabelled, stale = [], [], []
    for tid in pool:
        if not work.input(tid).exists():
            continue
        lab = labels.get(str(tid))
        atts = [a for a in _attempts(work, tid) if isinstance(a["raw"], dict)]
        if not atts:
            continue
        if lab is None:
            unlabelled.append(tid)  # no official preview or kicker: nothing to compare
            continue
        changed = lab.get("input_sha256") != work.input_sha(tid)
        if changed:
            stale.append(tid)
        last = max(a["attempt"] or 0 for a in atts)
        for a in atts:
            for f in ("preview", "kicker"):
                want = lab.get(f"{f}_kind")
                got = a["raw"].get(f"official_{f}_kind")
                gen = PREVIEW_GENERATED_FOR if f == "preview" else KICKER_GENERATED_FOR
                if want is None:
                    continue
                ok = got == want
                tally[f]["all_attempts"]["agree" if ok else "disagree"] += 1
                is_final = a["status"] == "final" or (a["attempt"] == last and a["status"] == "failed")
                if is_final:
                    tally[f]["final"]["agree" if ok else "disagree"] += 1
                    key = f"measured {want} / haiku {got}"
                    confusion[f][key] = confusion[f].get(key, 0) + 1
                if not ok:
                    disagreements.append({
                        "talk_id": tid, "field": f, "attempt": a["attempt"], "status": a["status"],
                        "haiku": got, "measured": want, "measured_basis": lab.get(f"{f}_basis"),
                        # Whether the two labels call for the same thing: generate alongside, or not.
                        "same_generate": (got in gen) == (want in gen),
                        "measured_ambiguous": lab.get("ambiguous", []),
                        "official": lab.get(f"official_{f}"), "date": lab.get("date"),
                        "input_changed_since_measured": changed,
                    })
    return {"labels": str(labels_path), "heuristic_version": doc.get("heuristic_version"),
            "tally": tally, "confusion_final": confusion, "disagreements": disagreements,
            "no_official_value": unlabelled, "input_changed_since_measured": stale}


# ---------------------------------------------------------------------------
# §6 topics control
# ---------------------------------------------------------------------------

TOPICS_CONTROL_SEED = 20261201
TOPICS_CONTROL_N = 20
TOPICS_CONTROL_FROM_YEAR = 2010
TOPICS_PRECISION_MIN = 0.60  # share of generated topics that are in the official list
TOPICS_RECALL_MIN = 0.50  # share of official topics recovered


def draw_topics_control(talks: Dict[int, Dict[str, Any]], seed: int = TOPICS_CONTROL_SEED,
                        n: int = TOPICS_CONTROL_N, exclude: Iterable[int] = ()) -> Dict[str, Any]:
    """talks: {id: {year, topics}}. The pool is every talk from 2010 on with at
    least one official topic, minus `exclude`; drawn like `sample` (sorted pool,
    random.Random(seed).sample), so the same seed gives the same talks."""
    import random
    excluded = set(exclude)
    pool = sorted(t for t, v in talks.items()
                  if v["year"] >= TOPICS_CONTROL_FROM_YEAR and v["topics"] and t not in excluded)
    return {"pool": len(pool), "ids": sorted(random.Random(seed).sample(pool, n))}


def cmd_sample_topics_control(work: Work, measured: Path = DEFAULT_MEASURED, seed: int = TOPICS_CONTROL_SEED,
                              n: int = TOPICS_CONTROL_N, out_path: Optional[Path] = None) -> Dict[str, Any]:
    """Draw the §6 topics control into <measured>/sample/topics_control.json,
    with each talk's official topics: outside both work folders, because the
    control inputs hide them. The pilot sample and smoke-test talks are left out."""
    out_path = outside_work(Work(DEFAULT_CONTROL_WORK), outside_work(work, out_path or Path(measured) / "sample" / "topics_control.json"))
    pilot = Path(measured) / "sample" / "pilot50.json"
    exclude = set(SMOKE_TEST_IDS) | (set(read_json(pilot)["ids"]) if pilot.exists() else set())
    talks, info = {}, {}
    for tid, inp, err in build_inputs(gc_talk_ids()):
        if err:
            continue
        talks[tid] = {"year": int((inp.get("date") or "0")[:4]), "topics": inp["official"]["topics"]}
        info[tid] = {"date": inp.get("date"), "title": inp.get("title"), "speaker": inp.get("speaker_name")}
    drawn = draw_topics_control(talks, seed, n, exclude)
    doc = {
        "seed": seed, "generated_at": now_iso(), "n": n, "from_year": TOPICS_CONTROL_FROM_YEAR,
        "definition": f"GC talks from {TOPICS_CONTROL_FROM_YEAR} on with at least one official topic, minus the "
                      "pilot sample (pilot50.json) and the smoke-test talks; draw_topics_control() in talk_metadata.py",
        "pool": drawn["pool"], "excluded": sorted(exclude), "ids": drawn["ids"],
        "talks": [{"talk_id": t, **info[t], "official_topics": talks[t]["topics"]} for t in drawn["ids"]],
    }
    write_atomic(out_path, dump(doc))
    return {"path": str(out_path), "seed": seed, "pool": drawn["pool"], "ids": drawn["ids"]}


def cmd_score_topics(work: Work, measured: Path = DEFAULT_MEASURED, control_path: Optional[Path] = None) -> Dict[str, Any]:
    """§6 topics control: per talk and overall, the share of generated topics
    that are in the official list (target >= 60%) and the share of official
    topics recovered (target >= 50%). Reads final/ of the control work folder;
    talks without a final answer are listed, not scored."""
    if not (work.manifest.exists() and read_json(work.manifest).get("topics_control")):
        raise SystemExit(f"{work.root} is not a topics-control folder (manifest topics_control); "
                         f"run with --work {DEFAULT_CONTROL_WORK}")
    doc = read_json(control_path or Path(measured) / "sample" / "topics_control.json")
    per, unscored = [], {}
    for t in doc["talks"]:
        tid, off = t["talk_id"], list(t["official_topics"])
        if not work.input(tid).exists():
            unscored[tid] = "no input"
            continue
        st = work.status(tid)
        if st != "final":
            unscored[tid] = st
            continue
        gen = read_json(work.final(tid)).get("topics") or []
        hit = [x for x in gen if x in off]
        per.append({"talk_id": tid, "generated": gen, "official": off, "matched": hit,
                    "in_official": round(len(hit) / len(gen), 3) if gen else None,
                    "recovered": round(len(set(hit)) / len(off), 3) if off else None})
    g = sum(len(p["generated"]) for p in per)
    o = sum(len(p["official"]) for p in per)
    m = sum(len(p["matched"]) for p in per)
    rec = sum(len(set(p["matched"])) for p in per)
    overall = {
        "talks_scored": len(per),
        "generated": g, "official": o, "matched": m,
        "in_official": round(m / g, 3) if g else None,
        "recovered": round(rec / o, 3) if o else None,
        "targets": {"in_official": TOPICS_PRECISION_MIN, "recovered": TOPICS_RECALL_MIN},
    }
    overall["pass"] = bool(g and o and overall["in_official"] >= TOPICS_PRECISION_MIN
                           and overall["recovered"] >= TOPICS_RECALL_MIN)
    return {"control": str(control_path or Path(measured) / "sample" / "topics_control.json"),
            "overall": overall, "talks": per, "not_scored": unscored}


def cmd_testwork(src: Work, out: Work, copies: int, ids: Optional[List[int]] = None) -> Dict[str, Any]:
    """A synthetic work folder for plumbing tests with a fake agent: for each
    current final/ record in src, `copies` new talks (id 900000 + 10000*k + id)
    with the same input under the new id, and fake/<id>.json holding the
    recorded answer, which passes every check. No db, no agent.

    The fake answer has the shape the workflow's `returns` schema asks of a
    real agent (§5, prompt_version 4): the discarded values put back, and a
    preview or kicker group the record never had (an answer from before v4)
    returned as null with a reason, which validate then discards."""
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
                    help=f"measured labels and the sample, outside the work folder (default {DEFAULT_MEASURED})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--ids", type=int, nargs="+", required=True)
    p.add_argument("--topics-control", action="store_true",
                   help=f"hide the official topics (§6 control); for its own --work, e.g. {DEFAULT_CONTROL_WORK}")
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
    p = sub.add_parser("sample")
    p.add_argument("--seed", type=int, default=SAMPLE_SEED)
    p.add_argument("--out", type=Path)
    p.add_argument("--per-group", type=int, default=SAMPLE_PER_GROUP)
    p.add_argument("--base", type=Path, help="an earlier sample (e.g. pilot50.json): its talks are left out of the "
                                             "draw and written alongside, marked")
    p.add_argument("--exclude-from", type=Path, nargs="*", default=[],
                   help="sample files (with `ids`) whose talks are left out, e.g. topics_control.json")
    p.add_argument("--min-untitled", type=int, default=0, help="force in Untitled talks until the draw holds this many")
    p = sub.add_parser("score-labels")
    p.add_argument("--labels", type=Path)
    p.add_argument("--ids", type=int, nargs="*")
    p = sub.add_parser("sample-topics-control")
    p.add_argument("--seed", type=int, default=TOPICS_CONTROL_SEED)
    p.add_argument("--n", type=int, default=TOPICS_CONTROL_N)
    p.add_argument("--out", type=Path)
    p = sub.add_parser("score-topics")
    p.add_argument("--control", type=Path)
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
    p = sub.add_parser("agent")
    p.add_argument("--run", required=True)
    p.add_argument("--attempt", type=int, required=True)
    p.add_argument("--job", help="JSON {errors, previous}: a retry's stored errors and previous answer (claim's job)")
    p.add_argument("--claude", type=Path, help=f"the claude executable (default {CLAUDE_BIN}); a fake in the tests")
    p.add_argument("--timeout", type=int, default=AGENT_TIMEOUT_SECONDS, help="seconds before the call is stopped")
    p.add_argument("--framing", choices=FRAMINGS, default="system",
                   help="system: the prompt is the system prompt (default); user: v9's brief as the user message")
    p.add_argument("--effort", choices=EFFORTS, default=EFFORT,
                   help=f"claude's --effort (default {EFFORT}); recorded in provenance.effort")
    p.add_argument("id", type=int)
    p = sub.add_parser("revalidate")
    p.add_argument("ids", type=int, nargs="+")
    p = sub.add_parser("cf-scan")
    p.add_argument("--ids", type=int, nargs="*")
    a = ap.parse_args(argv)
    work = Work(a.work)
    if a.cmd == "prepare":
        out: Any = cmd_prepare(work, a.ids, a.topics_control)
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
    elif a.cmd == "sample":
        out = cmd_sample(work, a.measured, a.seed, a.out, a.per_group, a.base, a.exclude_from, a.min_untitled)
    elif a.cmd == "score-labels":
        out = cmd_score_labels(work, a.measured, a.labels, a.ids)
    elif a.cmd == "sample-topics-control":
        out = cmd_sample_topics_control(work, a.measured, a.seed, a.n, a.out)
    elif a.cmd == "score-topics":
        out = cmd_score_topics(work, a.measured, a.control)
    elif a.cmd == "testwork":
        out = cmd_testwork(work, Work(a.out), a.copies, a.ids)
    elif a.cmd == "surname-words":
        out = cmd_surname_words(a.out, a.ids)
    elif a.cmd == "version":
        out = cmd_version()
    elif a.cmd == "usage-reset":
        out = cmd_usage_reset(a.provider_logs, sessions=work.root / SESSIONS)
    elif a.cmd == "agent":
        job = json.loads(a.job) if a.job else {}
        out = cmd_agent(work, a.run, a.attempt, a.id, job.get("errors") or [], job.get("previous"),
                        claude=a.claude, timeout=a.timeout, framing=a.framing,
                        effort=a.effort)
    elif a.cmd == "revalidate":
        out = cmd_revalidate(work, a.ids)
    elif a.cmd == "cf-scan":
        out = cmd_cf_scan(work, a.ids)
    else:
        out = cmd_hash(work, a.skip_written, a.without_outputs)
    print(json.dumps(out, ensure_ascii=False))
    return 1 if a.cmd == "prepare" and out["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
