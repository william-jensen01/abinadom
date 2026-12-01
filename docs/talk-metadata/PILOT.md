# Talk metadata pilot, 50 talks (2026-11-30, prompt_version 0)

The §6 pilot. The 50 talks in
`/srv/projects/talk-metadata-measured/sample/pilot50.json` (seed `20261130`),
run through the real loop: T3 workflow `talk-meta` (v3) → one `talk-batch`
child → one Haiku 5.5 agent per talk, at effort `high`, `full-access`, in the
work-folder project → `raw/` → `validate` → `final/`. Spec:
[GENERATION_SPEC.md](GENERATION_SPEC.md) §6–8. Smoke test:
[SMOKE_TEST.md](SMOKE_TEST.md).

**Verdict:** the loop, the agents' behaviour and the output quality are close
to ready. The mechanical gates **fail as run**:
- 42 of 50 talks passed every check on the first try (48 needed).
- 2 talks still failed after their retry.
- 2 talks never got their retry, because of a `validate` crash that the
  workflow reported as "done".

Every first-try failure traces to a prompt gap, a code bug or a small Haiku
slip. None comes from a wrong check. The fixes are listed below, each with its
example. Nothing was invented, every non-sermon was classified correctly, and
Haiku's labels agree with the measured ones on 56 of 57.

## The run

| | |
|---|---|
| Key | `pilot-pv0-1` (never used before) |
| Parent run | `d5b70a22c0dce101446c574588516b96`, completed |
| Child run | `0d6c4b5b744bacd5df5dd11a03084f1d` (`talk-batch 119… (50 talks, attempt 1)`), outcome `done` |
| Started / ended | 12:29:31 / 12:46:40 MST (19:29–19:46 UTC), 17 minutes |
| Agent sessions | **56 Haiku sessions**: 50 first tries plus 6 retries (119, 1575, 4806, 6160, 525, 2301). No agent failed outright; no `usage_blocked`, no `quality_stop`, no parked talk. |
| Before | five-hour window 0.59, seven-day 0.58. Two Opus sessions were open (this one and the thread that started it), both mostly idle during the run. |
| After | five-hour 0.63 (last agent), seven-day 0.59 |
| Pre-checks | stable worktree at `fe6ad3c` = `origin/talk-metadata/build`; live `talk-meta.ts` identical to the repo copy; the no-agent path check `orch-pathcheck-1` had returned `{done:0,failed:0}` |

Nothing was changed while the run was live: not the workflow, prompt, script,
inputs or labels. No database was written and Weaviate wasn't touched.

### Where the 50 ended up

| State | Talks |
|---|---|
| `final/`, first try | 42 |
| `final/`, after retry | 4: 119, 1575 (topics), 4806, 2301 (kicker source) |
| `failed/`, retry used up | 2: 6160, 525 |
| `failed/`, retry still owed | 8293 (see "The save-9 crash") |
| `raw/`, never validated | 5266 (see "The save-9 crash") |

## The save-9 crash (two bugs, found by this run)

The last group (3650, 3725, 5266, 8037, 8293) ran normally. Its `save-9`
step then crashed:

```
File "scripts/talk_metadata.py", line 619, in check_result
    pv, pp = r["preview"], r["preview_paragraphs"]
KeyError: 'preview_paragraphs'
```

1. **`check_result` crashes on a half-returned field group.** 5266 returned
   `"preview": null` and left out `preview_paragraphs`. The presence check
   (line ~562) records "preview must be returned … missing
   ['preview_paragraphs']", but the §4.4 block still runs because `"preview"
   in r`, and it indexes the missing key. The §4.2 block has the same pattern
   (`r["kicker_source"]`, `r["kicker_paragraphs"]`). `validate` handles talks
   in order, so 3650 and 3725 were saved and 5266, 8037 and 8293 were left in
   `raw/` with their claims.
2. **The workflow treats a failed `save` as done.** `talk-batch` pushes
   `save-9: python validate failed…` into `reasons`, takes `verdicts = []`,
   and carries on. The child returned `outcome: "done", done: 43, failed: 2`,
   and the parent completed. Nothing asked a person, and the run's own
   counts leave out three talks. In a 100-talk batch this would silently
   strand 5 talks per crash. They wouldn't be lost (the next run validates
   `raw/` first), but nobody would know.

After the run ended I ran `validate 8037 8293` by hand, exactly what `save-9`
should have done (disk only, no agent):
- 8037 went to `final/`.
- 8293 went to `failed/` with attempt 1 ("preview_paragraphs must list 1–3
  paragraphs, got 4") and its retry still owed.

5266 stays in `raw/` as evidence; a copy of `check_result` with the two
lookups made safe gives exactly one error for it, the missing
`preview_paragraphs`. **The retries of 8293 and 5266 were not run** (no
Haiku reruns without William).

## §6 mechanical gates

| Gate | Target | Result | Pass? |
|---|---|---|---|
| Schema-valid on the first try | ≥ 48/50 | **T3's `returns` shape:** 56/56 sessions submitted once, and T3 never had to ask for a fix. **All of our checks:** 42/50. | shape: yes. Checks: **no** |
| No talk fails after its retry | 0 | 6160 and 525 failed again on their retry. 8293 and 5266 never got a retry. | **no** |
| Kicker source check after retry | 100% | 2 first-try failures (4806, 2301), both passed on retry. No other kicker failed. | yes |
| Story quote check after retry | 100% | 0 failures in all 56 answers | yes |
| Topics all on the list | 100% | 3 of 14 first-try topic answers failed (119, 1575, 525), all on capitalization; all passed on retry. Every saved answer is on the list. | yes, after retry |
| Largest request < 100k | record | **88,109 tokens, 1267** (6,859 words, the longest GC talk). Next: 1815 79,492; 288 79,071. Median 66,829. | yes, 12k to spare |
| Usage per talk | record | see below | recorded |
| Time per talk, wake delay | record | see below | recorded |

### Usage

| Measure | Value |
|---|---|
| Five-hour window | 0.59 → 0.63 for 56 sessions, with two idle Opus sessions open: **≤ 0.07% of the window per session, about 0.08% per talk** (1.12 sessions per talk) |
| Seven-day window | 0.58 → 0.59. The meter moves in whole points. Today's logs show about 5 five-hour points per seven-day point (26:5, 23:5, 67:13 over three windows), so the pilot was about **0.8% of the week**, about **0.016% of the week per talk** |
| API-equivalent cost | $0.83 for 56 sessions (not billed; Pro) |
| Output tokens per session | median 10,355, max 19,541 |
| Requests per session | 4 (54 sessions) or 3 (2 sessions) |

**For the full run** (5,911 talks, about 6,600 sessions at this retry rate):
- About **470 five-hour points**, i.e. 4–5 full windows.
- About **80–95% of a whole week's allowance.**

The five-hour window isn't what limits the run. At 5 agents at a time it
fills at about 4 points per 17 minutes, so roughly 70% per window. The weekly
window is the real limit. The smoke test's estimate (≤ 0.3% of the five-hour
window per talk) was 4× too high.

### Time

| Measure | Value |
|---|---|
| Agent time (session `duration_ms`) | median 47 s, p90 71 s, max 87 s (1815) |
| Wall time per group of 5 (slowest agent) | 36–92 s |
| Groups | 10 first-try groups + 5 retry rounds = 15, in 17 minutes for 50 talks (about 20 s of wall time per talk) |
| **Child's wake delay** (one group's last agent ending → the next group's agents starting, with `save`, `log`, `claim` and the hash steps between) | **3.0–3.4 s**, flat across the 15 groups. Far below the ~7.5 s the scale probe predicted at this history size. |
| Projection | 5,911 talks ≈ 1,180 groups × ~65 s, plus retry rounds (a third of groups) ≈ **26–28 hours of wall time** with no usage waits. Usage, not time, sets the pace (above). |

## Label check (`score-labels --ids <the 50>`)

| | Final answers | All attempts |
|---|---|---|
| Preview kind | 36 agree, 1 disagree | 39 agree, 1 disagree |
| Kicker kind | 19 agree, 0 disagree | 21 agree, 0 disagree |

`score-labels` reads `final/` and `failed/`. 5266 is still in `raw/`; its
labels (preview `missing`, kicker `editorial_note`) agree with the measured
ones, so the kicker count is 20/20 with it. No input has changed since it was
measured.

Final-answer confusion: preview opening_lines 12/12, editorial_note 8/8,
pull_quote 8/8, summary 8 of 9 (one summary was labelled editorial_note);
kicker quote 16/16, editorial_note 3/3 (+5266).

**The one disagreement, read against the text:**

| Talk | Official preview | Measured | Haiku | Who's right |
|---|---|---|---|---|
| 8293 (2018, Solemn Assembly) | "In a solemn assembly, President Eyring presents the names of the First Presidency and Quorum of the Twelve Apostles for sustaining votes." | `summary` | `editorial_note` | **Measured.** It's a third-person description of what the speaker does, in exactly the form §4.4 asks us to generate for a non-sermon ("President Tanner presents the names…"). Haiku then generated a near-copy of it. **Prompt gap:** the editorial_note row says "a line not found in the talk that describes the occasion", and a non-sermon's summary does describe the occasion. |

**The "delivers a message titled" previews:** the sample has 5 (5001, 5322,
5395, 5552, 5628), as §6 says; no other input in the work folder has one. Haiku labelled all 5 `editorial_note`, matching the measurement and
William's decision, and generated a preview for each. All 5 previews are good.

**The non-sermon group's labels:** all agree.
- 2301 and 3650/3725: "Address delivered…" and "(Read by…)" are
  editorial_note for both preview and kicker.
- 5266: "Sisters from five different continents give us glimpses…" is an
  editorial_note kicker.
- 2838 and 3130: the preview is P1, so `opening_lines`.
- 8037: `summary`/`quote`.

**Does Haiku keep the labelling job?** On this sample the measurement is
right on all 57 official values and Haiku on 56. Under §6's rule ("at least
as accurate as the measurement") Haiku doesn't meet it, by one label, and the
fix is one prompt line. That's William's call (below).

## Failures, every one

| Talk | Try | Reason | Cause | Kind |
|---|---|---|---|---|
| 119 | 1 | topics not on the list: 'Death', 'Hope' | The list has 'death', 'hope'. 270 of the 335 names are lowercase common nouns; only proper names are capitalized. | **Prompt gap.** The prompt says "copy each one exactly, with its capitalization", but never says most names are lowercase. The check is right: names are keys into `conference_topic`. |
| 1575 | 1 | 'Repentance', 'Righteousness', 'Morality' | same | prompt gap |
| 525 | 1 | 'Death', 'Prayer' | same | prompt gap |
| 4806 | 1 | kicker_source is not an exact copy of text in P37 | Haiku trimmed the sentence after "your eternal worth" (an allowed kicker edit) and ended the *source* with "." where the talk has ",". The retry dropped the period and passed. | **Prompt gap**, about where trimming happens: the kicker may change punctuation, the source may not. |
| 2301 | 1 | kicker_source not exact in P47 | Same: "…whether salvation or destruction." (the talk has ","). The retry picked another sentence and passed. | prompt gap |
| 6160 | 1 | search term over 5 words: 'hearing the voice of the lord' | 6 words | **Haiku slip.** The rule is clear ("none over 5 words (count them)"). |
| 6160 | 2 | preview must be returned; missing ['preview', 'preview_paragraphs'] | The retry fixed the term and dropped the whole preview, which try 1 had (the official preview is a `pull_quote`). | **Retry-brief gap.** The retry brief lists only the errors, so the agent redoes the talk from scratch. Here it repeated the smoke test's run-1 mistake ("generate isn't the whole list"). |
| 525 | 2 | search term over 5 words: 'blessed are they which do mourn' | The retry fixed the topics and added a new 6-word term (a scripture phrase) | Haiku slip, plus the same retry-brief gap: a retry can break a field that passed |
| 8293 | 1 | preview_paragraphs must list 1–3, got 4 | [8, 10, 12, 14], the four vote paragraphs | Haiku slip. Also the wrong label above (prompt gap). |
| 5266 | 1 | (crashed validate) missing preview_paragraphs | `speaker_title` is null, and the 326-word piece shows no title ("By Doris Sertel, from Germany"). Haiku skipped the preview with a reason, which §4 rule 4 allows, but returned `preview: null` without `preview_paragraphs: []`. | **Prompt gap** (no rule for a null title with none in the talk), plus **code bug** (the crash) |
| — | — | `save-9` failed, child "done" | above | **workflow bug** |

`agent_failures/` doesn't exist: no agent failed outright, so nothing is
parked. **No check was wrong**, so none needs loosening. Two checks could
legitimately be made exact-but-tolerant (proposals 2 and 3 below); that's for
William to choose.

## Reading the outputs (against §4)

I read all 50 answers and checked the doubtful ones against the talk text.
Verdicts: G good, A acceptable, W wrong, — not generated. "kinds" means a
story's `kind`.

| Talk | Group | labels | type | kicker | topics | preview | questions | stories | terms | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| 119 | pre1971 | G | G | G | A | G | G | A | G | Kicker names "So His" as "Christ's", correct by P25–26. 'faith' is generic. Story P29 is Paul's words quoted from Acts, not a retold story. |
| 687 | pre1971 | G | G | A | A | G | A | A | G | Null title: Haiku wrote "President McKay", right for 1954. The kicker (honesty and prayer) is one of five virtues, not the thesis. The P11 "story" is a mention of letters. |
| 1267 | pre1971 | G | G | A | G | G | G | G | A | Kicker is the speaker's application of the voice in the Fletcher story (P4): his opening frame, not the correlation message. Two near-duplicate terms ('courses of study', 'study courses for priesthood'). Largest request (88k). |
| 2675 | 1970s–80s | G | A | A | — | A | G | A | G | `garbled` flag not borne out. The preview lists three counsels (gardens, Sabbath shopping, morality): fair for a many-topic opening address. Story kinds wrong for P6 (`personal`) and P9 (`family`): both are letters from members. |
| 4791 | 1970s–80s | G | G | A | — | G | A | G | A | The kicker is a verbless fragment ("The service that counts—the service…"); "This is" was dropped. 8 questions, two on P13. 'the service that counts' repeats the title. |
| 4802 | 1970s–80s | G | G | A | — | A | G | G | A | The kicker is a stock testimony line (any talk). The preview is a list of three. 'abortion decision' and 'right to life' come from one story (P3), but it's there. |
| 5001 | 1990s | G | G | G | — | G | G | G | G | "delivers a message titled" → editorial_note. The preview carries P7's "suffering is not the direct result of sin" correctly. |
| 5322 | 1990s | G | G | G | — | G | G | G | G | Same. The kicker trims the end clause, allowed. |
| 6068 | 1990s | G | G | — | — | A | G | G | G | The pull-quote preview gets a generated one; it joins two ideas. |
| 7754 | 2010+ | G | G | — | — | G | G | G | A | A few generic terms ('selfishness', 'charity'). |
| 8128 | 2010+ | G | G | — | — | — | G | G | A | Summary/quote, so no preview or kicker: right. 'prayer' is generic. The input ends with "end #primary" / "end #secondary" (below). |
| 8536 | 2010+ | G | G | — | — | — | G | A | A | 13 terms, some abstract ('spirituality alone versus community'). |
| 3130 | non-sermon | G | G | G (null) | G | G | G ([]) | G ([]) | G | Sustaining plus the 1978 priesthood revelation. The preview names both. |
| 3650 | non-sermon | G | G | A | — | G | G | G ([]) | G | read_for_speaker with `read_for_speaker: true`. The kicker turns "Let us keep…" into an imperative but keeps "our lives". |
| 2301 | non-sermon | G | G | A | — | G | G | A | G | Editorial note on both; sermon. The retry's kicker is fine. Story P23 is a real account labelled `analogy`. |

**What I looked for in particular:**

- **Invented stories: none.** Every story is in its paragraph (the quote
  check proves the text). The weak ones are mentions rather than stories:
  2391 Cortez (one sentence), 8393 a baby in a photo, 288 P14 a students'
  thank-you letter, 687 P11 letters received.
- **Story `kind`:** the most common slip. Members' letters and quoted
  accounts are labelled `personal` or `family` (2675 P6 and P9), and a real
  account `analogy` (2301 P23). It's harmless for search; it shows if the
  kinds are ever displayed.
- **Non-sermons misclassified: none.**
  - 3130 and 8293 are `sustaining`; 1231 and 2838 `report`; 3650 and 3725
    `read_for_speaker` with the flag; 8037 `brief_remarks`; 2301 and 5266
    are sermons with editorial notes.
  - The one judgement call is **525**, LeGrand Richards' "Invocation" at
    President George Albert Smith's funeral (April 1951). Haiku says `other`
    ("Opening prayer (invocation) at a funeral service"), while the heuristic
    counts it as `brief_remarks`. A prayer isn't any of the §4.1 rows, so
    `other` is defensible.
  - But Haiku also made a **kicker from the prayer** ("We ask that these
    services this day may prove a comfort to all who mourn") plus topics and
    search terms. §4.1 says to leave the kicker empty for a non-sermon
    unless it genuinely applies, so I count that kicker **W**.
- **Preview title/surname errors: none.** All 46 saved previews pass the
  check. 687's null title was handled right. 5266's null title with none in
  the text is the prompt gap above.
- **Topics that are passing mentions:** none clear-cut.
  - 119 'faith' and 189 'faith'/'blessings' are broad.
  - 288 'Brigham Young' is quoted throughout as the pioneers' voice (fine).
  - 687 'Articles of Faith' (the 13th is quoted in P16) is borderline.
  - Run 2 of the smoke test's Word-of-Wisdom kind of error didn't recur.
- **Kickers that change the claim:**
  - 620 drops "They knew that", which turns the pioneers' belief ("a great
    work … could only be achieved by the power of some ideal") into the
    speaker's own claim (A).
  - 4791 is a fragment (A).
  - 525 is from a prayer (W).
  - Every pronoun naming I checked is right: 119 "His" → Christ, 1815 "him
    who stands at the head" → Jesus Christ (P22–24), 4725 "Him" → Heavenly
    Father, 5266 "his" → Jesus Christ (P2).
- **`text_problems`:** 1231 `truncated` is plausible (it hands over to the
  other committee members). 8037 `garbled` is right: its input has junk
  paragraphs (below). 2675 `garbled` isn't borne out.

### Found in the inputs: "end #primary" paragraphs

5 of the 53 prepared inputs end with two junk paragraphs, `end #primary` and
`end #secondary`: 8037, 8100, 8128, 8130, 8132 (2014–2015). It's markup that
the extractors kept. Haiku ignored it except in 8037, where it flagged
`garbled`. `prepare` should drop it; whether the db, and therefore Weaviate,
carries the same paragraphs needs checking through
`db_schema_extractor.py`.

## William's 15-talk review

Three per group. They're chosen to cover the risks, not the best answers:
- the longest talk
- a null title
- a many-topic talk
- the "message titled" line
- pull-quote and summary 2010+ talks
- a sustaining, a read-for-speaker, and the invocation call

Each talk's full answer is in the appendix. The same records are in
`/srv/projects/talk-metadata-work/final/<id>.json` (525:
`failed/525.json`, attempt 2, with attempt 1 in `provenance.earlier_attempts`).

Score each field **G** (good), **A** (acceptable) or **W** (wrong). "—" means
the field wasn't generated.

| # | Talk | Group | What to look at | labels | type | kicker | topics | preview | questions | stories | terms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 119 | pre1971 | 7 "stories", 5 scriptural | | | | | | | | |
| 2 | 687 | pre1971 | "Untitled", null title → "President McKay" | | | | | | | | |
| 3 | 1267 | pre1971 | longest talk; kicker from the opening story | | | | | | | | |
| 4 | 2675 | 1970s–80s | many-topic opening address; story kinds | | | | — | | | | |
| 5 | 4791 | 1970s–80s | fragment kicker | | | | — | | | | |
| 6 | 4802 | 1970s–80s | stock-testimony kicker; list preview | | | | — | | | | |
| 7 | 5001 | 1990s | "delivers a message titled" | | | | — | | | | |
| 8 | 5322 | 1990s | "delivers a message titled" | | | | — | | | | |
| 9 | 6068 | 1990s | pull-quote preview, generated one alongside | | | — | — | | | | |
| 10 | 7754 | 2010+ | pull-quote preview | | | — | — | | | | |
| 11 | 8128 | 2010+ | summary: questions, stories and terms only | | | — | — | — | | | |
| 12 | 8536 | 2010+ | summary: questions, stories and terms only | | | — | — | — | | | |
| 13 | 3130 | non-sermon | sustaining + the 1978 revelation | | | | | | | | |
| 14 | 3650 | non-sermon | read for the speaker | | | | — | | | | |
| 15 | 525 | non-sermon | invocation: `other` or `brief_remarks`? kicker from a prayer? | | | | | | | | |

§6's human-review gates: below 10% wrong on preview and topics, zero invented
stories, every non-sermon right. My own reading of these 15 has no W on
preview or topics, no invented story, and no misclassified non-sermon. 525's
kicker is my one W.

## Topics control (§6): not covered

The pilot generated topics only where they were missing: the 10 pre-1971
talks plus 525, 1231, 3130 and 5266. None of the 2010+ talks had topics in
`generate`, so the control (generate topics for 20 2010+ talks that have them,
then compare: ≥ 60% of generated in the official list, ≥ half of the official
recovered) has **no data**.

What it needs:
- **A control input that withholds the answer.** `prepare` puts the official
  topics in `official.topics`, and Haiku would copy them. A control input has
  to leave them out and put `topics` and `topic_list` in `generate`.
- **Its own folder,** like `testwork`, so the control answers never land in
  the real `final/` next to official data.
- **A `score-topics` that compares the two numbers above.**
- **Cost:** 20 Haiku talks, about 22 sessions at this retry rate: about 1.5%
  of a five-hour window, about 0.3% of the week, and about 7 minutes. Not
  run.

## §7 unknowns

**5. No files changed, and each agent read only its own input: confirmed.**
- **Hashes:** `talk_metadata.py hash` over the work folder was identical
  before and after all 15 groups (`runs/0d6c4b5b….json`, `hashes[].same`).
- **Tool calls:** across all 56 sessions in the provider logs
  (`~/.t3/userdata/logs/provider/events.workflow-*.log`), every session made
  exactly one `Read`, of `/srv/projects/talk-metadata-work/inputs/<its own
  id>.json` (56/56 match). 54 then made one `ToolSearch` and 2 went straight
  to the submit, and each made one `t3_submit_output`. Nothing else: no
  Bash, Glob, Grep, Write or Edit, and no web.
- **The measured folder:** no log mentions `talk-metadata-measured`.
- **Outside the work folder:** Claude Code's session transcripts in
  `~/.claude/projects/-srv-projects-talk-metadata-work/` are now 40 MB
  (66 sessions, about 0.6 MB each, as in the smoke test), so expect about
  4 GB over the full run.

**6. Hidden agent threads:** no trouble at 56 threads (66 in the project).
- `t3 workflow list` and `show` (text) stayed quick.
- `show --json` was 281 KB for the child and 30 KB for the parent.
- The T3 server went from 730 to 759 MB RSS.
- As in the smoke test, a few `raw-<id>` steps show "(2 tries)" or
  "(3 tries)" (`raw-2838-a1`). They write the same bytes; harmless.

## Recommended changes for prompt_version 1 (or a rerun)

Prompt changes (all agents start the same way, so each is one line or two):

1. **Topic case.** Under "topics": "Most names are lowercase ('faith',
   'repentance', 'death'); only proper names are capitalized ('Jesus Christ',
   'Book of Mormon'). Copy the case exactly as listed." 119 'Death'/'Hope',
   1575 'Repentance'/'Righteousness'/'Morality', 525 'Death'/'Prayer'. 3 of
   14 first-try topic answers; at that rate, about 390 of the 1,842 talks
   that need topics (§1) would spend a retry.
2. **Trimmed kicker sources.** Under "kicker_source": "If you trim the end of
   a sentence, end `kicker_source` at the last word you copied, with no added
   punctuation; the kicker can add the period." Examples: 4806 "…your eternal
   worth." and 2301 "…salvation or destruction."; in both the talk has a comma
   there.
3. **Non-sermon summaries.** In the label table: "A third-person line that
   says what the speaker does ('President Eyring presents the names… for
   sustaining votes') is a `summary`, even for a non-sermon." Example: 8293.
4. **Null title with none in the talk.** Spell out what happens when
   `speaker_title` is null. 687 was right without this; 5266 didn't know.
   Either:
   - "use Sister or Brother as the talk shows (a Relief Society piece is
     Sister)", or
   - "skip it: `preview: null, preview_paragraphs: []` and a reason".

   Either way, show the empty pair (`[]`) explicitly.
5. **Prayers.** Under content_type: an invocation or benediction is `other`
   (or `brief_remarks`; William's choice). Under kicker: "Never from a
   prayer." Example: 525's kicker.
6. **Small reminders** where Haiku slipped despite the rule:
   - "A search term of 6 or more words is a sentence, not a term" (6160 'hearing
     the voice of the lord', 525 'blessed are they which do mourn').
   - "preview_paragraphs: at most 3" in the result shape (8293 gave 4).

Workflow and code (not prompt changes, so the prompt version doesn't change for these):

7. **Retry brief.** Include the previous answer and say "keep every field
   that passed; change only what these errors name". 6160's retry dropped a
   preview it had on try 1. 525's retry broke a search term that had passed.
   The added cost is about 2k tokens per retry.
8. **`check_result` must never crash.** Use `r.get` for the second key of
   each group, and in `validate_one` turn any exception into a `failed/`
   verdict ("check crashed: …"), so the talk still gets its retry. Add a test
   with 5266's raw answer.
9. **A failed `save` must not end "done".** In `talk-batch`, a failed
   `save-<n>` should end the child with `quality_stop` (or a new outcome the
   parent asks about), and the parent should ask. Raise both versions to 4.
   Test it with a fake agent whose answer crashes `validate`.
10. **`prepare`: drop the `end #primary` / `end #secondary` paragraphs**
    (8037, 8100, 8128, 8130, 8132), and check the db for the same.

Checks (William's choice; neither one is a loosening):

- **Topics:** map a case-only mismatch to the list's own spelling before
  checking. It's safe because no two of the 335 names differ only by case.
  The stored value is then exactly the list's name. This would have saved
  all 3 topic retries.
- **Kicker source:** ignore one trailing `.`, `,`, `;` or `:` at the end of
  `kicker_source` when matching. The words still have to be an exact copy.
  This would have saved both kicker retries.

If both are taken, prompt changes 1 and 2 become belt-and-braces.

## Before prompt_version 1 is frozen: William decides

1. **Labels:** keep Haiku labelling with change 3 (56/57 here, and the miss
   is a prompt gap), or have the driver assign them from `labels.json`
   (57/57 here, 30/30 in the hand check, already computed for all 4,086
   talks).
2. **525:** is an invocation `other` or `brief_remarks`, and should a prayer
   ever get a kicker, questions or topics?
3. **The two tolerant checks above:** yes or no.
4. **Score the 15 talks above.**
5. **Re-pilot under v1.** I recommend rerunning all 50 under prompt v1 with
   the fixes, plus the 20-talk topics control. About 75 sessions, ~5% of a
   five-hour window, ~1% of the week, ~25 minutes. Then the gates are
   measured on the prompt that will run. The cheaper option is the 8
   first-try failures plus the control (~30 sessions), but that doesn't
   re-test the 42 that passed.
6. **The talks left over:** 8293 (retry owed) and 5266 (in `raw/`) would
   need a Haiku retry under v0. A v1 rerun supersedes them, since
   `prompt_version` changes.
7. **Pacing the full run against the weekly window:** about 80–95% of one
   week's Pro allowance. For example, run it across two weeks, or cap it per
   day, rather than letting `usage_blocked` waits pace it alone, so the
   week isn't used up for everything else.
8. **Batch size 100:** the wake delay (3 s) gives no reason to change it.

## Decided after the pilot (2026-12-01, William)

William's answers to the list above. Prompt_version 1 and its re-pilot are
built from these; the evidence above stays as it was.

1. **Haiku keeps labelling**, with the non-sermon summary line (change 3).
   Supersedes decision 1's alternative of driver-assigned labels.
2. **Prayers get their own `content_type`, `prayer`** (invocations,
   benedictions, dedicatory prayers; 525). **Content type is a label only and
   never switches a field off:** every field is judged on what the text holds,
   generated if the talk supports it, else null/[] with a reason. A kicker
   still needs a principle, promise, invitation or testimony in the speaker's
   words, and a plain petition isn't one. Supersedes change 5 ("`other` or
   `brief_remarks`", "never from a prayer") and the §4.1 rule that leaves
   kicker, questions and stories empty for non-sermons.
3. **Both tolerant checks: yes, and more.** Validate fixes what it safely can
   instead of failing the talk:
   - topics matched ignoring case, stored in the list's spelling
   - trailing `.,;:!?` ignored at the end of `kicker_source` (the words stay exact)
   - search terms lowercased; duplicate terms, questions and story labels
     dropped; a missing "?" added
   - a skipped field with a reason is accepted; `preview: null` without
     `preview_paragraphs` counts as `[]`, and the same for the kicker group (5266)
   - with a null title and none in the talk, a preview may start with the
     speaker's full name (supersedes change 4's two options)

   **Ranges become advisories** recorded in `final/`, each with a wide outer
   limit that still fails (kicker 8–40 words, preview ≤ 50, preview_paragraphs
   1–5, questions ≤ 10, terms 3–18 of ≤ 8 words, topics ≤ 8). Supersedes
   change 6's reminders as the fix for 6160, 525 and 8293. The hard checks
   (exact quotes and kicker source, overlap, topics on the list, paragraph
   numbers, labels, preview title and surname, no speaker name or year in
   terms) stay.
4. **The 15-talk scores:** not given; the same 15 ids are re-read under v1.
5. **Re-pilot under v1: all 50 plus the 20-talk topics control** (the
   recommended option), with the topics hidden in the control inputs and their
   answers kept out of the real `final/`.
6. **8293 and 5266:** no v0 retry; the v1 re-pilot supersedes them.
7. **New field `title`**, generated only for the 188 talks titled exactly
   "Untitled" (ids 4–1474, 1942–1969; 687 in the pilot), stored beside the
   official title and never replacing it.
8. **Code fixes 7–10 as proposed:** the retry brief carries the previous
   answer, `check_result` never crashes, a failed `save` asks a person
   (workflow version 4), and `prepare` drops the `end #primary` /
   `end #secondary` paragraphs.
9. **Pacing the full run and batch size:** not decided yet; after the
   re-pilot.

## Appendix: the 15 review talks' answers

Format: the header gives the group, where the record is, the title, speaker
(title, surname; calling), date, paragraphs and words. `OFF` lines are the
Church's own fields and `generate`. Then the labels, the generated fields with
their paragraph numbers, the questions (with their evidence paragraph), the
stories (paragraph, kind, label | quote) and the search terms.

### 119 [pre1971] final | “He Is Risen from the Dead” | Albert E. Bowen (Elder Bowen; Of the Council of the Twelve Apostles) | 1944-04-09 | 50P 2576w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[26]: Christ's death and burial and resurrection from the dead bears fruit in the raising of all who die.
  src: So His death and burial and resurrection from the dead bears fruit in the raising of all who die.
TOPICS: ['Resurrection', 'Jesus Christ', 'death', 'hope', 'faith']
PREVIEW P[38, 48, 50]: Elder Bowen teaches that the resurrection of Jesus Christ is the foundation of faith and hope, assuring grieving mothers that their children will be raised to live again.
Q P21: How can I find hope when a loved one has died?
Q P26: What does the resurrection of Jesus Christ mean for everyone who dies?
Q P38: Why is the resurrection of Jesus Christ so central to Christian belief?
Q P22: How do I keep my faith when I face the death of someone I love?
Q P46: How can the resurrection be reconciled with natural law?
Q P33: What evidence is there that Jesus Christ rose from the dead?
S P2 analogy: a mother receiving the war message | some mother knows the dull heavy thud of a heartbreak signaling blasted hopes for her boy
S P3 scriptural: the angel's visit to Mary at Nazareth | the angel of God came to that mother at Nazareth and said
S P13 scriptural: the Nazareth crowd drives Jesus out | his own townspeople drove him out and through the city to the edge of the escapement
S P19 scriptural: the women at the empty tomb | an angel who was seated upon the stone which had been rolled back from the door of the tomb
S P29 scriptural: Paul's light from heaven on the road | At midday, O king, I saw in the way a light from heaven
S P40 historical: Mr. Moody and the young preacher | the great evangelist, Mr. Moody, was asked by a young minister
S P49 scriptural: the widow's son at Nain | They were met by a funeral procession taking to his burial the only son of a widow
TERMS: ['empty tomb', 'grieving mother', 'losing a son in war', 'vicarious sacrifice', 'atonement', 'natural law and resurrection', 'paul before agrippa', 'resurrection of the dead', 'mary mother of jesus', 'wartime loss']
```

### 687 [pre1971] final | Untitled | David O. McKay (None McKay; None) | 1954-04-03 | 19P 878w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[8]: If you have dealt honestly, the Lord will hear and answer your true feelings.
  src: if you have dealt honestly, the Lord will hear and answer your true feelings.
TOPICS: ['faith', 'Articles of Faith', 'honesty', 'loyalty']
PREVIEW P[6, 13]: President McKay teaches priesthood holders that faith, honesty, loyalty, chastity, and a willingness to serve should be associated with their sacred vow to do better.
Q P8: How does being dishonest during the day affect my nightly prayers?
Q P9: How can I be loyal to my wife, my family, and my friends?
Q P10: What happens to the Spirit of God when a man helps break up another man's family?
Q P6: What five virtues should a priesthood holder develop?
Q P16: What does the Thirteenth Article of Faith say about being honest and chaste?
S P11 personal: broken-hearted wives' letters this week | five or six letters that have come just this week from broken-hearted wives of some men
TERMS: ['marital fidelity', 'chastity', 'moral purity', 'breaking up a marriage', 'honest dealings', 'answered prayers', 'willingness to serve', 'priesthood brotherhood', 'covenant loyalty', 'thirteenth article of faith', 'five virtues']
```

### 1267 [pre1971] final | The Correlation Program | Harold B. Lee (Elder Lee; Of the Council of the Twelve Apostles) | 1963-04-06 | 79P 6859w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[4]: Ours is the responsibility to "stick with the old ship" if we want to be brought safely back home.
  src: ours is the responsibility to "stick with the old ship" if we want to be brought safely back home.
TOPICS: ['Church organization', 'home teaching', 'priesthood authority', 'accountability', 'Quorum of the Twelve Apostles']
PREVIEW P[13, 73]: Elder Lee teaches that every priesthood holder is accountable for his stewardship and that the Correlation Program centers Church work on the home and the priesthood.
Q P71: How should I go about home teaching the families I am assigned?
Q P58: What is the purpose of home teaching in the Church?
Q P14: How accountable am I to God for the way I use the priesthood?
Q P20: What should I do when I disagree with a decision from my Church leaders?
Q P60: Who decides which families a home teacher will visit?
Q P30: Why did the Church set up a plan to coordinate its courses of study?
Q P50: Why are the Twelve Apostles called the general priesthood board?
S P2 historical: Dr. Fletcher's father's canceled mission | some disease which left him with total deafness
S P4 historical: Dr. Fletcher's father hears a voice | heard distinctly a voice behind him, which said to him
S P17 historical: Brigham Young rebukes secret plotters | He rebuked them, after he had heard the purpose of their meeting.
S P18 historical: President Clark's worry as counselor | He said that when President Grant called him to be a Counselor in the First Presidency, he was worried.
S P42 historical: Wendell Ashton leaves his wife's bedside | It was word from his home that his lovely wife had just passed away.
S P43 historical: J. Golden Kimball on Office Building workers | He was asked on one occasion how many people worked in the Church Office Building
S P77 historical: Cecil Rhodes's dying words | Sir Cecil John Rhodes, who said in his last and dying words
TERMS: ['stick with the old ship', 'stewardship', 'home teacher duties', 'ward council', 'stake conferences', 'auxiliary organizations', 'general priesthood board', 'priesthood decentralization', 'bishop assignments', 'courses of study', 'study courses for priesthood']
```

### 2675 [opening_lines] final | The Time to Labor Is Now | Spencer W. Kimball (President Kimball; President of the Church) | 1975-10-03 | 63P 2926w

```text
OFF preview: We welcome you to this general conference, whether in the building or on the air. We convey to you our best wishes and our affection.
OFF kicker: None
OFF topics: ['abortion', 'family', 'loyalty', 'missionary work', 'morality', 'work'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=['garbled'] 
KICKER P[56]: There should be total chastity of men and women before marriage and total fidelity in marriage.
  src: there should be total chastity of men and women before marriage and total fidelity in marriage.
PREVIEW P[15, 35, 56]: President Kimball teaches that members should act now on the Lord's counsel, planting gardens, keeping the Sabbath free of purchases, and living moral standards.
Q P15: How can my family grow a garden to lower our food costs?
Q P35: Why should I avoid buying things on the Sabbath day?
Q P39: How can a husband and wife keep their marriage from ending in divorce?
Q P47: What is the Church's position on abortion?
Q P56: What does the Church teach about sexual morality before and within marriage?
Q P50: How can parents protect their children from violent and sexual television programs?
Q P37: How can local members serve as missionaries in their own communities?
S P6 personal: President's farewell at the last session | President Kimball said goodbye to the people. He waved his hand, and the congregation sang
S P9 family: sister walking with Sister Kimball | I walked with Sister Kimball. I told her I could hardly believe I was walking with her.
S P10 historical: member weeping as the President entered | I cried when the President first entered the hall and the congregation started to sing
S P11 historical: stranded travelers with a flat tire | We were still having our journey when our back tire got flat, so we had to stop.
S P12 historical: 1,200 young people singing Carry On | To see 1,200 young people all in costume, singing the song
S P16 historical: Japanese brother's potato garden | Now I have planted a garden here in Japan, and my potatoes are doing well.
S P25 historical: little girl helping daddy plant | I am helping my daddy plant a garden, and my little brother is cleaning the yard.
S P27 historical: rural family tears down the barn | Following your advice, we appraised our lot and became ashamed of it.
S P29 historical: administrator in Africa and fallen cedars | When an administrator in Africa rode out to inspect land that had been devastated in a storm
S P51 historical: Vietnamese refugees building new lives | We have several hundred Vietnamese brothers and sisters who are building a new life among us.
TERMS: ['home gardening', 'sabbath day shopping', 'keeping the sabbath', 'divorce rate', 'marriage budget', 'chastity before marriage', 'fidelity in marriage', 'pornography', 'local missionaries', 'area conferences', 'vietnamese refugees', 'customs duties honesty']
```

### 4791 [opening_lines] final | The Service That Counts | Thomas S. Monson (President Monson; Second Counselor in the First Presidency) | 1989-09-30 | 74P 2872w

```text
OFF preview: While driving to the office one morning, I passed a dry-cleaning establishment which had a sign by the side of the front door. It read, “It’s the Service That Counts.” I suppose in a highly competitive field such as the dry-cleaning business and many others, the differentiating factor which distinguishes one store from another is, in actual fact, service.
OFF kicker: None
OFF topics: ['charity', 'missionary work', 'self-esteem', 'service'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[7]: The service that counts—the service to which all of us have been called, the service of the Lord Jesus Christ.
  src: This is the service that counts, brethren—the service to which all of us have been called, the service of the Lord Jesus Christ.
PREVIEW P[2, 6, 7]: President Monson teaches that the service that counts is the service of the Lord, and that serving our fellow beings is serving God.
Q P7: How can I tell which kinds of service really count in the Lord's eyes?
Q P48: How can I keep serving when my callings have ended and I feel forgotten?
Q P41: What should I do when my service seems to go unnoticed by others?
Q P13: How can I be a good example to young priesthood holders I lead?
Q P13: How can I help less active members come back to Church service?
Q P22: What is the worth of a human soul to God?
Q P6: Why is serving my fellow beings the same as serving God?
Q P73: What does Jesus mean when He says that serving the least of these is serving Him?
S P1 personal: the dry-cleaning sign by the door | I passed a dry-cleaning establishment which had a sign by the side of the front door.
S P21 personal: Brother Child asks the worth of a soul | Who can tell me the worth of a human soul?
S P28 historical: youth host widows at a ward dinner | In early November all the widows and older people received an invitation to come to a lovely dinner.
S P35 historical: Joseph Millett gives flour to Brother Hall | One of my children came in, said that Brother Newton Hall’s folks were out of bread.
S P43 historical: the street photograph in Japan | a commercial street photographer stopped one of the brothers, having taken a picture of him holding a small child.
S P49 personal: Clifton Rooker and the Modesto stake division | Many years ago I was assigned to divide the Modesto California Stake.
TERMS: ['the service that counts', 'worth of souls', 'serving the least of these', 'ministering to widows', 'being remembered by the lord', 'service without recognition', 'reaching less active members', 'youth as examples', 'missionary sacrifice and support', 'released church leaders', 'helping lonely members', 'faithful retired members', 'serving fellow beings']
```

### 4802 [opening_lines] final | Keep the Faith | F. Arthur Kay (Elder Kay; Released Member of the Second Quorum of the Seventy) | 1989-10-01 | 12P 820w

```text
OFF preview: My beloved brothers and sisters, this is indeed a challenge and an opportunity, a privilege that I had not anticipated and yet one of those great opportunities to do that which I have been called to do for the past five years—and that is to bear witness of our Lord and Savior, Jesus Christ.
OFF kicker: None
OFF topics: ['blessings', 'faith', 'testimony'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[12]: Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
  src: I bear you my witness that Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
PREVIEW P[2, 11]: Elder Kay teaches that God hears and answers prayer, that priesthood blessings bring great results, and that faithful example strengthens family faith.
Q P2: How does God answer prayer in my life?
Q P3: What can a priesthood blessing do for someone facing a hard medical diagnosis?
Q P5: What should I do when I feel that God has forgotten me?
Q P11: How can I be a faithful example to my family?
Q P8: What does it mean to believe on the words of others, such as parents?
S P3 family: the unborn child with Down syndrome | I have in mind today a blessing given to someone precious and close to me
S P5 historical: Sharon with cystic fibrosis in Brisbane | She was downcast and desperate, feeling that God had forgotten her and that there was no chance for her.
S P7 personal: testimony as a little boy | my testimony came when I was a little boy at the feet of my parents
S P10 family: grandchildren answering Keep the faith | I have greeted most of my grandchildren, and I have shaken their hands
TERMS: ['priesthood blessing', 'answered prayer', 'down syndrome', 'abortion decision', 'right to life', 'cystic fibrosis', 'medical advances', 'feeling forgotten', 'grandfather example', "parents' testimony", 'restoration story', 'first vision']
```

### 5001 [1990s] final | The Moving of the Water | Boyd K. Packer (Elder Packer; Of the Quorum of the Twelve Apostles) | 1991-04-06 | 41P 2055w

```text
OFF preview: Elder Boyd K. Packer delivers a message titled "The Moving of the Water."
OFF kicker: None
OFF topics: ['Resurrection', 'adversity', 'disabilities', 'spirituality'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
  src: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
PREVIEW P[7, 20, 29]: Elder Packer teaches that suffering is not the direct result of sin, that healing will come after mortal life, and that we must look after the handicapped while they wait.
Q P11: Why do some people have disabilities if they have done nothing wrong?
Q P20: What happens to a disabled body or mind after we die?
Q P35: How can I help a family member with a disability?
Q P15: How do I treat someone with a disability without making fun of them?
Q P30: How can I endure caring for a severely handicapped family member?
Q P31: How should a handicapped person balance their own responsibility with help from others?
S P14 family: teenagers mimicking a girl with cerebral palsy | One of the girls laughingly mimicked one who suffered from cerebral palsy
S P16 personal: classmates carrying a boy up the steps | As the class marched in, two strong young classmates gracefully lifted him up the steps
S P17 personal: father holding daughter Heidi at stake conference | The father turned so that I could see Heidi’s face, which was buried into his shoulder
S P8 scriptural: Jesus and the man born blind | As Jesus passed by, he saw a man which was blind from his birth.
S P2 scriptural: the impotent folk at the pool of Bethesda | In these lay a great multitude of impotent folk, of blind, halt, withered, waiting for the moving of the water.
TERMS: ['disability', 'special needs', 'caring for disabled family', 'mental illness', 'cerebral palsy', 'mocking people with disabilities', 'suffering not caused by sin', 'healing after death', 'resurrection of the body', 'pool of bethesda', 'serving the disabled', 'physical limitations']
```

### 5322 [1990s] final | Spiritually Strong Homes and Families | Joseph B. Wirthlin (Elder Wirthlin; Of the Quorum of the Twelve Apostles) | 1993-04-04 | 39P 2461w

```text
OFF preview: Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."
OFF kicker: None
OFF topics: ['family', 'family home evening', 'home'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries.
  src: If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries where your families can be sheltered from the raging storms of life.
PREVIEW P[9, 11]: Elder Wirthlin teaches that families can make their homes spiritually secure by building them on the Savior's rock through prayer, faith, learning, and order.
Q P14: How can I make my home a house of prayer?
Q P25: How do I hold family home evening so it actually strengthens my family?
Q P9: Why is the home the best place to build a family's spiritual strength?
Q P10: What does it mean to build our home on the rock of our Redeemer?
Q P23: How do I teach my children the gospel at home?
Q P35: How can parents set standards at home while still showing love?
S P2 historical: Sister Beaumont loves the winter storm | Sister Karen Beaumont described her feelings about the raging winter storms
S P29 family: mother's singing and story hour | She seated herself in a well-used rocking chair, admonished us to listen carefully, to sing well, and to ask questions.
S P32 family: family home evening at the dinner table | It was a time when our father would reminisce and tell us about his life.
S P17 scriptural: Nephi returns for the brass plates | Nephi returned to Jerusalem for the plates of brass
S P17 scriptural: Alma prays for his wayward son | Alma prayed in faith for the repentance of his wayward son
S P11 analogy: homes built like a temple | The Lord’s standards for building a temple apply also to building spiritual strength in our homes
TERMS: ['spiritual strength at home', 'house of prayer and fasting', 'family prayer', 'gospel-centered home', 'rock of our redeemer', 'storms of life', 'parental authority', 'teaching children at home', 'single-parent families', 'house of order', 'children in crisis', 'king benjamin parents']
```

### 6068 [1990s] final | Look to God and Live | Thomas S. Monson (President Monson; First Counselor in the First Presidency) | 1998-04-05 | 65P 2335w

```text
OFF preview: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF kicker: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF topics: ['Atonement', 'Holy Ghost', 'Jesus Christ', 'Resurrection', 'adversity', 'patience'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[12, 41, 54]: President Monson teaches that others have endured life's trials and overcome them, and that the Savior's example and His Resurrection inspire patience and comfort.
Q P12: How can I cope when life's burdens feel too heavy to carry?
Q P9: Why does everyone face suffering and trouble in mortality?
Q P25: What should I do when I feel alone and abandoned in my trials?
Q P13: How can I develop patience when I want my problems solved right away?
Q P41: How does Jesus Christ's suffering and Resurrection help me endure hardship?
Q P27: How can I recognize the Lord's comfort during difficult times?
S P1 family: family Disneyland trip to Splash Mountain | My wife and I a few years ago joined our children, their companions, and the grandchildren at Disneyland
S P7 scriptural: Job tested by loss and suffering | Shorn of his possessions, scorned by his friends, afflicted by his suffering, shattered by the loss of his family
S P29 scriptural: Elijah and the widow of Zarephath | In the midst of a terrible famine, drought, and the despair of hunger, suffering, and perhaps even death
S P43 scriptural: Jesus's agony in Gethsemane | Then cometh Jesus with them unto a place called Gethsemane, and saith unto the disciples, Sit ye here
S P56 historical: Hilton children's graves in Samoa | Tragically, all three died in Samoa, and in 1895 the Hiltons returned from their mission childless.
TERMS: ['balm in gilead', 'burdens of life', 'time of probation', 'losing a loved one', 'heartache and grief', 'widow of zarephath', 'gethsemane', 'elijah', "job's afflictions", 'samoa', 'spiritual comfort', "trusting the lord's timing"]
```

### 7754 [2010plus] final | Pride and the Priesthood | Dieter F. Uchtdorf (President Uchtdorf; Second Counselor in the First Presidency) | 2010-10-03 | 41P 2152w

```text
OFF preview: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF kicker: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF topics: ['humility', 'pride', 'priesthood', 'service'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[12, 27, 30]: President Uchtdorf teaches that pride, the great sin of self-elevation, turns off priesthood power, while humility comes as we serve God and our fellowmen.
Q P30: How can I become more humble?
Q P21: How do I handle praise from others without becoming prideful?
Q P8: What is the difference between being proud of someone and being prideful?
Q P12: Why is pride considered the original sin?
Q P27: Why does pride shut off the power of the priesthood?
Q P24: How can I serve others without seeking praise or honor for myself?
S P4 family: wife's remark about the talk topic | she smiled and said, “It is so good that you talk about things you know so much about.”
S P20 personal: Faust's warning not to inhale praise | Dieter, be thankful for this. But don’t you ever inhale it.
S P33 analogy: the four-color pen that never complained | The pen did not complain when I wanted to use red ink instead of blue.
TERMS: ['prideful', 'self-glorification', 'envy', 'vanity', 'boasting', 'public image', 'praise from others', 'ego', 'selfishness', 'sin of comparison', 'sports rivalry', 'meekness', 'charity']
```

### 8128 [2010plus] final | Strengthened by the Atonement of Jesus Christ | Dallin H. Oaks (Elder Oaks; Of the Quorum of the Twelve Apostles) | 2015-10-03 | 35P 1811w

```text
OFF preview: Dallin H. Oaks testifies of the power of Christ’s Atonement to strengthen and help us in the pains, afflictions, and infirmities of mortality.
OFF kicker: Because of His Atonement, the Savior has the power to succor—to help—every mortal pain and affliction.
OFF topics: ['Atonement', 'Jesus Christ', 'addiction', 'disabilities', 'healing'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P14: How can I find the strength to endure the struggles of mortal life?
Q P7: Why did the Savior suffer our pains, sicknesses, and infirmities?
Q P23: How can the Savior help me overcome an addiction that remains after I have repented?
Q P22: How can I cope with depression or a physical or mental disability?
Q P31: What should I do to receive the Savior's help in my afflictions?
Q P29: Who can receive the Savior's strength through His Atonement?
S P23 historical: prisoner's letter about Christ's love | I know that our Savior is walking these halls, and I have often felt Christ’s love within these prison walls.
TERMS: ['succor', 'singleness', 'depression', 'rejection', 'prisoners', 'pornography', 'prayer', 'heartache', 'temptation', 'sickness', 'grief', 'descended below all things', 'bear our burdens']
```

### 8536 [2010plus] final | The Need for a Church | Dallin H. Oaks (President Oaks; First Counselor in the First Presidency) | 2021-10-02 | 25P 1648w

```text
OFF preview: President Oaks teaches the blessings of belonging to the Church of Jesus Christ.
OFF kicker: The scriptures clearly teach the origin and need for a church directed by and with the authority of our Lord, Jesus Christ.
OFF topics: ['Church attendance', 'Church membership', 'priesthood', 'service', 'unity', 'worship'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P25: Why do good people still need to go to church?
Q P7: Why should I keep going to church when I feel offended or get nothing out of it?
Q P9: How can I get more out of going to church each week?
Q P16: How does church membership help me grow spiritually and repent?
Q P12: How does serving in a church help me overcome selfishness?
Q P6: Why did Jesus Christ organize a church and give it authority?
S P2 historical: Kenneth and Lucille skipping church | Kenneth and his wife, Lucille, are good people, honest and upright.
S P8 historical: a member changing attitude about church | Years ago, I changed my attitude about going to church.
S P23 historical: Parley P. Pratt learning from Joseph Smith | I felt that God was my heavenly Father indeed; that Jesus was my brother
TERMS: ['feeling offended at meetings', 'declining religious attendance', 'active not passive worship', 'spiritual growth and repentance', 'membership councils', 'individualism in modern society', 'cooperative service in wards', 'helping hands humanitarian projects', 'fast offerings to the poor', 'sabbath day worship', 'spirituality alone versus community', 'good works outside religious organizations', 'raising children spiritually']
```

### 3130 [nonsermon] final | Revelation on Priesthood Accepted, Church Officers Sustained | N. Eldon Tanner (President Tanner; First Counselor in the First Presidency) | 1978-09-30 | 38P 1539w

```text
OFF preview: In early June of this year, the First Presidency announced that a revelation had been received by President Spencer W. Kimball extending priesthood and temple blessings to all worthy male members of the Church. President Kimball has asked that I advise the conference that after he had received this revelation, which came to him after extended meditation and prayer in the sacred rooms of the holy temple, he presented it to his counselors, who accepted it and approved it. It was then presented to the Quorum of the Twelve Apostles, who unanimously approved it, and was subsequently presented to all other General Authorities, who likewise approved it unanimously.
OFF kicker: None
OFF topics: [] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker', 'topics']
labels: pv=opening_lines k=missing ct=sustaining rfs=False tp=[] 
KICKER P[]: None
  src: None
TOPICS: ['revelation', 'priesthood', 'Church leaders', 'First Presidency', 'Quorums of Seventy']
PREVIEW P[8, 16]: President Tanner reads a letter announcing that all worthy male members may receive the priesthood and temple blessings, then presents Church leaders for a sustaining vote.
TERMS: ['priesthood for all worthy men', 'priesthood regardless of race', 'temple blessings for worthy men', 'kimball priesthood revelation', 'emeritus general authorities', 'priesthood worthiness interviews', 'first presidency letter', 'upper room temple prayer', 'sustaining general authorities', 'aaronic and melchizedek priesthood', 'priesthood expansion', 'seventy emeritus status']
SKIPPED: {'kicker': "No line states the talk's central message in the speaker's own words: the lines are the occasion, the letter read for President Kimball (a quotation), or lists of officers.", 'likely_questions': 'Sustaining talk: it presents officers for a vote and develops no message to answer questions.', 'stories': 'The talk contains no story or concrete illustration.'}
```

### 3650 [nonsermon] final | Remember the Mission of the Church | Spencer W. Kimball (President Kimball; President of the Church) | 1982-04-03 | 23P 1323w

```text
OFF preview: (Read by his personal secretary, D. Arthur Haycock)
OFF kicker: (Read by his personal secretary, D. Arthur Haycock)
OFF topics: ['mission of the Church'] | generate=['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=editorial_note k=editorial_note ct=read_for_speaker rfs=True tp=[] 
KICKER P[10]: Keep these sacred principles in mind and make them an integral part of our lives: to proclaim the gospel, to perfect the Saints, and to redeem the dead.
  src: Let us keep these sacred principles in mind and make them an integral part of our lives: that is, to proclaim the gospel, to perfect the Saints, and to redeem the dead.
PREVIEW P[5, 10]: President Kimball restates the Church's threefold mission to proclaim the gospel, perfect the Saints, and redeem the dead, in an address read by his secretary.
Q P10: What is the mission of the Church?
Q P8: What does it mean to redeem the dead?
Q P13: Why is regular temple attendance important?
Q P18: How can I get through personal trials and challenges?
Q P17: How should I respond to critics of the Church?
Q P15: How can I trust the Lord when His purposes are unclear to me?
TERMS: ['perfect the saints', 'redeem the dead', 'vicarious ordinances', 'genealogical research', 'temple attendance', 'temple building', 'member missionaries', 'family home evening', 'responding to critics', 'trials and challenges', 'peacemakers', 'wars and rumors of wars']
SKIPPED: {'stories': 'No developed story; only passing personal references (P5 hospital stay, P18 challenges) and quoted sources.'}
```

### 525 [nonsermon] failed | Invocation | LeGrand Richards (Bishop Richards; Presiding Bishop of the Church) | 1951-04-07 | 7P 520w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate=['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=other rfs=False tp=[] Opening prayer (invocation) at a funeral service; it is not a sermon.
KICKER P[7]: We ask that these services this day may prove a comfort to all who mourn.
  src: We ask that these services this day may prove a comfort to all who mourn
TOPICS: ['death', 'prayer']
PREVIEW P[2, 7]: Bishop Richards offers an invocation asking that these services comfort all who mourn and honor a worthy servant of God.
TERMS: ['funeral invocation', 'opening prayer for a funeral', 'prayer for comfort in grief', 'comforting those who mourn', 'bereaved family comfort', "tribute to a prophet's life", 'memorial service prayer', 'grief and sorrow', 'blessed are they which do mourn']
SKIPPED: {'likely_questions': 'Opening prayer at a funeral; it teaches nothing that a searcher would ask about, so no questions are generated.', 'stories': 'The prayer tells no story or illustration.'}
```

