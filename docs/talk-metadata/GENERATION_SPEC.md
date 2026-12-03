# Talk metadata generation spec (draft, prompt_version 5)

Haiku 5.5 fills in talk metadata that is missing, using one agent per talk,
started by a T3 Code workflow (§7) on the Claude Pro subscription only, never
the API. Each talk gets its own agent session so talks stay separate. Files on
disk are the source of truth; the workflow reads and writes them, and a run can
stop and resume at any point.

Status: draft. Nothing here is locked until the pilot gates in §6 pass.
§8 gives the order of work and what's still open.

**prompt_version 1** (2026-12-01) follows the v0 pilot
([PILOT.md](PILOT.md)) and William's decisions on it (PILOT.md, "Decided
after the pilot"). Haiku decides more and the checks fail less: validate fixes
what it safely can (§4, "What validate fixes"), ranges become advisories with
wide hard limits, the content type never switches a field off, prayers get
their own type, and the 188 "Untitled" talks get a generated title (§4.8).
[prompt_v0.md](prompt_v0.md) stays as history.

**prompt_version 2** (2026-12-01) follows the v1 re-pilot (branch
`talk-metadata/pilot-v1-results`, `PILOT_V1.md`) and William's decisions on
it (§8, step 7). It changes only what Haiku is told: kicker sources grounded
in the Church's 2023+ kickers (§4.2), no questions about facts that change
over time (§4.5), and the "Rules for every field" numbered 1–7 in order. The
topics instructions, the checks and the schema (`schema_version` 2) are
unchanged. The prompt is [prompt_v2.md](prompt_v2.md);
[prompt_v1.md](prompt_v1.md) stays as history.

**prompt_version 3** (2026-12-01) follows the v2 re-pilot (branch
`talk-metadata/pilot-v2-results`, `PILOT_V2.md`, PR #40) and William's
decisions on it (§8, step 8). Two rule changes and one change of style:
no hymn or song lyric is a kicker source, even reworded; a sustaining gets no
kicker (like a prayer); and the kicker source rule is a positive test with
six real Church 2023+ kickers as examples, replacing v2's "Never use as a
source" list (§4.2). The rest of the prompt leads each rule with what to do
and drops lines that only describe what `validate` fixes anyway. The prompt
is no longer than v2 (2,916 words against 2,918). Topics, questions, checks
and schema keep their meaning; no check changes, so v3 compares cleanly with
v2 (§6, "Gates under prompt_version 3"). The prompt is
[prompt_v3.md](prompt_v3.md); [prompt_v2.md](prompt_v2.md) stays as history.

**prompt_version 4** (2026-12-02) follows the v3 re-pilot (branch
`talk-metadata/pilot-v3-results`, `PILOT_V3.md`, PR #42) and William's
decision on it: **one fixed shape, code decides what to keep.** Almost every
check failure in four pilots was a field present or absent when it shouldn't
be, not bad content: v0's half-returned groups and 6160's dropped preview,
5266's null without keys, and all six v3 failures (3130 run 1; 2009, 5924 and
7754 run 2 dropped a preview their own `opening_lines`/`pull_quote` label
called for; 3130 run 1 and 2009's retry returned an unasked `"title": null`,
which exhausted 2009). Haiku labelled the official preview and kicker and then
had to decide from its own label which fields to return, and the workflow's
`returns` schema had those fields optional, so T3's in-session correction
couldn't catch a missing one. Content checks pass about 100%. So, from v4:
- **Every talk returns the preview group and the kicker group** (null with a
  reason in `skipped` is fine); `title` only for "Untitled" talks and `topics`
  only when in `generate`, as before. The workflow's `returns` schema is built
  per talk and **requires** them, and lists nothing else, so a missing group
  or an unasked key is bounced back to the agent inside its own session (§5,
  §7).
- **Haiku still labels** the official preview and kicker (William's earlier
  decision), but the label no longer decides what Haiku returns. **`validate`
  decides what to keep** (§5): the generated preview when the official kind
  is `missing`, `editorial_note`, `opening_lines` or `pull_quote`; the
  generated kicker when it is `missing` or `editorial_note`, and never for a
  sustaining or a prayer (the v3 rule, now enforced in code). Anything else
  is **discarded**: stored under `discarded` with the reason and a line in
  `fixes`, never failed, never content-checked, never treated as Church data.
  Church data is never overwritten.
- The prompt ([prompt_v4.md](prompt_v4.md)) is v3 with every conditional
  "generate one when…/leave out … when not called for" line rewritten as
  "always return the preview and kicker"; every v3 content rule is kept, and
  the topics line v3 dropped ("Most names are lowercase…") is back. 2,853
  words against v3's 2,916. No content check changes. `schema_version` 3.
  [prompt_v3.md](prompt_v3.md) stays as history.

**prompt_version 5** (2026-12-02) follows the v4 pilot (branch
`talk-metadata/pilot-v4-results`, `PILOT_V4.md`, PR #44) and William's
decisions on it (§8, step 10):
- **One prompt line, in `## stories`:** "One story is one event told as a
  whole. When the speaker walks through several moments of one account (a
  life, a journey, a sequence of events), return it once, labelled for the
  whole. A passing mention of an event in a clause isn't a story." v4 split
  Bowen's one-paragraph sketch of Christ's life (119) into 15 stories ("palm
  branches", "crowd tries to crown Him king", "followers leave over hard
  doctrines"…). Stories that share a starting paragraph with another story of
  the same answer: v4 **11** on the 50 (119 ×4, 620 ×2, 3162, 5322, 2301,
  2838, 8037), v3 run 1 2, v3 run 2 6, v2 6. The likely cause is "Include
  every story or concrete illustration…" read clause by clause. Genuinely
  separate examples side by side (5322 P17: Nephi returning for the plates,
  Alma praying for his son) stay two stories. Nothing else in the prompt
  changes ([prompt_v5.md](prompt_v5.md) = [prompt_v4.md](prompt_v4.md) plus
  that bullet, 2,900 words); the 5628 plea line and the 8752 lyric clause
  are still undecided and not added. No check changes; `schema_version`
  stays 3. All 14 v4 pilot answers used in the plumbing tests validate
  unchanged under v5.
- **The workflow runs a rolling pool of 10 agents** (v8, §7) instead of fixed
  groups of 5, each of which waited for its slowest agent (v4: group wall
  mean 81 s against an agent median of 57 s, plus a 3–3.6 s wake per group).
- **A bigger pilot:** the same 50 plus 150 new talks drawn the same way
  (§6, "Gates under prompt_version 5").
- Decisions (a), (b) and (c) from the v4 build stand as built: a
  sustaining/prayer null kicker needs no reason from Haiku (validate writes
  it); discarded fields are never checked; the extra output tokens on
  summary/quote talks (about +3–5% of the full run's cost) are accepted.

**Workflow v9 / script api 8** (2026-12-02, branch `talk-metadata/v9-fixes`)
hardens the run before the full 5,911 talks, which must run unattended,
once, without stopping early or parking talks wrongly. Nothing Haiku is told
changes: `prompt_version` stays 5 and `schema_version` 3. From the 200-talk
pilot (PILOT_V5, branch `talk-metadata/pilot-v5-results`) and a read-only
review of it (§8, step 11):
- An interrupted save keeps its retry (1386): a `validate` verdict marked
  `already` that this run's own attempt wrote is taken as that attempt's.
- The speaker check spares namesakes the talk itself names and surnames that
  are ordinary words in ≥3 GC talks (§4.7; `surname_words.json`, which must
  be there: `version` reports it and the run refuses to start without it).
- Usage waits sleep until the blocked window resets, read from T3's
  provider logs, with a one-talk probe after each wait and a 9-day cap
  instead of 48 waits (§7). A probe is never counted against its talk, and
  only a probe that produced an answer lets the pool go (review fix 1).
- Only failures about the talk itself count against it (timeout, no result,
  a result that didn't fit, context overflow); outages don't. A counted
  failure is recorded once per run and attempt, so a step the engine runs
  again can't park a talk (§3, §7).
- A final pass over talks left pending; `revalidate` for a stored answer
  that today's checks pass; the exact-copy checks drop invisible format
  characters (Unicode Cf, U+FEFF in 4 pilot inputs; §3, `cf-scan`).

Why a new version for a small change: the skip rule (§3) counts a talk done
only when its record's `prompt_version` matches, so any change to what Haiku
is told is a new version, however small. Editing prompt_v1.md in place would
label answers from two prompts as one. Nothing of the full run exists yet;
only the 70 v1 pilot and control answers become stale, and they stay on
disk.

---

## 1. Scope (measured 2026-11-29, SCI release 55)

| Set | Count | Source |
|---|---|---|
| `talk` rows in core.55.db | 7,732 | schema extractor row count |
| General Conference (`conference_talk`) | **5,911** | row count; `data/run.55.txt` "Total GC talks: 5911"; live `ConferenceTalks` count 5,911 |
| Journal of Discourses (`jod_discourse`) | 1,426 | row count |
| Teachings of the Prophet Joseph Smith (`stpjs_page`) | 395 | row count |

5,911 + 1,426 + 395 = 7,732. **This run covers only the 5,911 GC talks**, the
same set the pipeline embeds (`INNER JOIN conference_talk`, `scripts/run_pipeline.py:78`).
The README and `.planning/` figure of 5,838 comes from an older release.

### What is missing, by decade (live Weaviate)

| Decade | Talks | No preview | Preview is the opening lines | No kicker | No topics |
|---|---|---|---|---|---|
| 1940s | 438 | 438 | 0 | 438 | 438 |
| 1950s | 612 | 612 | 0 | 612 | 612 |
| 1960s | 693 | 693 | 0 | 693 | 693 |
| 1970s | 829 | 82 | 709 | 805 | 83 |
| 1980s | 662 | 2 | 639 | 654 | 4 |
| 1990s | 729 | 5 | 81 | 506 | 6 |
| 2000s | 741 | 1 | 48 | 4 | 1 |
| 2010s | 727 | 0 | 13 | 1 | 4 |
| 2020s | 480 | 0 | 0 | 2 | 1 |
| **Total** | **5,911** | **1,833** | **1,490** | **3,715** | **1,842** |

The 4,078 talks that have a preview break down as:

- **1,490 opening lines**: the talk's first words, usually from the 1970s–80s.
- **1,012 pull quotes**: a sentence copied from elsewhere in the talk.
- **1,576 summaries**: a third-person summary, e.g. "Elder Christofferson explains that…"

### Rule: never overwrite; an editorial note means "needs generating"

Official Church fields and saved data are never changed or removed. Generated
values go to their own files and fields, marked as generated, and sit next to
the official ones.

Each official preview and kicker has a **kind**, and the kind decides whether
a value is generated alongside it.

- **The driver only marks a field `missing`** when it's empty. That's a null
  check and needs no judgment.
- **For a field that is present, Haiku decides its kind** from the criteria
  below. It returns its label as `official_preview_kind` or
  `official_kicker_kind`, and generates a value wherever the kind calls for one.
- **The pilot scores Haiku's labels against the labels measured here.** The
  measured labels are heuristics too, so a disagreement can be either side's
  error. Disagreements are read by hand. Haiku keeps the job if it's at least
  as accurate (§6).

| Field | Kind | Measured count | Generate? |
|---|---|---|---|
| preview | `missing` (driver) | 1,833 | yes |
| preview | `editorial_note`: a note about the address, not its content, e.g. "Address delivered at general conference Saturday morning, April 3, 1971", "(Read by President Thomas S. Monson…)", 'Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."' | ≈479 | yes, alongside |
| preview | `opening_lines`: the talk's first sentences | ≈1,526 | yes, alongside (§4.4) |
| preview | `pull_quote`: one sentence quoted from later in the talk | ≈1,176 | yes, alongside (§4.4) |
| preview | `summary`: third person, "Elder X teaches that…" | 897 | no |
| kicker | `missing` (driver) | 3,715 | yes |
| kicker | `editorial_note` (1971–1993, plus 6236 and 7518) | 41 | yes, alongside |
| kicker | `quote`: a line from the talk, exact or lightly edited | 2,155 | no |
| topics | `missing` (driver) | 1,842 | yes |

An editorial note means "needs generating". It never means "remove". The
measured editorial-note labels combine a text pattern with a "not found in the
talk" test. The pattern alone misses some, such as "Sisters from five different
continents give us glimpses…".

The counts above are the stored measured labels (`talk_metadata.py labels`,
heuristic version 2, §6 "Measured labels"). The first measurement had 32
editorial notes, 1,490 opening lines, 1,012 pull quotes and 1,576 summaries.
The labels reproduce those counts with the first method, then correct it:
- 442 previews, nearly all from 1991–1997, read "X delivers a message titled
  …". They name the talk and say nothing of its content, so they move from
  summary to `editorial_note`. That's William's decision (2026-11-30), and the
  prompt gives one as an example.
- Edited pull quotes (`…`, `[ ]`) move from summary to `pull_quote`.

**Gaps since 2018 (614 talks):** every talk has its Church URI and preview.
Only 3 kickers are missing (two solemn assemblies and the Hosanna Shout), and 1
topic list (the 2026 solemn assembly). These are procedures, not sermons, so
"nothing to generate" is the right result. For talks from 2018 on, this run
adds only the search-only fields.

**Not in this run:** `speaker_role_id` is missing on 7 of President Nelson's
2019 talks. That's a pipeline lookup bug, to be fixed separately.

The search-only fields (§4.5–4.7) have no Church equivalent, so they're
generated for all 5,911 talks.

---

## 2. What the official kicker actually is (measured)

All 2,196 kickers were tested against the talk's own paragraph text after
normalizing case, punctuation and quote marks. Script:
[measurements/kicker_test.py](measurements/kicker_test.py). Use `--since 2023`
to rerun it on the current convention.

| Result | Count | What they are |
|---|---|---|
| Exact span of the talk | 1,722 (78%) | Copied word for word |
| Mostly matching (≥50% of 6-word runs found) | 378 (17%) | Copied, then edited: `…` joins two sentences, `[when]`-style inserts, trimmed clauses. About 60% contain `…` or `[`. |
| Not found | 96 (4%) | Explained by the next two rows |
| — 1971–1993, not found | 39 | **Not kickers.** Editorial headnotes: "Address delivered Sunday morning, October 3, 1971", "(Read by his personal secretary, D. Arthur Haycock)" |
| — 1997+, not found | 57 | Paraphrases written in the speaker's voice: "Humility about who we are and God's purpose for us is essential." |

### The current convention (268 kickers from 2023–2026)

| Measure | Value |
|---|---|
| Exact span of one paragraph | 211 (79%) |
| Adapted from one passage | 56 (21%) |
| Ellipses or brackets | **0**. That style ended; it belonged to the 1990s–2000s. |
| Words | median 20; p10 14; p90 25 |
| Sentences | 1 in 87%; 2 in 12% |
| Taken from the first paragraph | 1 |
| Taken from the last two paragraphs | 61 (23%). Testimony and promise endings are a common source. |

Adapted kickers are real lines edited so they stand on their own:

- **A lead-in is dropped.** "I testify that the Lord Jesus Christ is the
  solution…" becomes "The Lord Jesus Christ is the solution…"
- **A pronoun gets its name.** "He is always calling upon us" becomes "Jesus
  Christ is always calling upon us"
- **A clause is trimmed,** or two nearby lines are joined into one: "There is
  rejoicing in heaven over those who return. It is not too late for you to
  come back."

**Conclusion:** generated kickers follow the 2023+ convention (§4.2): a line
from the talk that stands on its own, lightly adapted at most. To keep it
checkable, the agent also returns the exact source text it adapted.

### Talk length

Words per talk, summed over paragraphs: p50 1,868, p90 2,734, p99 3,904,
max 6,859. The longest talk is about 9k tokens, so the talk itself never
brings a request near 100k. Most of each request is the agent's fixed overhead.

---

## 3. Files and contract

```
<work folder>/                 a folder of its own, registered as a T3 project (§7)
  inputs/<talk_id>.json        written by `talk_metadata.py prepare`; agents only read it
  raw/<talk_id>.json           written by the workflow from the agent's typed result
  final/<talk_id>.json         written by `validate`: the kept answer + provenance (+ fixes, advisories,
                               discarded), only if every check passes
  failed/<talk_id>.json        written by `validate`: reason, attempt count, raw answer
  manifest.json                prompt_version, schema_version, model, effort, topic list hash
```

The data stays out of `lds-sci-mcp`'s own `data/`, so agents never work in the
code checkout. Once a run passes, `final/` is copied or linked into the repo's
data folder for the loader.

- **`scripts/talk_metadata.py`** (in the repo) has these commands:
  - `prepare [--ids …]`: run once, by hand, from the shell. It reads the dbs
    and saved Church data with the pipeline's extractors and writes the inputs
    and the manifest. Agents never open a database.
    `--topics-control` hides the official topics, for the §6 control's own
    work folder (`/srv/projects/talk-metadata-control`); it refuses the real
    one.
  - `next`: list pending talks.
  - `claim`: validates any `raw/` answer left waiting first, then claims the
    talks a run may start, and gives a retry its errors and previous answer.
  - `validate <ids>`: move each talk's `raw/` file to `final/` or `failed/`.
    A check that crashes is a `failed/` verdict ("check crashed: …"), never
    a crashed command. A missing `surname_words.json` is the one exception
    (v9): the command fails and the answer waits in `raw/`, attempt intact.
    The exact-copy and word-overlap checks (§4.2 kicker source, §4.6 story
    quotes, §4.7 speaker names) drop Unicode format characters (category Cf:
    U+FEFF, soft hyphen, zero-width and bidi marks) on both sides first. They
    are invisible, so this is not a looser check: 8452 P2 reads "Sacred
    Grove\ufeff\ufeff—namely", and a quote copied as it reads failed v8's
    check.
  - `revalidate <ids>` (v9): validate a `failed/` record's stored answer
    again under today's checks, with its provenance (run, thread, attempt,
    times) restored. A pass goes to `final/` as that attempt (provenance
    `revalidated` keeps the old reasons); a fail rewrites `failed/` with the
    same retry. Run by hand only; it leaves a talk with `raw/` or a claim
    alone.
  - `release --run R [--run R2 …] <ids> [--count-failure … --attempt N]`:
    drop claims, count an outright failure against a talk (§7).
  - `usage-reset` (v9): when the usage block ends (§7, usage waits).
  - `cf-scan` (v9): count Unicode format characters in the inputs; run it
    after the full `prepare`.
  - `report`: progress counts.
  - `score-labels`, `sample-topics-control`, `score-topics`: §6.
- **The input** holds:
  - `talk_id`, title, speaker name, title/calling, date and session
  - the official fields, to read and label but never change
  - the list of fields to generate, which is the always-generated fields plus
    whichever official fields are missing, plus `title` when the title is
    exactly "Untitled" (§4.8)
  - numbered paragraphs `P1…Pn`. Paragraphs that are only `end #primary` or
    `end #secondary` (page markup the extractors keep; always the last ones)
    are dropped, so no paragraph is renumbered. Counted through the
    pipeline's extractors (`process_talk_paragraphs`, 2026-12-01): **188
    talks** have them (ids 7925–8149, 2014–2015, always the last two
    paragraphs). The pipeline uses the same extractor and doesn't drop them,
    so Weaviate carries them too: a read-only query finds 376 such paragraphs
    in 188 talks in `ConferenceTalkParagraphs`. Fixing the pipeline is a
    separate change.
  - the topic list (§4.3), when topics are needed
- **The agent's job:**
  - Read `inputs/<talk_id>.json`.
  - Return the §5 JSON as its typed result. T3's `returns` schema checks the
    shape and asks the agent to fix it up to 2 times. From v4 the schema is
    built per talk from the input's `generate` (which `claim` passes on with
    each job): the preview and kicker groups are required for every talk,
    `title` and `topics` only where `generate` lists them, and T3 checks the
    result as a closed JSON Schema, so a missing key and a key the schema
    doesn't list are both sent back for correction.
  - Change no files.
  - The fixed instructions open the brief, so every agent starts the same way.
- **Skip rule:** a talk is done when `final/<talk_id>.json` exists and its
  `input_sha256`, `prompt_version` and `schema_version` match the current run.
  Anything else is pending. A crash, an exhausted usage window or a cancelled
  run loses only the talks that were in progress.
- **Provenance** is added by `validate`, never by the agent:
  - `input_sha256`, `prompt_version` and `schema_version`
  - the requested `model` and `effort`
  - the model that actually ran, if T3 exposes it. This catches a quiet
    switch to a fallback model (§7).
  - `generated_at` and `attempt`
- **Retries:**
  - A talk that fails our content checks gets one retry. The brief carries
    the errors and the previous answer as JSON, with "keep every field that
    passed; change only what these errors name" (v0's retries redid the talk
    from scratch: 6160 dropped its preview, 525 broke a passing term).
  - After a second failure it stays in `failed/` and the run continues.
  - An agent that fails outright (timeout, exhausted usage, session error)
    writes nothing, so the talk stays pending. From v9 only a failure about
    the talk itself counts against it (§7); two such failures park it.
- **Atomic writes:** every write goes to a temp file and is then renamed into
  place, and running `validate` again is harmless. The guide warns that steps
  can run more than once.

---

## 4. Field instructions (these go into the agent's task text)

### Rules for every field

1. Use only the talk text you're given. Don't add anything you know about the
   speaker, the era, or the talk from elsewhere.
2. Generate the fields listed in `generate`, plus a preview or kicker
   wherever you label the official one as needing it (§1). Never restate or
   "improve" an official field. Label the official preview and kicker using
   the kinds in §1. **From v4** the prompt asks for the preview and kicker on
   every talk, and `validate` keeps them only where this rule calls for them
   (§5, "Kept or discarded").
3. Every claim must be traceable to the text. Fields that ask for evidence take
   paragraph numbers from the `P` numbering.
4. When a field can't be done honestly, return `null` (or `[]`) and give a
   one-line reason in `skipped`. Never fill a field just to fill it. A skipped
   group keeps its keys: `preview: null, preview_paragraphs: []`.
5. **The content type is a label only; it never switches a field off**
   (v1, William). Every field is judged on what the text holds: generated if
   the talk supports it, else null/[] with a reason. Examples: 3130
   (sustaining plus the 1978 priesthood revelation) should get questions;
   8037 (a welcome with broadcast and temple milestones) may.
   **One exception (v3, William, 2026-12-01):** a sustaining or a prayer has
   no kicker (null, with the reason in `skipped`); its preview, questions and
   stories still follow the rule. v2 only ruled out a prayer's lines
   addressed to God as a source (§4.2), and let a sustaining carry a kicker.
6. Write plain text only: no markdown, no surrounding quotation marks, no
   trailing notes.
7. Copied text means exactly as printed: same words, same order, no `…`, no
   `[ ]`, no changes to capitalization.

v2 numbers these 1–7 in order in the prompt too (v1's prompt read 1, 2, 3,
4, 7, 5, 6); the content-type rule is now rule 5 there as here. v3 keeps the
numbering; the kicker, preview and result-shape sections point to rule 4 for
the shape of a skipped field instead of repeating it.

### What validate fixes, and what it only notes (prompt_version 1)

Where a slip has one right answer, validate fixes it instead of failing the
talk, and lists what it changed under `fixes` in `final/`:
- a topic that matches the list ignoring case is stored in the list's own
  spelling (no two of the 335 names differ only by case; a test proves it)
- search terms are lowercased; duplicate terms, questions, topics and story
  labels are dropped (the first is kept)
- a question without "?" gets one
- `preview: null` without `preview_paragraphs` counts as `[]`; likewise
  `kicker: null` for `kicker_source`/`kicker_paragraphs` (5266)
- (v4) a field group the labels or `generate` don't call for, and a kicker on
  a sustaining or a prayer, is discarded instead of failed (§5, "Kept or
  discarded"); v1–v3 failed it as "must be absent"

Ranges are advisories: a value outside the asked range passes and is listed
under `advisories` in `final/`; only the wide outer limit fails. A count of 0
is fine whenever `skipped` gives a reason.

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

Hard checks, unchanged in kind: a story quote is an exact substring of its
paragraph; `kicker_source` is an exact copy (trailing `.,;:!?` ignored) and
the kicker overlap is ≥ 85%; topics are on the list; paragraph numbers exist;
the official labels agree with `official_missing`; the preview starts with
the title and surname (or, with a null title, the full name); no speaker name,
year or generic stop-list term in the search terms; a field group the label
calls for is returned (null with a reason counts); from v4 these run only on
kept fields, never on discarded ones; `read_for_speaker` and
`other` are consistent; the §4.8 title checks.

### 4.1 `content_type` (always)

Exactly one value:

| Value | Use when |
|---|---|
| `sermon` | The speaker develops a gospel message. Most talks. |
| `sustaining` | Presenting officers for a sustaining vote, or releasing them. |
| `report` | An audit committee report, statistical report, or announcement of facts. |
| `read_for_speaker` | Someone else reads the speaker's address. Classify the address, then also set `read_for_speaker: true`. |
| `brief_remarks` | A welcome, an introduction, a transition, or closing remarks with no developed message. |
| `prayer` | An invocation, a benediction or a dedicatory prayer (v1; 525). |
| `other` | Anything else. Give a one-line reason. |

Also: `text_problems`, a list drawn from `garbled`, `truncated`,
`multiple_speakers`, `mostly_quotation`, or empty.

For anything other than `sermon`: write the preview as a plain description of
what happened (see 4.4). Every other field follows rule 5; the content type
never empties a field by itself. (v0 said to leave kicker, questions and
stories empty unless they genuinely apply, and to return `[]` questions for
sustaining, report and brief remarks; v1 drops both.) v3's prompt says the
non-sermon preview once, in its preview section, and no longer repeats it
under content_type.

### 4.2 `kicker` (when the official kicker is missing or you label it `editorial_note`)

From v4 every talk returns a kicker group; `validate` keeps it only in the
cases this heading names, and never for a sustaining or a prayer (§5, "Kept
or discarded").

Follow the Church's 2023+ convention (§2).

- **Choose the source.** Find the one line in the talk that best states its
  central message in the speaker's words: a principle, a promise, an
  invitation, or a testimony.
  - The closing testimony or promise often works.
  - The first paragraph almost never does (1 of the 268 2023+ kickers,
    8686).
- **Return it as `kicker_source`,** copied exactly, with
  `kicker_paragraphs`: one paragraph number, or two consecutive ones. It may
  be up to two consecutive sentences, or two short lines from the same
  paragraph or from two consecutive paragraphs (the Church does this: talk
  8789). When the source spans two paragraphs, give each part in order,
  separated by a single space. If the end of a sentence is trimmed,
  `kicker_source` ends at the last word copied; the kicker may add the period.
- **Write `kicker`:** that source as one sentence (two at most), 12–28 words,
  able to stand on its own. Only these edits are allowed:
  - drop a lead-in such as "I testify that", "I witness that", "I promise you
    that", or "Brothers and sisters,"
  - replace a pronoun with what it refers to, as named in the talk. "He" may
    be Heavenly Father or Jesus Christ; find the name the talk uses for that
    pronoun's subject, nearby. If you can't tell which one it is, don't
    replace it: pick another line or trim the clause.
  - trim a clause at the start or end
  - join two short lines from the same paragraph, or from two consecutive
    paragraphs, into one kicker
  - adjust capitalization and punctuation to suit
- **Not allowed:**
  - new words or ideas beyond the source
  - synonyms
  - ellipses (`…`) or brackets
  - changing the speaker's claim
- **The source test** (prompt_version 3, replacing the v2 list below; the
  prompt says it as what to do, with real examples):
  - The source is a sentence the speaker composed: in the speaker's own
    wording, outside quotation marks. Words quoted or read aloud
    (scripture, a poem, a letter or statement, another person) belong to
    their authors. So does a hymn or song lyric, **even reworded into "you"
    or "we"** (William, decision 1; 4725).
  - A citation (`(Moses 1:39)`, `(See …)`, `Hymns, no. …`) marks the words it
    closes as borrowed. When a paragraph cites a hymn or song, its lines that
    echo the song are borrowed too.
  - A short quoted phrase inside the speaker's own sentence is fine, quotation
    marks kept. When a sentence ends in a quoted, cited phrase, the source
    ends before that phrase (what the Church did in 8776 and 8842, below).
  - It states the message itself, beyond a greeting or "amen", a story beat,
    or a remark about the occasion.
  - **A sustaining or a prayer has no kicker** (William, decision 2; 8293,
    3130). A sustaining is not a procedural address.
  - **An introduction or closing remarks:** its main announcement or testimony
    is the source, even when it speaks of the occasion (Oaks 8801, 8835,
    8906).
  - "Reworded" covers hymn and song lyrics only. A speaker who reports
    scripture in their own sentence, unquoted, is still the source's author:
    the Church's 8859 ("The Lord declared that His people would be a peculiar
    treasure unto Him…", Exodus 19:5 told in the speaker's words) stays
    allowed.
  - Examples in the prompt, all real 2023+ Church kickers and none from the
    pilot 50 (a test pins them to
    [kicker_sources_2023plus.json](measurements/kicker_sources_2023plus.json)):
    8639 (copied whole), 8881 (lead-in dropped, end trimmed, two sentences),
    8744 (pronoun named), 8789 (two consecutive paragraphs), 8752 (short
    quoted phrase kept, pronoun named), 8835 (an Oaks introduction).
- **Never use as a source** (prompt_version 2; history, replaced by the test
  above):
  - greetings or "In the name of Jesus Christ, amen"
  - a sentence that is only a story beat
  - a sentence about the occasion ("It is a privilege to stand before you"),
    unless the talk is a short procedural address (an introduction or closing
    remarks), where its main announcement or testimony is the source
  - a line that is itself quoted material: a scripture verse, another
    person's words, a hymn or song lyric, or a letter or statement read aloud
  - A sentence in the speaker's own voice that contains a short quoted
    phrase is allowed; keep its quotation marks.
  - In a prayer, a line addressed to God (a petition or a tribute) is not a
    source; return null if nothing else qualifies. (This replaces v1's "a
    plain petition is not one": 525's v0 kicker was a petition, its v1
    kicker a tribute, "Thy worthy servant has kept thy commandments…".)
- **Why these sources** (measured 2026-12-01, the Church's 268 official
  kickers dated 2023+). Method: the official kickers from
  `/srv/projects/talk-metadata-measured/labels.json`; paragraphs read-only
  from Weaviate `ConferenceTalkParagraphs`; for each kicker the best
  paragraph, or consecutive pair when it scores more than 0.05 better, by the
  [kicker_overlap.py](measurements/kicker_overlap.py) normalization and
  overlap; every case that wasn't the speaker's own unquoted words read by
  hand, plus a random 30 of those (seed 42), all confirmed. Summary:
  [measurements/kicker_sources_2023plus.md](measurements/kicker_sources_2023plus.md);
  per kicker: [kicker_sources_2023plus.json](measurements/kicker_sources_2023plus.json);
  script: [kicker_sources.py](measurements/kicker_sources.py).

  | Source of the official kicker | 2023+ kickers | Base rate in 2023+ talks |
  |---|---|---|
  | The speaker's own unquoted words | 258 | |
  | A scripture verse | 1 (8652 "Christlike Poise", Mark 4:39) | |
  | Another person's words | 0 | 266 of 268 talks contain quotations |
  | A hymn or song lyric | 0 | about 40 talks quote one |
  | A letter or statement read aloud | 0 | about 11 talks quote one |
  | The speaker's own sentence with a short quoted phrase, quotation marks kept | 8 (8752, 8692, 8746, …) | |
  | Other (8738: a Church-written summary not in the talk) | 1 | |
  | A greeting or "amen" | 0 | |
  | The first paragraph | 1 (8686) | |
  | An occasion line | 0 in ordinary talks; 3 of the 4 short procedural addresses (Oaks introductions and closing remarks 8801, 8835, 8906; the fourth, 8869, used its testimony) | |
  | A prayer | none to measure | 0 prayers among 2023+ talks |

  - The prayer rule is a **policy choice**: there are no 2023+ prayers to
    measure (no real prayer text in the corpus after the 1950s). It comes
    from 525 in the v1 re-pilot.
  - The procedural-occasion exception rests on **3 of 4** talks, all by one
    speaker.
  - The re-pilot's banned sources this rule names: 3130 (a First Presidency
    letter read aloud), 4725 (the Primary song "I Am a Child of God") and
    525 (a tribute inside a prayer).
  - **Why v3** (William, 2026-12-01): every kicker miss in three pilots came
    from the section written as a growing ban list with no real examples
    (4725 in v0, v1 and v2; v1's petition ban moved 525 to a tribute), while
    the preview section, written as a positive form with 8 real Church
    previews, had no wrong preview in three pilots. Anthropic's prompting
    guidance says the same: tell the model what to do rather than what not
    to do. v2's 4725 kicker, "Rich blessings are in store, and if you learn
    to do His will, you will live with Him once more", is the Primary song
    "I Am a Child of God" reworded into "you"; its paragraph P6 ends `(See "I
    Am a Child of God," Hymns, 1985, no. 301.)`. v2's 8293 kicker was the
    sustaining motion ("It is proposed that the First Presidency sustain
    Russell Marion Nelson…").
- **Proof of the v3 source test on the Church's 268 2023+ kickers**
  (2026-12-01). Paragraphs: the measurement's saved read-only fetch
  (`kicker_sources.py fetch`, Weaviate `ConferenceTalkParagraphs`), which is
  the text `prepare` writes: equal paragraph for paragraph with the inputs of
  pilot talks 7754, 8128, 8393 and 8536. Mechanical half:
  [measurements/kicker_v3_proof.py](measurements/kicker_v3_proof.py)
  `church`; every row below then read by hand.

  | v3 clause | Church kickers it touches | Excluded |
  |---|---|---|
  | Own wording, outside quotation marks | 8652's source sits inside quotation marks (Mark 4:39); the other 267 don't | 8652 |
  | Hymn or song lyric, even reworded | No source is a lyric. 3 source paragraphs mention a song (8742, 8803, 8887); in each the lyric is quoted elsewhere in the paragraph and the source is the speaker's own sentence. 8752's quoted phrase "blessed to open the last dispensation" is from the hymn "Praise to the Man" (the talk's title quotes its first line): a short quoted lyric phrase inside the speaker's sentence, which the quoted-phrase clause allows | none |
  | A citation marks the words it closes | 6 source paragraphs hold an inline citation (8676, 8776, 8833, 8842, 8873, 8895), all after the source; each closes a scripture quotation, never the source. In 8776 and 8842 the source sentence runs on into a quoted, cited phrase ("…the very “ministering of angels…” (Doctrine and Covenants 13:1)", "…and offer our “firstlings of [the] flock” (Moses 5:5)") and the Church ended the kicker just before it | none |
  | Short quoted phrase kept | the 8 own-sentence-with-quoted-phrase kickers: 8672, 8692, 8696, 8746, 8752, 8787, 8840, 8900 | none |
  | States the message (no greeting, "amen", story beat, occasion remark) | 0 greetings, 0 story beats; occasion lines only in the procedural talks below | none |
  | Introduction or closing remarks | the 3 Oaks occasion lines 8801, 8835 (introductions), 8906 (closing remarks); 8869 used its testimony | none |
  | Sustaining or prayer | none among the 268 | none |
  | Copy rules (not the source test): the source is a line of the talk | 8738, a Church-written summary not in the talk | 8738 |

  - **Result: the rule excludes exactly 8652 and 8738,** as expected; it
    keeps all 8 quoted-phrase kickers and all 3 Oaks occasion lines.
  - Only 36 of the 268 talks hold any inline citation: modern talks carry
    citations as footnotes, which the paragraph text leaves out. The
    citation clause matters mostly for talks before about 2000, where
    citations are inline (4725).
  - 8801's kicker adds "now" ("We now go forward…"), which v3's edits don't
    allow; the 85% overlap check passes it.
- **Sustainings have no Church kicker.** Of the 5 talks `nonsermon_kind`
  calls sustaining (§6), 3130, 8293, 8452 (Hosanna Shout) and 8836 have no
  official kicker; the two solemn-assembly sustainings with full Church data
  (8293, 2018; 8836, 2026) have a summary preview and no kicker, which is
  what v3 does. 7626 (2009, a welcome with a vote in it) has its opening
  lines as kicker, the 2009 style.
- **The pilot 50 under v3** (the v2 answers in
  `/srv/projects/talk-metadata-history/pv2/final/`, inputs read-only from
  the work folder; `kicker_v3_proof.py pilot`, then read by hand). 34 talks
  called for a kicker: 32 kickers and 2 nulls; the other 16 have an official
  `quote` kicker.

  | Talk | v2 kicker source | Under v3 |
  |---|---|---|
  | 4725 | the Primary song reworded into "you"; P6 ends with its Hymns citation | **changes**: a lyric, even reworded; another line or null |
  | 8293 | the sustaining motion | **changes**: null (a sustaining) |
  | 3130 | null (v2: the message is only in the letter read aloud) | null; the reason is now that it's a sustaining |
  | 525 | null (a prayer) | null |
  | 1815 | own words; the next sentence quotes Moses 1:39 and cites it | allowed: the citation closes the quotation |
  | 2838 | own words; the next sentence quotes Ether 2:9–10 and cites it | allowed, same |
  | 3650 | own words, ending where the sentence runs into the quoted, cited "to bring to pass…" (Moses 1:39) | allowed: what the Church did in 8776 and 8842 |
  | 1231, 2391, 3725 | own words; a citation earlier in the paragraph closes an earlier quotation | allowed |
  | the other 24 | own words, no citation in the paragraph | allowed |

  So the two rule decisions change exactly 2 of the 34 (4725, 8293); 3130
  and 525 keep a null for a new or restated reason.
- If nothing qualifies, return `null`.
- **Checks:**
  - `kicker_source` is an exact substring of the `kicker_paragraphs` text
    (the two joined by a space when there are two)
    after normalizing whitespace and quote marks. Trailing `.,;:!?` on
    `kicker_source` is ignored (v1; 4806 and 2301 ended a trimmed source on
    "." where the talk has ","); every word must still match.
  - `kicker` has no `…` and no `[`. 12–28 words is asked; under 8 or over 40
    fails, anything else outside 12–28 is an advisory.
  - At least **85%** of the kicker's content words come from the source
    paragraph, or are names found elsewhere in the talk.
    - Definition ([measurements/kicker_overlap.py](measurements/kicker_overlap.py)):
      both texts go through the method-notes normalization; content words are
      tokens of 2+ characters not on the script's stopword list, counted as a
      set. Score = |K ∩ (P ∪ (N ∩ T))| / |K|, where K is the kicker's content
      words, P the source paragraph's, T the whole talk's, and N the kicker's
      capitalized words that don't start a sentence.
    - Name credit (N ∩ T) is what lets a named pronoun pass ("Him" → "the
      Lord"): talk 8744's real source paragraph scores 0.60 without it and 1.0
      with it. It doesn't check that the name is the right one. "Heavenly
      Father" and "Jesus Christ" both appear in nearly every talk, so a "He"
      named as the wrong one passes. Only the prompt rule above and human
      review guard that.
    - Measured on the 268 real 2023+ kickers (best single paragraph, with
      credit): min 0.43, p1 0.89, p5 and up 1.0. The lowest acceptable
      adaptations score 0.889 (8891, 8826). At 85%, a kicker of 7+ content
      words may add one word, not two.
    - Below 85% among the real ones: 8738 (0.43) is our extraction damage,
      not the Church's kicker. The kicker backfill's `get_text(strip=True)`
      glued its citation into the text ("(see3 Nephi 27:21Mosiah 26:2227:13The
      combination…"). 8789 is a real Church kicker built from two consecutive
      paragraphs: 0.71 against one, 1.0 against both, which is how `validate`
      scores it (P is the `kicker_paragraphs` text). Joining two paragraphs
      raised the score of 6 real kickers and changed no other verdict. 8652
      (0.85) passes but is a scripture quotation, which §4.2 bans as a source.
    - Known gap: name credit also lets a capitalized idea from elsewhere in the
      talk through (8715 swaps in "His Atonement", 8791 inserts "Easter").

### 4.3 `topics` (only when the talk has none)

- Choose **2–6** topics from the provided list (the 335 names in
  `conference_topic`). Most names are lowercase ('faith', 'repentance',
  'death'); only proper names are capitalized. Copy them as listed. (v3's
  prompt dropped the lowercase line; v4 restores it.) Order them
  by importance in the talk. Talks that already have topics average 4.1 (16,508 assignments across
  4,069 talks).
- A topic counts only when the talk's main message is about it, or at least
  one full paragraph develops it. A passing mention doesn't count: "temple"
  named once is not the topic Temples.
- Don't create new topics, merge topics, or approximate one. If the closest
  topic is only loosely related, leave it out.
- Return `[]` with a reason when nothing fits.
- **Check:** every name is in the list, ignoring case; the list's spelling is
  stored (v1: 3 of 14 v0 first tries failed only on case). Over 8 fails; 1 or
  7–8 is an advisory; 0 needs a reason.

### 4.4 `preview` (every talk whose official preview kind isn't `summary`)

From v4 every talk returns a preview group; `validate` keeps it only when the
official preview kind isn't `summary` (§5, "Kept or discarded").

Stored as the generated preview, next to `talk_preview` and never replacing it.
How the generated previews are displayed or embedded is decided later, not in
this run.

- **Write one sentence, 15–35 words,** following the Church's current form:
  `<Title> <Surname> <verb> that <central message>.`
  - Title and surname come from the input (Elder, President, Sister, Bishop, Brother).
  - Use a present-tense verb: teaches, explains, testifies, shares, invites, encourages.
- **Describe the main message:** what the speaker teaches or urges. Not a
  list of topics, the occasion, or what happens in the stories.
- **Don't include:**
  - praise words such as "powerful" or "inspiring"
  - a scripture reference
  - more than 8 words quoted together
  - claims the talk doesn't make
- **For a talk that isn't a sermon,** describe what it is, for example
  "President Tanner presents the names of General Authorities and officers
  for a sustaining vote."
- **A null title with none shown in the talk:** start with the speaker's full
  name instead (5266, "By Doris Sertel, from Germany"). Never guess Sister or
  Brother from a name.
- **Skipped:** `preview: null`, `preview_paragraphs: []`, and a reason.
- **Evidence:** 1–3 paragraph numbers that carry the message, in
  `preview_paragraphs`.
- **Prompt examples:** the prompt includes these 8 real official previews,
  fixed so the prompt doesn't change between talks. Official summaries only
  exist from 2014 on. They were chosen to:
  - cover all five titles (Elder, President, Sister, Bishop, Brother), so the
    title visibly comes from the input
  - follow the `<verb> that` form exactly, with no quoted phrases, scripture
    references or praise words
  - use topics common in the 1940s–80s talks that most of the generation is
    for (repentance, tithing, the Book of Mormon, priesthood duty, obedience),
    and nothing tied to the present day
  - vary in structure (a contrast, a list, a condition, a promise, an
    audience-named talk) and in length, from 17 to 32 words

  | talk_id | Preview |
  |---|---|
  | 8198 (2016) | Elder Christofferson explains that God’s love is infinite and eternal but His greater blessings are conditioned on obedience. |
  | 8216 (2016) | Brother Ashton teaches that the doctrine of Christ includes faith, repentance, baptism, the sacrament, the gift of the Holy Ghost, and enduring to the end. |
  | 8386 (2019) | President Oaks teaches that Jesus Christ’s Atonement makes repentance and forgiveness possible for all if they follow the conditions prescribed by the Savior. |
  | 8408 (2019) | Sister Aburto testifies that the Savior can help all of God’s children endure mental and physical infirmities. |
  | 8436 (2020) | Bishop Caussé teaches that the Book of Mormon restores the true knowledge of Jesus Christ and His Atonement. |
  | 8510 (2021) | President Eyring teaches priesthood holders that the purpose for their receiving the priesthood is to bless people on the Lord’s behalf and in His name, magnifying their callings with love and diligence. |
  | 8693 (2023) | Elder Uchtdorf teaches that it is never too late to repent and return to the path that leads to God. |
  | 8899 (2026) | Elder Villanueva teaches that the Lord will bless us in subtle but significant ways when we obey the law of tithing. |

  Some text arrives HTML-escaped, so `prepare` runs `html.unescape` on names
  and official fields before they go in the input or any check:
  - `speaker_name` on 50 talks (19 speakers, e.g. talk 8436 is `G&eacute;rald
    Causs&eacute;`). It comes straight from core.db's speaker table; the
    pipeline doesn't unescape it.
  - `talk_preview` on 443 talks, nearly all 1990s (`&quot;` 888 times,
    `&amp;` 4). It's already escaped in the saved Church data
    (`db/one-off-migration/talk_previews.json`).
- **Check:** the preview starts with the speaker's title and surname (or,
  when `speaker_title` is null, the full `speaker_name`), has no line break,
  and its paragraph numbers exist. Words: over 50 fails, outside 15–35 is an
  advisory. Paragraphs: 0 or over 5 fails, 4–5 is an advisory.
  - `prepare` puts the title in the input as `speaker_title`, from the
    speaker's role at the time: President for the First Presidency, the
    President and Acting President of the Twelve, and (from April 2022) an
    auxiliary's general president; Bishop for the Presiding Bishopric;
    Sister/Brother for auxiliary presidencies; Elder for the Twelve, Seventy
    and Assistants. A role that doesn't decide it (no role, a local calling)
    gives `null`, and then any of the five titles passes.
  - `speaker_surname` drops a generational suffix ("Pingree, Jr."), and a
    compound surname may be shortened to its trailing words ("de Paula
    Parrella" → "Parrella"), as the Church's own previews do.
  - Proven on the 2014+ official summaries in `<Title> <Surname>` form: 752
    of 761 pass. The 9 that fail are Church typos or data errors ("Elder
    Bowens", "Bishop Causée", 8880 credited to the wrong speaker) and two
    one-off titles (President Pace 2019, Elder Nelson 2017).

### 4.5 `likely_questions` (every talk)

- **Write 5–8 questions** that someone might type into a search when looking
  for this talk's help or teaching.
- **How to word them:**
  - Use plain modern wording, even for a talk from 1950.
  - Write in first or second person where it's natural ("How can I…", "Why does God…").
  - Leave out the speaker, the title, the date, and words a searcher wouldn't know.
- **The talk must answer each question substantially,** not just mention the
  subject. Give each question a paragraph number in `evidence`.
- **Ask about what the talk teaches and how someone would find it**
  (prompt_version 2, William). Never a question whose answer is a fact that
  changes over time: membership or missionary counts, the number of
  temples, who "the current prophet" is, anything true "today". From the v1
  re-pilot: 8037 "How many members does the Church have today?" and "How
  many missionaries are serving right now?" (2014's answers), 8293 "Who is
  the current prophet…". If that leaves none, `[]` with a reason is fine.
- **Mix:**
  - at least 2 personal or practical questions ("how do I…")
  - at least 1 doctrinal question ("why…" or "what is…")
  - no yes/no questions
  - no two questions that ask the same thing in different words
- Only questions the text answers; fewer than 5 good ones is fine, and `[]`
  with a reason when it answers none. (v0 returned `[]` for sustaining,
  report and brief remarks; v1 judges the text.)
- **Check:** the evidence paragraph numbers exist; over 10 fails, 1–4 or 9–10
  is an advisory, 0 needs a reason. A missing "?" is added and duplicates
  (after normalizing) are dropped by validate.

### 4.6 `stories` (every talk; 0 is fine)

- **Include** every story or concrete illustration the speaker tells: specific
  people doing specific things.
  - This covers personal and family experiences, historical accounts, and
    analogies or parables told over at least a few sentences.
  - Include a scripture story only if the speaker retells it, not if it's
    only cited.
- **For each story:**
  - `label`: 3–8 words, named the way a listener would remember it, built
    from the story's concrete nouns, e.g. "the broken china plate" or "boy
    lost in the snowstorm". Not its moral.
  - `kind`: one of `personal`, `family`, `historical`, `scriptural`, `analogy`, `other`.
  - `paragraph`: where the story starts.
  - `quote`: 5–20 words copied from the story.
- **Don't invent a story** or turn general advice into one.
- **Check:** each quote is a substring of its paragraph. A story with a label
  already used is dropped by validate.

### 4.7 `search_terms` (every talk)

- **List 5–15 lowercase words or short phrases** (usually 1–5 words; a
  distinctive phrase a searcher would type can be longer, never a sentence)
  a searcher might use that the title, topics and preview don't already cover:
  - synonyms and modern wording for what the talk discusses
  - people and places that are central to it
  - distinctive phrases the speaker keeps returning to
- **Each term must relate to the talk's main content.**
- **Leave out:**
  - generic terms ("gospel", "church", "god", "jesus christ", "faith") unless
    the term is itself the talk's subject
  - speaker names
  - dates
- **Check:** no term on the generic stop list, no term naming the speaker,
  and no year (1800–2099). Count: under 3 or over 18 fails, 3–4 or 16–18 is
  an advisory, 0 needs a reason. Length: 9+ words fails, 6–8 is an advisory
  (v0's two 6-word failures, 6160 and 525, pass with an advisory). Validate
  lowercases and dedupes.
  - Naming the speaker: the term holds the surname together with a given name
    or a title, or the surname alone when the talk never uses it as an
    ordinary lowercase word. 67 of the 473 GC surnames are ordinary words
    (Child, Strong, Golden), so a bare surname alone isn't enough for those.
  - v9 (PILOT_V5: 325, 1386, 8006): the bare surname doesn't name the speaker
    after another given name the talk itself puts before it ("john tanner"
    in N. Eldon Tanner's talk), or when the surname is an ordinary lowercase
    word in this talk or in ≥3 GC talks
    (`docs/talk-metadata/measurements/surname_words.json`, built by
    `surname-words`; "young" 3,469 talks). The file is required.
  - Added after the smoke test: talk 1158 returned "henry d. moyle" and
    "semi-annual conference 1961", which the first check list let through
    ([SMOKE_TEST.md](SMOKE_TEST.md)).

### 4.8 `title` (only for talks titled "Untitled"; v1)

188 GC talks have the title exactly "Untitled": ids 4–1474, all 1942–1969
(counted read-only in Weaviate; 687 in the pilot). `prepare` puts `title` in
`generate` for those talks only.

- 2–10 words naming the talk's main message in plain wording, the way GC
  titles read.
- Stored as the generated title beside the official one, never replacing it.
- **Check:** 2–10 words; not "Untitled"; no surrounding quotation marks; no
  line break. Null needs a reason.

---

## 5. Output schema (the agent's typed result, saved as `raw/<talk_id>.json`)

The same shape is written twice: as an Effect `Schema` in the workflow, so T3
checks it, and in `validate`, which checks everything else.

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

- **Always returned (v4):** both field groups, `preview` + `preview_paragraphs`
  and `kicker` + `kicker_source` + `kicker_paragraphs`, on every talk; null
  (`[]`) with a reason counts. `topics` only when `generate` lists it, `title`
  only for "Untitled" talks. The workflow's per-talk `returns` schema
  requires exactly these (and lists nothing else), so T3 sends a missing or
  an unasked key back to the agent in its own session. v1–v3 asked for a
  group only where the label or `generate` called for it.
- **Must be present** (`validate`, unchanged): a field group that `generate`
  or the label calls for. Null with a reason counts as present. Under the v4
  schema this can only fail for an answer that bypassed it.
- **Kept or discarded (v4, William 2026-12-02: one fixed shape, code decides
  what to keep).** `validate` keeps:
  - the preview group when `official_preview_kind` is `missing`,
    `editorial_note`, `opening_lines` or `pull_quote` (discarded for
    `summary`);
  - the kicker group when `official_kicker_kind` is `missing` or
    `editorial_note` (discarded for `quote`), except for a `content_type` of
    `sustaining` or `prayer`, whose kept kicker is null (§4.2, the v3 rule,
    enforced in code). If such a talk's `skipped` has no kicker reason,
    validate writes the rule there.
  - `topics` and `title` only when `generate` lists them (an unasked
    `"title": null`, 3130 v3 run 1 and 2009 v3 run 2, is discarded).

  A discarded group is taken out of the kept answer and stored in `final/` as
  `"discarded": {"<field>": {"value": {<the keys as returned>}, "reason":
  "<why>"}}`, with a `"<field> discarded (<why>)"` line in `fixes`. It is
  never content-checked (a bad discarded kicker can't fail a talk) and never
  loaded as Church or generated data; Church data is never overwritten.
  v1–v3 failed a group that wasn't called for ("must be absent").
  `talk_metadata.py report` tallies the discards by field and reason
  (`discards`, with how many were non-null). `answer_of()` puts the discarded
  values back, for `score-labels`, `report` and `testwork`.
- `schema_version` is 3 from v4 (the groups are always returned, and `final/`
  can hold `discarded`); 2 from v1 (the `prayer` type and `title`).
- **Must appear in `skipped`:** a field the agent can't do.
- **`content_type_reason`** is the one-line reason §4.1 asks for with
  `other`; it may be left out otherwise.
- **Checked by `validate`:** the two `official_*_kind` values agree with what
  the input says. A field the input marks missing must be labelled `missing`,
  and a field that is present must not be.

---

## 6. Pilot gates (must pass before prompt_version 1 is frozen)

The pilot's job is to catch problems that would repeat across 5,900 talks.
Those show up in a small sample, so it's kept small.

**The sample:** 50 talks, 10 chosen at random from each group:

| Talks | Group |
|---|---|
| 10 | 1942–1970 (no Church data) |
| 10 | 1970s–80s (opening-line previews) |
| 10 | 1990s |
| 10 | 2010+ (control) |
| 10 | Non-sermons: sustainings, audit reports, read-for-speaker, plus talks with editorial notes |

**The drawn sample** (2026-11-30, `talk_metadata.py sample`, seed
`20261130`). It's written to
`/srv/projects/talk-metadata-measured/sample/pilot50.json`, outside the
agents' folder (see "Measured labels"), and the inputs were prepared with
`prepare --ids`. Each talk is in exactly one group: the non-sermon group is
tested first, and the year ranges don't overlap. The smoke-test talks 1158,
2459 and 8844 are left out. Drawn again after the non-sermon fixes below,
with the same seed, against the rebuilt db (#29 and #32 kicker fixes).

| Group | Exact membership | Pool | Drawn |
|---|---|---|---|
| `pre1971` | Session year ≤ 1970 and official preview, kicker and topics all missing (true of every talk up to 1970) | 1,809 | 119, 189, 288, 620, 687, 722, 1208, 1267, 1575, 1815 |
| `opening_lines` | Session year 1971–1989 and the measured preview kind is `opening_lines` | 1,363 | 2009, 2391, 2675, 2777, 3162, 4704, 4725, 4791, 4802, 4806 |
| `1990s` | Session year 1990–1999 | 718 | 5001, 5322, 5395, 5552, 5628, 5924, 6059, 6068, 6152, 6160 |
| `2010plus` | Session year ≥ 2010 | 1,174 | 7754, 7837, 7852, 8100, 8128, 8130, 8132, 8159, 8393, 8536 |
| `nonsermon` | A detected non-sermon (below), or a measured `editorial_note` preview or kicker, any year | 111 | 525, 1231, 2301, 2838, 3130, 3650, 3725, 5266, 8037, 8293 |

- 733 talks are in no group: 1971–1989 talks without an opening-line preview,
  and 2000–2009.
- **The "delivers a message titled" previews stay in their year group.**
  They're the normal 1991–1997 preview (442 talks). Moving them to the
  non-sermon group would leave a 1990s group of 282 talks that doesn't
  represent the decade. Five of the drawn 1990s talks have one (5001–5628).
- **The non-sermon group is drawn round-robin** over five sub-kinds
  (sustaining, report, read_for_speaker, brief_remarks, editorial_note), at
  random within each, so it holds 2 of each: 3130 and 8293 sustaining; 1231
  and 2838 reports; 3650 and 3725 read for the speaker; 525 and 8037 brief
  remarks; 2301 and 5266 editorial notes.
- **Forced in:** 1267 ("The Correlation Program", 1963, 6,859 words, the
  longest GC talk), replacing 1503. None of the 10 longest talks came up in
  the draw, and the §6 100k-token gate needs one. A forced talk replaces one
  of its own group, never an earlier forced talk; in the non-sermon group it
  replaces one of the same sub-kind, so the spread stays even. No editorial
  note had to be forced: 2301, 3650 and 3725 have both an editorial preview
  and kicker, 5266 an editorial kicker, and 5001–5628 the 1990s title line.
- **What the redraw changed.** 23 of the first draw's 50 are still in. The
  first draw was 118, 188, 287, 618, 685, 720, 1206, 1267, 1573, 1813 /
  2009, 2391, 2675, 2777, 3161, 4703, 4724, 4790, 4801, 4804 / the same
  1990s ten / 7754, 7836, 7851, 8098, 8126, 8128, 8130, 8157, 8390, 8534 /
  1231, 2001, 2838, 3650, 3725, 4805, 5183, 7025, 8293, 8427. The non-sermon
  fixes moved 525 and 24 out of `pre1971`, and 7770 and 7995 out of
  `2010plus`, so the same seed lands one place over in those sorted pools
  (118 → 119 and so on). The non-sermon group changed with its pool (106 →
  111). The 1990s pool didn't change, and neither did its ten.

**Non-sermon heuristic** (`nonsermon_kind`; first match wins). All 69 talks it
finds are listed in `sample/nonsermons.json` beside `pilot50.json`.

| Kind | Rule | Found |
|---|---|---|
| sustaining | Title "Solemn Assembly" or "Hosanna Shout", or 2 or more vote phrases, any length ("manifest it by the uplifted hand", "All in favor, please manifest it", "Any who may be opposed may…", "it is proposed that … be sustained") | 5: 3130, 7626, 8293, 8452, 8836 |
| report | Title "Report from/of/on …" or "…: A Report", or audit or statistical-report wording in P1–P2 | 11: the four 1962 Correlation Committee reports, four 1949–1959 mission-tour reports, 1350, 2838, 3500 |
| read_for_speaker | Official preview or kicker "(Read by …)", or "his message was read by" in P1–P2 | 6: 3309, 3650, 3725, 3804, 4578, 4775 |
| brief_remarks | Title Welcome, Opening/Closing/Concluding/Introductory Remarks or Message, Introduction, Remarks, Invocation, Benediction, Until/Till We Meet Again, A Word at Closing; under 1,000 words | 47 |

Vote phrases, counted on all 5,911 talks: 3130 has 19, 8293 and 8836 15
each, 7626 2, and 7025 and 3125 one each. One phrase is a sermon that
mentions or embeds a vote, so the count beats a word limit.

What the review's fixes changed:

| Talk | Before | After | Why |
|---|---|---|---|
| 3130 (1978, 1,539 words) | sermon | sustaining | "All in favor, please manifest it": the comma broke the old pattern |
| 7025 (2004, "Condition of the Church") | sustaining | sermon | one vote phrase |
| 24, 3385 ("Remarks"), 525 ("Invocation"), 7770 and 7995 ("Till We Meet Again") | sermon | brief_remarks | titles added |

The GC set has almost no standalone sustainings or audit reports. The SCI
release leaves most of them out, so the sustaining and report kinds are
small. The length limit on brief remarks keeps out the 1940s–50s "Closing
Address" talks, which are full sermons (1,000–4,500 words). Calls to read by
hand: 7626 is a welcome talk with a sustaining vote in it. The mission-tour
reports (392, 747, 874, 982) and 3500 ("A Report of My Stewardship") may read
as sermons. 3385 ("Remarks", 1980) is about a postage stamp.

**Mechanical gates, over all 50:**

- Schema-valid on the first try for at least 48 of the 50. No talk fails after
  its retry.
- The kicker source check passes for 100% after retry.
- The story quote check passes for 100% after retry.
- Every topic is on the list, 100%.
- No request exceeds 100k tokens. Record the largest seen.
- Usage per talk is recorded as a share of the Pro window, so the full run
  can be paced.

**Label check:** Haiku's `official_preview_kind` and `official_kicker_kind`
are compared with the labels measured in §1, on every talk that has an
official value. Every disagreement is read. Haiku keeps the labelling job if
it's at least as accurate as the measurement. Otherwise the driver assigns the
labels.

- `talk_metadata.py score-labels` does the comparison. It reads every answer
  in `final/` and `failed/`, `provenance.earlier_attempts` included, and lists
  each disagreement with the official text and the measured rule that fired.
  It also says whether the two labels call for the same thing
  (`same_generate`): `opening_lines` and `pull_quote` both generate a preview,
  so a disagreement between them changes nothing. A tally is kept for each
  talk's final answer and for all attempts.
- A label measured on an input that has changed since (`input_sha256`) is
  flagged, not silently compared.

### Measured labels (heuristic version 2)

`talk_metadata.py labels` writes `/srv/projects/talk-metadata-measured/labels.json`.
It covers the 4,086 GC talks with an official preview or kicker: their kinds,
the rule that fired, how much of the text was found, the official text, and
the hash of the talk's input. It reads each talk through the same
`build_inputs` that `prepare` uses, so the measurement sees exactly the text
Haiku gets.

**Outside the agents' folder.** The agents run with full access in the work
folder, so a label file there could be read and bias the label check. The
labels and the sample live in `/srv/projects/talk-metadata-measured/`
(`--measured` changes it). `labels`, `sample` and `score-labels` refuse a path
inside the work folder. Nothing under `/srv/projects/talk-metadata-work/`
holds a measured label. The workflow never reads them.

**Text.** Measured on the db rebuilt 2026-11-30 with the #29 and #32 kicker
fixes (main 8420d75). Against the labels from before the rebuild:
- 29 stored kickers changed.
- **No label kind changed.**
- Kicker matches only got better: 7 partial → exact, 6 first-80-characters →
  exact, 3 not found → exact (6069, 6074, 6426, where the glued text had
  broken the match), and 7498 not found → partial.
- Every pilot input's hash matches its label's (38 talks; the other 12 have
  no official preview or kicker).

After any later rebuild, rerun `labels` and `prepare` together;
`score-labels` flags a label whose input has changed since.

**Citations.** Matching ignores any parenthetical that holds a chapter and
verse ("(Isaiah 7:15)", "(see 3 Nephi 27:21; Mosiah 26:22; 27:13)") and a
citation glued onto the end, because the paragraphs carry those as footnotes.
That's for matching only; nothing is stripped from stored data or inputs.
8738's kicker still isn't found with its citation dropped: it's a paraphrase
("This is the Savior's gospel, and this is His Church"), so it's a `quote`.
Version 2 differs from version 1 only in this wider citation match. It moved
6 previews between "exact" and "first 80 characters" and changed no kind.

**Rules.** Text is normalized as in the method notes, after the citations
above are dropped. "Found" means the whole text is a span of the talk, or its
first 80 characters are, or at least half of its 6-word runs are (the
kicker_test.py measure).

| Kind | Rule, in order |
|---|---|
| preview `editorial_note` | Not found in the talk, and an editorial pattern matches: "Address delivered…", "(Read by…", "The following sermon/is…", "This address…" / "Part of this address…", "videotape presentation", "From a satellite broadcast", "prepared this article", "Special Message…", "give us glimpses of", "X's address at the…", "X delivers a message titled…", or a bare name ("Linda K. Burton", 2014) |
| preview `opening_lines` | Found in P1–P2 (fully, or by its first 80 characters; a partial match only when it isn't a third-person summary) |
| preview `pull_quote` | Found later in the talk, on the same terms. Also a line not found that isn't third person: a paraphrase in the speaker's voice (17 talks, 1997–2015, all flagged ambiguous) |
| preview `summary` | Third person: a title and name followed by a verb near the start ("Elder Lynn G. Robbins of the Seventy teaches", "Using imagery from …, Elder Holland gives"). Any title and name passes, because the Church's own summaries misspell some (Causée, Bowens). A summary that borrows the talk's words is still a summary. |
| kicker `editorial_note` | Not found, and an editorial pattern matches or the year is 1971–1993 |
| kicker `quote` | Everything else: found, or not found after 1993 (a paraphrase in the speaker's voice, §2) |

**Reproducing the first measurement.** `labels.json` also records the counts
from the method as first run (`spec_method`): preview 80-character prefix only,
kicker_test.py on the kicker, no citation handling. These are from before the
rebuild; after it the kicker rows read 1,739 / 365 / 39 + 53, because the
fixed kickers match better.

| Measure | Spec | Reproduced | Note |
|---|---|---|---|
| Preview missing | 1,833 | 1,833 | |
| Opening lines (prefix in P1–P2) | 1,490 | 1,490 | |
| Found later (pull quotes) | 1,012 | 1,012 | |
| Not found (the spec's summaries) | 1,576 | 1,576 | |
| Kicker exact | 1,722 | 1,723 | 8262. Its kicker spans P35–P37. kicker_test.py joins Weaviate's paragraphs in the order the query returns them, not by paragraph number, and missed the span. |
| Kicker partial | 378 | 377 | the same talk |
| Kicker not found | 96 (39 + 57) | 96 (39 + 57) | |

**What the measured labels change, and why:**

| Kind | Spec | Measured | Difference |
|---|---|---|---|
| preview `editorial_note` | 32 | 479 | 442 "X delivers a message titled …" (437 from 1991–1997, 5 from 1972–1980), plus 37 others. The spec's list of 32 wasn't saved. These labels find 31 of the kinds it describes (address delivered 22, read by 5, "the following" 1, videotape 1, "this address" 1, satellite broadcast 1) and 6 new ones: four 2014 previews that are only a name (8071–8074) and two "Elder X's address at the October 2014 General Conference" (8048, 8050). |
| preview `opening_lines` | 1,490 | 1,526 | +36. 9 found once a citation is ignored ("“Will a man rob God?” (.) This…"), 27 edited first lines found by their 6-word runs. |
| preview `pull_quote` | 1,012 | 1,176 | +164. Edited pull quotes from 1997–2013 with `…` or `[ ]`, which the 80-character test can't find, plus the 17 paraphrases. |
| preview `summary` | 1,576 | 897 | Only third-person summaries are left, all from 2010 on |
| kicker `editorial_note` | ~39 | 41 | The 39, plus 6236 ("From a satellite broadcast… 1999") and 7518 ("President Faust prepared this article…", 2007). The patterns alone catch all 41. |
| kicker `quote` | ~2,157 | 2,155 | |

**Hand check.** Five random talks of each label (seed 42) were read against
their text. All 30 were right. Examples: 5607 "Henry B. Eyring delivers a
message titled…" (editorial note); 2545 opening lines from P1; 6283 pull
quote from P15 of 17; 8626 "Elder Sitati teaches how…" (summary); 5265
"Sisters from five different continents…" (editorial kicker); 7888 kicker
exact in P8.

**Ambiguous, read these if Haiku disagrees** (43 flagged in `labels.json`):

- 17 previews from 1997–2015 that aren't found and aren't third person, e.g.
  6611 "Fill your mind with truth; fill your heart with love…". Labelled
  `pull_quote` (a paraphrase); `summary` is arguable.
- 26 opening-line or pull-quote previews only half found (6-word-run share
  0.50–0.58).
- 2000s talks whose pull quote comes from P1–P2 count as `opening_lines`
  under the method notes (61 in the 2000s, e.g. 7646). Both kinds generate a
  preview, so this doesn't change what's made.
- 5410 (1993): the preview "Combatting Spiritual Drift—Our Global Pandemic" is
  a heading inside the talk, so it measures as `pull_quote`.

The 1990s "delivers a message titled" line is settled: an editorial note
(William, 2026-11-30). The prompt names it as an example.

**Human review:** William reads 15 talks, 3 from each group, and scores each
generated field good / acceptable / wrong.

- Below 10% wrong on preview and topics.
- Zero invented stories.
- Every non-sermon classified correctly.

**Topics control, for talks that already have Church values:** generate
topics for 20 talks from 2010+ that have them, then compare against the
official topics.

- At least 60% of generated topics match the official list.
- At least half of the official topics are recovered.

Generated output is compared only. It never replaces official data.

How it runs (v1; the v0 pilot had no data for it):
- **The talks:** `talk_metadata.py sample-topics-control` draws 20 GC talks
  from 2010 on with at least one official topic, seed `20261201`, the same
  way `sample` draws (sorted pool, `random.Random(seed).sample`), leaving out
  the pilot 50 and the smoke-test talks. The list and each talk's official
  topics go to `/srv/projects/talk-metadata-measured/sample/topics_control.json`,
  outside every work folder. Drawn 2026-12-01: pool 1,189; 7783, 7844, 7881,
  7905, 7994, 7997, 8011, 8044, 8046, 8066, 8104, 8183, 8191, 8223, 8337,
  8374, 8388, 8646, 8819, 8858.
- **The inputs hide the answer:** `prepare --topics-control` writes them
  with `official.topics: []`, `topics` in `official_missing` and `generate`,
  and the `topic_list`: exactly what a talk with no topics looks like. Nothing
  in the input says it's a control.
- **Their own work folder,** `/srv/projects/talk-metadata-control`
  (manifest `topics_control: true`). The loader copies only the real
  `final/`, and `next` there never sees these talks. `prepare
  --topics-control` refuses the real folder, and a folder can't mix the two
  kinds. The workflow takes `work` for this run (§7); the agents still run in
  the work-folder project and read the control input by its absolute path
  (the brief says it's the only file to read). **Run the control before the
  full `prepare`:** until then the real folder has no input for these 20
  talks (they're outside the pilot 50), so an agent that wandered into the
  real `inputs/` couldn't see their official topics.
- `score-topics` refuses a folder whose manifest isn't `topics_control`.
- **Scoring:** `talk_metadata.py --work /srv/projects/talk-metadata-control
  score-topics` gives, per talk and overall, the share of generated topics in
  the official list (target ≥ 60%) and the share of official topics
  recovered (target ≥ 50%).

If a check itself turns out to be wrong, it gets fixed and proven against
real data. It is never loosened just so the pilot passes.

### Gates under prompt_version 1

The gates above stand, read against the v1 checks: "schema-valid on the first
try" means no error from `validate` (advisories and fixes don't count against
it). Record the advisories tallied by kind, and the fixes validate made.

**Proof of the v1 checks on the v0 pilot's answers** (2026-12-01; William's
v1 changes are decisions, not loosenings, but they were proven before
locking). `evaluate` (v1) and v0's `check_result` were run over all 56 stored
answers: 50 first tries, 6 retries, the earlier attempts in
`provenance.earlier_attempts`, and `raw/5266.json`, each against the input
it was made from.

| Talk, try | v0 | v1 | Why it changed |
|---|---|---|---|
| 119 a1 | fail: topics 'Death', 'Hope' | pass | case fixed to 'death', 'hope' |
| 1575 a1 | fail: 'Repentance', 'Righteousness', 'Morality' | pass | case fixed |
| 525 a1 | fail: 'Death', 'Prayer' | pass | case fixed |
| 4806 a1 | fail: kicker_source not exact (ends "." where the talk has ",") | pass | trailing punctuation ignored; the words match |
| 2301 a1 | fail: kicker_source not exact (same) | pass | same |
| 6160 a1 | fail: 6-word term 'hearing the voice of the lord' | pass | advisory |
| 8293 a1 | fail: 4 preview_paragraphs | pass | advisory |
| 5266 a1 | **crash** (KeyError 'preview_paragraphs') | pass | `preview: null` with a reason; `preview_paragraphs` taken as `[]` |
| 525 a2 | fail: 6-word term 'blessed are they which do mourn' | pass | advisory |
| 6160 a2 | fail: preview group missing | **fail** (same) | the retry dropped a preview it was asked for, with no reason: still a failure |

- All 8 first-try failures pass, and 6160's retry still fails, as expected.
- **No answer that passed under v0 fails under v1**, and the other 46 v0
  passes need no fix and raise no advisory (v0's ranges kept them inside).
- **Nothing that should fail now passes.** Each hard-check defect was
  injected into every stored answer it applies to; v1 failed all 1,236:

  | Defect | Answers | Failed |
  |---|---|---|
  | story quote word changed / story paragraph missing | 45 / 45 | all |
  | kicker_source word changed / kicker overlap < 85% (3 new words) / kicker > 40 words | 36 each | all |
  | topic not on the list / > 8 topics | 17 / 17 | all |
  | topics returned when not asked | 39 | all |
  | question evidence missing / > 10 questions | 49 / 49 | all |
  | preview paragraph missing / wrong surname / > 50 words / > 5 paragraphs | 46 each | all |
  | official label contradicts `official_missing` | 56 | all |
  | term names the speaker / holds a year / generic ('Gospel') / 9 words / > 18 terms | 56 each | all |
  | called-for preview group dropped | 47 | all |
  | called-for kicker group dropped / null kicker without a reason | 39 / 39 | all |
  | `read_for_speaker` type without the flag / `other` without a reason | 56 / 56 | all |

  Scripts: [measurements/proof_v1_checks.py](measurements/proof_v1_checks.py)
  and [measurements/mutate_v1_checks.py](measurements/mutate_v1_checks.py),
  run 2026-12-01 against `/srv/projects/talk-metadata-work` (the v0 inputs
  the answers were made from).

### Gates under prompt_version 2

The same gates, read the same way as under v1; v2 changes no check. v2 is
re-piloted on the same 50 talks (`pilot50.json`). The topics control is not
rerun: the topics instructions are unchanged, and William decided the
control doesn't drive the prompt (§8, step 7).

### Gates under prompt_version 3

All v2 gates stand, read the same way; v3 changes no check. v3 is run
**twice** on the same 50 talks, keys `pilot-pv3-1` and `pilot-pv3-2`, after
Miller 2024, "Adding Error Bars to Evals": compare prompts on the same items
(paired), and resample to tell run-to-run variation from the prompt's effect.

**The decision-affected set, fixed before the run** (from the v2 answers;
§4.2, "The pilot 50 under v3"): the pilot talks the two rule decisions can
change.

| Talk | Why it's in the set |
|---|---|
| 525 | v2 content type `prayer` |
| 3130, 8293 | v2 content type `sustaining` |
| 4725 | v2 kicker is a reworded lyric |
| 1815, 2838, 3650 | v2 kicker source is followed by a citation in its paragraph |

- 1231, 2391 and 3725 have a citation only **before** the source, so they're
  not in the set (the criterion is "followed by").
- **The rewrite-only set** is the other 43: 119, 189, 288, 620, 687, 722,
  1208, 1267, 1575, 2009, 2391, 2675, 2777, 3162, 4704, 4791, 4802, 4806,
  5001, 5322, 5395, 5552, 5628, 5924, 6059, 6068, 6152, 6160, 7754, 7837,
  7852, 8100, 8128, 8130, 8132, 8159, 8393, 8536, 1231, 2301, 3725, 5266,
  8037. On these, v3 differs from v2 only in wording, so v3 against v2
  measures the positive-framing rewrite alone. If v3 labels one of them
  `sustaining` or `prayer`, it's listed and read on its own, and stays in
  the set.

**Measures:**

1. **Noise floor: run 1 against run 2, per field, all 50.** Equal or not:
   `content_type`, `official_preview_kind`, `official_kicker_kind`,
   `read_for_speaker`, `text_problems` (as a set), kicker null or not, same
   `kicker_paragraphs`, same `kicker_source`. Jaccard: `topics`,
   `preview_paragraphs`, the question `evidence` paragraphs, the story
   `paragraph`s, `search_terms`. Counts: questions, stories, terms.
2. **v3 against v2 on the rewrite-only 43,** each v3 run against v2 with the
   same measures, per talk. A difference counts as the prompt's effect only
   where v3-vs-v2 agreement is below the run-1-vs-run-2 agreement by more
   than its standard error over the talks (paired, per Miller). v2 ran once,
   so its own run-to-run noise is taken to equal v3's.
3. **The affected 7, read by hand in both runs:** 4725's kicker isn't the
   lyric (another line or null with a reason); 8293 and 3130 null with a
   reason, previews still generated where called for; 525 null; 1815, 2838,
   3650 still the speaker's own words, and any change noted.
4. **Output tokens per session:** `report`'s `usage.output_tokens` median
   for each run against v2's median of 12,314 (does a clearer prompt cut
   thinking?). Claimed only if both v3 runs fall on the same side of v2.
5. **Every v2 gate** (mechanical gates, label check), for each run.

**Before run 1** (the setup the workflow run needs, plus one list): note the
child-run logs already in `runs/`, so run 1's can be told apart later.

```bash
W=/srv/projects/talk-metadata-work
H=/srv/projects/talk-metadata-history/pv3-run1
mkdir -p "$H" && ls "$W/runs" > "$H/runs-before.txt"
```

**After run 1, before run 2.** `next` and the parent pick a talk only while
its `status` is `pending` or `failed` (§3 skip rule, `Work.status`):

- `final/<id>.json` at the current input, prompt and schema version →
  `final`, never picked again.
- `failed/<id>.json` at the current versions → `exhausted` at attempt 2;
  at attempt 1 it's `failed`, and `claim` would hand run 2 a retry (attempt
  2 with run 1's answer), not a fresh try.
- `agent_failures/<id>.json` counts outright agent failures against the
  input, **whatever the prompt version**; at 2 the talk is `parked`.
- `raw/<id>.json` waiting is validated by the next `claim` as an answer of
  the current prompt; `claims/<id>` younger than 30 minutes blocks it.
- `report` also reads every `runs/*.json` for agent failures and wall
  times; its usage figures come from the thread ids in `final/` and
  `failed/` only.

So run 1's `final/`, `failed/` and `agent_failures/` records of the 50, and
its child-run logs, move to the history folder; nothing is deleted. First
save run 1's own figures while its files are in place
(`talk_metadata.py report --ids <the 50> > "$H/report.json"`, and
`score-labels` the same way, from the stable worktree). Then, with no
`talk-meta` run active:

```bash
# run-2 reset (§6, prompt_version 3): makes the 50 pending again, moving, never deleting.
set -eu
W=${W:-/srv/projects/talk-metadata-work}
H=${H:-/srv/projects/talk-metadata-history/pv3-run1}
IDS=${IDS:-$(python3 -c 'import json; print(*json.load(open("/srv/projects/talk-metadata-measured/sample/pilot50.json"))["ids"])')}
[ -f "$H/runs-before.txt" ] || { echo "no $H/runs-before.txt (made before run 1); stop" >&2; exit 1; }
for d in final failed agent_failures runs; do
  [ ! -e "$H/$d" ] || { echo "$H/$d exists already; stop" >&2; exit 1; }
done
for i in $IDS; do  # nothing in flight
  for f in "$W/raw/$i.json" "$W/raw/$i.meta.json" "$W/claims/$i"; do
    [ ! -e "$f" ] || { echo "in flight: $f; stop" >&2; exit 1; }
  done
done
mkdir "$H/final" "$H/failed" "$H/agent_failures" "$H/runs"
for i in $IDS; do
  for d in final failed agent_failures; do
    if [ -e "$W/$d/$i.json" ]; then mv -n "$W/$d/$i.json" "$H/$d/"; fi
  done
done
for f in "$W"/runs/*.json; do  # run 1's child-run logs: not listed before run 1
  [ -e "$f" ] || continue
  grep -qxF "$(basename "$f")" "$H/runs-before.txt" || mv -n "$f" "$H/runs/"
done
```

Then `talk_metadata.py next --ids <the 50>` must list all 50, and
`report --ids <the 50>` must count 50 `pending`; only then start
`pilot-pv3-2`. `test_run2_reset_in_the_spec_makes_run1s_talks_pending_again`
runs this exact block (read from this file) on a throwaway work folder with
a final, a failed-once, an exhausted and a parked talk, a run log from
before and one from run 1, and a talk outside the list; and checks that it
stops, moving nothing, when a `raw/` answer is waiting.

### Gates under prompt_version 4

All v3 gates stand, read the same way. v4 changes no content check: a group
that isn't called for is discarded instead of failed (§5, "Kept or
discarded"), and discarded values are never content-checked. **One run** of
the same 50 talks (`pilot50.json`), key `pilot-pv4-1`.

**Measures:**

1. **Every v3 gate** (mechanical gates, label check, non-sermons), with
   "first try" read as no `validate` error.
2. **Against v3's two runs and the noise floor** (PILOT_V3.md, "The noise
   floor"): the same per-field measures, v4 against each v3 run, paired by
   talk. A difference counts as v4's only where v4-vs-v3 agreement is below
   v3's run-1-vs-run-2 agreement by more than its standard error.
3. **Presence failures:** expected 0 (the schema requires the groups). Count
   any `must be returned` error, and from T3's agent threads any submission
   T3 sent back for correction (how many, and for what).
4. **Discards by kind:** `report`'s `discards` (field, reason, how many
   non-null, which talks). Expected: a preview for each `summary` talk, a
   kicker for each `quote` talk, the kicker of each sustaining/prayer talk.
5. **Discarded values never reach the kept fields:** for every final record,
   no kept preview where the label is `summary`, no kept kicker where it is
   `quote`, and a null kept kicker on every `sustaining`/`prayer` talk (3130,
   8293, 525 in the pilot): `kicker`, `kicker_source` null and
   `kicker_paragraphs` `[]`.
6. **Cost:** output tokens per session (median) against v3's 13,299 / 12,597;
   the summary/quote talks now write a preview and kicker they'll discard.

**Proof before locking** (2026-12-02, read-only,
[measurements/proof_v4_keep_discard.py](measurements/proof_v4_keep_discard.py),
with v3's `talk_metadata.py` from `0fd50b6` beside it). Every stored v1, v2
and v3 pilot answer (225: the finals of v1, the v1 topics control, v2, v3 run
1 and run 2; every `provenance.earlier_attempts`; 2009's `failed/` record),
each against the input it was made from (input hashes checked), through the
v3 and the v4 `evaluate`. The v3 re-run agrees with every stored verdict.

| Source | Answers | v3 pass | v4 pass | Kept fields identical | Kept fields changed |
|---|---|---|---|---|---|
| v1 | 51 | 50 | 50 | 48 | 2 (525, 3130: sustaining/prayer kicker) |
| v1 topics control | 20 | 20 | 20 | 20 | 0 |
| v2 | 50 | 50 | 50 | 49 | 1 (8293: sustaining kicker) |
| v3 run 1 | 51 | 50 | 50 | 50 | 0 |
| v3 run 2 | 53 | 49 | 50 | 49 | 0 (plus 2009 a2, newly passing) |

Every answer that failed before, and every change:

| Answer | v3 | v4 | v4 per-talk schema | Why |
|---|---|---|---|---|
| v1 525 a1 | pass | pass | fits | prayer: kicker discarded, kept kicker null |
| v1 3130 a1 | pass | pass | fits | sustaining: kicker discarded, kept kicker null |
| v2 8293 a1 | pass | pass | rejected (no preview group: a pre-v4 answer) | sustaining: the v2 sustaining-motion kicker discarded, kept kicker null |
| v1 6068 a1 | fail | fail | rejected (no kicker group) | a story quote not copied exactly (unchanged) |
| v3 r1 3130 a1 | fail | fail | **rejected**: no preview group; `title` not listed | preview must be returned |
| v3 r2 2009 a1 | fail | fail | **rejected**: no preview group | preview must be returned |
| v3 r2 5924 a1 | fail | fail | **rejected**: no preview or kicker group | preview must be returned |
| v3 r2 7754 a1 | fail | fail | **rejected**: no preview or kicker group | preview must be returned |
| v3 r2 2009 a2 | fail | **pass** | **rejected**: `title` not listed | the unasked `title: null` discarded |

- **No v3 pass fails under v4; kept fields are identical** except the three
  sustaining/prayer kickers from before v3's rule, which v4 discards (the
  rule, now in code; v3's own answers already had them null).
- The **4 preview-missing answers still fail `validate`** (the field really
  is absent) and **the per-talk schema rejects all six presence failures**,
  so under v4 T3 would have sent each back inside its session. The schema
  column mirrors the workflow's rule in Python (required: the §5 keys and
  both groups, `topics`/`title` exactly when `generate` lists them;
  `content_type_reason` optional; nothing else). The real Effect schema gave
  the same verdicts in T3 (§7, run `pv4-schema-1`). 131 of the 225 stored
  answers fit it; the rest are pre-v4 answers that left out a group their
  label didn't call for, which v4 asks of every talk.
- **Mutations, on the 220 answers that pass under v4:** each hard content
  check's defect injected wherever v4 keeps the field; **4,378 of 4,378
  fail**: story quote word / paragraph (187 each), kicker source word,
  overlap < 85%, > 40 words (124 each), topic off the list, > 8 topics (76
  each), question evidence, > 10 questions (220 each), preview paragraph,
  surname, > 50 words (170 each), > 5 paragraphs (166), label against
  `official_missing`, the five search-term defects (220 each), kept preview
  / kicker group dropped (170 / 136), null kept kicker / preview without a
  reason (124 / 170), the two content-type defects (220 each), a 1-word
  title on an Untitled talk (4).
- **Defects in discarded fields don't fail the talk, 654 of 654,** and the
  kept fields are unchanged: a bad preview on `summary` talks (50), a bad
  kicker on `quote` talks (84), on sustaining/prayer talks (12), and on every
  kept kicker after relabelling the talk `sustaining` (136), an unasked
  title (216) or off-list topics (144), and a null kicker with no reason on
  sustaining/prayer talks (12: validate writes the rule as the reason).
- The one rule that changed for kept fields: a sustaining or prayer talk's
  null kicker no longer needs Haiku's reason in `skipped` (validate writes
  it), since code decides that kicker. v1's mutation "null kicker without a
  reason" still fails on every other kept kicker.

**Before the run** (the setup the workflow needs, plus one list):

```bash
W=/srv/projects/talk-metadata-work
H=/srv/projects/talk-metadata-history/pv4-run1
mkdir -p "$H" && ls "$W/runs" > "$H/runs-before.txt"
```

The work folder's `final/` still holds v3 run 2's 49 records and
`failed/2009.json` (copies in `/srv/projects/talk-metadata-history/pv3-run2/`,
checked byte for byte). They stay: their `prompt_version` is 3, so the skip
rule makes all 50 pending under v4. Each talk's v4 answer then overwrites its
v3 record, as every earlier version's did, and a v4 pass on 2009 removes the
stale `failed/2009.json` (`validate` carries only a current failure into
`earlier_attempts`). Nothing is lost: the history copies are the record.

### Gates under prompt_version 5

All v4 gates stand, read the same way; v5 changes no check. **Decided
2026-12-02 (William), after PILOT_V4:** (a) keep (a sustaining/prayer null
kicker gets its reason from validate when Haiku gives none), (b) keep
(discarded fields are never content-checked), (c) accept (summary/quote
talks write a preview and kicker that are discarded, about +3–5% of the
full run's cost). **One run of 200 talks**, key `pilot-pv5-1`: the same 50
and 150 new ones, on workflow v8's pool of 10.

**The 150 new talks** (2026-12-02, `talk_metadata.py sample --base
pilot50.json --exclude-from topics_control.json --per-group 30
--min-untitled 5 --seed 20261202 --out pilot200.json`). The pilot50 method
unchanged (`draw_sample`: the five groups, round-robin over the non-sermon
sub-kinds, the longest-talk and editorial-note forcing), 30 per group, leaving
out the 50, the 20 topics-control talks and the smoke-test talks, plus one
new rule: **at least 5 "Untitled" talks**, the corpus rate (188 of 5,911 ×
150 ≈ 4.8). The plain draw held only 1 (1053); the 50 hold 1 (687), so the
generated `title` would have been tested on 2 talks. A forced talk replaces
one of its own group and never a forced or Untitled one; `min_untitled` 0
leaves pilot50's draw as it was (tested). Written to
`/srv/projects/talk-metadata-measured/sample/pilot200.json` (`sets`:
`pilot50` and `new`; each row marked `set`), the comma lists to
`/srv/projects/talk-metadata-history/tools/ids200.txt` (all 200, the 50
first) and `ids150.txt`.

| Group | Pool | The 150 |
|---|---|---|
| `pre1971` | 1,799 | 18, 23, 26, 76, 141, 154, 157, 166, 206, 316, 325, 350, 491, 492, 617, 646, 647, 694, 695, 774, 987, 1053, 1136, 1160, 1168, 1361, 1386, 1430, 1775, 1822 |
| `opening_lines` | 1,353 | 2310, 2394, 2458, 2540, 2688, 2768, 2772, 2834, 2845, 3000, 3056, 3060, 3084, 3276, 3354, 3453, 3468, 3598, 3663, 3667, 3670, 3734, 3877, 3884, 3886, 3978, 4131, 4204, 4344, 4717 |
| `1990s` | 708 | 4850, 4956, 4961, 5084, 5093, 5163, 5172, 5233, 5246, 5394, 5407, 5451, 5482, 5535, 5609, 5633, 5638, 5687, 5780, 5784, 5831, 5837, 5838, 5990, 5993, 6000, 6009, 6140, 6207, 6305 |
| `2010plus` | 1,144 | 7800, 7841, 7855, 7862, 7893, 7951, 8006, 8033, 8059, 8097, 8136, 8154, 8209, 8248, 8281, 8323, 8386, 8421, 8528, 8579, 8582, 8599, 8611, 8613, 8625, 8654, 8682, 8745, 8795, 8846 |
| `nonsermon` | 101 | 22, 187, 747, 874, 982, 1232, 1233, 1234, 1350, 2003, 2081, 2154, 2232, 2303, 2377, 3309, 3500, 3804, 4578, 4775, 7434, 7626, 7695, 8072, 8329, 8392, 8452, 8494, 8583, 8836 |

- **Forced in:** 23 (6,769 words, the longest talk left once 1267 is out;
  it replaced 277), and the Untitled 617, 154, 206, 166 (replacing 1273,
  1405, 1520, 628). The Untitled five are 154, 166, 206, 617, 1053, all
  1944–1960.
- **What the strata hold:** 1990s: 20 "delivers a message titled" editorial
  previews, 7 pull quotes, 3 opening lines. 2010+: 24 summary preview +
  quote kicker (both discarded under v4's rule), 6 pull quote + quote.
  Non-sermons, round-robin: all 3 sustainings left (7626, 8452, 8836), all 4
  read-for-speaker left (3309, 3804, 4578, 4775), 8 reports (incl. the
  mission-tour reports 747, 874, 982 and 3500), 8 brief remarks, 7 editorial
  notes.
- **Measured labels:** `labels.json` (heuristic version 2) already measured
  every one of the 5,911 GC talks and holds a label for each with an
  official preview or kicker: 111 of the 150 (the other 39 are pre-1971
  with no Church data, nothing to compare). So `score-labels --ids <the
  200>` covers them as it is; after `prepare --ids`, each of the 111
  labels' `input_sha256` is checked against the new input (§8 step 10).

**Measures:**

1. **Every v4 gate** on all 200 (mechanical gates with "first try" = no
   `validate` error, label check, non-sermons, discards never kept, the
   largest request; 23 is now the longest talk in the pilot).
2. **Stories sharing a paragraph** (`report`'s `stories`): a story whose
   starting paragraph another story of the same answer also starts in counts
   once per extra story. On the 50: v4 **11** (119 ×4, 620 ×2, 3162, 5322,
   2301, 2838, 8037), v3 run 1 2, v3 run 2 6, v2 6. **Expected well below
   11**, about v3's 2–6; 119's count of 15 down to v3's 7–8, its
   sketch of Christ's life one story. Story totals on the 50 against v4's
   208 and v3's 187/186. Read every remaining shared paragraph: two
   separate examples side by side (5322 P17) are fine.
3. **The 50, paired against v4** (`/srv/projects/talk-metadata-history/pv4-run1/final/`)
   **and v3's two runs**, with v3's run-1-vs-run-2 agreement as the noise
   floor (PILOT_V3/PILOT_V4 measures, per field): only stories should move.
   Any other field beyond 1 SE is listed and read, expecting about 3.5 of 22
   by chance.
4. **The 150 read on their own:** the same gates; the 5 generated titles;
   the 30 non-sermons' content types (sustainings 7626, 8452, 8836 get no
   kicker); the 20 editorial previews get a generated preview; the 24
   summary/quote talks discard both; stories per talk and sharing a paragraph
   against the 50's rate.
5. **The pool** (`report`'s `time`): agent time per session, `in_flight`
   (max 10, the mean), talks per minute over the run, and the child's wake
   delay (one talk's `raw/` write to the next talk's claim) against v4's
   3–3.6 s per group. 200 talks should take ~20–25 min.
6. **Usage:** output tokens per session and API-equivalent cost against v4's
   12,553 / $0.0171; the meter (`rate_limit_info`) before and after, with no
   other session open if possible. If a window runs out, the `usage_blocked`
   wait is itself a result: record it.
7. **§7 unknown 5:** the batch hash before = after (`runs/<child>.json`
   `hashes`), and `report`'s `tools` with no `unexpected` session.

**Before the run** (with the inputs prepared):

```bash
W=/srv/projects/talk-metadata-work
H=/srv/projects/talk-metadata-history/pv5-run1
mkdir -p "$H" && ls "$W/runs" > "$H/runs-before.txt"
```

The work folder's `final/` holds v4's 50 records (copies in
`/srv/projects/talk-metadata-history/pv4-run1/final/`). They stay: their
`prompt_version` is 4, so the skip rule makes them pending under v5, and
each v5 answer overwrites its v4 record.

---

## 7. Running it in T3

There's no orchestrator thread. A T3 workflow runs the loop as code, so it
spends no tokens on coordinating and its context doesn't grow.

- **References:**
  - The official authoring guide, installed as the `t3-workflows` skill
    (`~/.claude/skills/t3-workflows/SKILL.md`), from `pingdotgg/t3code`
    `skills/t3-workflows/SKILL.md` on `main`.
  - The user guide, also installed.
  - The installed version is `0.1.14-nightly.20261130.5465`, and workflows are
    switched on (`workflowsEnabled: true`).
- **Workflows aren't a session tool.** They're `.ts` files in
  `~/.t3/workflows/`, which the server loads automatically. You start one with
  `t3 workflow start <name> --input '<json>' --key <key>`; `--key` is required.
  Starting with a key that's already been used returns the existing run and
  never re-runs it, so every new run needs a fresh key.

### Shape: one parent run, one child run per 100 talks

**Why it's split** (the scale test, 2026-11-30,
[Workflow replay-scale probe](t3-thread://v2/bd86279e-7d10-44c4-9414-ec7f65f010fb/thread:delegated-task:command%3Amcp%3A9fe8bee1-11a3-4f23-bb95-2f4299de012e%3Adelegate-task%3A114ec5ec-d003-4cfc-8994-909c0b2b8f71)):
the probe ran 12,000 steps with no tokens, with a sleep every 200 steps. It
completed with no pauses or errors.

| Measure | Result |
|---|---|
| Steps run back to back | About 10 ms each, flat at any history size |
| Each wake, after a sleep or an agent finishing | Grows roughly in line with the history: ~7.5 s up to ~4k entries, ~17 s from ~4.4k, 24–27 s from ~10k entries. Most of the base delay is the engine's ~15 s check interval. |
| Server load at 12k entries | More than one CPU core while mostly sleeping; memory 638 MB → 1.23 GB |
| `t3 workflow show --json` | Returns the whole history with no paging: 2.7 MB at 12k entries |

In one run, every finished agent is a wake. Over 5,911 talks that could add
roughly 25–33 hours of delay, and a server load that grows faster than the
talk count. Small child runs keep each wake near the ~7.5 s baseline.

- **Parent, `talk-meta`:** `concurrency: 1`, started once per prompt version
  with the key `run-pv<N>`. There's no `every()` trigger. It saves roughly 60
  invokes plus any usage waits. Payload `{ ids?, usage_wait?, work? }`. `work` is
  the real work folder (default) or `/srv/projects/talk-metadata-control` for
  the §6 topics control; any other path is refused.
  1. `step.try("pick")` first checks that the script is new enough
     (`talk_metadata.py version` reports `api` ≥ the workflow's `SCRIPT_API`,
     now 8) and that it has `surname_words.json` (v9; without it the speaker
     check would quietly get stricter), then gets the pending talk IDs once,
     splits them into batches of 100, and saves the list. An empty `ids` list
     means no talks, never "all".
  2. For each batch: `invoke(\`batch-<n>-a<attempt>\`, talkBatch, { ids, attempt }, { key: \`<run id>/pv<N>/batch-<n>/a<attempt>/\` })`.
     `invoke` waits for the child to end, including while it is paused.
  3. **Usage waits (v9).** If a child reports `usage_blocked`, the step
     `usage-reset-batch-<n>-a<attempt>` runs `talk_metadata.py usage-reset`
     and journals the clock with its answer: the newest `rate_limit_info` in
     T3's provider logs (every session runs on the one account), found at any
     depth of a logged event (a `rate_limit_event`'s payload, or an assistant
     message's `api_error_params.rate_limit_info`, which T3 also reads as a
     rejection), and the latest `resetsAt` of any window it shows at or over
     its limit (or `rejected`). Then `sleep(\`usage-wait-batch-<n>-a<attempt>\`)` until
     that reset plus 2 minutes (at most 6 hours at a time, so a window reset
     early by hand is noticed), or for `usage_wait` (30 minutes; the tests
     pass "1 minute") when no reset is known (an overloaded API, an outage
     read from `FAIL_STREAK`, no fresh log). Both are in journaled steps, so a
     replay sleeps the same sleep. After the wait, **one talk goes first**: a
     `probe-pick-…` step takes the batch's first pending talk not yet probed
     in this batch and a child of that one talk runs as a probe (`probe-batch-<n>-a<attempt>`, payload `probe`).
     The probe child never counts a failure against its talk (release only,
     no `--count-failure`), and any outright failure stops it as
     `usage_blocked`. Only a probe whose agent produced an answer (`raw/`
     written; final, failed or a failed save) lets the pool go: the same
     batch runs with `attempt` + 1 and the full pool (talks in `final/` are
     skipped by `claim`). A probe that failed outright for any reason (a
     usage limit, a timeout in a hanging outage, a connection error) is still
     blocked: wait again, with the same reset/backoff and the 9-day cap. (A
     probe whose talk ran no agent, because `claim` skipped it, is no
     evidence; the pool goes.) Before the review fix, any probe that wasn't a
     usage failure let the pool go: in an outage that hangs, the probe's
     timeout counted a second strike on a talk already counted when the pool
     stopped (parking it), then the pool let 9 more time out. Rotating the
     probe's talk keeps one talk that always times out (uncounted as a probe)
     from blocking every probe. When every pending talk has been probed, the
     same journaled `probe-pick` step decides: if the latest `usage-reset`
     showed no block (`reset_at` null, `blocked` empty, no `error`), every
     pending talk failed on its own as a probe, so it returns no talk and the
     pool runs, counting its failures (those talks park at 2 and the run
     moves on, instead of probing to the 9-day cap); if it showed a block,
     probing starts over with the first pending talk. So a block costs one
     failed agent per wait, not ten. v8 slept 30 minutes and re-ran the pool
     each time, and stopped after 48 waits in a row (a day): a seven-day
     block would have ended the run. From v9 the run stops only when usage
     has stayed blocked for **9 days** (`MAX_BLOCKED_MS`) with no child
     getting through.
  4. If a child reports `quality_stop`: `ask(\`quality-<n>-a<attempt>\`)` in
     Needs you, with the choices continue or stop. Stop (or no answer) ends
     the run. Continue invokes the same batch again with `attempt` + 1. That
     child skips the talks in `final/` and the exhausted ones, does the rest,
     and counts its own failures afresh, so it asks again only if it crosses
     20% again.
  5. If a child reports `save_failed` (v4): `ask(\`save-<n>-a<attempt>\`)`
     in Needs you, continue or stop, like the quality stop. Continue invokes
     the same batch again; its `claim` validates the `raw/` answers the
     failed save left waiting before any agent starts.
  6. **The final pass (v9).** After the last batch, `sweep-pick` runs `next`
     again and drops every child's claims on what's left (all children have
     ended; `release --run <each child> --with-raw`). A talk can be left
     pending by its batch's last attempt: its `claim-` step failed, or a
     `claim-` step the engine ran again journaled `stopped` after writing a
     claim file, which then blocked the talk for 30 minutes. What `next`
     lists (pending, or failed once with its retry left; never parked or
     exhausted) runs once more in batches of 100 (`sweep-<n>`), with the same
     waits and questions. Then `left` journals what is still pending, and the
     run returns `{ done, failed, results, swept, left }`. There's no second
     pass: a talk in `failed/` has already had its one retry (§3), and a talk
     still pending after the final pass failed for reasons that aren't its
     own (an outage at its turn), which a later run can retry.
- **Child, `talk-batch`:** payload `{ ids, attempt, work? }`. From v8
  (prompt_version 5) it runs a **rolling pool of `POOL` = 10 talks**: a new
  talk starts as soon as any talk ends, so no agent waits for a slower one.
  v7 ran fixed groups of 5, and each group waited for its slowest agent (v4
  pilot: group wall 57–103 s, mean 81 s, against an agent median of 57 s).
  About 5–6 saved entries per talk (500–600 per child of 100), well inside
  the ~4k entries where the scale test's wake stayed near its baseline.
  1. **Each talk is one pipeline**, `Effect.all(ids.map(talk), { concurrency:
     POOL })`, with its own step names, all unique and stable across a
     resume:
     - `claim-<id>`: `claim` for this talk alone. It validates a `raw/`
       answer left waiting first, and gives the job its attempt: 2, with the
       stored errors and the previous answer, for a talk that failed once and
       still has its retry (the brief shows that answer as JSON and says "keep
       every field that passed; change only what these errors name"). Its
       time is the talk's start in the run log.
     - `talk-<id>-a<attempt>` (`agent.try`, the name v7 used), then
       `raw-<id>-a<attempt>` (the atomic write of `raw/<id>.json` and its
       meta).
     - `save-<id>-a<attempt>`: `validate` for this talk alone. A talk already
       in `final/` is skipped inside that step.
     - or, with no `raw/` file (the agent failed outright, or writing `raw/`
       failed), `release-<id>-a<attempt>`: the talk stays pending and its
       claim is dropped, so the next attempt of the batch (a new run) can
       start it at once instead of waiting 30 minutes for the claim to go
       stale. An outright failure **about the talk itself** also counts
       against it (`agent_failures/<id>.json`). At 2 the talk is **parked**:
       `next` and `claim` leave it out, and `report` lists it with its
       reasons. To try it again, delete that file. From v9 (review B4) only
       these count: the 15-minute timeout ("it was not done after 15m"), "the
       agent did not return a result", "the agent's result did not fit", and
       the talk overflowing the context window. An outage ("API Error:
       Connection error.", "Claude gave up after repeated API errors.", an
       expired login, "could not be started") or a usage limit is released
       without counting. A timeout whose wall time from the claim was over
       20 minutes isn't counted either: the machine slept or the server was
       down. The decision is made inside the journaled step, and `release
       --attempt` records a failure once per (run, talk, attempt), so the
       engine running `release-` again (the pilot re-ran 48 `raw-`, 8
       `save-` and 1 `claim-` steps) can't park a talk on one real failure.
     - `after-<id>-a<attempt>`: the pool's decision (below) and the run log
       `runs/<run id>.json` (every talk's agent outcome, reason, start and end,
       the pool size and the hash check; `report` reads it). Log writes are
       chained, so an older snapshot never lands over a newer one.
     - **The retry**, when the talk failed our checks: `claim-<id>-retry`,
       then the same steps at attempt 2. A verdict marked `already` is an old
       record: this agent wrote nothing (it failed outright). It isn't
       retried, because that would reuse the step name `talk-<id>-a2`.
  2. **The stop.** After every attempt, `after-<id>-a<attempt>` decides, and
     journals, whether the pool stops:
     - **`usage_blocked`:** a failed agent whose reason looks like a usage or
       rate limit, or 3 outright agent failures in a row with no success
       between (`FAIL_STREAK`; v7 asked for every agent of a group, at least
       2). A failed `agent.try` carries `reason` as "the agent's turn was cut
       short: <detail>", "…was stopped: <detail>", "the agent could not be
       started: …" or "the agent did not return a result…" (read from the T3
       0.1.14 server). On a Claude usage limit the detail is "Claude API rate
       limit reached. Try again later.", "API Error: Request rejected (429) …"
       or Claude Code's own "…hit your limit…" line, and an overloaded API
       (529) is waited out the same way. A timeout reads "it was not done
       after 15m" and doesn't count, so a lone talk that times out (1267) is
       not mistaken for usage running out. Every outright failure, outages
       included, adds to the streak, so an outage is waited out like usage.
       v9: the streak an attempt makes is worked out from the journaled one
       before the `after-` step and returned by it; the step changes nothing
       outside itself, so running it again can't count it twice.
     - **`save_failed`:** `validate` itself failed for this talk. Its answer
       waits in `raw/`; `release-raw-<id>-a<attempt>` drops this run's claim
       on it, so the next attempt's `claim` validates it before any agent
       starts. It's never counted as done in this run (in the v0 pilot the
       save-9 crash ended "done" and three talks went uncounted). `validate`
       doesn't crash on an answer: a check that throws is a `failed/`
       verdict, "check crashed: …", with the retry intact.
     - **`quality_stop`:** more than 20% of the talks validated in this run
       failed our checks (counted from 10 talks on). Verdicts marked
       `already` count as neither done nor failed, so a retry whose agent
       failed can't raise a false quality stop.

     Once stopped, a talk whose turn comes (or whose retry comes) isn't
     claimed: its `claim-` step journals `stopped` instead. Agents already
     running finish and their answers are saved, so nothing is lost; a talk
     left failed once keeps its retry for the batch's next attempt. The stop
     is read only inside the journaled claim steps and set only from the
     journaled `after-` steps, so a replay makes the same decisions. (After a
     server restart mid-batch the in-memory failure streak restarts from the
     journaled values; at worst one more talk starts.)
  3. When every pipeline has ended, the child returns `save_failed` first if
     any save failed, else `usage_blocked`, else `quality_stop`, else `done`,
     with `{ run_id, done, failed, reasons, talks, hashes }` (`run_id` from
     v9, for the parent's final pass; each talk's log carries `counted` when
     its outright failure was or wasn't counted against it).
  4. **The hash check, per batch** (§7 unknown 5): `hash-before` and
     `hash-after` around the whole batch, over the work folder **without the
     folders the workflow writes** (`raw/`, `final/`, `failed/`, `claims/`,
     `runs/`, `agent_failures/`; `hash --without-outputs`). v7 hashed around
     each group, leaving out only that group's own written files; with
     overlapping agents no window is free of other talks' writes. What the
     batch hash can't see (a write into one of those folders) the
     **provider-log audit** covers, per session: `report`'s `tools` lists
     each session's tool calls and flags any session that called anything
     but `Read`, `ToolSearch` and the submit tool, read a file other than
     its own `inputs/<id>.json`, or mentions the measured folder. In the v4
     pilot every session was exactly one `Read` of its own input, one
     `ToolSearch` and one submit. A changed hash adds a line to `reasons`;
     it doesn't stop the run.
  5. **Pool size, why 10.** Usage per talk doesn't depend on it, only how
     fast a window fills. At 5 (fixed groups) the v4 pilot did 50 talks in
     14 min, about 1,070 per five-hour window, which roughly matched the
     window. The limit on the pool is the child's wakes: every agent that
     ends wakes the run, and a wake costs ~3–3.6 s (v4 pilot). With ~57 s
     agents, 10 at once end about every 6 s, so the child is replaying about
     half the time; at 15–20 the wakes would queue behind each other. At 10
     the estimate is ~9–10 talks a minute, so a five-hour window fills in
     ~2–2.5 h and the parent's usage wait (until the window's reset, v9)
     takes over. The weekly window is still the real
     limit on the full run. The 200-talk pilot measures the wake delay and
     `report`'s `in_flight` under the pool.
- **Both workflows go in the same file,** so `invoke` gets the child
  definition directly. Raise both versions together. They're at version 9
  (the test pair 9 too after the review fixes; 8 before) from the v9
  hardening, still prompt_version 5 (8 and
  7 for the pilot, 7 and 6 from prompt_version 4).
- **Paths:** `SCRIPT` is
  `/srv/projects/lds-sci-mcp-talk-metadata/scripts/talk_metadata.py`, a stable
  worktree with `talk-metadata/build` checked out, and `PYTHON` is the main
  checkout's venv (`lds-sci-mcp-xl04c7JH`). That venv has everything the
  script imports. The commands the workflow runs (`version`, `next`, `claim`,
  `release`, `validate`, `hash`, `usage-reset`) open no database; `SCI_DB_DIR` is passed
  anyway. Pull that worktree to update the script. Don't commit in it. The
  measured labels and the sample are in `/srv/projects/talk-metadata-measured/`,
  which the workflow never reads.
- **Plumbing tests:** the same file defines `talk-meta-test` and
  `talk-batch-test`. They run the same parent and child bodies with a fake
  agent in a throwaway work folder made by `talk_metadata.py testwork`, so
  they spend no usage. The fake answers with a recorded passing answer, or
  fails the way an agent would, with T3's own reason text:
  - `agent_fail_below_batch_attempt`: usage ran out
  - `agent_fail_ids`: a timeout, every try
  - `bad_ids` / `bad_attempts`: an answer that fails our checks
  - `retry_fail_ids` / `retry_fail_reason` / `retry_fail_below_batch_attempt`:
    the retry's agent fails outright
  - `answers`: `{id: answer}` to submit instead of `fake/<id>.json` (v4's
    save-failure test used 5266's v0 answer against v0's validate)
  - v8: `delays` (a durable sleep before it answers)
  - v9: `save_twice_ids` (the save step runs `validate` twice, as the engine
    does when it runs an interrupted step again); `outage_ids` /
    `outage_below_batch_attempt` and `retry_fail_reason: "outage"` (API
    connection error); `release_twice_ids` (the release step runs twice);
    `claim_fail_ids` (the first claim step writes its claim, then fails,
    once); `timeout_wall_max_s` (the timeout wall-time guard);
    `timeout_below_batch_attempt` (every agent times out while the batch
    attempt is below N: an outage that hangs). The test
    parent's `provider_logs` points `usage-reset` at a folder with a fake
    `rate_limit_info`.

  `talk-meta-test` refuses the real work folder and the control folder.

  **v4 runs (2026-12-01, fake agent, no usage):**
  - `v4-savefail-3`: 5 talks with 5266's v0 answer first, the script's
    `validate` pointed at prompt_version 0's (which crashes on it). The child
    ended `save_failed` with its claims dropped, the parent asked
    `save-0-a1`; on "continue" attempt 2's `claim` validated all 5 waiting
    answers (5266 with the fix "preview_paragraphs taken as []"), no agent ran
    again, and the parent returned done 5, failed 0. (`v4-savefail-1` found
    that the failed child's claims made attempt 2 skip all 5; hence
    `release --with-raw`. `-2` found they went uncounted; claim's verdicts are
    now counted.)
  - `v4-regress-1`: 10 talks, usage blocked on attempt 1, two bad first
    answers: `usage_blocked` → wait → attempt 2 done 10, failed 0, both
    retries passed. Runs and results:
  SMOKE_TEST.md, "Before the 50-talk pilot".

  **prompt_version 4 runs (2026-12-02, workflow v7 / test pair v6, fake
  agent, no usage).** From v4 the fake checks its answer against the talk's
  schema as T3's submit tool does (`Schema.decodeUnknownEffect` with
  `onExcessProperty: "error"`) and fails like an agent whose result didn't
  fit. The throwaway folder came from v3 run 1's answers validated under v4
  and `testwork` (which now gives each fake answer every group the schema
  requires).
  - `pv4-regress-1`: 10 talks (Untitled 687, prayer 525, sustainings 3130 and
    8293, summary/quote talks 5924, 7754, 8128), usage blocked on attempt 1,
    2009 and 8293 bad on their first try: `usage_blocked` → 1-minute wait →
    attempt 2 done 10, failed 0, both retries final. `report`'s `discards`:
    3 `quote` kickers and 2 `summary` previews (null ones testwork filled).
  - `pv4-schema-1`: the six stored v3 presence failures as the fake's answers,
    beside 4 good ones. All six were rejected by the real schema: 3130 r1 a1
    "Expected no excess property at title; Missing key at preview,
    preview_paragraphs", 2009 a1 the preview keys, 2009 a2 "Expected no excess
    property at title", 5924 and 7754 the kicker and preview keys. The 4
    good ones (687 with its required `title`) were final.
  **prompt_version 5 runs (2026-12-02, workflow v8 / test pair v7, fake
  agent, no usage).** Run under candidate names (`tmcand-meta-test`, the
  file copied with only the four workflow names changed, removed after) so
  the live `talk-meta@7` stayed untouched until they passed. New in v8's
  fake: `delays` (a durable `sleep` before it answers, so the run waits on it
  as on an agent and the talks overlap) and the test-only `pool`. The
  throwaway folders came from 14 of v4's pilot answers validated under the v5
  script (all 14 final) and `testwork`.
  - `pv5-pool-1`: 14 talks, pool 4, delays 15/50/30 s, 900119 and 902009 bad
    on their first try, 905322 timing out: done 13, failed 0. `report`'s
    `in_flight` max 4, mean 3.1 over 255 s; each retry started inside the
    pool as soon as its first try was saved, while the others ran; 905322
    released and counted once (`agent_failures`), no claim or `raw/` left;
    the batch hash before = after. (`pv5-park-1`: its second outright failure
    parked it.)
  - `pv5-usage-1`: 10 talks, pool 4, usage limit on attempt 1; 900189 bad on
    its first try and its retry cut off by usage on attempt 2. Attempt 1: the
    pool's first 4 failed with the usage reason, the other 6 were never
    claimed, `usage_blocked`; 1-minute wait. Attempt 2: done 6, then
    900189's retry hit usage, the three talks already running finished and
    were saved, the rest weren't claimed, `usage_blocked`. Attempt 3: the
    retry with its errors (final, attempt 1 in `earlier_attempts`) and the
    rest: done 10, failed 0. No usage failure was counted against a talk.
  - `pv5-savefail-1`: 8 talks, pool 3, the script wrapped so `validate`
    exits non-zero for 905628. The child stopped the pool, counted 5 done
    (not 905628), dropped its claim with the answer left in `raw/`, and
    ended `save_failed`; the parent asked `save-0-a1`. On "continue",
    attempt 2's claim validated the waiting answer (final, no agent) and
    ran the other two: done 8, failed 0.
  **v9 runs (2026-12-02, workflow v9 / test pair v8, fake agent, no
  usage),** under candidate names as for v8 (`tmcand-meta-test`, removed
  after), 12 talks each (the 12 of pv5 `testwork --ids 119 189 288 620 687
  722 1208 1575 1815 2009 2391 2675`), pool 4, `usage_wait` "1 minute":
  - `v9fix-A-1796201895`: 900189 bad on try 1 with its save run twice, 900288
    timing out every time with its release run twice, 900620 an outage every
    time, 900687's first claim step failing after writing its claim. Batch:
    done 9; 900189's retry kept (final at attempt 2, attempt 1 in
    `earlier_attempts`); 900288 counted once though its release ran twice
    (`agent_failures` one entry for that run and attempt); 900620 not counted;
    900687 left pending under the child's claim. Final pass (`swept` 3): the
    claims dropped, 900687 final, 900288's second real failure (another run)
    parked it, 900620 failed again, uncounted. Result: done 10, failed 0,
    `left` [900620]; no claim or `raw/` left.
  - `v9fix-B-1796201895`: usage limit on batch attempts 1–2, the provider-log
    folder holding a fake `rejected` five-hour window resetting 60 s after the
    start. Attempt 1 `usage_blocked` → `usage-reset` read the reset → slept
    176 s (reset + 2 min) → probe of one talk (attempt 2) blocked → the reset
    now past, so the fixed 1-minute wait → probe (attempt 3) done → the batch
    at attempt 3 with the full pool: done 12, failed 0, nothing counted.
  - `v9fix-C-1796202185`: 4 talks with an outage on attempt 1, 900722 timing
    out every time with the wall-time guard at 0 (every timeout read as the
    machine asleep). Attempt 1: the outages made a streak of 3 →
    `usage_blocked`; no reset known → 1-minute wait → probe → batch: done 11;
    900722 never counted (no `agent_failures/` at all), `left` [900722].
  - `v9fix-B2-1796202303`: B again on the final code (the 6-hour cap on one
    sleep), adding 900189 bad on try 1 with its save run twice, release run
    twice for 900119 and 900288, and 900620's first claim failing after
    writing its claim. Same waits (176 s, then 1 minute), the batch at
    attempt 3 done 10 with 900189's retry final; 900620, held by attempt
    1's claim, was skipped there and picked up by the final pass, which
    itself met the fake's usage limit on its attempts 1–2 and waited it
    out the same way (probe, then the pool). Done 12, failed 0, `left` [],
    nothing counted, no claim or `raw/` left.
- **Where to watch:** in Open workflows, the parent shows overall progress
  and each child holds its batch's agent threads. Don't poll
  `t3 workflow show --json` in a tight loop; on a big run it's heavy. Use
  `talk_metadata.py report` for progress.

### Each agent call

- **The model is always set explicitly:**
  `{ instanceId: "claudeAgent", model: "claude-haiku-5-5", options: [{ id: "effort", value: "high" }] }`.
  If `model` is left out and the default model is out of usage, the source
  shows a new thread switching to the project's fallback model.
  - Effort is `high` (William, 2026-11-30). The option id is `effort`: T3's
    model list for `claude-haiku-5-5` (`orchestrator_capabilities`) offers
    `effort` with low…max; the guide's `reasoningEffort` example is for
    another provider. The smoke test confirms the thread ran at `high`.
- **`project`:** the separate work folder, registered as its own T3 project,
  not `lds-sci-mcp`. A topics-control run uses the same project; its brief
  names the control input by its absolute path. Running in this project would load its CLAUDE.md and the
  memory index into every one of the 5,911 sessions, and put full-access agents
  next to the code.
- **`runtimeMode: "full-access"`.** T3 has no read-only mode for Claude agents in a workflow (checked
  in the `0.1.14-nightly.20261130.5465` server). `sandboxPolicy` isn't an
  `agent()` option, and the read-only Claude tool set (Read, Glob, Grep) is
  only reachable through it. The four modes map to Claude permission modes:
  - `full-access` → `bypassPermissions`: nothing asks.
  - `approval-required` → `default` and `auto-accept-edits` → `acceptEdits`:
    a write or a Bash call asks for approval and waits. In a workflow that's a
    hang until the 15-minute timeout.
  - `auto` → Claude's auto mode, which some models don't have. T3 then falls
    back to asking about each action.

  So agents run `full-access`; it's the only mode that never waits on a
  person.
- **The rest:**
  - `workspace` root
  - `timeout: "15 minutes"`
  - `returns`: the §5 schema for this talk (v4: `talkResult(job.generate)`;
    the preview and kicker groups required, `topics`/`title` only when
    `generate` lists them; T3's submit tool checks it closed, so an unlisted
    key is an error, not dropped)
- **Always the `.try` forms.** A plain `agent` that gives up pauses the run
  for a person, and a paused run gives up its `concurrency` place while its
  running agents may continue. With `.try`, failures come back as data and the
  run never pauses on its own.
- **Where to watch:** agent threads are hidden from the sidebar. Open them
  from Open workflows → the run.

### Avoiding clashes

- **The parent** has `concurrency: 1` and one key per prompt version. Its
  steps never pause, and it runs one child at a time.
- **Claims:** each child writes `claims/<talk_id>` (holding its run id and the
  time) when it starts a talk, and skips talks with a fresh claim from another
  run. This is a backup: a paused or cancelled run gives up its place at once,
  and its agents that are still running can overlap with whatever starts next.
  A claim older than 30 minutes, twice the agent timeout, is stale and is
  taken over. Proven in a workflow run: a fresh claim from another run was
  skipped and left alone, and a 31-minute-old one was taken.
- **What's done** is still decided only by the files in `final/`.

### Rules for code that runs inside the server

- Steps run inside the T3 server's Node process. Use asynchronous `execFile`
  wrapped in `Effect.tryPromise`; a blocking call freezes the server.
- Call the virtualenv's Python by its full path
  (`/home/wbjen/.local/share/virtualenvs/lds-sci-mcp-xl04c7JH/bin/python`),
  because the server's `PATH` may not include `pipenv`.
- Keep helper code in the workflow file itself. A change to a helper in `lib/`
  needs a server restart.
- Raise `version` whenever the body changes. Cancel a run before changing its
  version; finished talks are on disk, so nothing is lost.
- Don't update T3 during the run, or redo the smoke test after an update. You
  run a nightly build, and an update restarts the server; runs resume, but
  engine behavior may change.

### Unknowns the smoke test must answer

1. What an agent does when usage runs out: wait until its timeout, or fail at
   once.
2. That the thread really ran at effort `high`.
3. Whether the model that actually ran can be seen, and the largest request
   in tokens.
4. Time and Pro usage per talk, which sets group size and pacing.
5. Whether a full-access Haiku agent really changes no files. Compare a hash
   of the work folder before and after every talk. (From v8: a hash per batch
   without the workflow's own folders, plus each session's tool calls from
   its provider log; "Shape", child step 4.)
6. How T3 copes with thousands of hidden agent threads. This one only gets
   watched during the pilot.

---

## 8. Order of work

1. **Scale test:** done 2026-11-30. Result: parent plus child runs (§7).
2. **Build for the smoke test:**
   - in the repo: `talk_metadata.py prepare --ids`, `validate`, and their tests
   - the v0 agent instructions, from §4 and §1, with the 8 fixed preview
     examples chosen
   - the Effect `Schema` for §5
   - the work folder, registered as a T3 project (needs William's go-ahead)
   - `talk-meta.ts`, listing 3 hand-picked talks: one before 1971, one 1970s–80s
     talk with an opening-line preview, and one recent talk with full Church data
3. **Smoke test, 3 talks:** answers the §7 unknowns.
4. **Pilot, 50 talks:** §6 gates.
   - Ready (2026-11-30):
     - the sample drawn, and its inputs prepared, against the rebuilt db
     - measured labels stored outside the agents' folder and checked
     - `score-labels`; `report` with failures by reason, usage and parked
       talks; `release` and parking
     - the stopping rules, retry round and claims tested with a fake agent
       in T3, after PR #34's review fixes
     - the workflow pointed at the stable worktree, versions raised to 3
   - Left: pull the stable worktree, then run the pilot:
     `t3 workflow start talk-meta --input '{"ids":[<the 50 from
     /srv/projects/talk-metadata-measured/sample/pilot50.json>]}' --key pilot-pv0-1`.
     Then `report` and `score-labels`, then William's review.
5. **Pilot, prompt_version 0:** ran 2026-11-30, key `pilot-pv0-1`; gates
   failed as run (42/50 first try). Results and William's decisions:
   [PILOT.md](PILOT.md).
6. **prompt_version 1** (2026-12-01): the decided changes (§4–§7), the proof
   of the checks on the v0 answers (§6), workflow v4, and the topics control.
   - Ready: the stable worktree pulled, `~/.t3/workflows/talk-meta.ts` = the
     repo copy (v4), `prepare --ids` run for the pilot 50 in the work folder
     and for the 20 control talks with `--topics-control` in
     `/srv/projects/talk-metadata-control`, and a no-agent path check.
   - Re-pilot, one after the other, never at once:
     `t3 workflow start talk-meta --input '{"ids":[<pilot50.json>]}' --key pilot-pv1-1`,
     then `t3 workflow start talk-meta --input '{"work":"/srv/projects/talk-metadata-control","ids":[<topics_control.json>]}' --key <fresh>`.
     Then `report`, `score-labels`, `score-topics` and the review.
   - Ran 2026-12-01 (keys `pilot-pv1-1`, `control-pv1-1`): every mechanical gate passes; topics
     control 50% in the official list against the 60% target. Write-up: `PILOT_V1.md` on branch
     `talk-metadata/pilot-v1-results` (PR #38).
7. **prompt_version 2** (2026-12-01): the kicker-source rules (§4.2), the
   dated-facts rule (§4.5) and the rules renumbered; workflow `talk-meta` and
   `talk-batch` version 5 (`talk-meta-test` and `talk-batch-test` 4), `PV = 2`.
   - **Decided 2026-12-01 (William), after the v1 re-pilot:**
     1. The topic list is fixed and never pruned.
     2. The topics control doesn't drive the prompt: no topics change in v2,
        and the control isn't rerun.
     3. Questions whose answer is a dated fact are out (§4.5).
     4. Kicker source rules are grounded in the Church's 2023+ kickers
        (§4.2), not in the pilot alone.
   - Ready: the stable worktree pulled, `~/.t3/workflows/talk-meta.ts` = the
     repo copy (v5, `PV = 2`), `prepare --ids <pilot50>` run in the work
     folder (it writes `prompt_v2.md` and the manifest), and a no-agent path
     check.
   - Re-pilot: `t3 workflow start talk-meta --input '{"ids":[<pilot50.json>]}' --key pilot-pv2-1`.
     Then `report`, `score-labels` and the review.
8. **prompt_version 3** (2026-12-01): the positive kicker-source test with
   real Church examples, no lyric kickers, no sustaining kickers (§4.2), rule
   5's one exception (§4), the prompt's other sections led by what to do;
   workflow `talk-meta` and `talk-batch` version 6 (`talk-meta-test` and
   `talk-batch-test` 5), `PV = 3`.
   - **Decided 2026-12-01 (William), after the v2 re-pilot:**
     1. No hymn or song lyric is a kicker source, even reworded into the
        speaker's own sentence (4725).
     2. A sustaining is not a procedural address: it gets no kicker (null,
        with a reason), and its preview is still generated (8293, 3130). The
        occasion-line exception stays only for introductions and closing
        remarks (Oaks 8801, 8835, 8906).
     3. Prompt style: say what to do, not what not to do; v3 no longer than
        v2.
   - Proof before locking: §4.2 (the Church's 268 2023+ kickers and the
     pilot's 34 kicker answers under the v3 test).
   - Ready when: the stable worktree pulled, `~/.t3/workflows/talk-meta.ts`
     = the repo copy (v6, `PV = 3`), `prepare --ids <pilot50>` run in the
     work folder (it writes `prompt_v3.md` and the manifest), a no-agent path
     check, and `runs-before.txt` written (§6, "Gates under prompt_version
     3").
   - Re-pilot, twice: `t3 workflow start talk-meta --input '{"ids":[<pilot50.json>]}' --key pilot-pv3-1`;
     then save its `report` and `score-labels`, run the §6 run-2 reset, and
     start the same input with `--key pilot-pv3-2`. Then the §6 measures and
     the review.
9. **prompt_version 4** (2026-12-02): one fixed shape, code decides what to
   keep (header, §3, §5 "Kept or discarded"); `PV = 4`, `schema_version` 3,
   script api 5; workflow `talk-meta` and `talk-batch` version 7
   (`talk-meta-test` and `talk-batch-test` 6).
   - **Decided 2026-12-02 (William), after the v3 re-pilot (PILOT_V3.md, PR
     #42):** always ask for every field; the per-talk `returns` schema
     requires the preview and kicker groups; Haiku keeps labelling, but the
     label no longer decides what it returns; `validate` keeps or discards
     (and enforces "a sustaining or a prayer has no kicker"); discarded values
     are stored, never content-checked, never Church data; the topics
     lowercase line comes back. Not decided, so not in v4: PILOT_V3's plea /
     invitation line (5628) and the 8752 lyric-phrase clause.
   - Proof before locking: §6, "Gates under prompt_version 4" (225 stored
     answers, 4,378 hard mutations, 654 discarded-field mutations), and the
     fake-agent runs `pv4-regress-1` and `pv4-schema-1` (§7).
   - Ready when: the stable worktree pulled, `~/.t3/workflows/talk-meta.ts`
     = the repo copy (v7, `PV = 4`) and loaded by the server
     (`talk-meta@7` in its "Workflows registered" log line), `version`
     reports `prompt_version` 4 in the work folder, `prepare --ids
     <pilot50>` run in the work folder (it writes `prompt_v4.md` and the
     manifest), `next --ids <pilot50>` lists all 50, a no-agent path check
     (`orch-pathcheck-pv4-1`, 0 chosen talks), and `runs-before.txt`
     written in `/srv/projects/talk-metadata-history/pv4-run1/` (§6).
   - Pilot, once, from `/srv/projects/talk-metadata-work`:
     `t3 workflow start talk-meta --input '{"ids":[119,189,288,620,687,722,1208,1267,1575,1815,2009,2391,2675,2777,3162,4704,4725,4791,4802,4806,5001,5322,5395,5552,5628,5924,6059,6068,6152,6160,7754,7837,7852,8100,8128,8130,8132,8159,8393,8536,525,1231,2301,2838,3130,3650,3725,5266,8037,8293]}' --key pilot-pv4-1`.
     Then `report` (with `discards`), `score-labels` and the §6 v4
     measures against v3's two runs.
10. **prompt_version 5** (2026-12-02): the stories line (header), workflow
   v8's rolling pool of 10 (§7, "Shape"), the 200-talk pilot (§6, "Gates
   under prompt_version 5"); `PV = 5`, `schema_version` 3, script api 6
   (`hash --without-outputs`; `report` adds `stories`, `tools` and
   `time.in_flight`; `sample --base`); workflow `talk-meta` and `talk-batch`
   version 8 (`talk-meta-test` and `talk-batch-test` 7).
   - **Decided 2026-12-02 (William), after the v4 pilot (PILOT_V4.md, PR
     #44):** (a) keep, (b) keep, (c) accept, with no code change; the
     stories line (wording William's); a bigger pilot (the 50 + 150 new);
     concurrency above 5 as a rolling pool, knowing the five-hour and weekly
     windows bound total throughput. Still not decided, so not in v5: the
     5628 plea line and the 8752 lyric clause.
   - Proof before locking: the fake-agent runs `pv5-pool-1`, `pv5-usage-1`
     and `pv5-savefail-1` (§7), the unit tests, and the 14 v4 answers that
     validate unchanged under v5.
   - Ready when: the stable worktree pulled, `~/.t3/workflows/talk-meta.ts`
     = the repo copy (v8, `PV = 5`) and loaded (`talk-meta@8`), `version`
     reports api 6 / `prompt_version` 5, `prepare --ids <the 200>` run in the
     work folder (the 50's inputs unchanged, checked by hash; the 111
     labelled new talks' `input_sha256` matching `labels.json`), `next --ids
     <the 200>` lists all 200, a no-agent path check
     (`orch-pathcheck-pv5-1`, 0 chosen talks), and `runs-before.txt` in
     `/srv/projects/talk-metadata-history/pv5-run1/`.
   - Pilot, once, from `/srv/projects/talk-metadata-work`:
     `t3 workflow start talk-meta --input '{"ids":[119,189,288,620,687,722,1208,1267,1575,1815,2009,2391,2675,2777,3162,4704,4725,4791,4802,4806,5001,5322,5395,5552,5628,5924,6059,6068,6152,6160,7754,7837,7852,8100,8128,8130,8132,8159,8393,8536,525,1231,2301,2838,3130,3650,3725,5266,8037,8293,18,23,26,76,141,154,157,166,206,316,325,350,491,492,617,646,647,694,695,774,987,1053,1136,1160,1168,1361,1386,1430,1775,1822,2310,2394,2458,2540,2688,2768,2772,2834,2845,3000,3056,3060,3084,3276,3354,3453,3468,3598,3663,3667,3670,3734,3877,3884,3886,3978,4131,4204,4344,4717,4850,4956,4961,5084,5093,5163,5172,5233,5246,5394,5407,5451,5482,5535,5609,5633,5638,5687,5780,5784,5831,5837,5838,5990,5993,6000,6009,6140,6207,6305,7800,7841,7855,7862,7893,7951,8006,8033,8059,8097,8136,8154,8209,8248,8281,8323,8386,8421,8528,8579,8582,8599,8611,8613,8625,8654,8682,8745,8795,8846,22,187,747,874,982,1232,1233,1234,1350,2003,2081,2154,2232,2303,2377,3309,3500,3804,4578,4775,7434,7626,7695,8072,8329,8392,8452,8494,8583,8836]}' --key pilot-pv5-1`.
     Then `report --ids <the 200>` (with `stories`, `tools`, `in_flight`),
     `score-labels --ids <the 200>`, and the §6 v5 measures.
11. **v9 before the full run** (2026-12-02, branch `talk-metadata/v9-fixes`):
   workflow `talk-meta`/`talk-batch` 9 (the test pair 9 too, since the review
   fixes changed its code), script api 8,
   `prompt_version` 5 and `schema_version` 3 unchanged. From the 200-talk
   pilot (PILOT_V5) and a read-only review of it:
   - **Save re-run keeps its retry** (1386): an `already` verdict written by
     this run's own attempt is that attempt's. Proof: fake `save_twice_ids`,
     runs `pv9-savetwice-2` and `v9fix-A`.
   - **Speaker check** (§4.7): namesakes the talk names, and surnames that
     ≥3 GC talks use in lowercase (`surname_words.json`), don't name the
     speaker. Unit tests on 325, 1386, 8006.
   - **B3, usage waits:** until the blocked window's `resetsAt` (+2 min, at
     most 6 h per sleep), from `usage-reset` in a journaled step; 30 minutes
     when unknown; a one-talk probe after each wait; a 9-day cap. Proof:
     `test_usage_reset_…`, runs `v9fix-B` and `v9fix-C`.
   - **Review fix 1, the probe:** a probe is never counted against its talk,
     any outright failure keeps it blocked, only an answer unblocks; the
     probe takes a talk not yet probed. Proof:
     `test_workflow_v9_probe_is_never_counted_and_only_an_answer_unblocks`,
     run `tmcand-probe-outage-1` (candidate names, 12 talks, pool 3,
     `timeout_below_batch_attempt` 4: every agent times out on batch
     attempts 1–3, an outage that hangs). Attempt 1: 7 talks timed out,
     each counted once, streak → `usage_blocked`; probe a2 (900119, already
     counted) timed out, not counted, still blocked; probe a3 took 900189
     (not yet probed), timed out, not counted, blocked; probe a4 (900288)
     answered → the pool at a4: done 12, failed 0, nothing parked, every
     `agent_failures/` count 1 (attempt 1 only), `left` [], no claim or
     `raw/` left.
   - **Probe stall fix:** when no unprobed talk is left and the latest
     `usage-reset` showed no block, `probe-pick` returns [] and the pool runs
     (a batch whose pending talks all fail on their own no longer probes
     until the 9-day cap). Proof:
     `test_workflow_v9_probe_stops_when_every_pending_talk_was_probed_and_usage_is_clear`
     (runs `probePick` under node); fake run `tmcand-probe-stall-2` (4 talks,
     pool 3, `agent_fail_ids` all four, empty provider logs): a1 all four
     timed out, counted once, `usage_blocked`; probes a2–a5 took each talk
     once, all blocked, none counted; `probe-pick` a6 returned [] → the pool
     counted each a second time (all four parked at 2); a7 [] → `done`;
     `left` [], no claims. (With 3 talks and pool 3 —
     `tmcand-probe-stall-1` — all three run at once, the child ends `done`
     and the final pass parks them: no probe.) `tmcand-probe-outage-2`
     repeats `tmcand-probe-outage-1` with the same result: done 12, nothing
     parked, `left` [].
   - **Review fix 2, `usage-reset` at any depth:** `rate_limit_info` is found
     anywhere in a logged event (an assistant message's `api_error_params`
     too), with the same at/over-limit or `rejected` rule. Proof:
     `test_usage_reset_finds_rate_limit_info_at_any_depth`.
   - **B4, only talk-specific failures count** (timeout under 20 min wall,
     no result, didn't fit, context overflow). Proof:
     `test_workflow_v9_counts_only_talk_specific_failures` (T3's own
     strings), runs `v9fix-A` (outage uncounted, timeout counted) and
     `v9fix-C` (outage streak waited out, "slept" timeout uncounted).
   - **S1, idempotent counting:** `release --attempt` records a failure once
     per (run, talk, attempt); `after-` takes its streak from before the
     step. Proof: `test_release_counts_one_failure_once_per_run_and_attempt`,
     fake `release_twice_ids` in `v9fix-A`.
   - **S2, `revalidate <ids>`:** 1386's stored first answer passes under
     v9 and becomes final as attempt 1 with its provenance. Proof:
     `test_revalidate_passes_1386s_stored_first_answer_and_keeps_its_provenance`
     (on a copy; the real folder is untouched).
   - **S3, invisible format characters:** the exact-copy and overlap checks
     drop Unicode Cf on both sides; `cf-scan` counts them (22 U+FEFF in 4 of
     the 203 prepared inputs: 8386, 8392, 8393, 8452). Proof:
     `test_invisible_format_characters_dont_break_exact_copy_checks` (8452
     P2), `test_cf_scan_…`.
   - **S4, the final pass** over what the batches left pending. Proof:
     fake `claim_fail_ids`, `v9fix-A` (`swept` 3, 900687 final).
   - **S5, `surname_words.json` required:** `version` reports it, `pick`
     refuses to start without it, `validate` fails as a command (the answer
     waits in `raw/`). Proof: `test_a_missing_surname_words_file_is_loud`.
   - Deploy, on William's go, in this order:
     1. Merge into `talk-metadata/build`.
     2. Pull the stable worktree `/srv/projects/lds-sci-mcp-talk-metadata`.
     3. In `/srv/projects/lds-sci-mcp-talk-metadata` (it has no `db/*.db`, so
        the real-db tests need the variable):
        `SCI_TEST_DB_DIR=/srv/projects/lds-sci-mcp/db pipenv run python -m pytest tests/test_talk_metadata_gen.py`,
        then `talk_metadata.py version` (api 8, `surname_words` present).
     4. Confirm Claude Code's `autoContinueAtUsageLimit` and T3's
        `autoResumeLimitedThreads` are off, and pause T3's nightly
        auto-updates for the run if possible.
     5. Copy `talk-meta.ts` to `~/.t3/workflows/talk-meta.ts`; confirm
        `talk-meta@9` and `talk-batch@9` registered and no "definitions file
        was not loaded" in the server log.
     6. A no-agent path check: `t3 workflow start talk-meta --input
        '{"ids":[<one id already final>]}' --key orch-pathcheck-pv5-v9`,
        expecting 0 chosen talks, a v9 run, `left: []`.
     7. The full `prepare` (all GC talks), checking the 199 pv5 finals still
        read `final` (input hashes unchanged).
     8. `revalidate 1386` (after `prepare`, before the run).
     9. `cf-scan` over all inputs.
     10. Start the full run.

     The 3 version-0 finals in the work folder get overwritten by the run
     (optionally move them to `v0-leftover/` first).
12. **Full run.** Run `full-pv5-1` (v9) stopped on purpose on 2026-12-02 at 1,219 final, to try a cheaper
   agent step.
   - **The minimal agent step (workflow v10, script api 9, branch `talk-metadata/minimal-agent`; not
     deployed).** Each talk is one `claude -p` call on the Pro login, run by `talk_metadata.py agent` inside the
     journaled step `talk-<id>-a<attempt>`. prompt_v5.md (unchanged) is the whole system prompt
     (`--system-prompt-file`). The input file is the user message, and a retry adds v9's lines. The flags are
     `--tools ""`, `--strict-mcp-config`, `--setting-sources ""`, `--disable-slash-commands` and
     `--no-session-persistence`. The talk's §5 schema goes in as `--json-schema`, with
     `--model claude-haiku-5-5 --effort high`. The call runs in a clean environment: no API key, no `CLAUDE_CODE_*`
     from the caller. Failures are worded like T3's, so v9's classification, streak, waits, probe and final pass
     are unchanged. Each call's stream is logged to `sessions/` (left out of `hash --without-outputs`), where
     `usage-reset` finds the rate-limit events and `report` the tokens. The 15-minute timeout kills claude's
     process group.
   - Proofs: unit tests, the fake-claude runs `tmcand-fake-A-1` and `tmcand-fake-B-2`, a real usage-limit stream
     (`tests/fixtures/real_usage_limit.log`), a 3-talk smoke test and the 50-talk pilot. Results:
     [PILOT_MINIMAL.md](PILOT_MINIMAL.md). Every gate passes, at $0.0053 a talk against $0.0183. But thinking
     halved and stories dropped from 172 to 130, so it is not adopted. William decides the fallback.
   - **Fallback framing (script api 10, `agent --framing user`; the workflow's optional `framing`).** v9's brief
     (prompt_v5.md, `---`, the talk line, the input file in full) goes in as the user message, and the system prompt
     is one neutral line. The default stays `system`. The pilot on the same 50 passed every gate at $0.0071 a talk.
     Thinking rose from 6.2k to 7.7k (the harness used 12.8k), and stories rose from 130 to 143 (pv5 172). It
     narrows the drift but does not remove it: [PILOT_MINIMAL.md](PILOT_MINIMAL.md) "Fallback framing".

**Still to decide or confirm:**
- Batch size: 100 to start. Measure the child's wake delay in the pilot.
- Settled 2026-11-30 (William): the 1991–1997 "X delivers a message titled …"
  preview is an editorial note, so a preview is generated alongside it (about
  440 talks). The prompt's editorial_note row has one as an example; the
  prompt stays at version 0, and `prepare` copied it with its new hash.

---

## Method notes

- Counts come from schema-extractor row counts on core.55.db, plus read-only
  queries against the live Weaviate at 10.0.0.231:8765 (`ConferenceTalks`,
  `ConferenceTalkParagraphs`).
- Normalization for matching: NFKC, lowercase, curly to straight quotes,
  non-alphanumerics to spaces, whitespace collapsed.
- A preview counts as the "opening lines" when its first 80 normalized
  characters appear in the first two paragraphs.
