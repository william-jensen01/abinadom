# Talk metadata re-pilot, prompt_version 3, two runs (2026-12-02)

The §6 pilot under prompt_version 3, run **twice** on the same 50 talks
(`/srv/projects/talk-metadata-measured/sample/pilot50.json`), as spec §6
"Gates under prompt_version 3" asks (Miller 2024, "Adding Error Bars to
Evals": paired items, and a resample to separate run-to-run variation from
the prompt's effect). Same loop as before: T3 workflow `talk-meta` (v6,
`PV = 3`) → one `talk-batch` child → one Haiku 5.5 agent per talk, effort
`high`, `full-access` → `raw/` → `validate` → `final/`. Spec:
[GENERATION_SPEC.md](GENERATION_SPEC.md) §4.2 (the v3 kicker-source test),
§6 "Gates under prompt_version 3", §8 step 8. The prompt is
[prompt_v3.md](prompt_v3.md). The v2 results compared here are PILOT_V2.md
(PR #40, unmerged); v1's are PILOT_V1.md (PR #38, unmerged).

**Verdict:**

| | Run 1 | Run 2 |
|---|---|---|
| First try ≥ 48/50 | **49/50, pass** | **47/50, FAIL** |
| No talk fails after its retry | **pass** (3130 fixed on retry) | **FAIL**: 2009 exhausted |
| Every other mechanical gate, labels, non-sermons | pass | pass |

**Every first-try failure in both runs is the same new defect,** which v1 and
v2 never showed. Four answers (3130 in run 1; 2009, 5924, 7754 in run 2) left
out the generated preview that their own label of the official preview calls
for. All four talks have an official `opening_lines` or `pull_quote` preview,
and `preview` isn't in their `generate` list. The checks are right; the cause
is v3's shortening of the line that tells Haiku a label-driven preview is
needed even when `preview` isn't in `generate` (see "Failures"). 2009's retry
returned the preview, but also `"title": null`, which the talk wasn't asked
for, so it was exhausted.

**What v3 was meant to change:**

| | v2 | v3 run 1 | v3 run 2 | |
|---|---|---|---|---|
| 4725 kicker | the "I Am a Child of God" lyric, reworded | P38, the speaker's own promise: "Angels will minister unto you also…" | the same line, trimmed | **fixed, both runs** |
| 8293 kicker | the sustaining motion | null, giving "sustaining" as the reason | null, giving "sustaining" as the reason | **fixed, both runs** |
| 3130 kicker | null (letter) | null, giving "sustaining" as the reason | null, giving "sustaining" as the reason | as decided |
| 525 kicker | null | null | null | unchanged |
| Positive framing: kickers stand alone | 1267 "this program", 3650 "All three", 4791 "brethren", 5628 plea → statement | 1267, 3650 and 4791 fixed; **5628 not** | the same | 3 of 4 better, both runs |
| Thinking (output tokens per session, median) | 12,314 | 13,299 | 12,597 | **not cut**; within run-to-run noise |

**The noise floor is high.** Between two runs of the *same* prompt, only 59%
of kicker sources, 54% of preview paragraphs, 75% of topics (Jaccard) and 23%
of search terms agree. Beyond that noise, v3's effects against v2 are:
- the two rule decisions (4725, 8293)
- the citation clause, which moved 1815 and 3650 off their v2 lines in both runs
- about 0.4 more stories and 0.35 more questions per talk, in both runs
- the dropped label-driven previews

Every other field difference from v2 is within the noise.

## The runs

| | Run 1 | Run 2 |
|---|---|---|
| Key | `pilot-pv3-1` | `pilot-pv3-2` |
| Payload | `{"ids": <the 50>}` | the same |
| Parent run | `a8a2e121fcbb32cc1aef10f94f5e7553`, completed | `0e1790e9074057a1c06865b056a60dff`, completed |
| Child run | `16cde4dbcbc62b5382f6a44a46bd733c`: 50 talks, 1 retry | `150d1af467a2e307807d888c06ff9320`: 50 talks, 3 retries |
| First group start → last agent end (UTC, 2 Dec) | 00:07:54 → 00:22:37, 14.7 min | 00:24:28 → 00:39:25, 14.9 min |
| Agent sessions | 51 | 53 |
| Outright agent failures, `usage_blocked`, `quality_stop`, `save_failed`, parked talks | none | none |

No question for a person and no pause came up in either run.

**Before run 1, checked:**
- The stable worktree `/srv/projects/lds-sci-mcp-talk-metadata` is clean at
  `0fd50b6` (the merge of #41).
- `~/.t3/workflows/talk-meta.ts` is byte-identical to the repo copy.
- `talk_metadata.py version` reports `api 4, prompt_version 3, schema_version 2`.
- The manifest names `prompt_v3.md` (sha `1edc3076…`).
- `next --ids <the 50>` gave 50 pending.
- The no-agent path check `orch-pathcheck-pv3-1` had completed.
- `runs-before.txt` was written.
- No workflow run was running or waiting. The other sessions open were idle:
  the v2 re-pilot thread (which launched this one) and the "build
  prompt_version 3" thread.

**Between the runs:**
- Run 1's `report` and `score-labels` were saved to
  `/srv/projects/talk-metadata-history/pv3-run1/`.
- Then the §6 run-2 reset block ran as written in the spec (extracted from
  the file, not retyped). It moved 50 `final/` records and run 1's one
  child-run log into `pv3-run1/`, with nothing in `failed/` or
  `agent_failures/`. Nothing was deleted.
- After it, `next --ids <the 50>` listed 50 talks and `report` counted 50
  `pending`.

**After run 2:** run 2's records stay in the work folder (49 `final/`, 1
`failed/`). Copies, together with run 2's `report`, `score-labels` and
child-run log, are in `/srv/projects/talk-metadata-history/pv3-run2/`.

Nothing was changed while a run was live: not the workflow, prompt, script,
inputs or labels. No database was written, Weaviate wasn't touched, and no
Haiku session ran beyond these 104.

**Usage meter** (`rate_limit_info` in the provider logs; it includes this
Opus session):

| When | Five-hour | Seven-day |
|---|---|---|
| Before run 1 (00:07 UTC) | 0.60 | 0.19 |
| After run 1 (00:24 UTC) | 0.66 | 0.20 |
| After run 2 (00:40 UTC) | 0.70 | 0.21 |

The five-hour window resets at 01:50 UTC on 2 Dec, and the seven-day one at
04:00 UTC on 8 Dec.

## Where the 50 ended up

| State | Run 1 | Run 2 |
|---|---|---|
| `final/`, first try | 49 | 47 |
| `final/`, after retry | 1 (3130) | 2 (5924, 7754) |
| `failed/` (exhausted) | 0 | 1 (2009) |
| `raw/` waiting | 0 | 0 |

## §6 mechanical gates (the v1/v2 checks, unchanged)

"First try" means no `validate` error. Advisories and fixes don't count
against it.

| Gate | Target | Run 1 | Run 2 | v2 |
|---|---|---|---|---|
| Schema-valid on the first try | ≥ 48/50 | **49/50**, pass | **47/50, fail** | 50/50 |
| No talk fails after its retry | 0 | **0**, pass | **1 (2009), fail** | 0 |
| Kicker source check after retry | 100% | 0 failures in 34 kicker answers (31 kickers, 3 null) | 0 in 34 (31 kickers, 3 null; 2009's kicker in its failed answer passes too) | 0 in 34 |
| Story quote check after retry | 100% | 0 failures in 187 stories | 0 in 186 | 0 in 166 |
| Topics all on the list | 100% | 14/14 | 14/14 (119 needed 3 case fixes) | 14/14 |
| Largest request < 100k | record | **94,815, 1267** | **91,763, 1267** | 89,985, 1267 |
| Labels (`score-labels`) | ≥ measured | 37/0 preview, 20/0 kicker | 37/0, 20/0 | 37/0, 20/0 |
| Non-sermons right | 10/10 | 10/10 (1231 `other`, see below) | 10/10 | 10/10 |
| Time per talk, wake delay | record | "Time" | "Time" | |

The largest request is the longest talk in the corpus (1267, 6,859 words) in
all three runs, so no other talk should come closer. It has grown 89,985 →
94,815 / 91,763 with a prompt of the same length. The size varies by about 3k
between runs on its own, so the margin to 100k is now **5–8k**. That's still
a pass, but it's worth watching if the prompt grows.

### Advisories

| Kind | Run 1 (14 in 13 talks) | Run 2 (10 in 9 talks) |
|---|---|---|
| search term of 6–8 words | 11: 288, 722, 2391 (8 words: 'lamb slain before the foundation of the world'), 4704 (7: 'eyes to see and ears to hear'), 4791 ×2, 4802, 6160, 7837, 525, 1231 | 8: 119, 722, 4704 (7), 5322, 6160, 8393, 1231 (8: 'home is the basis of a righteous life'), 8037 |
| likely_questions 1–4 | 2: 525 (4), 8037 (4) | 2: 1231 (4), 8293 (4) |
| kicker words | 1: 5266 (29) | 0 |

v2 had 7 advisories. The long terms are mostly scripture phrases people
search by ('turn the hearts of the fathers', 'eyes to see and ears to hear'),
so they read fine.

### Fixes validate made

- **Run 1, 3 fixes:** each lowercased a search term (687 'withdrawal of the
  Spirit', 5001 'pool of Bethesda', 8132).
- **Run 2, 8 fixes:**
  - **3 topic case fixes on 119** ('Hope', 'Death', 'Faith'). These are the
    first since v0. v3 dropped v2's line "Most names are lowercase ('faith',
    'repentance', 'death'); only proper names are capitalized". validate
    fixes the case, so it costs nothing.
  - 5 lowercased terms: 5395 ×3, 8536, 8037.

## Failures, every one

| Run, talk, try | What failed | Kind |
|---|---|---|
| r1 3130 a1, r2 2009 a1, r2 5924 a1, r2 7754 a1 | "preview must be returned": the generated preview group is missing. Each answer labels the official preview `opening_lines` (3130, 2009) or `pull_quote` (5924, 7754), which calls for a generated preview. `preview` isn't in their `generate` list. | **Prompt gap, made by the v3 rewrite.** See below. |
| r1 3130 a1, r2 2009 a2 | "title must be absent": `"title": null` returned where `title` isn't called for | **Haiku slip** that the prompt invites (rule 4, below). The check is right as written; a validate fix is proposed. |

**Why the label-driven preview is a v3 prompt gap, not chance:**
- **v2 said it three times:**
  - In the input section: "**It is not the whole list:** your own labels can
    add a preview or a kicker (below), even when the official one is present
    and the field isn't in `generate`."
  - In the labels section: "Return the generated `preview` fields … whether
    or not `preview` is in `generate`. If you label the official preview
    `opening_lines`, you must also return a generated preview."
  - The same section again: "Leave them out only for `summary`."
- **v3 says it once.** The labels section has "Generate a preview … even when
  `preview` isn't in `generate`", and the input section shortened to "Your
  labels of the official fields can add a preview or a kicker (below)."
- **The record:** 28 of the 50 talks need a label-driven preview. Over v1 and
  v2, none of 56 first tries dropped it (v0's one drop, 6160, was a retry).
  Under v3, 4 of 56 did, against 0 of 26 where `preview` *is* in `generate`.
  4/56 against 0/56 alone isn't decisive (Fisher one-sided p ≈ 0.06). But
  every failure is this one kind, it never happened before v3, and the line
  that guarded it was cut.
- **Every one of the four was a short session:** 2,370–4,038 output tokens,
  against a median of about 13k. v2 had no session under 6k. Only one other
  v3 session was that short: 8293 in run 2 (3,772), which needs no generated
  preview. Haiku seems to have answered from `generate` alone without working
  through the labels table. The retries, which name the error, all returned
  the preview.

**Why the null title slipped through:** v3's rule 4 now says "A skipped field
keeps its keys". The result-shape section still says to leave `title` out
entirely when it isn't called for, but the shorter rule 4 makes "keep the
key, null" the general habit. This happened in 2 of 104 answers, both on
talks whose answer was also under strain (a missing preview, or a retry).

**Proof for the proposed fix** (`evaluate` re-run on every stored v3
failure, read-only):

| Answer | As stored | With an unasked `title: null` removed |
|---|---|---|
| r1 3130 a1 | preview missing + title | preview missing (still fails, rightly) |
| r2 2009 a2 | title only | **passes** |
| r2 2009 a1, 5924 a1, 7754 a1 | preview missing | (no title key) |

So 2009 was lost only to a `null` key whose one right meaning is "absent".

No check is wrong. No code bug turned up. The workflow did what §3 says:
- each first-try failure got one retry carrying its errors
- 2009 stayed in `failed/` after its second failure
- the run carried on

## Label check (`score-labels --ids <the 50>`)

| | Run 1 final | Run 1 all attempts | Run 2 final | Run 2 all attempts |
|---|---|---|---|---|
| Preview kind | **37 agree, 0 disagree** | 38 / 0 | **37 / 0** | 40 / 0 |
| Kicker kind | **20 / 0** | 20 / 0 | **20 / 0** | 22 / 0 |

The confusion is the same as v2: preview opening_lines 12/12, editorial_note
8/8, pull_quote 8/8, summary 9/9; kicker quote 16/16, editorial_note 4/4.
There are no disagreements to read. `input_changed_since_measured` lists the
same five as before (8100, 8128, 8130, 8132, 8037).

**Content type,** read by hand:
- **1231** ("Report from the Correlation Committee", Lee 1962): run 1
  labelled it `other`, with the reason "Opening introduction to a committee
  report: … reporting no statistics or facts". Run 2 and v2 say `report`.
  It's Lee's introduction to the committee's report, and not an audit or
  statistics, so `other` with that reason is defensible. **A.**
- **1267** ("The Correlation Program", 1963, not in the non-sermon group):
  run 2 labelled it `other` ("Progress report on the Correlation Program").
  v2 and run 1 say `sermon`. It is a developed message, so `sermon` is right.
  **A.** The label switches no field off, and the answer is otherwise the
  same as run 1's.
- The other non-sermons are the same in both runs:
  - 525 `prayer`
  - 2838 `report`
  - 3130 and 8293 `sustaining`
  - 3650 and 3725 `read_for_speaker`, with the flag set
  - 8037 `brief_remarks`
  - 2301 and 5266 `sermon`
- `text_problems`: v2's unfounded 687 `garbled` is gone in both runs. 189
  `mostly_quotation`, 2675 `garbled` and 1231 `truncated` are as in v2, in
  both runs.

## The noise floor: run 1 against run 2

The same prompt, the same inputs and the same model, run twice. For run 2's
2009 the analysis uses its stored second answer, whose content is complete.
Mean over talks ± standard error; "near" means a text similarity ≥ 0.8.

| Field | Agreement, all 50 | n |
|---|---|---|
| content_type | 0.96 ± 0.03 (1231, 1267) | 50 |
| official preview kind / kicker kind / read_for_speaker / text_problems | 1.00 | 50 |
| kicker null or not | 1.00 | 34 |
| **kicker source: same paragraph** | **0.76 ± 0.07** | 34 |
| **kicker source: same text** | **0.59 ± 0.09** | 34 |
| kicker source: same or near-same | 0.71 ± 0.08 | 34 |
| kicker text similarity | 0.80 ± 0.06 | 34 |
| preview null or not | 1.00 | 41 |
| preview paragraphs (Jaccard) | 0.54 ± 0.05 | 41 |
| preview text similarity | 0.59 ± 0.03 | 41 |
| topics (Jaccard) | 0.75 ± 0.07 | 14 |
| question count equal / within 1 | 0.44 / 0.94 | 50 |
| question evidence paragraphs (Jaccard) | 0.55 ± 0.03 | 50 |
| story count equal | 0.52 ± 0.07 | 50 |
| story paragraphs (Jaccard) | 0.78 ± 0.04 | 50 |
| search term count within 2 | 0.90 | 50 |
| search terms (Jaccard) | **0.23 ± 0.01** | 50 |

**What this means:**
- **The labels are stable.** content_type changes on about 1 talk in 25.
- **Content is not.** The same prompt picks a different kicker source line
  in about 2 of every 5 talks. It picks different preview paragraphs about
  half the time, and shares only about a quarter of its search terms.
- **v1 → v2 was noise.** Between v1 and v2, 52% of the rewrite-type kicker
  sources were the same, against 52% between v3's own two runs on the same
  27 talks. "15 of 32 kickers changed" between v1 and v2 was run-to-run
  variation, not v2's prompt, as PILOT_V2 suspected.
- **Topics change by chance.** Topics agree 75% between identical runs.
  That's why 11 of 14 topic sets changed between v1 and v2 without a topics
  prompt change.

Scripts (scratch, not committed): `noise.py` computes these measures from the
answer folders. Its measures are the ones §6 lists: equality for the labels
and the kicker, Jaccard for paragraph sets, topics and terms, and counts.

## The framing effect: v3 against v2 on the 43 rewrite-only talks

Paired, talk by talk (§6 measure 2). For each field the table gives:
- r1~r2: agreement between the two v3 runs
- each v3 run against v2
- **diff** = (r1~r2) − mean(r1~v2, r2~v2), with its SE over the talks

A positive diff larger than its SE means v3 moved the field away from v2 by
more than the noise.

| Field | r1~r2 | r1~v2 | r2~v2 | diff ± SE | n |
|---|---|---|---|---|---|
| content_type | 0.95 | 0.98 | 0.98 | −0.02 ± 0.02 | 43 |
| kicker paragraphs | 0.70 | 0.81 | 0.74 | −0.07 ± 0.06 | 27 |
| kicker source | 0.52 | 0.56 | 0.63 | −0.07 ± 0.06 | 27 |
| kicker text similarity | 0.75 | 0.79 | 0.79 | −0.04 ± 0.03 | 27 |
| preview paragraphs | 0.55 | 0.60 | 0.51 | −0.01 ± 0.06 | 35 |
| preview text similarity | 0.62 | 0.68 | 0.59 | −0.01 ± 0.03 | 35 |
| topics | 0.84 | 0.74 | 0.79 | **+0.07 ± 0.05** | 11 |
| question evidence | 0.55 | 0.54 | 0.52 | +0.02 ± 0.03 | 43 |
| story paragraphs | 0.80 | 0.78 | 0.75 | +0.03 ± 0.04 | 43 |
| search terms | 0.23 | 0.22 | 0.22 | +0.01 ± 0.02 | 43 |

- **On the 43, v3 is no further from v2 than from itself** on any kicker,
  preview, question, story or term measure. The kicker differences even lean
  negative: v3 agrees with v2 slightly *more* than with its own other run.
- **Topics cross the spec's 1-SE line** (+0.07 ± 0.05 on 11 talks). That's
  1.5 SE, one field of 22 tested, so chance is a fair reading. The topics
  instructions lost only the lowercase line and some negations.
- **Counts moved, in both runs, by more than the noise:**

  | Per talk | r1 − v2 | r2 − v2 | r1 − r2 |
  |---|---|---|---|
  | stories | **+0.42 ± 0.18** | **+0.40 ± 0.18** | +0.02 ± 0.15 |
  | questions | **+0.34 ± 0.12** | **+0.36 ± 0.12** | −0.02 ± 0.12 |

  Totals: stories 166 → 187 / 186, questions 289 → 306 / 307.
  - **Stories:** v3 softened v2's "Don't invent a story or turn general
    advice into one" and "Include a scripture story only if the speaker
    retells it, not if it's only cited". Run 1 and run 2 both grew most on
    1267 (5 → 9, 9), 2675 (6 → 8, 10), 6068 (4 → 7, 6), 7754 (3 → 6, 5) and
    2301 (3 → 6, 5).
    - 2675 got back the real member accounts v2 dropped (the potato garden,
      the little girl planting, the Filipino family). **Better.**
    - Much of the rest is borderline items v2 had trimmed:
      - 1267 P50 "President Joseph F. Smith had said" and P78 (a quoted
        remark)
      - 7754's sports-fan analogies (PILOT_V2 called these mislabelled)
      - 119's palm-branch mention

      **Slightly worse.** Every quote is still an exact substring, and none
      is invented.
  - **Questions:** within the 5–8 asked. The extra ones read fine, and none
    is about a dated fact.

**Kickers, talk by talk on the 27 rewrite-only kicker talks** (v2 → run 1 /
run 2):

| Talk | v2 | v3 run 1 | v3 run 2 | Verdict |
|---|---|---|---|---|
| **1267** | P74 "…a bishop's assignment to work in **this program**" | P4 "We should remember that ours is the responsibility to "stick with the old ship" if we want to be brought safely back home." | same line, lead-in dropped | **better** (stands alone). The quoted phrase is the voice in Fletcher's story, which Lee adopts as his message ("the message with which I should like to commence"). A speaker sentence with a short quoted phrase, allowed. A: the metaphor needs the story to land. |
| **4791** | "This is the service that counts, **brethren**—…" | vocative dropped | vocative dropped | **better**, both runs |
| **5628** | "Each of us will look carefully at our homes…" (from "My plea today is that each of us will…") | same | same | **not fixed**: plea → statement in all three runs, so it's systematic, not chance. See "Remaining changes". |
| 620 | P19 "A great work of any sort could only be achieved by the power of some ideal." | P19 "Sublime was the Seventies' reverence for knowledge which is akin to the love of truth." | P19 "The seventies knew that a great work…" | run 1 **worse** (a historical description, not a message); run 2 = v2 with "They" named. Chance. |
| 1208 | P22 "We must protect this base of operations…" | P17 "America then becomes the Lord's base of operations…" ("This" named from the same sentence's "the land of America") | P40 "We must not fall short of the great mission…" | same |
| 722 | P11 "…welded into one great family" | P14 "We need to gather all the records of our ancestors…" | P11 = v2 | same |
| 2777 | P17 the premortal council, retold | P2 "We are here upon this earth… because we chose wisely…" | P21 "Through the medium of prayer we can receive a solution…" | same or better (v2's was closer to a story beat) |
| 2301 | P47 | P47, the next sentence | P2 (v1's line) | same |
| 4704 | P13 | P13 | P30 (v1's line) | same |
| 4806 | P37 | P20 "You have been born with all the godlike gifts…" | P37 "Part of what it means to be a Latter-day Saint…" | same |
| 5322 | P38 "…they can be sanctuaries" | P38, the sentence before ("house of God") | P39 "Heavenly Father is mindful of each one of us…" ("He" named right; Benson's name rightly left out) | same |
| 5266 | P4, trimmed | P4, whole (29 words, advisory) | P2 "We will find true happiness and peace if we trust in Jesus Christ's teachings…" (him/his named right) | same |
| 3725 | P10 | P10 | P10, "He" named "the Lord" | same |
| 1231, 2391 (citation *before* the source) | P6, P33 | same | same | unchanged: the citation clause didn't disturb them |
| the other 12 (119, 189, 288, 687, 1575, 2009, 2675, 3162, 4802, 5001, 5395, 5552) | | the same source as v2 in both runs, at most with a lead-in or pronoun handled differently | | same |

**Net:**
- Of v2's four weak kickers, three are fixed in both runs (1267, 4791, 3650;
  3650 is in the affected set below).
- One is systematic and unfixed (5628).
- One chance regression (620, run 1 only).
- No kicker invents words, names a pronoun wrongly, or quotes a then-current
  officeholder.

## The affected set (525, 3130, 8293, 4725, 1815, 2838, 3650)

| Talk | v2 | Run 1 | Run 2 | Verdict |
|---|---|---|---|---|
| **4725** (Benson to the children, 1989) | P6 the Primary song reworded ("Rich blessings are in store…") | P38 "Angels will minister unto you also. You may not see them, but they will be there to help you, and you will feel of their presence." | P38, the same, last clause trimmed | **G, both runs.** No lyric. P38 opens "I promise you, dear children, that…": the speaker's own promise, the kind of line §4.2 points to. Not null, so the any-content-beats-none question doesn't arise. |
| **8293** (2018 solemn assembly) | the sustaining motion | null: "sustaining talk; sustainings have no kicker" | null: the same | **G** under William's decision. The preview isn't generated because the official one is a `summary`, so none is called for. Questions are about the procedure only (4–5, nothing dated). |
| **3130** (1978 revelation + sustaining) | null (letter) | null: "Sustaining talk: a sustaining has no kicker." The preview was dropped on the first try, then generated: "President Tanner reads the revelation extending priesthood and temple blessings to all worthy male members and presents Church officers for a sustaining vote." | null, same reason; preview on the first try: "President Tanner explains that a revelation received by President Spencer W. Kimball extends priesthood and temple blessings…" | **G** for the kicker, under the decision. The rule-following line P1 (flagged in PILOT_V2) is now ruled out by William's decision, not by a prompt gap. Preview: run 1 describes what happened (better for a non-sermon); run 2 "explains that…" (A). |
| **525** (invocation) | null | null: "A prayer has no kicker." | null: the same | **G.** All 7 paragraphs are addressed to God; no line could fill it. |
| **1815** (the Aaronic Priesthood) | P34, own words, followed by the Moses 1:39 quotation and citation | P36, the closing testimony: "John the Baptist actually and literally did appear to Joseph Smith and Oliver Cowdery and conferred upon them the keys of the Aaronic Priesthood." | the same | **G.** Both runs moved off the paragraph with the citation, onto a testimony, the source §4.2 calls common. v2's line was allowed too. The move is in both runs, so it's the prompt's effect, not chance. |
| **2838** (Bicentennial report) | P19 "Let us remember the spirit of this glorious celebration…" | the same | the same | **A** (unchanged): an invitation about the celebration that the report is about. The Ether 2:9–10 citation after it in P19 didn't move it, which is right: the citation closes the quotation, not the source. |
| **3650** (read for Kimball) | P9 "All three are part of one work…", cut before the quoted, cited "to bring to pass…" | P10 "Make these sacred principles an integral part of our lives: that is, to proclaim the gospel, to perfect the Saints, and to redeem the dead." | the same | **G.** It stands alone; "them" is named from the same sentence. Both runs left P9, whose sentence ends in the quoted, cited Moses 1:39 phrase. |

**Nulls a rule-following line could have filled:** none. The three nulls (525,
3130, 8293) are each null because of a decided rule: a prayer, or a
sustaining.

## Kicker sources across all kickers

Classified by reading each source in its paragraph, with the categories of
[measurements/kicker_sources_2023plus.md](measurements/kicker_sources_2023plus.md):

| Source | v2 (34 answers) | v3 run 1 (34) | v3 run 2 (34) | Church 2023+ (268) |
|---|---|---|---|---|
| The speaker's own unquoted words | 30 | **29** | **29** | 258 |
| Quoted material (scripture, another person, a hymn or song, a letter) | 1 (4725 song) | **0** | **0** | 1 (8652) |
| A speaker sentence with a short quoted phrase | 0 | 1 (1267 "stick with the old ship") | 1 (1267) | 8 |
| An occasion or procedural line | 2 (2838; 8293 the motion) | 1 (2838) | 1 (2838) | 3, all in short procedural addresses |
| A line addressed to God | 0 | 0 | 0 | 0 |
| null with a reason | 2 (525, 3130) | 3 (525, 3130, 8293) | 3 (525, 3130, 8293) | |

2838 is counted as an occasion line to be strict, as in PILOT_V2. It's the
report's own invitation.

## Questions

- **Dated-fact questions: none,** in either run (306 and 307 questions read).
  The one pattern hit, 3162 "How should my family's food storage change as
  the number of people in our home changes?", is about the talk's advice, not
  a fact that changes.
- **Counts:**
  - v2 289 → run 1 306, run 2 307 (+0.35 per talk, beyond the noise; see
    above).
  - Moves of 2 or more against v2: 8393 and 2301 (5 → 7 in both runs), 2838
    (4 → 6) and 3725 (6 → 8) in run 1, 5628 (6 → 8) in run 2.
  - Under 5: 525 and 8037 (4, run 1), 1231 and 8293 (4, run 2).
- **Borderline:** one near yes/no question, 2675 "Do I have to pay customs
  duties when crossing national borders?" (run 1). The talk does answer it
  (P54, honesty at borders).

## Cost: did the positive rewrite cut thinking?

**No.** Output tokens per session:

| | v2 | v3 run 1 | v3 run 2 |
|---|---|---|---|
| Median, all sessions (`report`) | 12,314 | 13,299 | 12,597 |
| Median, first tries | 12,315 | 13,325 | 13,153 |
| Max | 19,899 | 24,627 | 23,555 |
| API-equivalent cost, run (not billed; Pro) | $0.832 | $0.876 (51 sessions) | $0.791 (53 sessions) |
| Per talk | **$0.0166** | **$0.0175** | **$0.0158** |
| Requests per session | 4 (47), 3 (3) | 4 (50), 3 (1) | 4 (51), 3 (2) |

**Paired first tries, the same 50 talks** (mean per talk ± SE):

| | Output tokens | Cost |
|---|---|---|
| run 1 − v2 | +917 ± 425 (higher on 33/50) | +$0.0007 ± 0.0003 |
| run 2 − v2 | +300 ± 422 (28/50) | −$0.0014 ± 0.0003 |
| mean(v3) − v2 | +609 ± 349 | |
| **run 1 − run 2 (noise)** | **+617 ± 479** | **+$0.0020 ± 0.0004** |

- **Output tokens:** both v3 runs fall on the *same* side of v2, the side
  the spec asks for before claiming an effect, but it's the higher side. v3
  thinks about **5% more** per session, not less. That difference is about
  the size of run 1 against run 2 (617), so it's at most a small increase.
  The clearer prompt didn't reduce thinking.
- **Cost per talk:** v3 lands on both sides of v2 ($0.0175 and $0.0158
  against $0.0166). The gap between v3's own runs ($0.0020 per talk) is
  bigger than either run's gap to v2. Cost is unchanged within noise. Most
  of the run-to-run cost spread comes from caching (cache writes against
  reads of the fixed ~30k overhead), not from Haiku's output.
- The four first tries that failed were the four shortest sessions (2.4–4.0k
  tokens). They cost little, but each needed a retry of about 10–13k, so
  they didn't save anything.

## §7 unknown 5: no files changed, each agent read only its own input

Confirmed for all 104 sessions (51 + 53), from
`~/.t3/userdata/logs/provider/events.workflow-*.log`:
- **Tool calls:**
  - Run 1: every session made exactly one `Read` and one
    `t3_submit_output`; 49 also made one `ToolSearch`. One session (5628)
    submitted twice, which is T3's `returns` shape retry.
  - Run 2: one `Read` and one submit each, 51 with one `ToolSearch`.
  - Nothing else in either run: no Bash, Glob, Grep, Write, Edit or web.
- **The Read path:** each session read
  `/srv/projects/talk-metadata-work/inputs/<its own id>.json`, retries
  included.
- **Hashes:** `runs/16cde4db….json` holds 11 group hashes and
  `runs/150d1af4….json` 13. Before = after for every one.
- **The measured folder:** no log mentions `talk-metadata-measured` (or the
  control folder).
- Every session ran `claude-haiku-5-5`, effort `high`.

## Usage

| Measure | v3 run 1 (51 sessions) | v3 run 2 (53 sessions) | v2 (50) |
|---|---|---|---|
| Five-hour window | 0.60 → 0.66 | 0.66 → 0.70 | 0.25 → 0.30 |
| Seven-day window | 0.19 → 0.20 | 0.20 → 0.21 | 0.12 → 0.13 |

All windows include this Opus session's own use.

**Full-run projection** (5,911 talks, the PILOT_V1/V2 method):
- Both runs together: 0.10 of a five-hour window over 104 sessions, about
  **0.096% per talk** (an upper bound, since it includes the Opus session).
  That's about **570 five-hour points** for the full run.
- At ~5 five-hour points per seven-day point: about **95–115 seven-day
  points, roughly one whole week's Pro allowance, possibly a little more.**
  The meter reads two decimals, so the seven-day reading (0.02 over 104
  talks) is too coarse to narrow this.
- This is the same as v1 and v2. The weekly window is still the limit, not
  the five-hour one.

## Time

| Measure | v3 run 1 | v3 run 2 | v2 |
|---|---|---|---|
| Agent time (`report`) | median 59 s, max 106 s | median 56 s, max 99 s | median 57 s, max 89 s |
| Wall time per group of 5 (slowest agent) | 60–113 s | 56–103 s | 45–93 s |
| Retry groups of 1 | 23 s | 17 s ×3 | none |
| **Child's wake delay** (last result → next group's first session) | **3.0–3.5 s** | **3.1–4.4 s** | 6.6–8.6 s |
| 50 talks | 14.7 min | 14.9 min | 13.4 min |

- **The wake delay is back to v1's 3–3.5 s.** PILOT_V2's guess holds: its
  doubling came from analysis scripts running on the machine during that
  run. This time nothing heavy ran during the runs.
- **Projection:** 1,183 groups × about (78 + 3.5) s ≈ **27 hours**, with no
  usage waits.
- Batch size 100 is fine.

## Reading the outputs (against §4)

The same 15 review ids, read in run 1, with run 2 noted where it differs.
Verdicts: G good, A acceptable, W wrong, — not generated.

| Talk | Group | lab | type | title | kicker | topics | preview | Q | stories | terms | Notes (run 2 differences in *italics*) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 119 | pre1971 | G | G | — | G | G | G | G | A | A | Same kicker as v1/v2. 7 stories, mostly scripture retold. P2 "war department message" is a general statement labelled `analogy`. 'all or none' is an odd term. *8 stories (adds the palm-branch mention); 3 topic case fixes.* |
| 687 | pre1971 | G | G | G | A | G | G | G | A | G | The `garbled` label is gone. Same title and kicker. Topics now include `priesthood` and `faith`. *Title "Five Fundamental Virtues of the Priesthood"; `virtue` back.* |
| 1267 | pre1971 | G | G | — | **A** | A | G | G | A | G | Kicker P4 "stick with the old ship": stands alone, better than v2's "this program". 9 stories, some borderline (P50 "had said", P78 a quoted remark). The largest request: 94,815. *Type `other` (A); kicker lead-in dropped; preview on home teaching.* |
| 2675 | 1970s–80s | G | A | — | G | — | G | A | G | G | `garbled` again. The 3 member accounts v2 dropped are back (8 stories). Q "Do I have to pay customs duties…" is near yes/no. *10 stories.* |
| 4791 | 1970s–80s | G | G | — | **G** | — | G | G | G | A | "brethren" dropped (v2 kept it). Story labels are lowercase. 2 six-word terms. |
| 4802 | 1970s–80s | G | G | — | A | — | A | G | G | A | Stock testimony kicker, as before. The preview covers P2–P3. *Preview "…testifies that God hears and answers prayer, that there is power in the priesthood…" (G); 7 questions.* |
| 5001 | 1990s | G | G | — | G | — | G | G | G | G | *Preview quotes "deformed bodies and warped minds" (A).* |
| 5322 | 1990s | G | G | — | G | — | G | G | G | G | *Kicker P39 "Heavenly Father is mindful of each one of us…" (G).* |
| 6068 | 1990s | G | G | — | — | — | G | G | G | G | |
| 7754 | 2010+ | G | G | — | — | — | G | G | A | G | The sports-fan "analogies" are back (P16, P19). *Preview dropped on the first try, given on retry.* |
| 8128 | 2010+ | G | G | — | — | — | — | G | G | A | Generic terms ('disabilities', 'depression'). *Adds a Good Samaritan story.* |
| 8536 | 2010+ | G | G | — | — | — | — | G | A | G | P8 "member who greets people sitting alone" is a mention. |
| 3130 | non-sermon | G | G | — | **G** (null) | A | G | G | A | G | Null under the sustaining decision. **Preview dropped on the first try**, given on retry; it describes what happened. Topics `sustaining` (2024+ name), `Spencer W. Kimball`. *Stories [] with a reason; preview "explains that…" (A).* |
| 3650 | non-sermon | G | G | — | **G** | — | A | G | G ([]) | G | Kicker P10 stands alone. The preview still says "teaches" and drops that the address was read for him (as v2). *1 story (the hospital stay).* |
| 525 | non-sermon | G | G (`prayer`) | — | **G** (null) | A | G | A | G ([]) | A | Null is right. Questions come from the prayer (4, advisory). *Preview "offers an invocation asking God to comfort…" (better).* |

**Outside the 15:**
- 5628's kicker turns a plea into a statement (A, all three runs).
- 620's run-1 kicker is a historical description (A).

My reading of all 50 in run 1 found:
- no W on preview or topics
- no invented story
- 10/10 non-sermons right (1231 `other` is A)

I found no W at all in v3's outputs. The defects are the four missing
previews, which the checks caught.

## Remaining changes (William's call)

**Prompt** (each would be prompt_version 4):

1. **Restore the label-driven preview line (required for the gates).** Put
   back v2's sentence in the input section, word for word: "**It is not the
   whole list:** your own labels can add a preview or a kicker (below), even
   when the official one is present and the field isn't in `generate`." Add
   to the labels section: "If you label the official preview `opening_lines`,
   `pull_quote` or `editorial_note`, return a generated preview."
   - Evidence: 4 of 56 v3 first tries dropped it, all short sessions, and
     each was a gate failure. v1 and v2 had 0 of 56 with these lines.
   - Costs about 40 words, which keeps v3 at v2's length if lines elsewhere
     are trimmed.
2. **Pleas and invitations (5628), optional.** Add an edit rule: "Keep an
   invitation or plea as one: keep 'I invite you to…' or 'My plea is that…',
   or make it a command ('Look carefully at our homes…'). Never turn it into
   a statement of what people will do."
   - Church 2023+ evidence: of the 10 official kickers whose source opens
     with a plea or invitation, 9 keep the lead-in. Examples: 8723 "I invite
     you to live the doctrine of Christ…", 8889 "I plead with you as
     disciples of Jesus Christ…", 8728 "My invitation is to act now…".
     1 makes it a command (8716 "…walk the path of covenants…"). 0 turn it
     into a statement.
   - Pilot evidence: 5628 did this in v2, run 1 and run 2, so the prompt is
     the cause, not chance. The "drop a lead-in such as 'I testify that'"
     edit reads as covering "My plea today is that".
3. **The lowercase topics line, optional.** Its loss brought back topic
   case slips (119 in run 2). validate fixes them, so this is cosmetic.

**Checks** (none is wrong; one fix is proposed, which is William's to take or
leave):

4. **validate fix: drop a `title: null` that isn't called for.** It has one
   right answer ("absent"), like the `preview: null` without paragraphs fix
   v1 added. Proven above: it turns 2009's run-2 retry from fail to pass and
   changes no other verdict among the five stored failures. Not applied
   here.

**The open points from the v3 build:**

5. **8752's quoted lyric phrase against "no lyric, even reworded".** The v3
   prompt allows a short quoted phrase inside the speaker's own sentence, and
   uses 8752 as one of its six examples: Joseph Smith was "blessed to open
   the last dispensation," and we are blessed that he did. That phrase is
   from the hymn "Praise to the Man".
   - **What each source says:**
     - William's decision: no lyric as a source, even reworded.
     - The prompt: a lyric is borrowed even reworded, but a short quoted
       phrase inside the speaker's sentence is fine.
     - The Church: 0 lyric kickers in 2023+, and 8752 is its own kicker.
     - The pilot: no v3 kicker used a lyric phrase in 100 answers. The only
       quoted phrase was 1267's (not a lyric).
   - **The difference between them:** in 4725 the whole claim was the song's,
     with no quotation marks. In 8752 the quotation marks show the borrowing,
     and the claim, "we are blessed that he did", is the speaker's.
   - **My recommendation:** no conflict; keep it. If William wants it
     explicit, add: "…fine, even from a hymn, when the sentence's claim is
     the speaker's own."
6. **1231, 2391, 3725: a citation only *before* the source.** All three kept
   the same own-words source as v2 in both runs (P6, P33, P10). The
   citation clause ("marks the words it closes") didn't push them off, so
   the clause works as written. No change needed.

## Before the full run: William decides

1. **Prompt change 1 (required):** v4 with the label-driven preview line
   restored, then a re-pilot. The failure is about 7% of first tries on the
   28 label-driven talks, so 50 talks once more would show it.
   - Option: also run v4 twice, as here. The noise floor above now lets one
     v4 run be read against v3's two.
2. **Changes 2–4:** the plea line, the topics case line, and the
   `title: null` validate fix. Each is optional.
3. **Point 5 (8752):** keep as is, or add the clarifying clause.
4. **Score the 15 talks below.**
5. **Pacing:** about one week's Pro allowance (95–115 seven-day points).
   Split it over two weeks or cap it per day.
6. **Batch size 100:** keep it (wake delay 3–4 s).
7. **The full `prepare`:** allowed since the control ran. Not run here.
8. **PRs #38, #40 and this one:** all unmerged, into `talk-metadata/build`.

## William's 15-talk review

The same 15 ids as before. Each talk's run-1 answer is in the appendix, with
run 2's differences under it. The records are:
- run 1: `/srv/projects/talk-metadata-history/pv3-run1/final/<id>.json`
- run 2: `/srv/projects/talk-metadata-work/final/<id>.json` (copies in
  `pv3-run2/`)
- v2: `/srv/projects/talk-metadata-history/pv2/final/<id>.json`

Score each field **G**, **A** or **W**; "—" means not generated.

| # | Talk | Group | What to look at | labels | type | title | kicker | topics | preview | questions | stories | terms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 119 | pre1971 | same kicker; 7–8 stories | | | — | | | | | | |
| 2 | 687 | pre1971 | generated title (two wordings) | | | | | | | | | |
| 3 | 1267 | pre1971 | kicker "stick with the old ship"; 9 stories | | | — | | | | | | |
| 4 | 2675 | 1970s–80s | member accounts back | | | — | | — | | | | |
| 5 | 4791 | 1970s–80s | kicker without "brethren" | | | — | | — | | | | |
| 6 | 4802 | 1970s–80s | stock-testimony kicker | | | — | | — | | | | |
| 7 | 5001 | 1990s | "delivers a message titled" | | | — | | — | | | | |
| 8 | 5322 | 1990s | "delivers a message titled" | | | — | | — | | | | |
| 9 | 6068 | 1990s | pull quote | | | — | — | — | | | | |
| 10 | 7754 | 2010+ | pull quote; preview dropped in run 2's first try | | | — | — | — | | | | |
| 11 | 8128 | 2010+ | summary: questions, stories, terms only | | | — | — | — | — | | | |
| 12 | 8536 | 2010+ | summary: questions, stories, terms only | | | — | — | — | — | | | |
| 13 | 3130 | non-sermon | **kicker null** (sustaining); preview dropped in run 1's first try | | | — | | | | | | |
| 14 | 3650 | non-sermon | kicker P10; preview says "teaches" | | | — | | — | | | | |
| 15 | 525 | non-sermon | **kicker null** (prayer) | | | — | | | | | | |

§6's human-review gates: under 10% wrong on preview and topics, zero
invented stories, and every non-sermon right. My own reading of all 50 found
no W on preview or topics, no invented story, and 10/10 non-sermons.

## Appendix: the 15 review talks' answers (run 1, with run 2's differences)

The format is as in PILOT_V2.md:
- The header gives the group, the record's state and attempt, the title, the
  speaker (`speaker_title`, surname; calling), the date, paragraphs and
  words.
- The `OFF` lines are the Church's own fields and `generate`.
- Then the labels and the generated fields with their paragraph numbers.
- Then the questions (each with its evidence paragraph) and the stories
  (paragraph, kind, label | quote).
- Then the terms, and any skips, advisories and fixes.
- "Run 2 differences" lists only what changed in run 2: labels, title,
  kicker, topics, preview, counts, the story paragraphs added or dropped,
  fixes and advisories.

### 119 [pre1971] final a1 | “He Is Risen from the Dead” | Albert E. Bowen (Elder Bowen; Of the Council of the Twelve Apostles) | 1944-04-09 | 50P 2576w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[26]: Christ's death and burial and resurrection from the dead bears fruit in the raising of all who die.
  src: So His death and burial and resurrection from the dead bears fruit in the raising of all who die.
TOPICS: ['Resurrection', 'Jesus Christ', 'death', 'hope']
PREVIEW P[26, 38]: Elder Bowen teaches that the resurrection of Jesus Christ is the foundation of faith and hope and assures that all who die will be raised.
Q P22: What can I hold on to when someone I love has died?
Q P50: What does the empty tomb mean for a parent who has lost a child?
Q P38: What is the resurrection of Jesus Christ, and why does it matter?
Q P46: Can the resurrection really happen if it goes against natural law?
Q P26: Will everyone who dies be raised from the dead?
Q P44: How can I know that Jesus Christ really rose from the dead?
S P2 analogy: mother receiving the war department letter | some home is not made desolate by receipt of a message from the war or navy department
S P3 scriptural: the angel's visit to Mary at Nazareth | the angel of God came to that mother at Nazareth
S P13 scriptural: townspeople drive Jesus from Nazareth | his own townspeople drove him out and through the city to the edge of the escapement
S P19 scriptural: women and the angel at the empty tomb | an angel who was seated upon the stone which had been rolled back from the door of the tomb
S P29 scriptural: Paul's light from heaven on the road | At midday, O king, I saw in the way a light from heaven, above the brightness of the sun
S P40 historical: Moody and the young preacher | the great evangelist, Mr. Moody, was asked by a young minister
S P49 scriptural: widow's only son raised at Nain | They were met by a funeral procession taking to his burial the only son of a widow
TERMS: ['empty tomb', 'grieving mothers', 'losing a son in war', 'bereaved parents', 'death of a child', 'mary at the tomb', 'paul before agrippa', 'natural law and miracles', 'rising from the dead', 'firstfruits of them that slept', 'all or none', 'triumph over death']
```

Run 2 differences:

```text
TOPICS: ['Resurrection', 'Jesus Christ', 'hope', 'death', 'faith']
PREVIEW P[48, 50]: Elder Bowen teaches that the resurrection of Jesus Christ is the foundation of faith and hope, offering every grieving mother the assurance that her child will be raised to live again.
questions 6→6; stories 7→8; terms 12→15
FIXES: ["topic 'Hope' spelled as the list has it: 'hope'", "topic 'Death' spelled as the list has it: 'death'", "topic 'Faith' spelled as the list has it: 'faith'"]
ADVISORIES: ["search term has 6 words (5 asked): 'hope after losing a loved one'"]
```

### 687 [pre1971] final a1 | Untitled | David O. McKay (None McKay; None) | 1954-04-03 | 19P 878w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics', 'title']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
TITLE: Five Fundamental Virtues for Priesthood Holders
KICKER P[8]: Honesty, a childish sincerity, honest in dealing with our fellow men, is the foundation of all character.
  src: The second is honesty, a childish sincerity, honest in dealing with our fellow men. It is the foundation of all character.
TOPICS: ['loyalty', 'honesty', 'faith', 'Articles of Faith', 'priesthood']
PREVIEW P[6, 13]: David O. McKay teaches priesthood holders that faith, honesty, loyalty, chastity and a willingness to serve are five fundamental virtues that belong with their sacred vow to do better.
Q P6: What five virtues should a priesthood holder live by?
Q P9: How can I stay loyal to my wife, family, and friends?
Q P8: How can dishonesty during the day affect my prayers at night?
Q P10: What happens to the Spirit of God when a man helps break up another man's family?
Q P16: What does the Thirteenth Article of Faith teach about living a good life?
S P11 personal: letters from broken-hearted wives | five or six letters that have come just this week from broken-hearted wives
TERMS: ['chastity', 'clean living', 'marital infidelity', 'breaking up a marriage', 'dishonest dealings', 'keeping covenants', 'answered prayers', 'withdrawal of the spirit', 'disillusioned members', 'general priesthood meeting', 'serving fellow men', 'stake quarterly conference', 'letters from wives']
FIXES: ["search term 'withdrawal of the Spirit' lowercased: 'withdrawal of the spirit'"]
```

Run 2 differences:

```text
title: 'Five Fundamental Virtues of the Priesthood'
TOPICS: ['virtue', 'honesty', 'loyalty', 'priesthood', 'Articles of Faith']
PREVIEW P[6, 8, 13]: David O. McKay teaches that faith, honesty, loyalty, chastity, and willingness to serve are five fundamental virtues that should go with a sacred vow to do better.
questions 5→5; stories 1→1; terms 13→14
```

### 1267 [pre1971] final a1 | The Correlation Program | Harold B. Lee (Elder Lee; Of the Council of the Twelve Apostles) | 1963-04-06 | 79P 6859w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[4]: We should remember that ours is the responsibility to "stick with the old ship" if we want to be brought safely back home.
  src: we should remember that ours is the responsibility to "stick with the old ship" if we want to be brought safely back home.
TOPICS: ['Church organization', 'priesthood authority', 'accountability', 'home teaching', 'curriculum']
PREVIEW P[13, 20]: Elder Lee teaches that priesthood holders are each accountable for their stewardship and should follow the prophet's inspired direction as the Correlation Program advances.
Q P14: How will I be held accountable for the way I use the priesthood?
Q P20: What should I do when I disagree with a decision from my Church leaders?
Q P58: What is home teaching and why does the Church have it?
Q P67: How do I prepare to be an effective home teacher?
Q P27: Why does the Church coordinate what is taught in its classes and programs?
Q P22: How is priesthood power shared between the Church president and local quorums?
S P2 historical: Dr. Fletcher's deaf father hears voice | While he was home and preparing to go back to his mission, he was stricken with deafness
S P17 historical: Brigham Young rebukes secret Kirtland scheming brethren | They made the mistake of inviting Brigham Young to one of these secret meetings
S P18 historical: President Clark learns when to stop counseling | He had always thought of the President of the Church as the
S P42 historical: Wendell Ashton's wife passes during meeting | It was word from his home that his lovely wife had just passed away
S P43 historical: Golden Kimball's about a third remark | He was asked on one occasion how many people worked in the Church Office Building
S P50 historical: Joseph F. Smith's general priesthood board remark | President Joseph F. Smith had said
S P75 historical: Joseph F. Smith and Penrose not too old | Brother Charles W. Penrose is eighty-two years of age
S P77 historical: Cecil Rhodes's dying words, so little done | who said in his last and dying words, after a lifetime of great accomplishments
S P78 historical: John Taylor recalls Prophet's trials remark | You have all kinds of trials to pass through
TERMS: ['stick with the old ship', 'stewardship', 'watch over the church', 'ward council', 'ward teaching', 'general priesthood board', 'auxiliary organizations', 'courses of study', 'priesthood power decentralized', 'counselors to the prophet', "prophet's inspired judgment", 'leadership training']
```

Run 2 differences:

```text
content_type: 'other' (Progress report on the Correlation Program, explaining its organization and charts.)
KICKER P[4]: Ours is the responsibility to "stick with the old ship" if we want to be brought safely back home.
TOPICS: ['Church organization', 'home teaching', 'priesthood authority', 'Church leadership', 'responsibility']
PREVIEW P[49, 73]: Elder Lee explains that the Correlation Program centers Church work on the home and the priesthood, with every holder of the priesthood expected to serve in home teaching.
questions 6→6; stories 9→9 (paragraphs added [4], dropped [78]); terms 12→12
```

### 2675 [1970s–80s] final a1 | The Time to Labor Is Now | Spencer W. Kimball (President Kimball; President of the Church) | 1975-10-03 | 63P 2926w

```text
OFF preview: We welcome you to this general conference, whether in the building or on the air. We convey to you our best wishes and our affection.
OFF kicker: None
OFF topics: ['abortion', 'family', 'loyalty', 'missionary work', 'morality', 'work'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=['garbled'] 
KICKER P[56]: There should be total chastity of men and women before marriage and total fidelity in marriage.
  src: there should be total chastity of men and women before marriage and total fidelity in marriage.
PREVIEW P[55, 56]: President Kimball teaches that God’s moral standards do not change, so members should keep total chastity before marriage and total fidelity within it.
Q P55: What does the Church teach about sex before marriage?
Q P46: What does the Church teach about abortion?
Q P39: How can my marriage stay happy and avoid divorce?
Q P35: Is it wrong to shop on the Sabbath day?
Q P15: How can planting a garden help my family with the cost of living?
Q P54: Do I have to pay customs duties when crossing national borders?
Q P40: Why isn't just calling on the Lord enough to enter the kingdom of heaven?
S P6 historical: sister who wept at the last session | The last session is so special. President Kimball said goodbye to the people.
S P9 historical: sister who walked with Sister Kimball | I walked with Sister Kimball. I told her I could hardly believe I was walking with her.
S P11 historical: Filipino family stranded by a flat tire | We were still having our journey when our back tire got flat, so we had to stop.
S P16 historical: Japanese brother's potato garden | Now I have planted a garden here in Japan, and my potatoes are doing well.
S P25 historical: little girl helping her daddy plant | I am helping my daddy plant a garden, and my little brother is cleaning the yard.
S P27 historical: rural family who tore down the barn | Following your advice, we appraised our lot and became ashamed of it.
S P29 historical: African administrator and the uprooted cedars | You will have to plant some cedars here.
S P51 personal: Vietnamese refugees building new lives | We have several hundred Vietnamese brothers and sisters who are building a new life among us.
TERMS: ['sabbath shopping', 'premarital chastity', 'sexual purity before marriage', 'preventing divorce', 'marriage budget', 'home gardens', 'vegetable gardens', 'customs duties honesty', 'pornography', 'permissiveness', 'local missionaries', 'vietnamese refugees', 'temple in tokyo', 'temple in sao paulo', 'moral standards']
```

Run 2 differences:

```text
PREVIEW P[32, 38, 56]: President Kimball teaches that members should live the moral standards of the Lord, refrain from Sabbath purchases, and keep their marriages faithful and happy.
questions 7→6; stories 8→10 (paragraphs added [10, 12], dropped []); terms 15→13
```

### 4791 [1970s–80s] final a1 | The Service That Counts | Thomas S. Monson (President Monson; Second Counselor in the First Presidency) | 1989-09-30 | 74P 2872w

```text
OFF preview: While driving to the office one morning, I passed a dry-cleaning establishment which had a sign by the side of the front door. It read, “It’s the Service That Counts.” I suppose in a highly competitive field such as the dry-cleaning business and many others, the differentiating factor which distinguishes one store from another is, in actual fact, service.
OFF kicker: None
OFF topics: ['charity', 'missionary work', 'self-esteem', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[7]: This is the service that counts—the service to which all of us have been called, the service of the Lord Jesus Christ.
  src: This is the service that counts, brethren—the service to which all of us have been called, the service of the Lord Jesus Christ.
PREVIEW P[2, 6, 24]: President Monson teaches that the service that counts is the Lord's service, which we give as we serve our fellow beings and bring souls unto Him.
Q P7: What kind of service counts most to the Lord?
Q P6: How can I serve my fellow beings and still serve God?
Q P13: How can I reach out to less active members and bring them back?
Q P22: What is the worth of a human soul?
Q P48: Does God still remember members who have been released from their callings?
Q P25: How can young men learn the joy of serving the Lord?
Q P41: Does the Lord notice the service I give to others?
S P1 personal: the dry-cleaning shop sign | I passed a dry-cleaning establishment which had a sign by the side of the front door.
S P3 scriptural: king benjamin's people pitched tents by the temple | Even a high tower had to be erected that the people might hear his words.
S P26 historical: youth serve widows at thanksgiving dinner | She had just returned from a dinner sponsored by her bishopric.
S P21 personal: brother child asks the worth of a soul | Brother Child left the stand and began to walk down the aisle
S P34 historical: joseph millett's flour for brother hall | One of the great missionaries of pioneer times was Joseph Millett
S P42 historical: the missionary photograph in japan | Let me share with you a wonderful experience which came to these grandsons of mine.
S P49 personal: clifton rooker called to the stand | Many years ago I was assigned to divide the Modesto California Stake.
TERMS: ['reach out to less active members', 'worth of souls', 'serving the least of these', 'care for widows and the elderly', 'youth service to widows', 'young men as examples', 'king benjamin', 'joseph millett', 'released church callings', 'unrecognized service', 'serving fellow beings', 'pioneer missionary']
ADVISORIES: ["search term has 6 words (5 asked): 'reach out to less active members'", "search term has 6 words (5 asked): 'care for widows and the elderly'"]
```

Run 2 differences:

```text
PREVIEW P[6, 7]: President Monson teaches that service to our fellow beings is service to the Lord, and that this is the service that counts.
questions 7→6; stories 7→7 (paragraphs added [35], dropped [34]); terms 12→12
```

### 4802 [1970s–80s] final a1 | Keep the Faith | F. Arthur Kay (Elder Kay; Released Member of the Second Quorum of the Seventy) | 1989-10-01 | 12P 820w

```text
OFF preview: My beloved brothers and sisters, this is indeed a challenge and an opportunity, a privilege that I had not anticipated and yet one of those great opportunities to do that which I have been called to do for the past five years—and that is to bear witness of our Lord and Savior, Jesus Christ.
OFF kicker: None
OFF topics: ['blessings', 'faith', 'testimony'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[12]: Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
  src: I bear you my witness that Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
PREVIEW P[2, 3]: Elder Kay teaches that God hears and answers prayer and that priesthood blessings bring great things into people’s lives.
Q P5: How can I keep my faith when I feel God has forgotten me?
Q P3: Can a priesthood blessing really help in a difficult medical situation?
Q P2: What is the power of the priesthood and what can it do in people’s lives?
Q P8: Is it enough to believe what my parents taught me about the gospel?
Q P11: How can I set a good example of faith for my family?
S P3 personal: the blessing for a child with Down’s syndrome | had been promised that the little child would be normal and healthy
S P5 historical: the blessing for Sharon with cystic fibrosis | there will come in your lifetime medical advances which will correct the problem
S P7 personal: the little boy taught by his parents | I was taught the story of the Restoration
S P10 family: grandchildren answering I will, Grandpa | Almost invariably there has come the response, “I will, Grandpa, I will.”
TERMS: ['priesthood blessing', 'power of the priesthood', 'answered prayer', 'feeling abandoned in illness', 'down syndrome', 'cystic fibrosis', 'medical advances', "parents' testimony", 'believing on the words of others', 'example to family', 'grandchildren', 'the restoration', 'first vision']
ADVISORIES: ["search term has 6 words (5 asked): 'believing on the words of others'"]
```

Run 2 differences:

```text
PREVIEW P[2, 3]: Elder Kay testifies that God hears and answers prayer, that there is power in the priesthood, and that great things happen in people's lives when it is exercised in his name.
questions 5→7; stories 4→4; terms 13→12
```

### 5001 [1990s] final a1 | The Moving of the Water | Boyd K. Packer (Elder Packer; Of the Quorum of the Twelve Apostles) | 1991-04-06 | 41P 2055w

```text
OFF preview: Elder Boyd K. Packer delivers a message titled "The Moving of the Water."
OFF kicker: None
OFF topics: ['Resurrection', 'adversity', 'disabilities', 'spirituality'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
  src: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
PREVIEW P[29, 38]: Elder Packer teaches that every body and mind will be restored in perfect frame, and that we must care for the handicapped in the meantime.
Q P7: Why are some children born with disabilities, and is it the parents' fault?
Q P20: Will people with disabilities be made whole after this life?
Q P35: How can I help families who care for a disabled family member?
Q P15: How do I teach my children to stop mocking people with disabilities?
Q P30: How can I keep going when caring for a disabled loved one feels overwhelming?
Q P27: How can I find peace about unfair suffering that seems permanent?
S P1 scriptural: the impotent folk at Bethesda | Now there is at Jerusalem by the sheep market a pool
S P8 scriptural: the man blind from his birth | As Jesus passed by, he saw a man which was blind from his birth.
S P14 family: teenagers mimicking a girl with palsy | One day some teenagers were picking fruit.
S P16 personal: classmates lifting a young man up steps | two strong young classmates gracefully lifted him up the steps.
S P17 personal: the girl hidden in her father's shoulder | a girl of ten who has palsy and is deaf
TERMS: ['special needs children', 'birth defects', 'suffering not caused by sin', 'mocking people with disabilities', 'family caregivers', 'pool of bethesda', 'healing in the resurrection', 'mental illness', 'cerebral palsy', 'deafness', 'premortal perfection', 'compassion for the disabled']
FIXES: ["search term 'pool of Bethesda' lowercased: 'pool of bethesda'"]
```

Run 2 differences:

```text
PREVIEW P[29, 34, 38]: Elder Packer teaches that deformed bodies and warped minds will be restored in perfect frame, and that until then we should look after the handicapped with compassion.
questions 6→7; stories 5→5; terms 12→12
```

### 5322 [1990s] final a1 | Spiritually Strong Homes and Families | Joseph B. Wirthlin (Elder Wirthlin; Of the Quorum of the Twelve Apostles) | 1993-04-04 | 39P 2461w

```text
OFF preview: Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."
OFF kicker: None
OFF topics: ['family', 'family home evening', 'home'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: If you will make your home a house of prayer and fasting, faith, learning and glory, and order, it can become a house of God.
  src: if you will make your home a house of prayer and fasting, faith, learning and glory, and order, it can become a house of God.
PREVIEW P[11, 38]: Elder Wirthlin teaches that homes become spiritually strong when families pray, have faith, learn the gospel, and keep order on the foundation of the Redeemer.
Q P11: How can I make my home a spiritually strong place for my family?
Q P14: How often should my family pray together?
Q P25: How do I hold family home evening in a way that strengthens my family?
Q P23: How can I teach my children the gospel at home?
Q P35: How can parents bring order and respect into the home?
Q P16: How do I keep my faith when I feel discouraged?
Q P10: What does it mean to build a family on the rock of Christ?
S P2 historical: Sister Beaumont and the winter storm | Sister Karen Beaumont described her feelings about the raging winter storms
S P17 scriptural: Nephi returning for the brass plates | In faith, Nephi returned to Jerusalem for the plates of brass
S P17 scriptural: Alma praying for his wayward son | Alma prayed in faith for the repentance of his wayward son
S P29 family: Mother's singing and story hour | Come, children, it is the singing and story hour.
S P32 personal: Dinner-table family home evening | When I was a boy, our family home evening took place at the dinner table
TERMS: ['gospel-centered home', 'parenting', 'parental authority', 'raising righteous children', 'single-parent families', 'children in crisis', 'storms of life', 'fortresses of righteousness', 'family storytelling', 'divorce', 'house of order']
```

Run 2 differences:

```text
KICKER P[39]: Heavenly Father is mindful of each one of us and wants our homes and our families to be spiritually strong.
PREVIEW P[9, 38]: Elder Wirthlin teaches that building gospel-centered homes on the Redeemer's foundation can shelter families from the storms of life.
questions 7→6; stories 5→5; terms 11→12
ADVISORIES: ["search term has 6 words (5 asked): 'shelter from the storms of life'"]
```

### 6068 [1990s] final a1 | Look to God and Live | Thomas S. Monson (President Monson; First Counselor in the First Presidency) | 1998-04-05 | 65P 2335w

```text
OFF preview: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF kicker: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF topics: ['Atonement', 'Holy Ghost', 'Jesus Christ', 'Resurrection', 'adversity', 'patience'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[12, 25, 41]: President Monson teaches that when life's trials burden us, we can find comfort in the gospel, the Savior's example, and the patience to endure.
Q P25: How do I cope when life keeps bringing me trouble?
Q P6: Why does God allow suffering and trials in our lives?
Q P13: How can I be more patient when I want my problems solved right away?
Q P26: How can I find peace when I feel alone and heartbroken?
Q P41: How can the Savior's example help me endure affliction?
Q P27: How do I recognize the Lord's comfort when I am going through hard times?
Q P7: What can I learn from Job's suffering?
S P1 family: the Splash Mountain ride at Disneyland | My wife and I a few years ago joined our children, their companions, and the grandchildren at Disneyland
S P7 scriptural: Job stripped of possessions and family | Shorn of his possessions, scorned by his friends, afflicted by his suffering, shattered by the loss of his family
S P29 scriptural: Elijah and the widow at Zarephath | In the midst of a terrible famine, drought, and the despair of hunger, suffering, and perhaps even death
S P43 scriptural: Jesus praying in Gethsemane | Then cometh Jesus with them unto a place called Gethsemane
S P54 scriptural: the Savior's death and resurrection | He was buried in a tomb. He rose on the morning of the third day.
S P56 historical: the Hilton children's graves in Samoa | Tragically, all three died in Samoa, and in 1895 the Hiltons returned from their mission childless.
S P57 historical: David O. McKay's visit to the graves | Elder McKay stopped in Samoa, accompanied by Elder Hugh J. Cannon.
TERMS: ['why me', 'suffering and tribulation', 'school of experience', 'mortal probation', 'balm in gilead', 'joy cometh in the morning', 'feeling alone', 'expecting instant solutions', 'gethsemane', 'job and suffering', 'elijah and the widow', 'language of the spirit', 'samoa graves', 'loss of a loved one']
```

Run 2 differences:

```text
PREVIEW P[12, 25, 41]: President Monson teaches that the gospel brings ultimate comfort in life's trials, and that patience and endurance, following the Savior's example, help us overcome.
questions 7→6; stories 7→6 (paragraphs added [], dropped [54]); terms 14→13
```

### 7754 [2010+] final a1 | Pride and the Priesthood | Dieter F. Uchtdorf (President Uchtdorf; Second Counselor in the First Presidency) | 2010-10-03 | 41P 2152w

```text
OFF preview: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF kicker: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF topics: ['humility', 'pride', 'priesthood', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[27, 31]: President Uchtdorf teaches that pride switches off priesthood power, while humility switches it on as we lose ourselves in service.
Q P30: How can I overcome pride and become more humble?
Q P21: How can I keep from becoming prideful when I receive praise or a calling?
Q P12: Why is pride called the original sin?
Q P8: What is the difference between being proud of my family and being prideful?
Q P27: How does pride affect the power of the priesthood?
Q P10: Why does pride make people envious or hostile toward others?
S P2 personal: hearing Benson's 1989 sermon on pride | I heard a timeless sermon by President Ezra Taft Benson
S P4 family: wife's smile at the talk topic | When I told my wife that this would be the topic of my talk
S P16 analogy: sports fans and hostility toward rivals | But I confess there are times when the lack of civility in sports is embarrassing.
S P19 analogy: God’s children wearing the same jersey | all of God’s children wear the same jersey
S P20 personal: driving President Faust to stake conference | One day I had the opportunity to drive President James E. Faust to a stake conference
S P33 analogy: the pen that never complained | The pen did not complain when I wanted to use red ink instead of blue.
TERMS: ['envy', 'vanity', 'selfishness', 'self-exaltation', 'sin of comparison', 'original sin', 'public image', 'sportsmanship', 'rivalry and hatred', "tool in the lord's hands", 'two great commandments', 'own press clippings']
```

Run 2 differences:

```text
attempt 2 (first try failed: preview must be returned (fields ['preview', 'preview_paragr…)
PREVIEW P[27, 30]: President Uchtdorf teaches that pride turns off priesthood power, while humility, found in thinking less about ourselves and serving others, turns it on.
questions 6→6; stories 6→5 (paragraphs added [], dropped [19]); terms 12→11
```

### 8128 [2010+] final a1 | Strengthened by the Atonement of Jesus Christ | Dallin H. Oaks (Elder Oaks; Of the Quorum of the Twelve Apostles) | 2015-10-03 | 33P 1807w

```text
OFF preview: Dallin H. Oaks testifies of the power of Christ’s Atonement to strengthen and help us in the pains, afflictions, and infirmities of mortality.
OFF kicker: Because of His Atonement, the Savior has the power to succor—to help—every mortal pain and affliction.
OFF topics: ['Atonement', 'Jesus Christ', 'addiction', 'disabilities', 'healing'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P14: How can I find strength to endure pain and affliction in mortality?
Q P7: Does Jesus Christ understand the suffering and heartaches I go through?
Q P5: Why did Jesus Christ suffer pains, sicknesses, and infirmities of every kind?
Q P29: How do I ask Jesus Christ for help when I am struggling?
Q P23: Can the Atonement help me overcome an addiction?
Q P22: Can the Savior help me cope with depression or a physical or mental disability?
Q P28: Is the Savior's help only for people who have made covenants, or for everyone?
S P23 historical: prisoner’s letter about Christ’s love | I know that our Savior is walking these halls, and I have often felt Christ’s love within these prison walls.
TERMS: ['succor', 'understanding our suffering', 'overcoming addiction', 'pornography addiction', 'disabilities', 'depression', 'singleness', 'emotional pain', 'mental health', 'rejection', 'enduring trials', 'asking for help']
```

Run 2 differences:

```text
questions 7→7; stories 1→2 (paragraphs added [32], dropped []); terms 12→14
```

### 8536 [2010+] final a1 | The Need for a Church | Dallin H. Oaks (President Oaks; First Counselor in the First Presidency) | 2021-10-02 | 25P 1648w

```text
OFF preview: President Oaks teaches the blessings of belonging to the Church of Jesus Christ.
OFF kicker: The scriptures clearly teach the origin and need for a church directed by and with the authority of our Lord, Jesus Christ.
OFF topics: ['Church attendance', 'Church membership', 'priesthood', 'service', 'unity', 'worship'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P15: Why do I need to go to church if I can be a good person on my own?
Q P16: Does going to church help me grow spiritually?
Q P12: How can I serve others through my church?
Q P7: What should I do when I'm offended at church or don't feel I learned anything?
Q P13: How does church attendance help parents raise children in the faith?
Q P6: What does the Bible teach about why Christ organized a church?
Q P21: What blessings come from being a member of the Church?
S P2 historical: Kenneth and Lucille who skip church | Kenneth and his wife, Lucille, are good people, honest and upright
S P8 historical: member who greets people sitting alone | I make a point of saying hello to people who sit alone
S P23 historical: Parley P. Pratt hearing Joseph Smith explain | I felt that God was my heavenly Father indeed; that Jesus was my brother
TERMS: ['why go to church', 'individual spirituality', 'sabbath worship', 'spiritual growth', 'membership councils', 'good works outside the church', 'fast offerings', 'helping hands', 'individualism', 'restored church', 'fulness of doctrine', 'covenant path']
```

Run 2 differences:

```text
questions 7→7; stories 3→3; terms 12→13
FIXES: ["search term 'should I go to church' lowercased: 'should i go to church'"]
```

### 3130 [non-sermon] final a2 | Revelation on Priesthood Accepted, Church Officers Sustained | N. Eldon Tanner (President Tanner; First Counselor in the First Presidency) | 1978-09-30 | 38P 1539w

```text
OFF preview: In early June of this year, the First Presidency announced that a revelation had been received by President Spencer W. Kimball extending priesthood and temple blessings to all worthy male members of the Church. President Kimball has asked that I advise the conference that after he had received this revelation, which came to him after extended meditation and prayer in the sacred rooms of the holy temple, he presented it to his counselors, who accepted it and approved it. It was then presented to the Quorum of the Twelve Apostles, who unanimously approved it, and was subsequently presented to all other General Authorities, who likewise approved it unanimously.
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker', 'topics']
labels: pv=opening_lines k=missing ct=sustaining rfs=False tp=[] 
KICKER: null
TOPICS: ['priesthood', 'revelation', 'sustaining', 'Church leadership', 'Spencer W. Kimball']
PREVIEW P[1, 8, 16]: President Tanner reads the revelation extending priesthood and temple blessings to all worthy male members and presents Church officers for a sustaining vote.
Q P8: Can a worthy man of any race or color be ordained to the priesthood?
Q P8: How can a worthy man receive the priesthood and the blessings of the temple?
Q P8: How is worthiness checked before a man is ordained to the priesthood?
Q P1: How does the Lord reveal His will to His prophet?
Q P15: What does it mean to be an emeritus member of the First Quorum of the Seventy?
Q P17: How are Church leaders sustained?
S P1 historical: counselors and apostles approve the revelation | he presented it to his counselors, who accepted it and approved it.
S P7 historical: leaders praying in the Temple Upper Room | spending many hours in the Upper Room of the Temple supplicating the Lord for divine guidance.
TERMS: ['priesthood for all worthy men', 'race or color priesthood', 'priesthood worthiness interview', 'temple blessings for all', 'emeritus general authorities', 'emeritus seventy', 'first presidency announcement', 'constituent assembly vote', 'raising right hand vote', 'upper room of the temple']
SKIPPED: {'kicker': 'Sustaining talk: a sustaining has no kicker.'}
```

Run 2 differences:

```text
TOPICS: ['revelation', 'priesthood', 'Spencer W. Kimball', 'Church leaders']
PREVIEW P[1, 8]: President Tanner explains that a revelation received by President Spencer W. Kimball extends priesthood and temple blessings to all worthy male members, and that all General Authorities have approved it.
questions 6→5; stories 2→0 (paragraphs added [], dropped [1, 7]); terms 10→10
```

### 3650 [non-sermon] final a1 | Remember the Mission of the Church | Spencer W. Kimball (President Kimball; President of the Church) | 1982-04-03 | 23P 1323w

```text
OFF preview: (Read by his personal secretary, D. Arthur Haycock)
OFF kicker: (Read by his personal secretary, D. Arthur Haycock)
OFF topics: ['mission of the Church'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=editorial_note k=editorial_note ct=read_for_speaker rfs=True tp=[] 
KICKER P[10]: Make these sacred principles an integral part of our lives: that is, to proclaim the gospel, to perfect the Saints, and to redeem the dead.
  src: make them an integral part of our lives: that is, to proclaim the gospel, to perfect the Saints, and to redeem the dead.
PREVIEW P[9, 10]: President Kimball teaches that proclaiming the gospel, perfecting the Saints, and redeeming the dead are three parts of one work that assists Heavenly Father and Jesus Christ.
Q P9: What is the mission of the Church?
Q P13: Why is regular temple attendance so important?
Q P19: How can I find help during personal trials and hard times?
Q P16: How can I be a better member missionary?
Q P17: How should I treat people who criticize the Church?
Q P14: Does the Lord still guide His Church when the world is full of troubles?
TERMS: ['temple building', 'genealogical research', 'regular temple attendance', 'member missionaries', 'responding to critics', 'love your enemies', 'peacemakers', 'wars and rumors of wars', 'family home evenings', 'trials and adversity', 'stay close to the lord', 'sabbath day observance']
SKIPPED: {'stories': 'No developed story: only brief personal references (P5 hospital stay, P14, P18) and quoted statements (P19, P20-21).'}
```

Run 2 differences:

```text
PREVIEW P[9, 10]: President Kimball teaches that the Church's three parts, to proclaim the gospel, perfect the Saints, and redeem the dead, are one work that helps Heavenly Father bring to pass immortality and eternal life.
questions 6→7; stories 0→1 (paragraphs added [5], dropped []); terms 12→14
```

### 525 [non-sermon] final a1 | Invocation | LeGrand Richards (Bishop Richards; Presiding Bishop of the Church) | 1951-04-07 | 7P 520w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=prayer rfs=False tp=[] 
KICKER: null
TOPICS: ['Heavenly Father', 'Church leaders', 'death']
PREVIEW P[2, 7]: Bishop Richards prays that those who mourn the loss of a worthy servant and prophet may be comforted and that his life may be honored.
Q P7: How do I pray for comfort when someone I love has died?
Q P5: How can I honor the life of someone I have lost?
Q P7: Why are those who mourn promised comfort?
Q P4: How can the Holy Spirit bring comfort to people who are grieving?
TERMS: ['comfort for those who mourn', 'loss of a loved one', 'tribute to a prophet', 'honoring a worthy servant', 'bearing the family name', 'posterity', 'blessed are they which do mourn', 'comfort and consolation', 'holy spirit poured out', 'grief and sorrow', 'keeping the commandments']
SKIPPED: {'kicker': 'A prayer has no kicker.', 'stories': 'The prayer tells no story or illustration.'}
ADVISORIES: ['likely_questions: 4 (5–8 asked)', "search term has 6 words (5 asked): 'blessed are they which do mourn'"]
```

Run 2 differences:

```text
TOPICS: ['death', 'prayer', 'prophets']
PREVIEW P[2, 7]: Bishop Richards offers an invocation asking God to comfort those who mourn and to bless services honoring the life of a worthy servant.
questions 4→5; stories 0→0; terms 11→10
```
