# Talk metadata generation spec (draft, prompt_version 0)

Haiku 5.5 fills in talk metadata that is missing, using one agent per talk,
started by a T3 Code workflow (§7) on the Claude Pro subscription only, never
the API. Each talk gets its own agent session so talks stay separate. Files on
disk are the source of truth; the workflow reads and writes them, and a run can
stop and resume at any point.

Status: draft. Nothing here is locked until the pilot gates in §6 pass.
§8 gives the order of work and what's still open.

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
| preview | `editorial_note`: a note about the address, not its content, e.g. "Address delivered at general conference Saturday morning, April 3, 1971", "(Read by President Thomas S. Monson…)" | 32 | yes, alongside |
| preview | `opening_lines`: the talk's first sentences | ~1,490 | yes, alongside (§4.4) |
| preview | `pull_quote`: one sentence quoted from later in the talk | 1,012 | yes, alongside (§4.4) |
| preview | `summary`: third person, "Elder X teaches that…" | 1,576 | no |
| kicker | `missing` (driver) | 3,715 | yes |
| kicker | `editorial_note` (1971–1993) | ~39 | yes, alongside |
| kicker | `quote`: a line from the talk, exact or lightly edited | ~2,157 | no |
| topics | `missing` (driver) | 1,842 | yes |

An editorial note means "needs generating". It never means "remove". The
measured editorial-note labels combine a text pattern with a "not found in the
talk" test. The pattern alone misses some, such as "Sisters from five different
continents give us glimpses…".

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
  final/<talk_id>.json         written by `validate`: raw + provenance, only if every check passes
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
  - `next`: list pending talks.
  - `validate <ids>`: move each talk's `raw/` file to `final/` or `failed/`.
  - `report`: progress counts.
- **The input** holds:
  - `talk_id`, title, speaker name, title/calling, date and session
  - the official fields, to read and label but never change
  - the list of fields to generate, which is the always-generated fields plus
    whichever official fields are missing
  - numbered paragraphs `P1…Pn`
  - the topic list (§4.3), when topics are needed
- **The agent's job:**
  - Read `inputs/<talk_id>.json`.
  - Return the §5 JSON as its typed result. T3's `returns` schema checks the
    shape and asks the agent to fix it up to 2 times.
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
  - A talk that fails our content checks gets one retry, with the error added
    to the brief.
  - After a second failure it stays in `failed/` and the run continues.
  - An agent that fails outright (timeout, exhausted usage, session error)
    writes nothing, so the talk stays pending.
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
   the kinds in §1.
3. Every claim must be traceable to the text. Fields that ask for evidence take
   paragraph numbers from the `P` numbering.
4. When a field can't be done honestly, return `null` (or `[]`) and give a
   one-line reason in `skipped`. Never fill a field just to fill it.
5. Write plain text only: no markdown, no surrounding quotation marks, no
   trailing notes.
6. Copied text means exactly as printed: same words, same order, no `…`, no
   `[ ]`, no changes to capitalization.

### 4.1 `content_type` (always)

Exactly one value:

| Value | Use when |
|---|---|
| `sermon` | The speaker develops a gospel message. Most talks. |
| `sustaining` | Presenting officers for a sustaining vote, or releasing them. |
| `report` | An audit committee report, statistical report, or announcement of facts. |
| `read_for_speaker` | Someone else reads the speaker's address. Classify the address, then also set `read_for_speaker: true`. |
| `brief_remarks` | A welcome, an introduction, a transition, or closing remarks with no developed message. |
| `other` | Anything else. Give a one-line reason. |

Also: `text_problems`, a list drawn from `garbled`, `truncated`,
`multiple_speakers`, `mostly_quotation`, or empty.

For anything other than `sermon`: write the preview as a plain description of
what happened (see 4.4), and leave kicker, questions and stories empty unless
they genuinely apply.

### 4.2 `kicker` (when the official kicker is missing or you label it `editorial_note`)

Follow the Church's 2023+ convention (§2).

- **Choose the source.** Find the one line in the talk that best states its
  central message in the speaker's words: a principle, a promise, an
  invitation, or a testimony.
  - The closing testimony or promise often works.
  - The first paragraph almost never does.
- **Return it as `kicker_source`,** copied exactly, with
  `kicker_paragraphs`: one paragraph number, or two consecutive ones. It may
  be up to two consecutive sentences, or two short lines from the same
  paragraph or from two consecutive paragraphs (the Church does this: talk
  8789). When the source spans two paragraphs, give each part in order,
  separated by a single space.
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
- **Never use as a source:**
  - greetings or "In the name of Jesus Christ, amen"
  - sentences about the occasion ("It is a privilege to stand before you")
  - a quotation of another person or of scripture
  - a sentence that is only a story beat
- If nothing qualifies (common for `sustaining` and `report`), return `null`.
- **Checks:**
  - `kicker_source` is an exact substring of the `kicker_paragraphs` text
    (the two joined by a space when there are two)
    after normalizing whitespace and quote marks.
  - `kicker` is 12–28 words, with no `…` and no `[`.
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
  `conference_topic`). Copy each one exactly. Order them by importance in the
  talk. Talks that already have topics average 4.1 (16,508 assignments across
  4,069 talks).
- A topic counts only when the talk's main message is about it, or at least
  one full paragraph develops it. A passing mention doesn't count: "temple"
  named once is not the topic Temples.
- Don't create new topics, merge topics, or approximate one. If the closest
  topic is only loosely related, leave it out.
- Return `[]` when nothing fits (typical for `sustaining` and `report`).
- **Check:** every name is in the list, there are no duplicates, and the count
  is 0 or 2–6.

### 4.4 `preview` (every talk whose official preview kind isn't `summary`)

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
- **Check:** word count is in range, the first two words match the speaker's
  title and surname, no line break, and the paragraph numbers exist.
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
- **Mix:**
  - at least 2 personal or practical questions ("how do I…")
  - at least 1 doctrinal question ("why…" or "what is…")
  - no yes/no questions
  - no two questions that ask the same thing in different words
- For `sustaining`, `report` and `brief_remarks`, return `[]`.
- **Check:** count is 0 or 5–8, each question ends with `?`, there are no
  duplicates after normalizing, and the evidence paragraph numbers exist.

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
- **Check:** each quote is a substring of its paragraph, and labels are unique.

### 4.7 `search_terms` (every talk)

- **List 5–15 lowercase words or short phrases** a searcher might use that
  the title, topics and preview don't already cover:
  - synonyms and modern wording for what the talk discusses
  - people and places that are central to it
  - distinctive phrases the speaker keeps returning to
- **Each term must relate to the talk's main content.**
- **Leave out:**
  - generic terms ("gospel", "church", "god", "jesus christ", "faith") unless
    the term is itself the talk's subject
  - speaker names
  - dates
- **Check:** count is in range, all lowercase, no duplicates, no term over
  5 words, no term on the generic stop list, no term naming the speaker, and
  no year (1800–2099).
  - Naming the speaker: the term holds the surname together with a given name
    or a title, or the surname alone when the talk never uses it as an
    ordinary lowercase word. 67 of the 473 GC surnames are ordinary words
    (Child, Strong, Golden), so a bare surname alone isn't enough for those.
  - Added after the smoke test: talk 1158 returned "henry d. moyle" and
    "semi-annual conference 1961", which the first check list let through
    ([SMOKE_TEST.md](SMOKE_TEST.md)).

---

## 5. Output schema (the agent's typed result, saved as `raw/<talk_id>.json`)

The same shape is written twice: as an Effect `Schema` in the workflow, so T3
checks it, and in `validate`, which checks everything else.

```json
{
  "talk_id": 0,
  "official_preview_kind": "summary | pull_quote | opening_lines | editorial_note | missing",
  "official_kicker_kind": "quote | editorial_note | missing",
  "content_type": "sermon",
  "content_type_reason": null,
  "read_for_speaker": false,
  "text_problems": [],
  "kicker": null, "kicker_source": null, "kicker_paragraphs": [],
  "topics": [],
  "preview": null, "preview_paragraphs": [],
  "likely_questions": [{"q": "", "evidence": 0}],
  "stories": [{"label": "", "kind": "personal", "paragraph": 0, "quote": ""}],
  "search_terms": [],
  "skipped": {"field": "one-line reason"}
}
```

- **Must be absent:** a field that isn't in `generate` and isn't called for by
  the agent's own label.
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

If a check itself turns out to be wrong, it gets fixed and proven against
real data. It is never loosened just so the pilot passes.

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
  invokes plus any usage waits.
  1. `step.try("pick")` gets all pending talk IDs once, splits them into
     batches of 100, and saves the list.
  2. For each batch: `invoke(\`batch-<n>\`, talkBatch, { ids, attempt }, { key: \`pv<N>/batch-<n>/a<attempt>/\` })`.
     `invoke` waits for the child to end, including while it is paused.
  3. If a child reports `usage_blocked`: `sleep(\`usage-wait-<n>\`, "30 minutes")`,
     then invoke the same batch again with `attempt` + 1. Talks already in
     `final/` are skipped.
  4. If a child reports `quality_stop`: `ask(\`quality-<n>\`)` in Needs you,
     with the choices continue or stop.
  5. At the end, return the counts. There's no retry pass: a talk in `failed/`
     has already had its one retry (§3).
- **Child, `talk-batch`:** payload `{ ids, attempt }`, about 150–250 saved
  entries.
  1. Work through the ids in groups of 5–10 agents, 5 at a time. Each talk is
     `agent.try(\`talk-<id>\`, …)`. After each group, `step.try(\`save-<n>\`)`
     writes `raw/` and runs `validate`. A talk already in `final/` is skipped
     inside that step.
  2. If every agent in a group failed, end at once and return
     `{ outcome: "usage_blocked", done, failed }`.
  3. If more than 20% of validated talks failed our checks (counted from 10
     talks on), end and return `{ outcome: "quality_stop", reasons }`. The
     parent asks the question, so there's only one place to answer.
  4. Otherwise return `{ outcome: "done", done, failed }`.
- **Both workflows go in the same file,** so `invoke` gets the child
  definition directly. Raise both versions together.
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
  not `lds-sci-mcp`. Running in this project would load its CLAUDE.md and the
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
  - `returns`: the §5 schema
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
  A claim older than 30 minutes, twice the agent timeout, is stale.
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
   of the work folder before and after every talk.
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
4. **Pilot, 50 talks:** §6 gates. Add `next`,
   `report` and the stopping rules.
5. **Full run.**

**Still to decide or confirm:**
- Batch size: 100 to start. Measure the child's wake delay in the pilot.

---

## Method notes

- Counts come from schema-extractor row counts on core.55.db, plus read-only
  queries against the live Weaviate at 10.0.0.231:8765 (`ConferenceTalks`,
  `ConferenceTalkParagraphs`).
- Normalization for matching: NFKC, lowercase, curly to straight quotes,
  non-alphanumerics to spaces, whitespace collapsed.
- A preview counts as the "opening lines" when its first 80 normalized
  characters appear in the first two paragraphs.
