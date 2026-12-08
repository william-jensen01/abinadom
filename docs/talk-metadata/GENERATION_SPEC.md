# Talk metadata generation spec (production v1)

**Production v1:**

| | |
|---|---|
| Model | Haiku 5.5, `claude-haiku-5-5` |
| Effort | `high` |
| Prompt | [prompt_v1.md](prompt_v1.md) (`prompt_version` 1) |
| Output schema | §5 (`schema_version` 1) |
| Runner | the T3 workflow `talk-meta` / `talk-batch` ([workflows/talk-meta.ts](../../workflows/talk-meta.ts), deployed to `~/.t3/workflows/`), a rolling pool of 10 agents |
| Driver | [scripts/talk_metadata/driver.py](../../scripts/talk_metadata/driver.py) |
| Checks | [scripts/talk_metadata/checks.py](../../scripts/talk_metadata/checks.py) (§5; its sha256 is each record's `checks_sha256`) |

Haiku fills in General Conference talk metadata that is missing, one agent
session per talk. Files on disk are the source of truth: the workflow reads
and writes them, and a run can stop and resume at any point. Church data is
never changed.

Any change to what Haiku is told is a new `prompt_version` (§3, skip rule).

---

## 1. Scope

The 5,911 General Conference talks (`conference_talk`, SCI release 55), the
same set the pipeline embeds. Journal of Discourses and TPJS pages are out of
scope.

**Never overwrite.** Official Church fields and saved data are never changed
or removed. Generated values go to their own fields, marked as generated,
beside the official ones.

Each official preview and kicker has a **kind**, and the kind decides
whether a generated value is kept beside it:

- The driver marks a field `missing` when it is empty (a null check).
- For a field that is present, Haiku labels its kind
  (`official_preview_kind`, `official_kicker_kind`) from the criteria below.

| Field | Kind | Generated value kept? |
|---|---|---|
| preview | `missing` | yes |
| preview | `editorial_note`: a note about the address, not its content ("Address delivered at general conference…", "(Read by …)", "Elder X delivers a message titled …") | yes, alongside |
| preview | `opening_lines`: the talk's first sentences | yes, alongside |
| preview | `pull_quote`: one sentence quoted from later in the talk | yes, alongside |
| preview | `summary`: third person, "Elder X teaches that…" | no |
| kicker | `missing` | yes |
| kicker | `editorial_note` (an editorial headnote, not a line of the talk) | yes, alongside |
| kicker | `quote`: a line from the talk, exact or lightly edited | no |
| topics | `missing` | yes |

An editorial note means "needs generating", never "remove". The search-only
fields (§4.5–4.7) have no Church equivalent and are generated for every talk.

---

## 2. The official kicker

Most official kickers are a line of the talk, copied or lightly edited; those
from 1971–1993 that aren't found in the talk are editorial headnotes. The
current convention (268 kickers, 2023–2026): one sentence (87%), median 20
words, an exact span of one paragraph (79%) or adapted from one passage
(21%: a lead-in dropped, a pronoun named, a clause trimmed, two nearby lines
joined), no ellipses or brackets, almost never from the first paragraph.
Generated kickers follow it (§4.2); the agent also returns the exact source
text, so the kicker is checkable.
[scripts/talk_metadata/kicker_test.py](../../scripts/talk_metadata/kicker_test.py)
(`--since 2023`) measures it against live Weaviate.

---

## 3. Files and contract

```
<work folder>/                 --work or $TALK_META_WORK, registered as its own T3 project
  inputs/<talk_id>.json        written by `prepare`; agents only read it
  raw/<talk_id>.json           written by the workflow from the agent's typed result
  final/<talk_id>.json         written by `validate`: the kept answer + provenance (+ fixes, advisories, discarded)
  failed/<talk_id>.json        written by `validate`: reasons, attempt, raw answer
  claims/, runs/, agent_failures/   workflow bookkeeping (§7)
  prompt_v1.md, manifest.json  the prompt copy; kind ("real" from `prepare`, "test" from `testwork`), prompt_version,
                               schema_version, model, effort, topic list hash
```

The data stays out of the repo, so agents never work in the code checkout.

### `scripts/talk_metadata/driver.py`

Run as `python scripts/talk_metadata/driver.py [--work DIR] <command>`.

Run by hand:
- `prepare --ids …`: reads the dbs and saved Church data with the pipeline's
  extractors and writes the inputs, the prompt copy and the manifest. Agents
  never open a database. (`SCI_DB_DIR` in a worktree.)
- `revalidate <ids>`: validates a `failed/` record's stored answer again
  under today's checks, keeping its provenance. A pass goes to `final/`; a
  fail rewrites `failed/` with the same retry.
- `restore-earlier <ids>`: puts back a final's earlier answer that failed
  only the speaker check and passes today, when it differs from the final
  only in `search_terms` (the replaced final is kept under provenance
  `superseded`).
- `report`: progress, failures by reason, parked talks, discards, agents in
  flight, and each session's tool calls from T3's provider logs.
- `testwork --out DIR`: a throwaway work folder for the fake-agent workflow
  tests (§7).
- `labels`: the measured official kinds (§6).
- `recheck (--all | <ids>)`: for finals whose `checks_sha256` isn't today's
  `checks.py`, runs today's checks on the kept answer. When they pass and
  keep the same answer, it stamps today's `checks_sha256` (and `rechecked`,
  with the old hash); `validated_at` stays. Otherwise it leaves the final
  alone and says why.
- `export --out DIR --sci-release N`: builds the release archive
  (`docs/ARCHITECTURE.md`) when every input has a current final checked
  under today's `checks.py` and no `raw/` or claim is left; otherwise it
  names the talks that block it (`recheck` clears the "checked under other
  checks" ones). `prompt_version`, `schema_version`, `prompt_sha256`, `model`
  and `effort` come from the finals' provenance and must agree across all of
  them, and `prompt_sha256` must be today's prompt. `source_commit` is the
  checkout's `HEAD`, which must be on a remote branch, with `checks.py` and
  the prompt unchanged from it: any commit with the same checks and prompt
  names the same rules.
  `generated_from`/`generated_to` are the UTC dates of the earliest and latest
  `generated_at`. The tarball is the same bytes on every run (sorted entries,
  uid/gid 0, every mtime the newest `validated_at`, gzip mtime 0). It only
  reads the work folder, needs manifest kind "real", and refuses a `DIR`
  inside it.

Run by the workflow: `version`, `next`, `claim`, `validate`, `release`,
`hash`, `usage-reset`. None opens a database.

- `next [--ids …]`: the pending talk ids (an empty `--ids` means none).
- `claim --run R <ids>`: validates any `raw/` answer left waiting, then
  claims the talks this run may start; gives each its attempt and the
  input's `generate`, and a retry its errors and previous answer.
- `validate <ids>`: moves each `raw/` file to `final/` or `failed/`. A check
  that crashes is a `failed/` verdict ("check crashed: …"), never a crashed
  command.
- `release --run R [--run R2 …] <ids> [--count-failure … --reason … --attempt N] [--with-raw]`:
  drops claims; counts an outright agent failure against a talk.
- `usage-reset`: when the current usage block ends (§7).
- `version`: the script api (8), `prompt_version` and `schema_version`.

### The input

- `talk_id`, title, speaker name, `speaker_title`, `speaker_surname`, date and
  session.
- The official fields, html-unescaped, to read and label but never change.
- `generate`: the always-generated fields, plus whichever official fields
  are missing, plus `title` when the title is exactly "Untitled".
- Numbered paragraphs `P1…Pn`. Trailing page-markup paragraphs
  (`end #primary`, `end #secondary`) are dropped; nothing is renumbered.
- The topic list (the 335 names in `conference_topic`), when topics are
  needed.

### The agent's job

Read `inputs/<talk_id>.json` by its absolute path, return the §5 JSON as its
typed result, change no files. The prompt opens the brief, so every agent
starts the same way.

### Skip rule, provenance, retries

- **Done** means `final/<talk_id>.json` exists and its `input_sha256`,
  `prompt_version` and `schema_version` match the current run. Anything else
  is pending. A crash, a usage block or a cancelled run loses only the talks
  in progress.
- **Provenance**, added by `validate`, never by the agent: `input_sha256`,
  `prompt_version`, `schema_version`, `prompt_sha256`, `checks_sha256` (of
  `checks.py`), the requested `model` and `effort`, the model that actually ran (from T3), run and thread ids,
  `started_at`, `generated_at`, `validated_at`, `attempt`, and any
  `earlier_attempts`.
- **Retries:** a talk that fails the checks gets one retry (`MAX_ATTEMPTS`
  2). The brief carries the errors and the previous answer as JSON: "keep
  every field that passed; change only what these errors name". After a
  second failure it stays in `failed/` (exhausted).
- **Outright agent failures** write nothing, so the talk stays pending. Only
  a failure about the talk itself counts against it (§7); two park it
  (`agent_failures/<id>.json`; `next` and `claim` leave it out; delete the
  file to try again).
- **Atomic writes:** every write goes to a temp file renamed into place, and
  running any command again is harmless.

---

## 4. Field instructions

### Rules for every field

1. Use only the talk text given. Nothing from outside knowledge.
2. Generate the fields in `generate`, plus the preview and kicker on every
   talk. Never restate or "improve" an official field. Label the official
   preview and kicker (§1). `validate` decides what is kept (§5).
3. Every claim is traceable to the text; evidence fields take paragraph
   numbers.
4. When a field can't be done honestly, return `null` (or `[]`) and a
   one-line reason in `skipped`. A skipped group keeps its keys:
   `preview: null, preview_paragraphs: []`.
5. The content type is a label only; it never switches a field off. Every
   field is judged on what the text holds. One exception: a sustaining or a
   prayer has no kicker.
6. Plain text only: no markdown, no surrounding quotation marks, no
   trailing notes.
7. Copied text is exactly as printed: same words, same order, no `…`, no
   `[ ]`, no change of capitalization.

### What validate fixes, and what it only notes

Where a slip has one right answer, `validate` fixes it and lists it under
`fixes` in `final/`:
- a topic matching the list ignoring case is stored in the list's spelling
- search terms are lowercased; duplicate terms, questions, topics and story
  labels are dropped (the first is kept)
- a question without "?" gets one
- `preview: null` without `preview_paragraphs` counts as `[]`; likewise for
  the kicker group
- a field group the labels or `generate` don't call for, and a kicker on a
  sustaining or a prayer, is discarded (§5)

Ranges are advisories: a value outside the asked range passes and is listed
under `advisories`; only the outer limit fails. A count of 0 is fine whenever
`skipped` gives a reason.

| Field | Asked | Advisory | Fails |
|---|---|---|---|
| kicker words | 12–28 | outside 12–28 | < 8 or > 40 |
| preview words | 15–35 | outside 15–35 | > 50 |
| `preview_paragraphs` | 1–3 | 4–5 | 0 or > 5 |
| likely_questions | 5–8 | 1–4 or 9–10 | > 10 |
| search_terms count | 5–15 | 3–4 or 16–18 | < 3 or > 18 |
| term length | ≤ 5 words | 6–8 words | 9+ words |
| topics | 2–6 | 1, or 7–8 | > 8 |
| story label / quote | 3–8 / 5–20 words | outside | never |

Hard checks run only on kept fields: the kicker source and story quotes are
exact copies, the kicker overlap is ≥ 85%, topics are on the list, paragraph
numbers exist, the official labels agree with the input's `missing`, the
preview starts with the speaker's title and surname, no speaker name, year
or generic term in the search terms, a kept group is returned, the title
checks, and `read_for_speaker` / `other` are consistent.

The exact-copy and overlap checks drop Unicode format characters (category
Cf: U+FEFF, soft hyphen, zero-width and bidi marks) on both sides first.
They are invisible, so this doesn't loosen the check.

### 4.1 `content_type` (always)

| Value | Use when |
|---|---|
| `sermon` | The speaker develops a gospel message. Most talks. |
| `sustaining` | Presenting officers for a sustaining vote, or releasing them. |
| `report` | An audit committee report, statistical report, or announcement of facts. |
| `read_for_speaker` | Someone else reads the speaker's address. Classify the address, and set `read_for_speaker: true`. |
| `brief_remarks` | A welcome, introduction, transition, or closing remarks with no developed message. |
| `prayer` | An invocation, benediction or dedicatory prayer. |
| `other` | Anything else, with a one-line `content_type_reason`. |

Also `text_problems`: any of `garbled`, `truncated`, `multiple_speakers`,
`mostly_quotation`, or empty.

### 4.2 `kicker` (kept when the official kicker is `missing` or `editorial_note`)

Follows the Church's 2023+ convention: a line from the talk that states its
central message and stands on its own, lightly adapted at most.

- **`kicker_source`:** the line, copied exactly, with `kicker_paragraphs`
  (one paragraph, or two consecutive). Up to two consecutive sentences, or
  two short lines from one paragraph or two consecutive paragraphs (joined
  by a single space). A trimmed source ends at the last word copied.
- **`kicker`:** that source as one sentence (two at most), 12–28 words.
  Allowed edits: drop a lead-in ("I testify that", "Brothers and sisters,");
  replace a pronoun with the name the talk uses for it (if unsure which,
  pick another line); trim a clause at either end; join two short lines;
  adjust capitalization and punctuation. Not allowed: new words or ideas,
  synonyms, `…` or brackets, changing the claim.
- **The source** is a sentence the speaker composed, in their own wording,
  outside quotation marks. Quoted or read-aloud words (scripture, a poem, a
  letter, another person) belong to their authors; so does a hymn or song
  lyric, even reworded into "you" or "we". A citation marks the words it
  closes as borrowed. A short quoted phrase inside the speaker's own
  sentence is fine (keep its quotation marks); a sentence ending in a
  quoted, cited phrase is cut before it. It states the message, not a
  greeting, "amen", story beat or remark about the occasion. Scripture the
  speaker retells in their own unquoted words is the speaker's.
- **An introduction or closing remarks:** its main announcement or
  testimony is the source, even when it speaks of the occasion.
- **A sustaining or a prayer has no kicker:** null, with the reason in
  `skipped` (`validate` writes it if missing).
- The prompt's examples are six real 2023+ Church kickers (8639, 8881, 8744,
  8789, 8752, 8835). A test reads each from the core and content dbs and
  checks the official kicker, the date, that the shown source is in the talk
  and that the kicker passes the overlap check against it.
- **Checks:**
  - `kicker_source` is an exact substring of the `kicker_paragraphs` text
    (two joined by a space) after normalizing whitespace and quote marks;
    trailing `.,;:!?` on the source is ignored.
  - `kicker` has no `…` and no `[`; words as in §4.
  - At least **85%** of the kicker's content words come from the source
    paragraph(s), or are names found elsewhere in the talk. Definition
    ([kicker_overlap.py](../../scripts/talk_metadata/kicker_overlap.py),
    copied verbatim into the driver; a test fails if they drift): content words are
    normalized tokens of 2+ characters not on the stopword list, as a set.
    Score = |K ∩ (P ∪ (N ∩ T))| / |K|: K the kicker's content words, P the
    source paragraph(s)', T the whole talk's, N the kicker's capitalized
    words that don't start a sentence. Name credit lets a named pronoun pass;
    it doesn't check the name is the right one.

### 4.3 `topics` (only when `generate` lists it)

- 2–6 topics from the given list, copied as listed (most are lowercase;
  proper names capitalized), most important first.
- A topic counts only when the main message is about it, or a full paragraph
  develops it. No new, merged or approximate topics. `[]` with a reason when
  nothing fits.
- **Check:** every name is on the list (ignoring case; the list's spelling is
  stored); over 8 fails.

### 4.4 `preview` (kept unless the official preview is a `summary`)

Stored as the generated preview beside `talk_preview`, never replacing it.

- One sentence, 15–35 words, in the Church's current form:
  `<Title> <Surname> <verb> that <central message>.` Title and surname from
  the input; a present-tense verb (teaches, explains, testifies, shares,
  invites, encourages).
- Describe the main message, not a list of topics, the occasion, or the
  stories. No praise words, scripture references, more than 8 words quoted
  together, or claims the talk doesn't make.
- A talk that isn't a sermon: describe what it is ("President Tanner
  presents the names of General Authorities and officers for a sustaining
  vote.").
- `speaker_title` null: start with the full name; never guess Sister or
  Brother.
- Evidence: 1–3 paragraph numbers in `preview_paragraphs`.
- The prompt shows 8 fixed real official previews (8198, 8216, 8386, 8408,
  8436, 8510, 8693, 8899) covering all five titles.
- **Check:** starts with the title and surname (or the full name when
  `speaker_title` is null), no line break, paragraph numbers exist.
  - `speaker_title` comes from the speaker's role at the time: President for
    the First Presidency, the President and Acting President of the Twelve,
    and (from April 2022) an auxiliary general president; Bishop for the
    Presiding Bishopric; Sister/Brother for auxiliary presidencies; Elder for
    the Twelve, Seventy and Assistants. A role that doesn't decide it gives
    null, and then any of the five titles passes.
  - `speaker_surname` drops a generational suffix ("Pingree, Jr."); a
    compound surname may be shortened to its trailing words ("de Paula
    Parrella" → "Parrella").

### 4.5 `likely_questions` (always)

- 5–8 questions someone might search for this talk's help or teaching, in
  plain modern wording, first or second person where natural, without the
  speaker, title or date.
- The talk must answer each substantially; `evidence` is a paragraph number.
- At least 2 personal or practical, at least 1 doctrinal; no yes/no
  questions, no near-duplicates.
- Never a question whose answer is a fact that changes over time
  (membership counts, number of temples, who the current prophet is).
- **Check:** evidence paragraphs exist; over 10 fails.

### 4.6 `stories` (always; 0 is fine)

- Every story or concrete illustration the speaker tells: personal and
  family experiences, historical accounts, analogies or parables told over a
  few sentences; a scripture story only if retold, not merely cited.
- One story is one event told as a whole: several moments of one account
  are one story. A passing mention in a clause isn't a story.
- Each: `label` (3–8 words, the way a listener would remember it, from its
  concrete nouns, not its moral), `kind` (`personal`, `family`,
  `historical`, `scriptural`, `analogy`, `other`), `paragraph` (where it
  starts), `quote` (5–20 words copied from it).
- Don't invent a story or turn general advice into one.
- **Check:** each quote is a substring of its paragraph. A repeated label is
  dropped. `report` counts stories sharing a starting paragraph.

### 4.7 `search_terms` (always)

- 5–15 lowercase words or short phrases (usually 1–5 words) a searcher might
  use that the title, topics and preview don't already cover: synonyms and
  modern wording, central people and places, distinctive phrases.
- Leave out generic terms ("gospel", "church", "god", "jesus christ",
  "faith") unless the term is the talk's subject, speaker names, and dates.
- **Check:** no term on the generic stop list, no term naming the speaker,
  no year (1800–2099).
  - Naming the speaker: the term holds the surname with one of the
    speaker's given names or a title (so the full name and the short name
    count), or right after an initial of the short name with its dot
    ("b. eyring").
  - The bare surname alone never names the speaker: in the pilot and the
    full run that rule fired 7 times, all false positives ("temptation for
    young people" in Elder Young's talk), and Haiku never wrote a bare
    speaker surname.
  - A "<word> <surname>" pair the talk itself writes is taken out of the
    term before the given-name and title checks, even when its first word
    is one of the speaker's given names, unless it is the speaker's own
    short name (the given name right before the surname, initials skipped).
    "joseph smith" (the Prophet) in Joseph Fielding Smith's talk passes;
    "fielding smith", "president smith" and "henry eyring" in Henry B.
    Eyring's talk still fail.

### 4.8 `title` (only for talks titled "Untitled")

188 GC talks (1942–1969) are titled exactly "Untitled"; `prepare` puts
`title` in `generate` for those only.

- 2–10 words naming the talk's main message, the way GC titles read. Stored
  beside the official title, never replacing it.
- **Check:** 2–10 words, not "Untitled", no surrounding quotation marks, no
  line break. Null needs a reason.

---

## 5. Output schema (`schema_version` 1)

The agent's typed result, saved as `raw/<talk_id>.json`. The same shape is
written twice: as an Effect `Schema` in the workflow (T3 checks it) and in
`validate` (which checks everything else).

```json
{
  "talk_id": 0,
  "official_preview_kind": "summary | pull_quote | opening_lines | editorial_note | missing",
  "official_kicker_kind": "quote | editorial_note | missing",
  "content_type": "sermon | sustaining | report | read_for_speaker | brief_remarks | prayer | other",
  "content_type_reason": null,
  "read_for_speaker": false,
  "text_problems": [],
  "kicker": null, "kicker_source": null, "kicker_paragraphs": [],
  "topics": [],
  "title": null,
  "preview": null, "preview_paragraphs": [],
  "likely_questions": [{"q": "", "evidence": 0}],
  "stories": [{"label": "", "kind": "personal", "paragraph": 0, "quote": ""}],
  "search_terms": [],
  "skipped": {"field": "one-line reason"}
}
```

- **Always returned:** the preview group (`preview`, `preview_paragraphs`)
  and the kicker group (`kicker`, `kicker_source`, `kicker_paragraphs`);
  null with a reason counts. `topics` only when `generate` lists it, `title`
  only for "Untitled" talks. The workflow builds the `returns` schema per
  talk from `generate`; T3 checks it as a closed JSON Schema, so a missing
  key or an unasked one goes back to the agent in its own session (up to 2
  corrections).
- **Kept or discarded.** `validate` keeps:
  - the preview group when `official_preview_kind` is `missing`,
    `editorial_note`, `opening_lines` or `pull_quote`;
  - the kicker group when `official_kicker_kind` is `missing` or
    `editorial_note`, except for a `sustaining` or `prayer`, whose kept
    kicker is null;
  - `topics` and `title` only when `generate` lists them.

  A discarded group is taken out of the kept answer and stored in `final/` as
  `"discarded": {"<field>": {"value": {…}, "reason": "<why>"}}`, with a line
  in `fixes`. It is never content-checked and never loaded as data.
  `answer_of()` puts discarded values back (for `report` and `testwork`); `report` tallies discards by field and reason.
- **Labels:** the two `official_*_kind` values must agree with the input: a
  field the input marks missing is labelled `missing`, and a present one
  isn't.
- `content_type_reason` is required with `other`, optional otherwise.

---

## 6. Measured labels

`labels` writes the measured official preview and kicker kinds of every GC
talk with an official value (heuristic version 2) to `labels.json` under
`--measured` (default `$TALK_META_MEASURED`). It reads talks
through the same `build_inputs` as `prepare`; rerun both after a db rebuild.
It refuses a path inside the work folder, because agents there could read it.

---

## 7. Running it in T3

Workflows are `.ts` files in `~/.t3/workflows/`, loaded by the T3 server.
The repo copy is [workflows/talk-meta.ts](../../workflows/talk-meta.ts);
deploy by copying it there. The workflow holds no machine paths; every
start passes them in the payload, and each child batch gets them from its
parent:

- `work`: the work folder. Its `manifest.json` must say `"kind": "real"`
  (`talk-meta`) or `"kind": "test"` (`talk-meta-test`); `pick` and each
  batch's `setup` refuse any other folder.
- `python`: an interpreter with the repo's dependencies, by full path.
- `script`: `scripts/talk_metadata/driver.py` in a checkout you don't commit
  in (pull it to update).
- `t3_bin`: the `t3` binary, by full path (the T3 service's PATH may not
  hold it), for each agent's `model_actual`.

```bash
# prepare (all GC talks, or --ids …), then:
P='"work":"<work folder>","python":"<venv>/bin/python","script":"<checkout>/scripts/talk_metadata/driver.py","t3_bin":"<path to t3>"'
t3 workflow start talk-meta --input "{$P}" --key run-pv1                 # every pending talk
t3 workflow start talk-meta --input "{$P,\"ids\":[1158,2459]}" --key <fresh> # some talks
python scripts/talk_metadata/driver.py report                            # progress (--work or TALK_META_WORK)
```

`--key` is required, and a used key returns the existing run without
re-running it. The script must report `api` ≥ the workflow's `SCRIPT_API`
(8), or `pick` refuses to start. Watch the run
in Open workflows (agent threads are hidden from the sidebar); don't poll
`t3 workflow show --json` in a loop.

### Parent, `talk-meta`

`concurrency: 1`; payload `{ ids?, usage_wait?, work? }` (`work`: only the
real work folder is accepted). An empty `ids` means no talks.

1. **`pick`:** checks `version`, gets the pending ids once, splits them into
   batches of 100.
2. For each batch: `invoke` a `talk-batch` child with `{ ids, attempt }`
   (key `<run id>/pv1/batch-<n>/a<attempt>/`).
3. **Usage waits.** On `usage_blocked`, `usage-reset` reads the newest
   `rate_limit_info` from T3's provider logs and the latest `resetsAt` of any
   window at or over its limit; the parent sleeps until then plus 2 minutes
   (at most 6 hours per sleep), or `usage_wait` (30 minutes) when no reset is
   known. Then **one talk goes first** as a probe: never counted against its
   talk, and only a probe that produced an answer lets the full pool go;
   otherwise wait again. The probe rotates through the batch's pending
   talks; once all were probed and usage shows no block, the pool runs and
   counts its failures. The run stops only after **9 days** blocked with no
   child getting through.
4. **`quality_stop`** and **`save_failed`** ask in Needs you: continue
   (same batch, `attempt` + 1) or stop.
5. **Final pass:** after the last batch, every child's claims are dropped and
   whatever `next` still lists runs once more in batches of 100. The run
   returns `{ done, failed, results, swept, left }`.

### Child, `talk-batch`

Payload `{ ids, attempt, work? }`. A **rolling pool of 10**
(`Effect.all(ids.map(talk), { concurrency: POOL })`): a new talk starts as
soon as any ends. Each talk is one pipeline of journaled steps with stable
names:

- `claim-<id>`: `claim` for this talk (validates a waiting `raw/`, gives
  the attempt, and on attempt 2 the errors and previous answer).
- `talk-<id>-a<attempt>`: the agent (`agent.try`), then `raw-<id>-a<attempt>`
  writes `raw/<id>.json`, then `save-<id>-a<attempt>` runs `validate`. A
  failed check gets `claim-<id>-retry` and the same steps at attempt 2.
- With no `raw/` file: `release-<id>-a<attempt>` drops the claim. The
  failure counts against the talk only when it is about the talk: the
  15-minute timeout (unless the wall time was over 20 minutes: the machine
  slept), no result, a result that didn't fit, or a context overflow.
  Outages and usage limits are never counted. A failure is recorded once per
  (run, talk, attempt), so a re-run step can't double-count.
- `after-<id>-a<attempt>`: decides and journals whether the pool stops, and
  writes the run log `runs/<run id>.json`.

The pool stops on:
- **`usage_blocked`:** a failure that reads as a usage or rate limit (or an
  overloaded API), or 3 outright failures in a row (`FAIL_STREAK`).
- **`save_failed`:** `validate` itself failed; the answer waits in `raw/`
  and the claim is dropped so the next attempt's `claim` validates it.
- **`quality_stop`:** more than 20% of the talks validated in this run
  failed the checks (from 10 talks on).

Once stopped, no new talk is claimed; running agents finish and are saved. A
validate verdict marked `already` that this run's own attempt wrote is taken
as that attempt's (an interrupted save keeps its retry); any other `already`
is an old record. The child returns `save_failed`, else `usage_blocked`,
else `quality_stop`, else `done`, with `{ run_id, done, failed, reasons,
talks, hashes }`.

**Integrity:** `hash --without-outputs` before and after the batch (the work
folder without `raw/`, `final/`, `failed/`, `claims/`, `runs/`,
`agent_failures/`), plus `report`'s per-session tool audit, which flags any
session that called anything but `Read`, `ToolSearch` and the submit tool,
or read a file other than its own input. A changed hash adds a reason; it
doesn't stop the run.

### Each agent call

- `{ instanceId: "claudeAgent", model: "claude-haiku-5-5", options: [{ id: "effort", value: "high" }] }`,
  always explicit.
- `project`: the work folder's own T3 project, not `lds-sci-mcp`.
- `timeout: "15 minutes"`; `returns`: the talk's §5 schema.
- Always the `.try` forms, so failures come back as data and the run never
  pauses on its own.

### Claims

Each talk's claim writes `claims/<talk_id>` (run id, time); a fresh claim
from another run is skipped, and one older than 30 minutes (twice the agent
timeout) is stale and taken over. What's done is decided only by `final/`.

### Plumbing tests

`talk-meta-test` / `talk-batch-test` run the same bodies with a fake agent
in a throwaway folder from `driver.py testwork`, spending no usage.
The fake answers with a recorded passing answer or fails as an agent would,
with T3's own reason texts (options in the `Fake` schema: usage, timeouts,
outages, bad answers, failed retries, delays, re-run save/release/claim
steps, a fake `rate_limit_info` via `provider_logs`). `talk-meta-test`
runs only in a folder whose manifest says `"kind": "test"`, which `testwork`
writes, so it refuses the real folder.

```bash
t3 workflow start talk-meta-test --key <fresh> --input '{"work":"<dir from testwork>","python":"<venv>/bin/python","script":"<scripts/talk_metadata/driver.py>","t3_bin":"<path to t3>","usage_wait":"1 minute","fake":{"agent_fail_below_batch_attempt":2}}'
```

### Rules for code in the workflow

- Steps run inside the T3 server's Node process: asynchronous `execFile` in
  `Effect.tryPromise`, never a blocking call.
- Python by its full venv path (the server's `PATH` may lack `pipenv`).
- Helpers stay in the workflow file (a `lib/` change needs a server
  restart).
- Raise every workflow `version` whenever the body changes (including
  `PV`); cancel a run before changing its version.

---

## Method notes

- Normalization for matching: NFKC, lowercase, curly to straight quotes,
  non-alphanumerics to spaces, whitespace collapsed.
- The kicker overlap's `norm` is a verbatim copy of
  [kicker_test.py](../../scripts/talk_metadata/kicker_test.py), and its
  stopwords and score of [kicker_overlap.py](../../scripts/talk_metadata/kicker_overlap.py).
