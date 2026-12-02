# Talk metadata pilot, prompt_version 5, 200 talks (2026-12-02)

This is the §6 pilot under prompt_version 5, run once on 200 talks: the same
50 as every earlier pilot and 150 new ones
(`/srv/projects/talk-metadata-measured/sample/pilot200.json`), key
`pilot-pv5-1`. It was read as spec §6 "Gates under prompt_version 5" asks:
the 50 paired against v4 and v3's two runs (v3's run-to-run agreement is the
noise floor), and the 150 on their own.

The loop: T3 workflow `talk-meta` (v8, `PV = 5`) → two `talk-batch` children
of 100 → a **rolling pool of 10** Haiku 5.5 agents (effort `high`,
`full-access`), one per talk → `raw/` → `validate` (keep or discard by label)
→ `final/`.

- Spec: [GENERATION_SPEC.md](GENERATION_SPEC.md) §6 "Gates under
  prompt_version 5", §7 (the pool), §8 step 10.
- The prompt: [prompt_v5.md](prompt_v5.md) (v4 + the stories line).
- The model for this write-up and the baseline: PILOT_V4.md (PR #44,
  unmerged). v3's noise floor is PILOT_V3.md (PR #42).

**Verdict: the prompt and the pool work, but two defects must be fixed
before the full run.** One talk (1386) ended in `failed/` without its retry.
That has two causes, neither of them Haiku's:
1. **A workflow v8 bug (code):** the engine re-ran 1386's `save` step after
   the step had already moved the failed answer to `failed/`. The re-run
   found no `raw/` and returned `already`, and the pool reads `already` as
   "this agent wrote nothing", so **the retry was skipped.**
2. **A wrong check:** 1386's only error was "search term names the speaker:
   'john tanner'". John Tanner is the speaker's great-great-grandfather,
   whose conversion the talk tells. The same check failed 325 ("temptation
   for young people", speaker Young) and 8006 ("heinrich eyring", President
   Eyring's ancestor). The retries passed only by dropping those terms.

| Gate | v5 (200) | v4 (50) |
|---|---|---|
| First try ≥ 96% | **196/200 = 98%, pass** (the 50: 49/50; the 150: 147/150) | 50/50 |
| No talk fails after its retry | **fail: 1386** (retry skipped by the bug above) | pass |
| First-try failures | 4: 1 Haiku slip (4704), **3 wrong check** (325, 1386, 8006) | 0 |
| In-session schema bounces (two submits) | **2** (647, 1775: unasked `title`, caught and fixed in-session) | 0 |
| Kicker source / story quote / topics on list | 0 / 0 / all on the list | the same |
| Largest request < 100k | **93,146** (1267) | 86,298 (119) |
| Labels (`score-labels`) | preview **145/3**, kicker **74/0** (3 read: 1 measured heuristic wrong, 2 Haiku slips) | 37/0, 20/0 |
| Non-sermons | the 50: 10/10; the 150: 30 read, 26 G, 4 A, 0 W | 10/10 |
| Discarded values never kept (measure 5) | **0 violations** (61 kickers, 38 previews discarded) | 0 |
| Batch hash before = after; tools audit | **same; 0 unexpected** | same |

**The stories line worked.** On the 50, stories sharing a paragraph with
another story fell from v4's **11 to 1** (v3: 2 / 6; v2: 6), and 119 went from
15 stories back to 7. No real story was lost. One talk is inconsistent: 5322
P17 now keeps Alma and drops Nephi, though each is told in one clause.

**The pool works as designed.**
- It kept 9.1 agents in flight on average (max 10, ≥ 9 for 81% of the
  run).
- It ran **7.56 talks/min against v4's 3.6**: 200 talks in 26.4 min.
- The wake delay was 2.8–2.9 s median.
- **Cost per talk is unchanged:** $0.0175 (the 50: $0.0171, as v4).

**Nothing else moved beyond noise on the 50.** The usage projection for the
full run is **~0.9 of a week**. Under the pool the **five-hour window now
binds**: it fills after about 1,300 talks (~3 h).

## The run

| | v5 |
|---|---|
| Key | `pilot-pv5-1` |
| Parent run | `ca0afa0fb2cbbd4cf670d414c1ec2089`, completed |
| Child runs | `a575df356afd9ae887d60348e9865ada` (100 talks), `efbcb59e1120c773fbf4d54718297155` (100) |
| First start → last agent end (MST, 2 Dec) | 00:16:06 → 00:42:32, **26.4 min** |
| Agent sessions | 203 (200 + retries of 4704, 325, 8006) |
| Outright agent failures, `usage_blocked`, `quality_stop`, `save_failed`, parked | none |
| Questions for a person, pauses | none |

**Before:**
- The stable worktree was clean at `47dc126`, and `~/.t3/workflows/talk-meta.ts`
  was byte-identical to the repo copy (`talk-meta@8`).
- `report --ids <the 200>`: 200 pending.
- The run started right after the five-hour window reset (00:10 MST), so its
  meter reading is clean.
- Only this Opus session was open (the launching thread's process had
  ended), and no workflow run was active.

**During:** progress was followed every 150 s with `report` and `t3 workflow
list` only. The pool was checked at minute 2.5: 12 talks final, 10 claims
held, so ended talks were replaced at once. Nothing was changed while the run
was live.

**After:** `report.json`, `score-labels.json`, copies of the 199 `final/`
records and `failed/1386.json`, both child-run logs and the usage readings
are in `/srv/projects/talk-metadata-history/pv5-run1/`. The originals stay in
the work folder. The analysis scripts and their outputs are in
`/srv/projects/talk-metadata-history/tools/pv5/`.

Not done: no database written, Weaviate not touched, no Haiku beyond these
203 sessions.

**Usage meter** (`rate_limit_info`):

| When | Five-hour | Seven-day |
|---|---|---|
| Before (00:15 MST) | 0.00 | 0.34 |
| First Haiku reading (07:16:14Z) | 0.01 | 0.34 |
| Last Haiku reading (07:41:37Z) | 0.16 | 0.37 |

## §6 mechanical gates

| Gate | Target | v5 |
|---|---|---|
| First try (no `validate` error) | ≥ 96% | **196/200**; the 50: 49/50 (4704); the 150: 147/150 (325, 1386, 8006) |
| No talk fails after its retry | 0 | **1386** (no retry ran; see "Failures") |
| Kicker source check | 100% | 0 failures in 138 kept kicker answers (134 kickers, 4 null) |
| Story quote check | 100% | 0 failures in 724 stories |
| Topics on the list | 100% | all on the list; no case fixes |
| Largest request | < 100k | **93,146 (1267)**; then 747 90,774, 774 89,141, 3354 87,007, 2394 86,208. 23, the longest talk left, isn't in the top 5. |
| Labels | ≥ measured | 145/3 preview, 75/0 kicker (below) |

**Advisories:**
- 69 in all: 61 search terms of 6–7 words (46 / 15).
- 8 question counts of 3–4: 187, 3000, 3500, 3978, 4131, 7434, 8528,
  8836. All are short or non-sermon talks.

**Fixes:**
- 36 search terms lowercased (e.g. 774's 'Oliver Cowdery', 316 ×6).
- No topic case fixes.
- 99 discard lines.
- No "validate gave skipped the reason" line: 525, 3130, 8293 and 8836 gave
  their own null-kicker reasons.

### Discards (measures 4 and 5)

| Field: reason | Count | Non-null |
|---|---|---|
| kicker: official kicker labelled 'quote' | **61** | 61 |
| preview: official preview labelled 'summary' | **38** | 38 |
| kicker of a sustaining/prayer talk | **0** | Haiku returned null itself on 525, 3130, 8293, 8836 |

- **Measure 5** (no kept preview on `summary`, no kept kicker on `quote`,
  every called-for group kept, sustaining/prayer kickers null, no unasked
  `topics`/`title` kept): **0 violations** on 199 records.
- **The discarded values would have passed.** Put back as if kept and run
  through `evaluate` (`discheck5.py`): **63 talks, 99 groups, no error.**
- **On the 150:** the 24 summary + quote 2010+ talks discarded both groups.
  The 20 "delivers a message titled" talks all kept a generated preview.

## Failures, every one

| Talk | Attempt | Error | Class | Outcome |
|---|---|---|---|---|
| 4704 | 1 | "skipped names an unknown field 'kicker_official'" | **Haiku slip** | a2 passed 20 s later, fields kept |
| 325 | 1 | "search term names the speaker: 'temptation for young people'" | **wrong check** | a2 passed by changing the term |
| 8006 | 1 | "search term names the speaker: 'heinrich eyring'" | **wrong check** | a2 passed by dropping the term, the talk's central figure |
| 1386 | 1 | "search term names the speaker: 'john tanner'" | **wrong check**, then **code bug** | no retry; in `failed/` with `retry: true` still owed |

### 4704: a Haiku slip

`skipped` held `{"kicker_official": "The official kicker is missing and was
filled from the talk; no field was skipped."}`. The prompt says plainly that
`skipped` is `{}` when nothing was skipped, and that it's keyed by field name.
The check is right.

### 325, 8006, 1386: the speaker check is wrong

`names_speaker` (§4.7 "leave out speaker names") counts the speaker's surname
on its own as the speaker's name when the talk never uses that word in
lowercase. That rule was meant for Elder Child and Elder Strong. It fails two
ways:
- **A namesake in the talk:**
  - 1386 (N. Eldon Tanner): "my great-great-grandfather, John Tanner"
    (P11, P13).
  - 8006 (Henry B. Eyring): "His name was Heinrich Eyring", the ancestor
    whose story the whole talk tells.

  Both terms are exactly what a searcher would type.
- **An ordinary word:** 325 (Clifford E. Young) never writes "young" in
  lowercase, so Haiku's own phrase "temptation for young people" counted as
  the speaker's name.

**Proved on real answers:**
- Over every stored answer from all pilots (every attempt in `final/` and
  `failed/` under history), the check has fired exactly **3 times, all
  three in this run, all three wrong. 0 true positives.**
- The prompt (rule "leave out speaker names") is about the speaker, so
  Haiku did nothing against it.

**A candidate rule, proven in scratch, not applied.** Keep today's rule and
add two exemptions:
- **(a)** a surname right after a *different* given name that appears with
  that surname in the talk ("john tanner", "heinrich eyring") isn't the
  speaker.
- **(b)** a surname that is an ordinary lowercase word anywhere in the corpus
  ("young") needs a given name or title, as the rule already requires within
  one talk.

Results:
- **Stored answers:** fires on 0 (the 3 wrong cases pass).
- **Injected speaker names**, 7 forms on each of the 203 prepared inputs
  (full name, surname, "surname's talk", "elder/president surname", "given
  surname", "surname on faith"): **catches 1,377 of 1,421.**
- **The 37 misses** are all a bare surname that is an ordinary word ("young
  on faith", "snow's talk", "strong", "brown", "gong", "rose", "mason",
  "grant"). That's the same trade-off the current rule makes inside one
  talk.
- The scratch version used the 203 prepared inputs for (b). A real version
  should use the full corpus or a word list.

### 1386: the retry was skipped (workflow v8 bug)

From `t3 workflow show` on the child runs:
- **`save-1386-a1` ran twice** (`attempts: 2`). The first execution
  validated the answer and moved it to `failed/`.
- The second found no `raw/` and returned the `failed/` record with
  `already: true`.
- `oneTalkPipeline` skips the retry for an `already` verdict ("an old record:
  this agent wrote nothing"), so 1386 ended exhausted-looking. Its `failed/`
  record still says `retry: true`, so the next batch's `claim` would give it
  attempt 2.

**Why steps re-run:**
- The server trace files still on disk (00:32 onward; earlier ones have
  rotated out) show 42 `client.activity` spans ending `Interrupted`
  ("All fibers interrupted without error at step/raw-…"). When the run
  suspends or replays, the code steps running in other pool fibers are cut
  off after their command may already have finished, and are run again.
- In this run: 48 `raw-` steps ran more than once, `save-` steps 8 times
  (189, 288, 325 a2, 1168, 1386, 5407, 6305, 7855) and `talk-` steps 3
  times. There was no duplicate agent session: 203 = 200 + 3 retries.
- `raw-` re-runs are harmless. A re-run `save-` after a *final* verdict only
  stops that talk from counting as "done" in this run's quality-stop
  arithmetic. **After a *failed* verdict it loses the retry.** At this
  run's rates (2% of first tries fail, ~4% of saves re-run), the full run
  would lose about 5 retries.
- The fake-agent proofs (`pv5-pool-1` etc.) never had a failing verdict
  while a save was interrupted.

**Proposed fix (not applied):**
- `validate` returns the stored record's `provenance.thread_id` with an
  `already` verdict.
- The pool treats an `already` verdict whose thread is this attempt's own
  agent thread as this attempt's verdict: retry it if failed, count it if
  final.
- An `already` verdict from another thread stays "old".

Testing it needs a fake-agent run whose validate fails while a sibling
fiber's wake interrupts the save. One way is a test-only hook that makes
`save-<id>` succeed and then throw once.

### In-session schema bounces

Two sessions submitted twice: **647 and 1775 (both pre-1971, neither
Untitled) returned an unasked `title`.** T3's strict per-talk schema rejected
it ("Expected no excess property at ["title"]"), and both resubmitted
without it in the same session. This is the first time v4's safety net
caught something in a real run, and it worked. Under v3 an unasked
`title: null` exhausted 2009.

## Labels (`score-labels --ids <the 200>`)

| | final | all attempts |
|---|---|---|
| Preview kind | **145 agree, 3 disagree** | 147 / 3 |
| Kicker kind | **74 / 0** | 75 / 0 |

The 39 pre-1971 talks with no Church data have nothing to compare.

| Talk | Haiku | Measured | Read against the text | Effect |
|---|---|---|---|---|
| 4204 | editorial_note | opening_lines | **Haiku right.** The official preview is the editorial meeting note ("'Draw Near unto Me' was the theme of this year's General Women's Meeting…"), and the input's P1 *is* that note, so the heuristic saw "opening lines". | none: preview kept either way |
| 3162 | editorial_note | opening_lines | **Haiku slip.** The official preview is Peterson's own P1 ("Brothers and sisters, this morning President Kimball has outlined…"). v4 labelled it right. | none: preview kept either way |
| 8452 | editorial_note | summary | **Haiku slip.** "President Nelson leads participants in the sacred Hosanna Shout…" is a third-person line about what the speaker does, which the prompt explicitly calls a `summary`. | the generated preview is **kept** alongside the Church's (it reads well) |

**One wrong keep in 200** (8452), and it's harmless.

### Content types

**The 50: 10/10, as before.** 1267 is now `report` (v4 `other`, earlier
runs `sermon`). A: it's a developed message about the correlation program.

**The 30 new non-sermons** (sampled by sub-kind):

| Sampled as | Talks | Haiku | Verdict |
|---|---|---|---|
| brief_remarks | 8 (22, 187, 7434, 7695, 8329, 8392, 8494, 8583) | all `brief_remarks` | G |
| report | 8 | 982, 1232, 1234, 1350, 3500 `report`; 1233 `other`; **747, 874 `sermon`** | 6 G, 2 A: 747/874 are mission-tour reports carrying a sermon (982, the same kind, is `report`) |
| read_for_speaker | 4 | 3309, 3804, 4578 `read_for_speaker` + flag; 4775 `sermon` + flag | G (§4.1: classify the address and set the flag; both forms seen) |
| sustaining | 3 | **8836 `sustaining`**, null kicker; **8452 `other`**; **7626 `brief_remarks`** | 8836 G. 8452 G: the Hosanna Shout, not a sustaining (the sample's sub-kind was wrong). 7626 **A**: a welcome that includes Elder Andersen's sustaining vote (P2–P3); its kicker is discarded anyway (`quote`). |
| editorial_note | 7 (2003, 2081, 2154, 2232, 2303, 2377, 8072) | all `sermon` | G: they're sermons with an editorial Church field |

`text_problems`: as before on the 50 (189, 2675, 1231). New: 4961
`truncated`, 747 `garbled`, 4578 `multiple_speakers`.

## Stories (§6 measure 2)

Stories sharing a paragraph with another story count once per extra story
(`report`'s `stories`):

| On the 50 | v2 | v3 r1 | v3 r2 | v4 | **v5** |
|---|---|---|---|---|---|
| Sharing a paragraph | 6 | 2 | 6 | 11 | **1** (3162) |
| Stories | 166 | 187 | 186 | 208 | **172** |
| 119 | 7 | 7 | 8 | 15 | **7** |
| 620 | 9 | 6 | 6 | 11 | 4 |
| 2301 | 3 | 6 | 5 | 8 | 4 |
| 5322 | 5 | 5 | 5 | 5 | 4 |
| 3162 / 2838 / 8037 | 4 / 3 / 0 | 3 / 3 / 0 | 5 / 3 / 2 | 5 / 4 / 3 | 3 / 3 / 3 |

Per talk, paired:
- v5 − v4 **−0.72 ± 0.24**
- v5 − v3 −0.30 ± 0.16 / −0.28 ± 0.15
- v3 r1 − r2 (the noise) +0.02 ± 0.15

So v5 also sits about 0.3 per talk *below* v3, about 2 SE.

**Read, talk by talk:**
- **119:** Bowen's sketch of Christ's life is one story ("Mary recalling
  her Son's life", P10), not v4's eight clause-stories. The other six are
  v3's. **G.**
- **620:** keeps the newspaperman, Joseph Smith's classes, the unbuilt hall
  and Bacon's essays. It dropped Keyserling's stop (P6, one sentence leading
  into a quotation) and the territorial library (P21, a catalogue of books).
  **Neither is a told event.** G.
- **2301:** dropped Rome (P21, a quoted image from a speech) and Joseph,
  Moses and Daniel (P24, a list in one sentence). Both are mentions. G.
- **3162, 2838, 8037:** v3's stories. 8037's three broadcast/temple events
  are separate. G.
- **5322 P17:** "Nephi returned to Jerusalem for the plates of brass… Alma
  prayed in faith for the repentance of his wayward son". Each is one
  clause. v5 kept Alma and dropped Nephi.
  - By the new line both are passing mentions, so neither is a lost story.
  - But keeping one is inconsistent, and the spec expected both to stay.
  - **A.**
- **The one shared paragraph left, 3162 P5:** the tennis match and the
  jogging habit. Two separate events. Fine.

**The 150:**
- 555 stories (3.70 per talk) and 15 sharing a paragraph in 10 talks (0.10
  per talk, against 0.02 on the 50).
- Every one is **separate events side by side**, never one account split.
  The line fixed exactly what it targeted.
- **What it didn't fix: lists of one-sentence exemplars**, which the line's
  "a passing mention of an event in a clause isn't a story" also covers:
  - **774** has 20 stories, among them P72's Jonah / Sherem / Nehor /
    Korihor, one clause each, and P11–P16's three "There is the man
    who…".
  - **3884** P17–P22: Michelangelo, Goethe, Hoover, Edison, Franklin,
    Churchill and Schweitzer, each "did X at age N".
  - **8795** P17: three healings, one sentence each.
  - **7951** P24: two relief efforts given as statistics.
- They are all exact quotes and nothing is invented. **A.** Per-group story
  rates: opening_lines 4.9, pre1971 4.1, others 3.0–3.3.

## The 50 against v4 and v3 (§6 measure 3)

Paired over all 50 (v3 run 2's 2009 is its second answer, as before; scratch
`noise.py effect4`, with v5 in v4's column):

| Field | r1~r2 (noise) | v5~r1 | v5~r2 | diff ± SE | n | v5~v4 |
|---|---|---|---|---|---|---|
| content_type | 0.96 | 0.96 | 0.98 | −0.01 ± 0.01 | 50 | 0.98 |
| preview kind / kicker kind | 1.00 / 1.00 | 0.98 / 1.00 | 0.98 / 1.00 | +0.02 ± 0.02 / 0 | 50 | 0.98 / 1.00 |
| kicker paragraphs | 0.76 | 0.76 | 0.82 | −0.03 ± 0.07 | 34 | 0.76 |
| **kicker source** | 0.59 | 0.62 | 0.62 | −0.03 ± 0.08 | 34 | 0.59 |
| kicker text similarity | 0.80 | 0.83 | 0.85 | −0.04 ± 0.04 | 34 | 0.78 |
| preview paragraphs | 0.54 | 0.59 | 0.56 | −0.03 ± 0.05 | 41 | 0.56 |
| preview text similarity | 0.59 | 0.67 | 0.61 | −0.05 ± 0.03 | 41 | 0.67 |
| **topics** | 0.75 | 0.66 | 0.71 | **+0.07 ± 0.05** | 14 | 0.71 |
| question count within 1 | 0.94 | 0.96 | 0.94 | −0.01 ± 0.03 | 50 | 0.96 |
| question evidence | 0.55 | 0.60 | 0.58 | −0.04 ± 0.02 | 50 | 0.56 |
| story count equal | 0.52 | 0.64 | 0.54 | −0.07 ± 0.07 | 50 | 0.58 |
| story paragraphs | 0.78 | 0.82 | 0.79 | −0.03 ± 0.03 | 50 | 0.79 |
| search terms | 0.23 | 0.22 | 0.22 | +0.01 ± 0.02 | 50 | 0.21 |

(The full 22-row table is in `tools/pv5/eff5.out`; the rows left out are all
1.00 or 0.)

- **Only topics crosses 1 SE** (1.3 SE, 14 talks), the same field and size
  as v4 against v3 (1.4 SE). 1 of 22 fields, against about 3.5 by chance.
  Not a v5 effect.
- **Counts:**
  - stories −0.3 per talk against v3 (above), the intended change.
  - questions **299** (v4 287, v3 306 / 307): v5 − v3 −0.14 ± 0.10 /
    −0.16 ± 0.13, within noise. v4's dip has partly come back.
  - search terms 613 (v4 603, v3 626 / 608).
- **Kicker sources on the 50: 30 / 0 / 0 / 1 / 0 / 3** (own words / quoted /
  own sentence with a short quoted phrase / occasion / to God / null),
  against v4's 29 / 0 / 1 / 1 / 0 / 3. 1267 moved from "stick with the old
  ship" to P73, its own summary line ("a home-centered, priesthood-centered
  responsibility…").
- **The affected set:**
  - **4725 is back to P38** "Angels will minister unto you also…", v3's
    choice. It's Benson's own words, no lyric. G.
  - 525, 3130 and 8293 are null with Haiku's own reasons.
  - 2838 is the same occasion line (A).
  - 1815 is the same.
  - 3650 moved from P10 to the P23 closing testimony. G.
- **5628 turns a plea into a statement again** ("My plea today is that each
  of us will…" → "Each of us will look carefully at our homes…"). That's 5
  of 5 runs. The plea line isn't in v5, by decision.
- **525 has 5 questions again** (v4 `[]`).
- **8536's P8 story** is labelled "another member's changed attitude about
  going to church". That's right: P7 introduces it as another member's
  words. PILOT_V4 read it as Oaks's own, which was the mistake.

## The 150 new talks

| Group | First try | Questions / talk | Stories / talk | Terms / talk |
|---|---|---|---|---|
| pre1971 (30) | 28/30 (325, 1386: wrong check) | 5.8 | 4.1 | 11.6 |
| opening_lines (30) | 30/30 | 5.9 | 4.9 | 12.4 |
| 1990s (30) | 30/30 | 6.1 | 3.3 | 12.3 |
| 2010plus (30) | 29/30 (8006: wrong check) | 5.9 | 3.1 | 12.3 |
| nonsermon (30) | 30/30 | 5.4 | 3.0 | 12.0 |

**Every first-try failure on the 150 is the wrong speaker check.** Haiku made
none.

- **Titles, the 5 Untitled talks.** All are G; each names the talk's
  subject.

  | Talk | Title |
  |---|---|
  | 154 | "It Is One Thing to Hear, Another to Do" (McKay's own line, P3) |
  | 166 | "Keeping the Sabbath Day Holy" |
  | 206 | "The Sacredness and Purpose of Life" |
  | 617 | "The Sacredness of Promise" |
  | 1053 | "Quorums Keep in Touch with Their Members" |
  | 687 (the 50) | "Five Fundamental Virtues for Priesthood Holders" |

  The 1944–60 McKay talks have no `speaker_title`, so three previews open
  "David O. McKay teaches…". That comes from the data, as v4 noted for 687.
- **The 20 "delivers a message titled" talks:** every generated preview was
  kept and reads as a summary ("Elder Maxwell teaches that our desires shape
  how we use our agency…").
- **The 24 summary + quote talks:** both groups were discarded, all non-null.
- **Kicker sources** (104 kept kicker answers on the 150, each read; scratch
  `kclass.py`):

  | Source | The 150 | Church 2023+ (268) |
  |---|---|---|
  | The speaker's own unquoted words | **103** | 258 |
  | Quoted material (scripture, another person, hymn, letter) | **0** | 1 |
  | Own sentence with a short quoted phrase | 0 | 8 |
  | Occasion or procedural line | 0 | 3 |
  | Addressed to God | 0 | 0 |
  | null with a reason | **1** (8836, sustaining) | |

  - 4961 has a quotation mark in its paragraph, but the open quote is never
    closed in the source. The kicker is Monson's own sentence, with "its"
    named "the lighthouse's".
  - **No lyric** in any kicker.
- **Weak kickers** (all pass the checks):
  - **W, 350:** "These latter quotations and interpretations are truths
    which all men must accept…" points back at the scripture quoted just
    before.
  - **W, 3734:** "The peace, security, happiness, and contentment a bishop
    can bring to a ward if we will only allow the bishop to administer."
    Dropping "I know" left a fragment with no main verb.
  - **A, 2845:** "We also have the personal courage…" ("That means" was
    dropped, so "also" leans on the sentence before).
  - **A, 3670:** "we too will find our way".
- **Plea → statement:** none on the 150; only 5628 on the 50. The
  invitation lines kept their form (5609 "Let us face our earthly
  challenges…", 4850 "Let us live the commandments of God…").
- **Dated-fact questions: none.**
  - The pattern search found 5 ("…right now", "…today", "this year"). Each
    asks about the reader's life, not a changing fact.
  - Example: 1350 "How can I help bring someone into the Church this
    year?"

## The pool, time and §7 unknown 5

| Measure | v5 (pool of 10) | v4 (groups of 5) |
|---|---|---|
| Agents in flight | **mean 9.1, max 10**; ≥ 9 for 81% of seconds, 10 for 69% | ≤ 5, group waits for its slowest |
| Agent time (`report`) | median 61 s, max 124 s | median 57 s, max 98 s |
| Wake delay (a talk's start − the latest end before it) | **median 2.8 / 2.9 s**, p90 3.5 s, max 6.0 s | 3.0–3.6 s per group |
| Wall time | **200 talks in 26.4 min** (13.6 + 12.7 min per child, 4 s between them) | 50 in 14.0 min |
| Throughput | **7.56 talks/min** | 3.57 talks/min |

- The pool dips only while each child drains: minutes 12–13 and 25–26 fall
  to 3–5 in flight as the last agents finish.
- The full run is 60 children, so about 1 min lost per 100 talks.
- **Projection, ignoring usage limits:** 5,911 ÷ 7.56 ≈ **13 hours**
  (v4's projection: 28). Usage limits change this; see "Usage".

**§7 unknown 5** (`report`'s `tools`, provider logs via `logs4.py`):
- **Batch hash before = after** in both children
  (`fabc45ea…`, `hash --without-outputs`).
- **Tool patterns:**
  - 198 sessions: Read + ToolSearch + submit
  - 3 (the retries): Read + submit
  - 2: Read + ToolSearch + two submits (647, 1775, above)
- `unexpected`: none.
- Every Read was the session's own `inputs/<id>.json`.
- No Bash, Write, Edit, Glob, Grep or web.
- No log mentions `talk-metadata-measured` or the control folder.
- Every session ran `claude-haiku-5-5`, effort high. Requests per session:
  4 (198), 3 (3), 5 (2).

## Cost

| | v5 the 50 | v5 the 150 | v5 all 200 | v4 (50) | v3 r1 / r2 |
|---|---|---|---|---|---|
| Output tokens, median | 13,003 | 13,447 | 13,369 | 12,553 | 13,299 / 12,597 |
| API-equivalent cost per talk (not billed; Pro) | **$0.0171** | $0.0177 | **$0.0175** ($3.506 / 200) | $0.0171 | $0.0175 / $0.0158 |

**Paired first tries on the 50**, mean per talk ± SE:

| | Output tokens | Cost |
|---|---|---|
| v5 − v4 | −143 ± 515 | **−$0.0001 ± 0.0004** |
| v5 − v3 r1 / r2 | −323 ± 577 / +294 ± 466 | −$0.0004 / +$0.0017 |
| v3 r1 − r2 (noise) | +617 ± 479 | +$0.0020 ± 0.0004 |

**v5 costs what v4 did.** The stories line saved no measurable thinking.

**Summary/quote talks against the rest** (first tries, output tokens):
- on the 50: 12,752 ± 764 (17) against 13,613 ± 703 (33)
- on the 150: 12,430 ± 386 (46) against 14,894 ± 440 (104)

The talks that write a value to discard stay cheaper than the rest, because
they are mostly 2010+ talks, which are shorter. (c)'s +20% (PILOT_V4) is a
within-talk effect and can't be seen in this comparison.

## Usage

| Measure | v5 (203 sessions) | v4 (50) |
|---|---|---|
| Five-hour window | **0.01 → 0.16** (0.15) | 0.19 → 0.26, with other work running |
| Seven-day window | **0.34 → 0.37** (0.03) | 0.26 → 0.28 |

This run was clean: only this Opus session was open, and it did light
reading while the run was live.

**Per talk:** 0.15 ÷ 200 ≈ **0.075% of a five-hour window** (v3 0.096%, v4
0.13% inflated). The five-to-seven-day ratio is 5:1, as before.

**Full-run projection (5,911 talks):**
- **Seven-day:** by the five-hour reading, 5,911 × 0.075% ≈ 4.4 windows ≈
  **0.89 of a week**. Read directly, 0.03 per 200 (± 0.01 rounding) gives
  0.6–1.2. **About 0.9 of a week's Pro allowance.** That's in line with
  PILOT_V4's "about one week", since the cost per talk is the same.
- **Five-hour, under the pool:** 0.15 in 26 min, so **a window fills in about
  3 hours, after about 1,300 talks.** The run then waits on `usage_blocked`
  (30-minute sleeps) until the window resets.
  - The full run would take **at least ~22 hours of wall time** (4.4
    windows × 5 h), not 13.
  - This is the designed behaviour, and it's the first time the five-hour
    window binds.
- **The seven-day window was at 0.37 after this run** and resets at 04:00
  UTC on 8 Dec. A full run (~0.9) doesn't fit in the rest of this week. Start
  it after the reset, or split it.

## Reading the outputs (G/A/W)

The 15 review talks plus 10 from the 150, two per group, each read in full
against its text. "—" means not generated or not kept. The answers are in
the appendix.

| Talk | Group | lab | type | title | kicker | topics | preview | Q | stories | terms | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 119 | pre1971 | G | G | — | G | G | G | G | **G** | G | 7 stories (v4 15); the life of Christ is one story. Kicker P26 with "His" named. |
| 687 | pre1971 | G | G | G | G | G | G | G | G | G | Title "Five Fundamental Virtues for Priesthood Holders". Kicker back to "Honesty… is the foundation of all character" (v3's). |
| 1267 | pre1971 | G | A (`report`) | — | G | G | G | G | G | G | Kicker P73, own words (no "old ship"). Request 93,146. |
| 2675 | 1970s–80s | G | A | — | G | — | G | G | G | G | `garbled` as before; 10 stories, the member accounts. |
| 4791 | 1970s–80s | G | G | — | G | — | G | G | G | G | "brethren" dropped, as before. |
| 4802 | 1970s–80s | G | G | — | A | — | G | G | G | G | Stock testimony kicker, as before. |
| 5001 | 1990s | G | G | — | G | — | G | G | G | G | New kicker P38 "I bear witness of the restoration which will come…" |
| 5322 | 1990s | G | G | — | G | — | G | G | **A** | G | P17 keeps Alma, drops Nephi (both one clause). |
| 6068 | 1990s | G | G | — | — | — | G | G | G | G | Pull quote; the discarded kicker is the official one, lead-in dropped. |
| 7754 | 2010+ | G | G | — | — | — | G | G | A | G | Sports-fan "analogy" P16 again. |
| 8128 | 2010+ | G | G | — | — | — | — | G | G | G | Summary + quote: both discarded. 1 story (the prisoner's letter). |
| 8536 | 2010+ | G | G | — | — | — | — | G | G | G | P8 story rightly "another member's". |
| 3130 | non-sermon | G | G | — | G (null) | A | G | G | G | G | Preview: "presents the revelation… and the Church officers for a sustaining vote." |
| 3650 | non-sermon | G | G | — | G | — | A | G | G ([]) | G | Kicker now the P23 testimony. Preview still "teaches" without "read for him". |
| 525 | non-sermon | G | G | — | G (null) | G | G | **G** | G ([]) | G | 5 questions again (v4 `[]`). |
| 154 | pre1971 new | — | G | G | A | G | G | G | G | G | Title and kicker are both P3's "It is one thing to hear…", from a conference summary. |
| 774 | pre1971 new | — | G | — | G | G | G | G | **A** | G | 20 stories: P72's four one-clause exemplars, P11–P16's "There is the man who…". |
| 3734 | 1970s–80s new | G | G | — | **W** | — | G | G | G | G | Kicker is a fragment ("I know" dropped). |
| 3884 | 1970s–80s new | G | G | — | G | — | G | G | **A** | G | 11 stories, 7 of them "did X at age N" one-liners. |
| 4961 | 1990s new | G | G | — | G | — | G | G | G | G | `truncated`. Kicker names "its" as "the lighthouse's". |
| 5831 | 1990s new | G | G | — | G | — | G | G | A | G | P11/P27 scriptural mentions as stories. |
| 7951 | 2010+ new | G | G | — | — | — | G | G | A | G | P24 relief statistics as two stories. |
| 8006 | 2010+ new | G | G | — | — | — | — | G | G | **A** | a2: lost the term 'heinrich eyring' to the wrong check. |
| 747 | non-sermon new | — | A (`sermon`) | — | G | G | G | G | G | G | A mission-tour report typed `sermon` (982 is `report`). |
| 8452 | non-sermon new | **A** (label) | G (`other`) | — | G | — | G (kept) | G | G ([]) | G | Hosanna Shout. Preview label slip keeps the generated preview. |

**Across the 25:**
- **No W on preview or topics.**
- No invented story.
- One W kicker (3734). One more outside the sample (350).
- The A's are story lists and two content types.

**Reading all 200's kept fields for patterns:** no W on preview, no
invented story, and every non-sermon G or A.

## Remaining changes (William's call)

### Must fix before the full run

1. **The workflow v8 `save` re-run (code bug).** Fix as proposed under
   "Failures": an `already` verdict carries its thread, and the pool treats
   its own thread's verdict as its own. That means workflow v9 (test pair
   v8) and script api 7, proven with a fake-agent run that interrupts a
   failing save.
   - The prompt doesn't change, so `prompt_version` stays 5 and the 199
     final records stay valid.
   - 1386 keeps its owed retry. The next batch to include it, the full run's
     first or a one-talk run, gives it attempt 2.
2. **The speaker check (wrong check).** Adopt candidate (a)+(b) above (or a
   variant), proven on the stored answers and the injected names.
   - It's a `validate` change, so it can't fail a stored answer: it fires on
     none.
   - Re-validating 325 and 8006 isn't possible, because their first answers
     are history now. They keep their a2 answers, minus 'heinrich eyring'
     for 8006.
   - 1386 would pass on its stored answer under the new check. Its retry
     could re-validate the stored a1 rather than ask Haiku again, but that
     needs a tool that doesn't exist. The simplest route is to let the full
     run's retry handle it.

### Prompt (optional, each would be prompt_version 6 and a re-pilot)

3. **The 5628 plea line**: still undecided, now 5 of 5 runs. Unchanged from
   PILOT_V4. It affected 1 of 200 talks here.
4. **The 8752 lyric clause**: no lyric kicker in 200 talks (0 of 138 kept
   kicker answers). No conflict seen.
5. **Exemplar lists in stories** (774, 3884, 8795): the stories line already
   says it ("a passing mention of an event in a clause isn't a story").
   Haiku applies it to one account split into parts, but not to a list of
   one-sentence exemplars. An example in the prompt ("a list of people who
   each did one thing, one sentence each, isn't a story") would likely fix
   it. **My recommendation: leave it.** These are A (exact quotes,
   searchable names), and it's 4 talks in 150.

### Checks

6. Only the speaker check (item 2). All other checks passed every answer,
   and the 99 discarded groups would have passed too.

### Worth watching, no change proposed

7. **Kickers that lean on context** (350, 3734 W; 2845, 3670 A): 4 of 138.
   The 85%-overlap check can't see grammar.
8. **Labels on non-sermon summaries** (8452): 1 of 38 `summary` previews was
   labelled `editorial_note`. The effect is a kept generated preview, which
   is harmless.

## Before the full run: William decides

1. **The workflow fix** (item 1): approve it as v9. It's needed: without it
   the full run loses a few retries.
2. **The speaker check** (item 2): approve candidate (a)+(b), or ask for a
   different rule.
3. **Re-run anything after 1 and 2?** The prompt is unchanged, so my
   recommendation is no Haiku re-pilot. Prove the two fixes with fake
   agents and unit tests, then let the full run's first child serve as the
   check.
4. **Optional prompt lines** (items 3–5): none needed. Adding any is
   prompt_version 6 and a re-pilot.
5. **Pacing:** ~0.9 of a week's Pro allowance. The five-hour window fills
   in ~3 h under the pool, so the run self-paces through `usage_blocked`
   waits (≥ 22 h). The seven-day window is at 0.37 until 8 Dec 04:00 UTC.
6. **The pool size:** 10 works. Keep it.
7. **The "≥ 5 Untitled" sample rule** (the build thread's addition): it gave
   5 titles to read, all G. Confirm or drop.
8. **Score the 15 talks below** (and any of the 10 new ones).
9. **PRs #38, #40, #42, #44 and this one:** all unmerged, into
   `talk-metadata/build`.
10. **The full `prepare`:** allowed, not run here.

**If William approves items 1 and 2 and adds no prompt line, the full run
can start under prompt_version 5 once the fixes are proven.** That should be
after the seven-day reset, or split.

## William's 15-talk review

The same 15 as before, plus 10 from the 150. The records are:
- v5: `/srv/projects/talk-metadata-history/pv5-run1/final/<id>.json`
- v4: `pv4-run1/final/`
- v3: `pv3-run1/final/` and `pv3-run2/final/`

Score each field **G**, **A** or **W**. "—" means not generated or not kept.
Discarded fields aren't scored.

| # | Talk | Group | What to look at | labels | type | title | kicker | topics | preview | questions | stories | terms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 119 | pre1971 | **7 stories** (v4 15) | | | — | | | | | | |
| 2 | 687 | pre1971 | title; kicker back to v3's | | | | | | | | | |
| 3 | 1267 | pre1971 | type `report`; kicker P73 | | | — | | | | | | |
| 4 | 2675 | 1970s–80s | preview; member accounts | | | — | | — | | | | |
| 5 | 4791 | 1970s–80s | kicker without "brethren" | | | — | | — | | | | |
| 6 | 4802 | 1970s–80s | stock-testimony kicker | | | — | | — | | | | |
| 7 | 5001 | 1990s | new kicker P38 | | | — | | — | | | | |
| 8 | 5322 | 1990s | **P17: Nephi dropped** | | | — | | — | | | | |
| 9 | 6068 | 1990s | pull quote; kicker discarded | | | — | — | — | | | | |
| 10 | 7754 | 2010+ | pull quote | | | — | — | — | | | | |
| 11 | 8128 | 2010+ | summary + quote: both discarded | | | — | — | — | — | | | |
| 12 | 8536 | 2010+ | summary + quote: both discarded | | | — | — | — | — | | | |
| 13 | 3130 | non-sermon | null kicker; preview | | | — | | | | | | |
| 14 | 3650 | non-sermon | kicker P23; preview "teaches" | | | — | | — | | | | |
| 15 | 525 | non-sermon | null kicker; 5 questions again | | | — | | | | | | |
| 16 | 154 | pre1971 new | title and kicker from one line | | | | | | | | | |
| 17 | 774 | pre1971 new | **20 stories** | | | — | | | | | | |
| 18 | 3734 | 1970s–80s new | **fragment kicker** | | | — | | — | | | | |
| 19 | 3884 | 1970s–80s new | exemplar stories | | | — | | — | | | | |
| 20 | 4961 | 1990s new | kicker "the lighthouse's" | | | — | | — | | | | |
| 21 | 5831 | 1990s new | "delivers a message titled" | | | — | | — | | | | |
| 22 | 7951 | 2010+ new | relief statistics as stories | | | — | — | — | | | | |
| 23 | 8006 | 2010+ new | retry after the wrong check | | | — | — | — | — | | | |
| 24 | 747 | non-sermon new | report typed `sermon` | | | — | | | | | | |
| 25 | 8452 | non-sermon new | Hosanna Shout; label slip | | | — | | — | | | | |

## Appendix: the 25 review talks' answers (v5)

The format is PILOT_V4's:
- The header gives the group (marked "new" for the 150), the record's state
  and attempt, the title, the speaker, the date, paragraphs and words.
- The `OFF` lines are the Church's own fields and `generate`.
- Then the labels and the kept generated fields, the questions (each with
  its evidence paragraph), the stories (paragraph, kind, label | quote), the
  terms, any skips, advisories and fixes.
- **DISCARDED** lines show each discarded group as Haiku returned it, with
  validate's reason.

### 119 [pre1971] final a1 | “He Is Risen from the Dead” | Albert E. Bowen (Elder Bowen; Of the Council of the Twelve Apostles) | 1944-04-09 | 50P 2576w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[26]: Christ's death and burial and resurrection from the dead bears fruit in the raising of all who die.
  src: His death and burial and resurrection from the dead bears fruit in the raising of all who die.
TOPICS: ['Resurrection', 'Jesus Christ', 'death', 'hope', 'faith']
PREVIEW P[26, 48]: Elder Bowen teaches that the resurrection of Jesus Christ is the foundation of faith and hope, and it bears fruit in the raising of all who die.
Q P22: How can I find hope after a loved one dies?
Q P26: What does the resurrection of Jesus Christ mean for people who have died?
Q P38: Why is the resurrection the foundation of Christian faith?
Q P46: How can I believe in the resurrection when it seems to go against natural law?
Q P44: Why can't I accept Jesus's moral teachings without believing in His resurrection?
S P2 analogy: a mother receiving the war department letter | some mother knows the dull heavy thud of a heartbreak signaling blasted hopes for her boy
S P3 scriptural: the angel's announcement to Mary at Nazareth | the angel of God came to that mother at Nazareth and said:
S P10 scriptural: Mary recalling her Son's life | she would live again those thirty years of filial obedience
S P19 scriptural: the angel at the empty tomb | an angel who was seated upon the stone which had been rolled back from the door of the tomb
S P29 scriptural: Paul's light from heaven on the road | I saw in the way a light from heaven, above the brightness of the sun
S P40 historical: Mr. Moody and the young preacher | the great evangelist, Mr. Moody, was asked by a young minister
S P49 scriptural: Jesus raises the widow's son at Nain | Having compassion upon that mother, Jesus bade her cease weeping
TERMS: ['grieving mothers', 'death of a son in war', 'empty tomb', 'resurrection of the dead', 'natural law', 'firstfruits', 'all or none', "paul's conversion", "moody's advice to a young preacher", 'atoning sacrifice', 'hope after losing a loved one', 'mary the mother of jesus']
ADVISORIES: ["search term has 6 words (5 asked): 'death of a son in war'", 'search term has 6 words (5 asked): "moody\'s advice to a young preacher"', "search term has 6 words (5 asked): 'hope after losing a loved one'"]
```

### 687 [pre1971] final a1 | Untitled | David O. McKay (None McKay; None) | 1954-04-03 | 19P 878w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics', 'title']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
TITLE: Five Fundamental Virtues for Priesthood Holders
KICKER P[8]: Honesty, a childish sincerity, honest in dealing with our fellow men, is the foundation of all character.
  src: honesty, a childish sincerity, honest in dealing with our fellow men. It is the foundation of all character.
TOPICS: ['virtue', 'honesty', 'loyalty', 'faith', 'priesthood']
PREVIEW P[6, 13]: David O. McKay teaches that priesthood holders should practice five fundamental virtues: faith, honesty, loyalty, chastity, and a willingness to serve.
Q P8: How can I be more honest in my dealings with other people?
Q P9: How can I stay loyal to my wife, my family and my friends?
Q P10: Why would the Spirit of God withdraw from a man who helps break up another man's family?
Q P7: What are the five fundamental virtues every priesthood holder should have?
Q P8: How does dishonesty during the day affect my prayers at night?
S P11 historical: wives writing letters about disillusioned husbands | five or six letters that have come just this week from broken-hearted wives
TERMS: ['five fundamental virtues', 'priesthood loyalty', 'dishonest dealings', 'childish sincerity', 'loyalty to covenants', 'withdrawal of the spirit', 'breaking up a family', 'willingness to serve', 'moral cleanliness', 'articles of faith', 'dishonesty and prayer', 'disillusioned husbands']
FIXES: ["search term 'withdrawal of the Spirit' lowercased: 'withdrawal of the spirit'"]
```

### 1267 [pre1971] final a1 | The Correlation Program | Harold B. Lee (Elder Lee; Of the Council of the Twelve Apostles) | 1963-04-06 | 79P 6859w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=report rfs=False tp=[] 
KICKER P[73]: Here, then, you will see a home-centered, priesthood-centered responsibility in which every member of the priesthood is expected to function.
  src: Here, then, you will see a home-centered, priesthood-centered responsibility in which every member of the priesthood is expected to function.
TOPICS: ['priesthood', 'home teaching', 'Church organization', 'Quorum of the Twelve Apostles', 'Church leadership']
PREVIEW P[25, 49, 73]: Elder Lee explains that the correlation program puts the home and priesthood at the center of Church programs, with auxiliaries aiding the home.
Q P68: How do I prepare to be an effective home teacher?
Q P58: What does it mean to watch over the Church as a priesthood holder?
Q P16: Why does the priesthood have so many different offices and quorums?
Q P20: What happens when Church leaders try to overturn the President's decisions?
Q P60: How does a bishop decide which home teachers visit which families?
Q P34: How can Church programs be coordinated so they don't overlap?
S P2 historical: Fletcher's father hears voice on the road | He told about the experience of his father being called on a mission
S P17 historical: Brigham Young rebukes secret Kirtland plotters | They made the mistake of inviting Brigham Young to one of these secret meetings.
S P18 historical: President Grant asks counselors for opinions | He said that when President Grant called him to be a Counselor in the First Presidency, he was worried.
S P42 historical: Wendell Ashton leaves his wife's bedside | It was word from his home that his lovely wife had just passed away.
S P43 historical: Kimball's answer on Church Office Building workers | He was asked on one occasion how many people worked in the Church Office Building
TERMS: ['ward council', 'general priesthood board', 'auxiliary organizations', 'stake conference', 'courses of study', 'ward teaching', 'home teacher', 'priesthood committees', 'auxiliary advisers', 'bishopric', 'general authorities', 'church office building', 'priesthood responsibility', 'mia']
```

### 2675 [1970s–80s] final a1 | The Time to Labor Is Now | Spencer W. Kimball (President Kimball; President of the Church) | 1975-10-03 | 63P 2926w

```text
OFF preview: We welcome you to this general conference, whether in the building or on the air. We convey to you our best wishes and our affection.
OFF kicker: None
OFF topics: ['abortion', 'family', 'loyalty', 'missionary work', 'morality', 'work'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=['garbled'] 
KICKER P[56]: There should be total chastity of men and women before marriage and total fidelity in marriage.
  src: there should be total chastity of men and women before marriage and total fidelity in marriage.
PREVIEW P[15, 32, 56]: President Kimball urges members to labor now by planting gardens, keeping the Sabbath sacred, and upholding moral standards in marriage.
Q P15: How can a vegetable garden help my family with the cost of living?
Q P35: Why should I avoid shopping on the Sabbath day?
Q P39: How can my marriage last and avoid divorce?
Q P46: What is the Church's position on abortion?
Q P56: Why does the Church teach chastity before marriage and fidelity in marriage?
Q P54: How can I be honest about customs duties when I travel abroad?
S P6 historical: sister weeping at the last session | President Kimball said goodbye to the people. He waved his hand, and the congregation sang
S P10 historical: Filipino member crying as the President entered | I cried when the President first entered the hall and the congregation started to sing
S P9 historical: a sister walking with Sister Kimball | I walked with Sister Kimball. I told her I could hardly believe I was walking with her.
S P11 historical: Filipino family stranded at the gas station | We were still having our journey when our back tire got flat, so we had to stop.
S P12 personal: 1,200 young people singing in costume | To see 1,200 young people all in costume, singing the song
S P16 historical: Japanese brother's potatoes in his garden | Now I have planted a garden here in Japan, and my potatoes are doing well.
S P25 historical: little girl helping her daddy plant | I am helping my daddy plant a garden, and my little brother is cleaning the yard.
S P27 historical: rural family rebuilding their pioneer farm lot | A letter came from a rural area addressed to me.
S P29 historical: administrator replanting cedars after the storm | When an administrator in Africa rode out to inspect land that had been devastated in a storm
S P51 historical: Vietnamese refugees placed in the community | It has been a satisfaction to us to assist somewhat in the placement of the Vietnamese people
TERMS: ['home gardening', 'planting trees', 'sunday shopping', 'sabbath observance', 'divorce rate', 'marriage budget', 'customs duties', 'vietnamese refugees', 'area conferences', 'local missionaries', 'premarital chastity', 'family-friendly television', 'pornography']
```

### 4791 [1970s–80s] final a1 | The Service That Counts | Thomas S. Monson (President Monson; Second Counselor in the First Presidency) | 1989-09-30 | 74P 2872w

```text
OFF preview: While driving to the office one morning, I passed a dry-cleaning establishment which had a sign by the side of the front door. It read, “It’s the Service That Counts.” I suppose in a highly competitive field such as the dry-cleaning business and many others, the differentiating factor which distinguishes one store from another is, in actual fact, service.
OFF kicker: None
OFF topics: ['charity', 'missionary work', 'self-esteem', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[7]: This is the service that counts—the service to which all of us have been called, the service of the Lord Jesus Christ.
  src: This is the service that counts, brethren—the service to which all of us have been called, the service of the Lord Jesus Christ.
PREVIEW P[2, 6]: President Monson teaches that the service that counts is the Lord's service, and that serving our fellow beings is serving God.
Q P6: Why is serving other people the same as serving God?
Q P48: Does God remember me if I am no longer in a Church calling?
Q P22: What is the worth of a human soul?
Q P13: How can I reach out to less-active members and bring them back to the Lord's service?
Q P25: How can young men prepare to serve as missionaries?
S P1 personal: the dry-cleaning sign seen while driving | While driving to the office one morning, I passed a dry-cleaning establishment which had a sign
S P3 scriptural: King Benjamin's people gather around the temple | pitched their tents round about the temple, every man having his tent
S P21 personal: Brother Child asks the worth of a soul | Brother Child left the stand and began to walk down the aisle among the assembled priesthood brethren
S P26 historical: young people's dinner for widows in Bountiful | Following Thanksgiving time a year or so ago, I received a letter from a widow
S P34 historical: Joseph Millett shares flour with Brother Hall | One of the great missionaries of pioneer times was Joseph Millett, who served a mission
S P42 historical: photograph of a missionary in Japan | came to the office with two grandsons who were brothers, one having served an honorable mission in Japan
S P49 personal: Clifton Rooker invited to the stand in Modesto | Many years ago I was assigned to divide the Modesto California Stake.
TERMS: ['worth of souls', 'ministering', 'reactivation of less-active members', 'caring for widows', 'pure religion', 'king benjamin', 'sheep and goats', 'mindful of his missionaries', 'aaronic priesthood youth', 'serving the lonely', 'released from callings', 'joseph millett']
```

### 4802 [1970s–80s] final a1 | Keep the Faith | F. Arthur Kay (Elder Kay; Released Member of the Second Quorum of the Seventy) | 1989-10-01 | 12P 820w

```text
OFF preview: My beloved brothers and sisters, this is indeed a challenge and an opportunity, a privilege that I had not anticipated and yet one of those great opportunities to do that which I have been called to do for the past five years—and that is to bear witness of our Lord and Savior, Jesus Christ.
OFF kicker: None
OFF topics: ['blessings', 'faith', 'testimony'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[12]: I bear you my witness that Jesus is the Christ, the Son of the living God.
  src: I bear you my witness that Jesus is the Christ, the Son of the living God.
PREVIEW P[2, 11, 12]: Elder Kay teaches that God hears and answers prayer, that priesthood power blesses lives, and that Jesus is the Christ, the testimony he hopes his family will keep.
Q P5: How can I keep trusting God when I feel forgotten during a long illness?
Q P2: Why does God answer prayers and what role does priesthood power play?
Q P11: How can I set a faithful example for my children and grandchildren?
Q P8: Can I have a real testimony if I believe the words of others?
Q P3: Can a priesthood blessing make a difference when doctors give a bleak diagnosis?
S P3 historical: blessing for a child with Down's syndrome | She had been given a priesthood blessing by her father
S P5 historical: Sharon's cystic fibrosis and priesthood blessing | She was downcast and desperate, feeling that God had forgotten her
S P7 personal: boy learning testimony at parents' feet | I loved my parents. They taught me in the way of truth and righteousness.
S P10 family: greeting grandchildren with keep the faith | I have greeted most of my grandchildren, and I have shaken their hands
TERMS: ['priesthood blessing', 'answered prayer', 'down syndrome', 'cystic fibrosis', 'right to life', 'medical advances', 'first vision', 'believe on their words', 'faithful example to family', 'grandchildren', 'testimony from parents']
```

### 5001 [1990s] final a1 | The Moving of the Water | Boyd K. Packer (Elder Packer; Of the Quorum of the Twelve Apostles) | 1991-04-06 | 41P 2055w

```text
OFF preview: Elder Boyd K. Packer delivers a message titled "The Moving of the Water."
OFF kicker: None
OFF topics: ['Resurrection', 'adversity', 'disabilities', 'spirituality'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
  src: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
PREVIEW P[29, 15]: Elder Packer teaches that the handicapped will be made whole after mortal life, and urges everyone to serve them instead of ridiculing them.
Q P7: Did I do something wrong to cause my child's disability?
Q P20: Will people with disabilities be healed after this life?
Q P19: What happens to a person's spirit when they have a physical or mental handicap?
Q P35: How can I help a family caring for a disabled family member?
Q P15: How can I teach my children not to make fun of people with disabilities?
Q P30: How do I keep going when caring for a disabled family member feels too hard?
S P1 scriptural: the lame man at the pool of Bethesda | Now there is at Jerusalem by the sheep market a pool
S P8 scriptural: Jesus and the man born blind | As Jesus passed by, he saw a man which was blind from his birth
S P14 family: teenagers mimicking a girl with cerebral palsy | One of the girls laughingly mimicked one who suffered from cerebral palsy
S P16 personal: classmates lifting a boy up the steps | two strong young classmates gracefully lifted him up the steps
S P17 personal: a deaf girl with palsy at stake conference | a girl of ten who has palsy and is deaf
TERMS: ['special needs', 'caregivers', 'cerebral palsy', 'pool of bethesda', 'mocking the disabled', 'handicapped children', 'suffering and sin', 'healing after death', 'perfect frame', 'mental illness', 'spirit children', 'compassion for the disabled', 'impaired body or mind']
```

### 5322 [1990s] final a1 | Spiritually Strong Homes and Families | Joseph B. Wirthlin (Elder Wirthlin; Of the Quorum of the Twelve Apostles) | 1993-04-04 | 39P 2461w

```text
OFF preview: Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."
OFF kicker: None
OFF topics: ['family', 'family home evening', 'home'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: If you will make your home a house of prayer and fasting, faith, learning and glory, and order, it can become a house of God.
  src: if you will make your home a house of prayer and fasting, faith, learning and glory, and order, it can become a house of God.
PREVIEW P[9, 38]: Elder Wirthlin teaches that families can build spiritually strong homes on the rock of the Redeemer by making them houses of prayer, faith, learning, glory, and order.
Q P38: How can I make my home a spiritually safe place for my family?
Q P14: How often should my family pray together?
Q P25: How do I hold family home evening so it strengthens my family?
Q P23: How can parents teach their children the gospel at home?
Q P35: How can parents set rules and limits for their children in a loving way?
Q P10: Why does the gospel need to be the foundation of a home?
Q P9: How can a home protect children from the evil influences of the world?
S P2 historical: Sister Beaumont's feelings about winter storms | Sister Karen Beaumont described her feelings about the raging winter storms
S P17 scriptural: Alma prays for his wayward son | Alma prayed in faith for the repentance of his wayward son
S P29 family: mother's singing and story hour | She seated herself in a well-used rocking chair, admonished us to listen carefully
S P32 personal: family home evening at the dinner table | When I was a boy, our family home evening took place at the dinner table
TERMS: ['family prayer', 'gospel centered home', 'spiritual foundation of the home', 'family breakdown', 'parental authority', 'teaching children at home', 'singing and story hour', 'sanctuary from the world', 'raising righteous children', 'children in crisis']
```

### 6068 [1990s] final a1 | Look to God and Live | Thomas S. Monson (President Monson; First Counselor in the First Presidency) | 1998-04-05 | 65P 2335w

```text
OFF preview: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF kicker: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF topics: ['Atonement', 'Holy Ghost', 'Jesus Christ', 'Resurrection', 'adversity', 'patience'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[12, 25, 41]: President Monson teaches that when trials come, the Savior's example and the gospel bring patience, strength, and comfort to endure and overcome.
Q P12: How can I cope when life's troubles feel like too much to bear?
Q P6: Why do we have to go through trials and afflictions in this life?
Q P25: How can I feel close to God when I feel alone in my troubles?
Q P13: How do I develop patience when I expect instant solutions to my problems?
Q P28: How can I keep faith and not question the Lord when trials come?
Q P41: What is the Savior's example for enduring affliction and grief?
S P1 family: family trip to Disneyland's Splash Mountain | My wife and I a few years ago joined our children, their companions, and the grandchildren at Disneyland
S P7 scriptural: Job's loss of possessions and family | Shorn of his possessions, scorned by his friends, afflicted by his suffering, shattered by the loss of his family
S P29 scriptural: Elijah and the widow of Zarephath | In the midst of a terrible famine, drought, and the despair of hunger, suffering, and perhaps even death
S P37 scriptural: shepherds hear of the Savior's birth | when shepherds were abiding with their flocks and heard the holy pronouncement
S P43 scriptural: Jesus praying in the garden of Gethsemane | Then cometh Jesus with them unto a place called Gethsemane
S P54 scriptural: the Savior's death and resurrection | He was buried in a tomb. He rose on the morning of the third day.
S P56 historical: the Hiltons' three graves in Samoa | In 1892, Thomas and Sarah Hilton, Laurence’s grandparents, went to Samoa
TERMS: ['trials and afflictions', 'enduring hardship', 'patience in trouble', 'why me', 'is there no balm in gilead', 'weeping may endure for a night', 'job bible story', 'elijah and the widow', 'losing a loved one', 'time of probation', 'gethsemane']
ADVISORIES: ["search term has 6 words (5 asked): 'is there no balm in gilead'", "search term has 6 words (5 asked): 'weeping may endure for a night'"]
FIXES: ["kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED KICKER P[12]: Let us remember that others have passed the same way, have endured, and then have overcome.
  src: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
  why: official kicker labelled 'quote': the Church's kicker stands
```

### 7754 [2010+] final a1 | Pride and the Priesthood | Dieter F. Uchtdorf (President Uchtdorf; Second Counselor in the First Presidency) | 2010-10-03 | 41P 2152w

```text
OFF preview: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF kicker: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF topics: ['humility', 'pride', 'priesthood', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[27, 31]: President Uchtdorf teaches that pride turns off priesthood power, while humility turns it back on through service to others.
Q P30: How can I become more humble?
Q P8: What is the difference between being proud and being prideful?
Q P12: Why is pride called the original sin?
Q P27: What happens to priesthood power when someone becomes prideful?
Q P20: How can a priesthood holder stay humble when others praise him?
Q P14: What does pride look like in everyday life?
S P2 personal: hearing President Benson's 1989 sermon | I heard a timeless sermon by President Ezra Taft Benson, “Beware of Pride.”
S P4 family: the wife's remark about the talk topic | When I told my wife that this would be the topic of my talk, she smiled and said
S P16 analogy: sports fans vilifying their rivals | Perhaps there is no better laboratory to observe the sin of pride than the world of sports.
S P20 personal: President Faust's car ride to stake conference | One day I had the opportunity to drive President James E. Faust to a stake conference.
S P33 analogy: the pen that never complained | I once owned a pen that I loved to use during my career as an airline captain.
TERMS: ['self-glorification', 'vanity', 'envy', 'sin of comparison', 'praise of men', 'rameumptom', 'original sin', 'sports fans', 'public image', 'tools in the hands of god', 'being prideful', 'press clippings', 'stumbling block to zion', 'lucifer']
ADVISORIES: ["search term has 6 words (5 asked): 'tools in the hands of god'"]
FIXES: ["kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED KICKER P[27]: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
  why: official kicker labelled 'quote': the Church's kicker stands
```

### 8128 [2010+] final a1 | Strengthened by the Atonement of Jesus Christ | Dallin H. Oaks (Elder Oaks; Of the Quorum of the Twelve Apostles) | 2015-10-03 | 33P 1807w

```text
OFF preview: Dallin H. Oaks testifies of the power of Christ’s Atonement to strengthen and help us in the pains, afflictions, and infirmities of mortality.
OFF kicker: Because of His Atonement, the Savior has the power to succor—to help—every mortal pain and affliction.
OFF topics: ['Atonement', 'Jesus Christ', 'addiction', 'disabilities', 'healing'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P7: Why did Jesus Christ suffer our pains, afflictions and infirmities?
Q P28: Is the Savior's help only for Church members, or for everyone?
Q P29: How do I qualify for the Savior's help when I am struggling?
Q P23: How can I overcome an addiction with the Savior's help?
Q P22: How can I cope with loneliness when I am single?
Q P14: Does the Savior always heal sickness, or only give strength to endure it?
S P23 historical: a prisoner's letter about feeling Christ's love | I have often felt Christ’s love within these prison walls
TERMS: ['succor', 'infirmities', 'pains and afflictions', 'strength to endure', 'mortal challenges', 'addiction', 'depression', 'singleness', 'loneliness', 'physical disability', 'prison', 'rejection', 'descended below all things']
FIXES: ["preview discarded (official preview labelled 'summary': the Church's preview stands)", "kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED PREVIEW P[14, 32]: Elder Oaks teaches that the Savior's Atonement gives every one of us the strength to bear mortal pains, afflictions and infirmities when we ask Him.
  why: official preview labelled 'summary': the Church's preview stands
DISCARDED KICKER P[32]: The healing and strengthening power of Jesus Christ and His Atonement is for all of us who will ask.
  why: official kicker labelled 'quote': the Church's kicker stands
```

### 8536 [2010+] final a1 | The Need for a Church | Dallin H. Oaks (President Oaks; First Counselor in the First Presidency) | 2021-10-02 | 25P 1648w

```text
OFF preview: President Oaks teaches the blessings of belonging to the Church of Jesus Christ.
OFF kicker: The scriptures clearly teach the origin and need for a church directed by and with the authority of our Lord, Jesus Christ.
OFF topics: ['Church attendance', 'Church membership', 'priesthood', 'service', 'unity', 'worship'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P5: Why should I go to church if I can be a good person without it?
Q P9: How can I get more out of church meetings when I don't feel I learned anything?
Q P12: How can serving at church help me overcome selfishness?
Q P16: How does going to church help me repent and grow spiritually?
Q P6: Why did Jesus Christ organize a church?
Q P25: What does the restored Church offer that good works outside a church cannot?
Q P13: How does church attendance help parents raise children in their faith?
S P2 historical: Kenneth and Lucille who don't attend church | Kenneth and his wife, Lucille, are good people, honest and upright.
S P8 historical: another member's changed attitude about going to church | Years ago, I changed my attitude about going to church.
S P23 historical: Parley P. Pratt hearing Joseph Smith explain principles | I felt that God was my heavenly Father indeed; that Jesus was my brother
TERMS: ['individual spirituality', 'spiritual growth', 'membership councils', 'active not passive worship', 'fulness of doctrine', 'humanitarian service', 'fast offerings', 'individualism', 'like-minded believers', 'parents raising children spiritually', 'helping hands', 'missionary callings']
FIXES: ["preview discarded (official preview labelled 'summary': the Church's preview stands)", "kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED PREVIEW P[15, 25]: President Oaks teaches that membership and attendance in the restored Church bring priesthood ordinances and the fulness of doctrine that individual spirituality cannot provide.
  why: official preview labelled 'summary': the Church's preview stands
DISCARDED KICKER P[25]: The fulness of doctrine and its saving and exalting ordinances are available only in the restored Church.
  src: Despite the good works that can be accomplished without a church, the fulness of doctrine and its saving and exalting ordinances are available only in the restored Church.
  why: official kicker labelled 'quote': the Church's kicker stands
```

### 3130 [non-sermon] final a1 | Revelation on Priesthood Accepted, Church Officers Sustained | N. Eldon Tanner (President Tanner; First Counselor in the First Presidency) | 1978-09-30 | 38P 1539w

```text
OFF preview: In early June of this year, the First Presidency announced that a revelation had been received by President Spencer W. Kimball extending priesthood and temple blessings to all worthy male members of the Church. President Kimball has asked that I advise the conference that after he had received this revelation, which came to him after extended meditation and prayer in the sacred rooms of the holy temple, he presented it to his counselors, who accepted it and approved it. It was then presented to the Quorum of the Twelve Apostles, who unanimously approved it, and was subsequently presented to all other General Authorities, who likewise approved it unanimously.
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker', 'topics']
labels: pv=opening_lines k=missing ct=sustaining rfs=False tp=[] 
KICKER: null
TOPICS: ['revelation', 'priesthood', 'sustaining', 'Church leadership', 'First Presidency']
PREVIEW P[8, 16]: President Tanner presents the revelation extending priesthood and temple blessings to all worthy male members, and the Church officers for a sustaining vote.
Q P8: Why did the Church extend the priesthood to all worthy male members?
Q P8: Does race or color affect who can hold the priesthood in the Church?
Q P8: How do priesthood leaders decide whether a man is worthy to be ordained?
Q P1: How was the new priesthood revelation received and approved by Church leaders?
Q P15: What does emeritus status mean for a General Authority?
Q P7: How does the Lord reveal his will to a prophet?
S P1 historical: the revelation presented to the General Authorities | after extended meditation and prayer in the sacred rooms of the holy temple
TERMS: ['priesthood ban lifted', 'priesthood revelation', 'race and the priesthood', 'all worthy male members', 'temple blessings', 'emeritus general authorities', 'ordination worthiness interview', 'upper room of the temple', 'sustaining vote', 'general authorities', 'priesthood eligibility', 'first presidency counselors']
SKIPPED: {'kicker': 'A sustaining has no kicker.'}
```

### 3650 [non-sermon] final a1 | Remember the Mission of the Church | Spencer W. Kimball (President Kimball; President of the Church) | 1982-04-03 | 23P 1323w

```text
OFF preview: (Read by his personal secretary, D. Arthur Haycock)
OFF kicker: (Read by his personal secretary, D. Arthur Haycock)
OFF topics: ['mission of the Church'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=editorial_note k=editorial_note ct=read_for_speaker rfs=True tp=[] 
KICKER P[23]: God, our Heavenly Father, lives. Jesus is the Christ, the Only Begotten of the Father in the flesh.
  src: God, our Heavenly Father, lives. Jesus is the Christ, the Only Begotten of the Father in the flesh.
PREVIEW P[9, 10]: President Kimball teaches that the Church's three-part mission to proclaim the gospel, perfect the Saints, and redeem the dead is one work to assist the Father and the Son.
Q P9: What is the mission of the Church?
Q P13: Why is regular temple attendance so important?
Q P19: How can prayer help me through trials and adversity?
Q P14: How can I stay hopeful when I hear about troubles in the world?
Q P15: How can I bring more love and peace into my home?
Q P17: How should I respond to critics of the Church?
TERMS: ['threefold mission', 'proclaim the gospel', 'perfect the saints', 'redeem the dead', 'vicarious ordinances', 'genealogical research', 'temple attendance', 'temple building', 'member missionaries', 'family home evenings', 'peacemakers', 'adversity and affliction', 'immortality and eternal life']
SKIPPED: {'stories': 'The talk gives general counsel; its personal mentions are passing clauses, not a story told over several sentences.'}
```

### 525 [non-sermon] final a1 | Invocation | LeGrand Richards (Bishop Richards; Presiding Bishop of the Church) | 1951-04-07 | 7P 520w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=prayer rfs=False tp=[] 
KICKER: null
TOPICS: ['prayer', 'death', 'family']
PREVIEW P[2, 7]: Bishop Richards prays that God will comfort all who mourn and that these services will honor His worthy servant.
Q P7: How can I find comfort when I am grieving the loss of someone I love?
Q P7: What does the Lord promise to people who mourn?
Q P4: How do I pray for comfort for family members who are grieving?
Q P2: What is a good prayer to say at a funeral?
Q P5: How can I pay tribute to someone's life and example at their funeral?
TERMS: ['funeral prayer', 'invocation at a funeral', 'comfort for those who mourn', 'grieving the loss of a loved one', 'tribute to a church leader', 'honoring the dead', 'consolation', 'posterity and the family name', 'blessed are they which do mourn', 'memorial service']
SKIPPED: {'kicker': 'A prayer has no kicker.', 'stories': "The prayer describes the deceased's life in general terms and tells no story."}
ADVISORIES: ["search term has 7 words (5 asked): 'grieving the loss of a loved one'", "search term has 6 words (5 asked): 'blessed are they which do mourn'"]
```

### 154 [pre1971 new] final a1 | Untitled | David O. McKay (President McKay; Second Counselor in the First Presidency) | 1944-10-08 | 15P 830w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics', 'title']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
TITLE: It Is One Thing to Hear, Another to Do
KICKER P[3]: It is one thing to hear, it is another thing to do.
  src: It is one thing to hear, it is another thing to do.
TOPICS: ['obedience', 'teaching', 'Church leadership', 'unity']
PREVIEW P[3, 14]: President McKay teaches that hearing is not enough: officers and leaders must do the Father's will and radiate a testimony to the people they serve.
Q P3: How can I turn what I learn at church into action?
Q P9: How do I prepare well to teach others the gospel?
Q P14: How can I share my testimony through what I do, not only what I say?
Q P5: What does it mean to build my life on a rock?
Q P13: What does it take to reach unity of the faith and a knowledge of the Son of God?
S P9 analogy: the teacher preparing his lesson | When a teacher prepares his lesson he receives benefits from the efforts put forth and from his study.
S P5 scriptural: the wise and foolish builders | I will liken him unto a wise man, which built his house upon a rock;
TERMS: ['doing the will of the father', 'hearing versus doing', 'wise man built on a rock', 'lesson preparation', 'unity of the faith', 'knowledge of the son of god', 'radiating a testimony', 'priesthood leaders', 'perfect man stature of christ', 'acting on what we learn', 'ward and stake leaders']
ADVISORIES: ["search term has 6 words (5 asked): 'doing the will of the father'", "search term has 6 words (5 asked): 'wise man built on a rock'", "search term has 6 words (5 asked): 'knowledge of the son of god'"]
```

### 774 [pre1971 new] final a1 | “To Kick Against the Pricks” | Spencer W. Kimball (Elder Kimball; Of the Council of the Twelve Apostles) | 1955-04-06 | 77P 3343w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[66]: Peace, sweet peace, finally comes to all men when they humbly yield to the gentle pressures of the Spirit.
  src: Peace, sweet peace, finally comes to all men when they humbly yield to the gentle pressures of the Spirit.
TOPICS: ['pride', 'apostasy', 'Church leaders', 'priesthood authority', 'offense']
PREVIEW P[21, 66]: Elder Kimball teaches that resisting God's work and His Church leaders brings misery, while peace comes when people humbly yield to the Spirit.
Q P5: What does it mean to kick against the pricks?
Q P74: How can I stop being critical of Church leaders and let go of bitterness?
Q P66: How can I find peace when I'm frustrated with Church decisions?
Q P20: Why can't opposition stop the Lord's work?
Q P13: How does a parent's rebellion affect their children?
Q P16: What happens when someone resists being released from a Church calling?
S P1 personal: young Navajo lad bearing testimony | A young Indian lad in my presence recently bore his testimony, and he said
S P6 historical: neighbor who kicked the chair | in his quick, fierce anger, he kicked the chair and broke his toe.
S P5 analogy: burro kicking the goad | The burro who kicks the sharp instrument with which he is being prodded is kicking at the pricks.
S P7 scriptural: Saul losing his kingdom to stubbornness | The first king of Israel quarreled with Providence
S P11 historical: man who rebelled against Brigham Young's call | There is the man who rebelled against the call of Brigham Young to go to southern valleys
S P13 historical: man who turned against Church authorities | There is the man who, to satisfy his own egotism, took a stand against the Authorities of the Church.
S P16 historical: man who resisted release from callings | There is the man who resisted release from positions in the Church.
S P18 historical: family who defied the young bishop | Never would they be active, nor enter the door of that Church as long as that bishop presided.
S P34 historical: Almon Babbitt condemned by the Lord | In the last century the Lord condemned a Brother Almon Babbitt
S P41 historical: Martin Harris chastised by the Redeemer | Martin Harris was chastised by the Redeemer as
S P50 historical: Caesars persecuting the early Saints | The Caesars burned the early Saints as torches, subjected them to the claws of wild beasts in the coliseums
S P52 historical: Joseph Smith murdered in cold blood | they said a century ago as they murdered Joseph Smith in cold blood
S P53 scriptural: Gamaliel warning the chief priests | Gamaliel, the noted Pharisee doctor of the law, teacher of Saul of Tarsus
S P64 scriptural: prodigal son eating with the swine | whose sad fate brought him to the eating of husks with the swine
S P63 historical: Oliver Cowdery's late return to the Church | Write to Oliver Cowdery and ask him if he has not eaten husks long enough
S P72 scriptural: Jonah angry at Nineveh's repentance | Jonah, in his egotism, took offense when the repentance of Nineveh rendered unnecessary the fulfillment of his prophecy
S P72 scriptural: Sherem turning people from the faith | Sherem with his learning, his eloquence and his flattery, sought to turn away people from the simple faith
S P72 scriptural: Nehor seeking popularity and a following | Nehor tried to advance his own cause, increase his popularity, and lead a following with his criticisms and flatteries
S P72 scriptural: Korihor begging in the streets | Korihor, with his teachings of intellectual liberty and his rationalizations, followed his temporary popularity with begging in the streets
S P67 scriptural: Alma struck down by an angel | Carried helpless to his father he was recovered after long fasting and prayer by those who loved him
TERMS: ['kicking against the goad', 'sour grapes', 'rebellion against leaders', 'resisting priesthood authority', 'pride and vain ambition', 'estrangement from family', 'bitterness and criticism', 'saul of tarsus', 'prodigal son', 'oliver cowdery', 'martin harris', 'almon babbitt', 'korihor']
FIXES: ["search term 'Saul of Tarsus' lowercased: 'saul of tarsus'", "search term 'Oliver Cowdery' lowercased: 'oliver cowdery'", "search term 'Martin Harris' lowercased: 'martin harris'", "search term 'Almon Babbitt' lowercased: 'almon babbitt'", "search term 'Korihor' lowercased: 'korihor'"]
```

### 3734 [1970s–80s new] final a1 | “For a Bishop Must Be Blameless” | L. Tom Perry (Elder Perry; Of the Quorum of the Twelve Apostles) | 1982-10-02 | 38P 2389w

```text
OFF preview: This conference marks the beginning of a new era for the Church in communications. The advent of the satellite affords us the opportunity of reaching more of the membership of the Church with general conference than we have ever had the privilege of doing before.
OFF kicker: None
OFF topics: ['bishops'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[36]: The peace, security, happiness, and contentment a bishop can bring to a ward if we will only allow the bishop to administer.
  src: I know the peace, security, happiness, and contentment he can bring to a ward if we will only allow him to administer
PREVIEW P[2, 37]: Elder Perry teaches that members who sustain and support their bishops will bless their lives and help bishops serve with joy in their sacred calling.
Q P37: How can I support and sustain my bishop?
Q P31: How should I approach my bishop with a problem?
Q P16: What can a bishop's wife do to support her husband in his calling?
Q P33: Should I gossip about or speak ill of my bishop?
Q P21: What role do quorum leaders and home teachers play in helping a bishop?
Q P11: What does it mean that a bishop is a judge in Israel?
S P3 personal: the bishopric's farewell party and all-night vigil | On our final night in the community in which we were living, they held a party.
S P4 personal: the stake interview about the bishop | The first question the General Authority asked was
S P19 family: father weeping at his release as bishop | He called the family together to announce that his term of service as a bishop was over.
TERMS: ['supporting your bishop', 'bishopric', 'ward leadership', 'home teaching', 'bishop as judge in israel', "bishop's wife", 'sustaining church leaders', 'burden on bishops', 'quorum leaders', 'speaking ill of leaders', "bishop's children", 'ward members']
```

### 3884 [1970s–80s new] final a1 | “Honour Thy Father and Thy Mother” | Paul H. Dunn (Elder Dunn; Of the First Quorum of the Seventy) | 1983-10-01 | 55P 1534w

```text
OFF preview: It’s 3:00 in Salt Lake City. Can you just imagine the scramble that’s going on in many homes, with those trying to decide which channel and station to tune in on? Being somewhat interested in sports myself, I couldn’t help but think as I was sitting here about some wise counsel my father once gave. I think it’s appropriate here.
OFF kicker: None
OFF topics: ['elderly'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[44]: Older folks are able, productive, and useful, and should not be put on a shelf.
  src: Third, older folks are able, productive, and useful, and should not be put on a shelf.
PREVIEW P[43, 44, 47]: Elder Dunn teaches that older people have wisdom and value to offer, and families should seek their counsel, visit them, and include them rather than set them aside.
Q P54: How can I show love to my aging parents and grandparents?
Q P49: How can I help elderly family members feel included and valued?
Q P45: Am I responsible for caring for the elderly in my neighborhood?
Q P44: Can older people still be productive and useful?
Q P43: What can I learn from the wisdom of older people?
Q P54: What does scripture say about honoring aging parents?
Q P16: How can I stay young at heart as I grow older?
S P2 family: father's sayings about church and fun | remember: one day for church, six days for fun.
S P4 family: granddaughter asks if grandfather was born before water | Granddaddy, were you born before they invented water?
S P17 historical: Michelangelo's Sistine altar wall at sixty-nine | Michelangelo didn’t undertake his monumental frescoed altar wall of the Sistine Chapel until he was sixty-nine years of age.
S P18 historical: Goethe finishing Faust at eighty-one | Goethe, German genius of literature, didn’t finish the classic Faust until he was eighty-one.
S P19 historical: Herbert Hoover coordinating world food at seventy-two | Herbert Hoover took on the job of coordinating the world’s food supplying of thirty-eight countries
S P20 historical: Thomas Edison inventing past ninety | Thomas Edison was still inventing when past ninety.
S P20 historical: Benjamin Franklin as diplomat past seventy-five | Benjamin Franklin was a key political figure and a wise, insightful diplomat for America when past seventy-five.
S P21 family: speaker's mother still painting and gardening | My own mother, now past eighty-five, still paints and gardens.
S P22 historical: Churchill's wartime promise at sixty-five | Winston Churchill was sixty-five when he promised the British people his blood, toil, tears, and sweat
S P22 historical: Albert Schweitzer tending the sick in Africa | Albert Schweitzer was in his eighties when he roamed equatorial Africa tending the sick
S P32 historical: old man waiting all day for his family | Just next door lives a wonderful old man.
TERMS: ['aging parents', 'grandparents', 'older adults', 'growing older', 'elder care', 'put on a shelf', 'visiting the elderly', 'senior citizens', 'age and experience', 'golden years', 'great-grandparents', 'reach out to the elderly', 'enthusiasm in old age']
```

### 4961 [1990s new] final a1 | The Lighthouse of the Lord | Thomas S. Monson (President Monson; Second Counselor in the First Presidency) | 1990-09-29 | 25P 1170w

```text
OFF preview: My dear sisters, the spirit which permeates this meeting here in the historic Tabernacle and in hundreds of chapels and stake centers in many parts of the world is a reflection of your strength, your devotion, your goodness. To quote the words of the Lord: “Ye are the salt of the earth. … Ye are the light of the world. … Let your light so shine before men, that they may see your good works, and glorify your Father which is in heaven.” (.)
OFF kicker: None
OFF topics: ['Sabbath', 'Word of Wisdom', 'morality', 'obedience', 'repentance', 'temptation', 'women', 'youth'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=['truncated'] 
KICKER P[13]: There is no fog so dense, no night so dark, no gale so strong, no mariner so lost but what the lighthouse's beacon light can rescue.
  src: There is no fog so dense, no night so dark, no gale so strong, no mariner so lost but what its beacon light can rescue.
PREVIEW P[13, 14]: President Monson teaches that the Lord's lighthouse guides us to safety through life's storms, and its safety standards are found in For the Strength of Youth.
Q P13: How can I find safety when life's storms and temptations feel overwhelming?
Q P20: How do I stay morally clean as a teenager?
Q P19: Why does God want me to live a pure and clean life?
Q P6: What does God expect of me as His daughter?
Q P22: How can I avoid the burden of guilt and sin as a young woman?
S P11 analogy: mariners lost at sea and the lighthouse | The world seems to have slipped from the moorings of safety and drifted from the harbor of peace.
TERMS: ['terrific teens', 'peer pressure', 'pornography', 'morally clean life', 'pure and undefiled', 'sea of sin', 'harbor of peace', 'daughters of our heavenly father', 'image of god', 'standards for youth', 'earth life', 'how men should treat women']
```

### 5831 [1990s new] final a1 | “According to the Desire of [Our] Hearts” | Neal A. Maxwell (Elder Maxwell; Of the Quorum of the Twelve Apostles) | 1996-10-05 | 34P 1934w

```text
OFF preview: Elder Neal A. Maxwell delivers a message titled "According to the Desire of [Our] Hearts."
OFF kicker: None
OFF topics: ['Satan', 'adversity', 'agency', 'parenthood'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[31]: A loving God will work with us, but the initiating particle of desire which ignites the spark of resolve must be our own.
  src: Brothers and sisters, a loving God will work with us, but the initiating particle of desire which ignites the spark of resolve must be our own
PREVIEW P[2, 13, 22]: Elder Maxwell teaches that our desires shape how we use our agency, so we must educate and train them, since God will help but will not force us.
Q P22: How can I train my desires to become more righteous?
Q P23: How can I get rid of wrong desires?
Q P17: What if I only have a small spark of desire to change?
Q P8: How do I take responsibility for my choices instead of making excuses?
Q P6: Will God judge me by my desires as well as my works?
Q P13: Why does God help us change but not force us to?
Q P28: How can parents help their children develop good desires?
S P11 scriptural: candidates awaiting baptism at the waters of Mormon | Meek desire characterized those awaiting baptism at the waters of Mormon.
S P11 scriptural: Nephite multitude kneeling before the resurrected Jesus | The Nephite multitude, enraptured by the presence of the resurrected Jesus, knelt in humble and intensive prayer
S P17 scriptural: the prodigal son coming to himself | The prodigal son, sunk in despair, nevertheless desired and “came to himself,”
S P27 scriptural: Adam and Eve teaching their children all things | Adam and Eve, such superb parents who conscientiously taught all things to their children
S P27 scriptural: Lehi and Sariah's sons Laman and Lemuel | Yet they experienced the same thing with Laman and Lemuel, who “understood not the dealings of the Lord”
S P25 analogy: trying to pat a porcupine | Sometimes reaching out is like trying to pat a porcupine.
TERMS: ['righteous desires', 'educating our desires', 'wrong desires', 'personal accountability', 'no fault excuses', 'lukewarm', 'spiritual sloth', 'temptation', 'desire for sin', 'moral agency', 'prodigal son', 'sanctification']
```

### 7951 [2010+ new] final a1 | Followers of Christ | Dallin H. Oaks (Elder Oaks; Of the Quorum of the Twelve Apostles) | 2013-04-07 | 29P 2022w

```text
OFF preview: Following Christ is not a casual or occasional practice but a continuous commitment and way of life that applies at all times and in all places.
OFF kicker: Following Christ is not a casual or occasional practice but a continuous commitment and way of life that applies at all times and in all places.
OFF topics: ['Jesus Christ', 'obedience'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[10, 12]: Elder Oaks teaches that following Christ is a continuous way of life, shown by keeping His commandments in every time and place.
Q P12: How can I follow Jesus Christ in my everyday life?
Q P9: How can I avoid being pulled into worldly ways as a follower of Christ?
Q P21: How can I forgive someone who has wronged me?
Q P27: How can I become more like Jesus Christ?
Q P13: Why is prayer important for followers of Christ?
Q P22: How can I help the poor and needy as a follower of Christ?
S P3 historical: John Nicholson, the Scottish convert hymn writer | were written by John Nicholson, a Scottish convert.
S P21 historical: Chris Williams forgives the drunken driver | Chris Williams drew upon his faith in Jesus Christ to forgive the drunken driver
S P24 historical: Relief after the 2011 Japanese earthquake | Our massive relief effort following the 2011 Japanese earthquake and tsunami provided $13 million in cash and relief supplies.
S P24 historical: Hurricane Sandy relief by Church members | almost 300,000 hours of service in cleanup efforts by about 28,000 Church members
TERMS: ['discipleship', 'keeping the commandments', 'obedience', 'worldly traditions', 'forgiveness', 'humanitarian aid', 'fast offering', 'missionary work', 'becoming perfect', 'the sacrament', 'baptism', 'lost sheep', 'daily family prayer', 'come follow me hymn']
FIXES: ["kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED KICKER P[12]: Following Christ is not a casual or occasional practice but a continuous commitment and way of life that applies at all times and in all places.
  why: official kicker labelled 'quote': the Church's kicker stands
```

### 8006 [2010+ new] final a2 | A Priceless Heritage of Hope | Henry B. Eyring (President Eyring; First Counselor in the First Presidency) | 2014-04-05 | 47P 2626w

```text
OFF preview: Henry B. Eyring encourages us to leave an inheritance of hope for those who will follow our example.
OFF kicker: When you choose whether to make or keep a covenant with God, you choose whether you will leave an inheritance of hope to those who might follow your example.
OFF topics: ['covenants', 'hope'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P33: How can I keep hope for a loved one who has broken their covenants with God?
Q P40: How do I help my young children build gospel habits that will last as they grow older?
Q P28: Why do I need to make covenants through the true Church to receive eternal life?
Q P34: How can I encourage someone I love to choose righteousness without forcing them?
Q P35: Why do the blessings of choosing right sometimes take a long time to arrive?
Q P39: How can I be patient while waiting for my family to change?
S P6 family: orphan Heinrich Eyring's journey from Germany to faith | His name was Heinrich Eyring. He was born into great wealth.
S P31 scriptural: Alma's son and Mosiah's sons return from rebellion | Alma the Younger saw his son Corianton turn from gross sin to faithful service.
S P36 scriptural: Father Lehi sorrowing over his sons' choices | Father Lehi sorrowed over the choices made by some of his sons and their families.
S P45 family: Heinrich's great-great-grandchildren at the temple at dawn | many of his great-great-grandchildren go to temples of God at 6:00 in the morning
S P43 personal: counselor observing the prophets' optimism | their most frequent response is “Oh, things will work out.”
TERMS: ['inheritance of hope', 'second estate', 'sacred covenants', 'eternal families', 'family history', 'temple work for ancestors', 'children who wander', 'family prayer and scripture study', "ancestor's example of hope", "lehi's example", 'patience with loved ones', 'delayed blessings']
FIXES: ["preview discarded (official preview labelled 'summary': the Church's preview stands)", "kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED PREVIEW P[4, 21]: President Eyring teaches that choosing to make and keep covenants with God leaves an inheritance of hope for those who follow our example.
  why: official preview labelled 'summary': the Church's preview stands
DISCARDED KICKER P[46]: After all we can do in faith, the Lord will justify our hopes for greater blessings for our families than we can imagine.
  why: official kicker labelled 'quote': the Church's kicker stands
```

### 747 [non-sermon new] final a1 | Report on the Orient | Harold B. Lee (Elder Lee; Of the Council of the Twelve Apostles) | 1954-10-03 | 57P 4285w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=['garbled'] 
KICKER P[57]: I know these things are true, that God lives, and that this is his work.
  src: I know these things are true, that God lives, and that this is his work
TOPICS: ['miracles', 'missionary work', 'military', 'conversion', 'healing']
PREVIEW P[5, 6, 32]: Elder Lee teaches that miraculous divine intervention among servicemen and missionaries in the Far East is a sign of the divinity of the Lord's work.
Q P2: How can a blessing and prayer bring healing to someone who is seriously ill?
Q P21: How can I keep my faith and standards while serving in the military?
Q P36: How do missionaries teach the gospel to people who speak a different language?
Q P5: What are the signs that the work of the Lord is divine?
Q P39: How can a young person help bring a grandparent or family member to the Church?
Q P33: Why does faith bring healing to both the body and the soul?
S P1 family: wife healed after President's blessing | my dear companion lay critically ill in the LDS Hospital
S P32 historical: seaman's infected arm healed after handshake | his arm in a sling, and explained that he had a badly infected arm
S P35 historical: Japanese missionary Elder Aki's testimony | As terrible as was war in Japan, it proved a great blessing.
S P34 family: boys gathering around Sister Lee | they gathered around her because she was a touch of mother
S P38 historical: Japanese sister's efforts reach grandmother | Her brother had beaten her rather cruelly because of her insistence on Church activity
S P41 historical: Japanese religious leaders' invitation and letter | They asked that I meet with fifteen leaders of these fifteen religious organizations
S P51 historical: Korean youths' welcome scroll at Pusan | they presented to me this scroll, written on silk parchment
S P18 historical: General Whitcomb's praise of Latter-day Saint soldiers | what General Richard S. Whitcomb said to us down at Pusan, Korea
S P22 historical: Douglas K. Eager, Airman of the Month | for the month of August one of our boys there, a Brother Douglas K. Eager
S P23 historical: Clark Field chaplain's praise of the boys | I have never known any group of men in my military experience who have greater devotion to their country
S P24 historical: servicemen singing hymns in every district conference | they sang three songs over and over again without anybody suggesting it
S P15 historical: anxious father's request to see his boy | Will you see my boy over there, and take him the love from a lonesome dad?
S P55 historical: Hong Kong girl's request for the Church | Apostle Lee, tell President McKay to please send the Church back to China.
S P55 historical: Brother Cowley dedicating Hong Kong land | had dedicated that land to the opening of a mission, July 14, 1949
TERMS: ['latter-day saint servicemen', 'military chaplains', 'japanese mission', 'divine intervention', 'signs of divinity', 'language barrier', 'religious freedom', 'communism', 'hong kong', 'pusan', 'korea', 'far east', 'military service']
```

### 8452 [non-sermon new] final a1 | Hosanna Shout | Russell M. Nelson (President Nelson; President of the Church of Jesus Christ of Latter-day Saints) | 2020-04-05 | 7P 270w

```text
OFF preview: President Nelson leads participants in the sacred Hosanna Shout in commemoration of the First Vision of the Father and the Son.
OFF kicker: None
OFF topics: ['First Vision', 'Restoration'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=other rfs=False tp=[] 
KICKER P[2]: The Father and the Son are two glorified Beings, whom we worship and praise.
  src: the Father and the Son are two glorified Beings, whom we worship and praise.
PREVIEW P[2]: President Nelson explains that the Hosanna Shout honors the Father and the Son as two glorified Beings whom we worship and praise.
Q P4: How do I give the Hosanna Shout?
Q P4: What words are said during the Hosanna Shout?
Q P4: What if I don't have a white handkerchief for the Hosanna Shout?
Q P2: What is the Hosanna Shout and what does it mean?
Q P2: Why do we praise the Father and the Son as two glorified Beings?
Q P2: When and where was the Hosanna Shout first given?
TERMS: ['waving a white handkerchief', 'hosanna anthem', 'the spirit of god', 'hosanna to god and the lamb', 'kirtland temple dedication', 'triumphal entry', 'sacred grove', 'temple dedication', 'sacred observance', 'sacred tribute']
SKIPPED: {'stories': 'No story is told; the talk describes the shout and its meaning.'}
ADVISORIES: ["search term has 6 words (5 asked): 'hosanna to god and the lamb'"]
CT REASON: Leads and explains the Hosanna Shout, a ceremonial observance, with no developed gospel message.
```
