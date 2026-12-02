# Talk metadata re-pilot, prompt_version 4, one run (2026-12-02)

This is the §6 pilot under prompt_version 4, run once on the same 50 talks
(`/srv/projects/talk-metadata-measured/sample/pilot50.json`), key
`pilot-pv4-1`. It was read against v3's two runs and their noise floor, as
spec §6 "Gates under prompt_version 4" asks.

The loop is the same as v3's: T3 workflow `talk-meta` (v7, `PV = 4`, a
per-talk strict `returns` schema) → one `talk-batch` child → one Haiku 5.5
agent per talk, effort `high`, `full-access` → `raw/` → `validate` (keep or
discard by label) → `final/`.

- Spec: [GENERATION_SPEC.md](GENERATION_SPEC.md) §3–§5 (always-returned
  groups, keep/discard, `discarded`, schema_version 3), §6 "Gates under
  prompt_version 4", §8.
- The prompt: [prompt_v4.md](prompt_v4.md).
- Earlier results, all on unmerged PRs: v3 is PILOT_V3.md (PR #42), v2 is
  PILOT_V2.md (PR #40), v1 is PILOT_V1.md (PR #38).

**Verdict: every gate passes.**

| Gate | v4 | v3 run 1 | v3 run 2 |
|---|---|---|---|
| First try ≥ 48/50 | **50/50, pass** | 49/50 | 47/50 (fail) |
| No talk fails after its retry | **pass** (no retries) | pass | 2009 exhausted (fail) |
| Presence failures (`must be returned`) | **0** | 1 | 3 |
| In-session schema bounces (two submits) | **0** | 1 (5628) | 0 |
| Kicker source / story quote / topics on list | 0 / 0 / 14 of 14 | the same | the same |
| Largest request < 100k | **86,298** (119); 1267 85,176 | 94,815 (1267) | 91,763 (1267) |
| Labels (`score-labels`) | 37/0 preview, 20/0 kicker | the same | the same |
| Non-sermons right | 10/10 | 10/10 | 10/10 |
| Discarded values never kept (§6 measure 5) | **0 violations** | n/a | n/a |

**The fixed shape did what it was for.**
- Every one of the 50 answers returned both groups on the first submit, so
  no presence failure occurred.
- T3's strict per-talk schema never had to send an answer back. So **the
  new safety net caught nothing this time, because nothing reached it.**
  Its proof is still the one in spec §6: the 6 stored v3 presence failures
  are rejected by the real Effect schema in T3 run `pv4-schema-1`.
- Under v3, 4 of 104 first tries (3130 r1; 2009, 5924 and 7754 r2) dropped
  the preview their label called for, and two answers returned an unasked
  `title: null`. Under v4 all four of those talks returned the preview, and
  no answer returned an unasked key.
- 2009 passed on its first try, which removed v3 run 2's stale
  `failed/2009.json`.

**Code decided what to keep, and it followed the labels.**

| Discard | Count | Talks |
|---|---|---|
| Kicker on a `quote` talk | **16** (all non-null) | 5924, 6059, 6068, 6152, 6160, 7754, 7837, 7852, 8100, 8128, 8130, 8132, 8159, 8393, 8536, 8037 |
| Preview on a `summary` talk | **9** (all non-null) | 8100, 8128, 8130, 8132, 8159, 8393, 8536, 8037, 8293 |
| Kicker of a sustaining/prayer talk | **0** | Haiku returned null with a reason itself on 525, 3130 and 8293 |

Every label is right (37/0, 20/0), so every keep or discard is right.

**What v4 changed beyond v3's noise floor:**
- Topics and search terms each cross the 1-SE line, by 1.4 and 1.5 SE (2 of
  22 fields; about 3.5 would cross by chance).
- Stories rose and questions fell, each by about 0.4 per talk, against both
  v3 runs. Those moves are real for this run, but the prompt doesn't change
  stories or questions.
- Kickers, previews and labels are within the noise.
- The affected set holds:
  - 4725 has no lyric. It moved from P38 to P14, still the speaker's own
    words.
  - 525, 3130 and 8293 are null.
  - 1815, 2838 and 3650 are unchanged.
- Kicker sources: **29 / 0 / 1 / 1 / 0 / 3 of 34**, the same as both v3
  runs.

**Cost:** $0.0171 per talk, which sits between v3's $0.0175 and $0.0158.
The output-token median is 12,553, against v3's 13,299 and 12,597. Both are
within v3's own run-to-run difference.
- **(c) is real but local.** On the 17 summary/quote talks, which now
  write a preview or kicker that gets discarded, output rose by about
  **+2,200 tokens per session (+20%)**: +1,972 ± 660 against run 1 and
  +2,371 ± 670 against run 2, while v3's own run-to-run difference is
  +399 ± 532.
- About 37% of the full corpus is in that group. That makes about **+6–7%
  output overall**, an estimate (see "Cost").

## The run

| | v4 |
|---|---|
| Key | `pilot-pv4-1` |
| Payload | `{"ids": <the 50>}` |
| Parent run | `b63e9613aeed74381edadb826e3e864f`, completed |
| Child run | `fb4ec9c84a5436952d1f893fde5f06da`: 50 talks, 0 retries |
| First group start → last agent end (UTC, 2 Dec) | 02:43:14 → 02:57:14, **14.0 min** |
| Agent sessions | 50 |
| Outright agent failures, `usage_blocked`, `quality_stop`, `save_failed`, parked talks | none |

No question for a person and no pause came up.

**Before the run, checked:**
- The stable worktree `/srv/projects/lds-sci-mcp-talk-metadata` is clean at
  `caefc07`, the merge of #43.
- `~/.t3/workflows/talk-meta.ts` is byte-identical to the repo copy, and the
  server has `talk-meta@7`.
- `talk_metadata.py version` reports `api 5, prompt_version 4,
  schema_version 3`.
- `next --ids <the 50>` gave 50 pending, and the manifest names
  `prompt_v4.md`.
- The no-agent path check `orch-pathcheck-pv4-1` had completed (done 0).
- `runs-before.txt` was written.
- No workflow run was running or waiting. Two Claude sessions were open:
  this analysis session and the thread that launched it, which was idle.

**After the run:** `report --ids <the 50>`, `score-labels --ids <the 50>`,
copies of the 50 `final/` records, the child-run log and the usage readings
are in `/srv/projects/talk-metadata-history/pv4-run1/`. The originals stay in
the work folder, and `failed/` is now empty.

Nothing was changed while the run was live: not the workflow, prompt,
script, inputs or labels. Progress was followed every 150 s with `report`
and `t3 workflow list` only. No database was written, Weaviate wasn't
touched, and no Haiku session ran beyond these 50.

**Usage meter** (`rate_limit_info` in the provider logs; it includes this
Opus session):

| When | Five-hour | Seven-day |
|---|---|---|
| Before (02:43 UTC) | 0.19 | 0.26 |
| First reading inside the run (02:43:21) | 0.20 | 0.26 |
| After (02:59 UTC) | 0.26 | 0.28 |

The five-hour window resets at 07:10 UTC on 2 Dec, and the seven-day one at
04:00 UTC on 8 Dec.

## §6 mechanical gates

"First try" means no `validate` error. Advisories, fixes and discards don't
count against it.

| Gate | Target | v4 | v3 run 1 | v3 run 2 |
|---|---|---|---|---|
| Schema-valid on the first try | ≥ 48/50 | **50/50**, pass | 49/50 | 47/50 |
| No talk fails after its retry | 0 | **0**, pass (no retries) | 0 | 1 |
| Kicker source check | 100% | 0 failures in 34 kept kicker answers (31 kickers, 3 null) | 0 in 34 | 0 in 34 |
| Story quote check | 100% | 0 failures in **208** stories | 0 in 187 | 0 in 186 |
| Topics all on the list | 100% | 14/14 (no case fixes) | 14/14 | 14/14 (3 case fixes) |
| Largest request < 100k | record | **86,298, 119** | 94,815, 1267 | 91,763, 1267 |
| Labels (`score-labels`) | ≥ measured | 37/0, 20/0 | 37/0, 20/0 | 37/0, 20/0 |
| Non-sermons right | 10/10 | 10/10 | 10/10 | 10/10 |
| Time per talk, wake delay | record | see "Time" | | |

**The largest request** fell from 94,815 / 91,763 (1267 in v3) to 85,176
for 1267. 119 is now the largest, at 86,298. The input sizes are unchanged
and the prompt is 63 words shorter, so the last request's size moves mostly
with how much thinking it carries. The four largest under v4 are 119
86,298, 1267 85,176, 288 82,759 and 620 79,856. The margin to 100k is
13.7k, the widest since v1.

### Advisories (17 in 16 talks; v3: 14 / 10)

| Kind | Count | Talks |
|---|---|---|
| Search term of 6–8 words | 16 | 119 (7), 722 ×2, 4791, 5001, 5322, 5924, 6059, 6068 ×3, 6152 (7), 6160, 8393, 1231 (8: 'home is the basis of a righteous life', as v3 run 2), 5266 |
| likely_questions 1–4 | 1 | 2777 (4) |

As in v3, the long terms are mostly scripture phrases people search by ('is
there no balm in gilead', 'weeping may endure for a night', 'turn the hearts
of the fathers').

### Fixes validate made

- 2 lowercased search terms: 1267 'watch over the Church' and 5266 'you are
  important child of God'.
- **No topic case fixes.** v3 run 2 needed 3, on 119. v4 restored the line
  "Most names are lowercase…", and the slip didn't recur.
- 25 discard lines, one per discarded group (below).
- No "validate gave skipped the reason" line. All three sustaining/prayer
  talks gave their own kicker reason (decision (a)).

### Discards (§6 measures 4 and 5)

`report`'s `discards`:

| Field: reason | Count | Non-null | Talks |
|---|---|---|---|
| kicker: official kicker labelled 'quote': the Church's kicker stands | 16 | 16 | 5924, 6059, 6068, 6152, 6160, 7754, 7837, 7852, 8100, 8128, 8130, 8132, 8159, 8393, 8536, 8037 |
| preview: official preview labelled 'summary': the Church's preview stands | 9 | 9 | 8100, 8128, 8130, 8132, 8159, 8393, 8536, 8037, 8293 |

**This is exactly what the spec expected:**
- a kicker for each `quote` talk (the measured labels have 16)
- a preview for each `summary` talk (9)
- no sustaining/prayer kicker to discard, since all three returned null

8293 has no official kicker (`missing`), so its kicker group is kept, and
kept null.

**Measure 5, checked on every final record** (scratch `v4check.py`):
- no kept preview where the label is `summary`
- no kept kicker where it is `quote`
- every kept group present where the label calls for it
- 525, 3130 and 8293 each have `kicker`, `kicker_source` null and
  `kicker_paragraphs` `[]`
- no kept `topics` or `title` outside `generate`

**0 violations.**

## Failures, every one

**None.** No `validate` error on any first try, no retry, no agent failure.
Nothing to classify as a prompt gap, a Haiku slip, a code bug or a wrong
check.

### In-session schema bounces

Per spec §3, the per-talk `returns` schema lets T3 send a wrong shape back
inside the agent's own session. A bounce shows up as two
`t3_submit_output` calls in one session.

From the provider logs (`events.workflow-*.log`, scratch `logs4.py`, which
pairs each submit with its tool result):
- **50 sessions, 50 submits.**
- Every submit's result was the run id, not an error.
- **0 bounces.**

So the schema had nothing to catch: every agent returned the fixed shape the
first time. Under v3, run 1 had one double submit (5628), with an optional
schema.

**Why there was nothing to catch:** the prompt no longer asks Haiku to work
out from its own labels which groups to return. Every v3 presence failure
came from that step:
- the four dropped previews, all short sessions of 2.4–4.0k output tokens
- the unasked `title: null`

The shortest v4 session was 5,069 tokens, against v3's 4,038 and 2,370. The
schema is the backstop if the prompt alone ever fails.

## Label check (`score-labels --ids <the 50>`)

| | v4 final = all attempts | v3 run 1 final | v3 run 2 final |
|---|---|---|---|
| Preview kind | **37 agree, 0 disagree** | 37 / 0 | 37 / 0 |
| Kicker kind | **20 / 0** | 20 / 0 | 20 / 0 |

The confusion matrix:
- preview: opening_lines 12/12, editorial_note 8/8, pull_quote 8/8,
  summary 9/9
- kicker: quote 16/16, editorial_note 4/4

There are no disagreements to read. `input_changed_since_measured` lists the
same five as before (8100, 8128, 8130, 8132, 8037). Those five were read by
hand: each label matches the official text. All four previews are
third-person summaries, and all five kickers are lines from the talk.

**Labels now decide what is kept, so a wrong label would lose or wrongly
keep a field.** None was wrong here: 57 of 57 labelled official fields agree with the
measured labels, as in v2 and both v3 runs. The 12 talks with neither
official field get `missing`, which the input decides.

**Content type,** read by hand:
- **1267** ("The Correlation Program", Lee 1963) is `other`: "Progress
  report on the Correlation Program, framed by a priesthood-responsibility
  message." That's the same as v3 run 2, while v3 run 1 and v2 said
  `sermon`. It's a developed message, so `sermon` is right. **A.** The
  label switches nothing off, and both groups are kept because the official
  fields are missing.
- **1231** is `report`, like v2 and v3 run 2 (v3 run 1 said `other`). A.
- The rest of the non-sermons are as in v3:
  - 525 `prayer`
  - 2838 `report`
  - 3130 and 8293 `sustaining`
  - 3650 and 3725 `read_for_speaker`, with the flag set
  - 8037 `brief_remarks`
  - 2301 and 5266 `sermon`
- **10/10.**
- `text_problems` are as in v3: 189 `mostly_quotation`, 2675 `garbled`,
  1231 `truncated`.

## v4 against v3, beyond the noise floor

Paired, talk by talk, on all 50 (§6 measure 2). For each field the table
gives:
- **r1~r2:** the agreement between v3's two runs (the noise floor)
- **v4~r1 and v4~r2:** v4's agreement with each v3 run
- **diff** = (r1~r2) − mean(v4~r1, v4~r2), with its SE over the talks

A positive diff larger than its SE means v4 moved the field further from v3
than v3 moves from itself. Run 2's 2009 is its stored second answer, as in
PILOT_V3. Scratch script: `noise.py effect4`.

| Field | r1~r2 | v4~r1 | v4~r2 | diff ± SE | n |
|---|---|---|---|---|---|
| content_type | 0.96 | 0.96 | 1.00 | −0.02 ± 0.01 | 50 |
| official preview / kicker kind, read_for_speaker, text_problems | 1.00 | 1.00 | 1.00 | 0 | 50 |
| kicker null or not | 1.00 | 1.00 | 1.00 | 0 | 34 |
| kicker paragraphs | 0.76 | 0.74 | 0.82 | −0.02 ± 0.07 | 34 |
| **kicker source** | **0.59** | **0.56** | **0.59** | +0.02 ± 0.06 | 34 |
| kicker source, near | 0.71 | 0.65 | 0.71 | +0.03 ± 0.06 | 34 |
| kicker text similarity | 0.80 | 0.77 | 0.80 | +0.02 ± 0.04 | 34 |
| preview null or not | 1.00 | 1.00 | 1.00 | 0 | 41 |
| preview paragraphs | 0.54 | 0.51 | 0.51 | +0.04 ± 0.06 | 41 |
| preview text similarity | 0.59 | 0.67 | 0.60 | −0.04 ± 0.02 | 41 |
| topics | 0.75 | 0.70 | 0.63 | **+0.08 ± 0.06** | 14 |
| question count equal / within 1 | 0.44 / 0.94 | 0.44 / 0.92 | 0.40 / 0.86 | +0.02 / +0.05 | 50 |
| question evidence | 0.55 | 0.57 | 0.54 | −0.00 ± 0.03 | 50 |
| story count equal | 0.52 | 0.58 | 0.54 | −0.04 ± 0.07 | 50 |
| story paragraphs | 0.78 | 0.81 | 0.82 | −0.04 ± 0.03 | 50 |
| search term count within 2 | 0.90 | 0.90 | 0.92 | −0.01 ± 0.05 | 50 |
| search terms | 0.23 | 0.21 | 0.22 | **+0.02 ± 0.01** | 50 |

**Kickers and previews on the label-driven talks are within the noise.** v4
picks the same kicker source as a v3 run as often as v3's runs agree with
each other (0.56 / 0.59 against 0.59). The preview text is, if anything,
closer to v3 than v3 is to itself. The label-driven previews (the 28
opening_lines, pull_quote and editorial_note talks) are all present and
read as before.

**Two fields cross 1 SE**, but neither is large:
- **Topics:** +0.08 ± 0.06 on 14 talks, 1.4 SE. v3 against v2 crossed by
  the same amount (+0.07 ± 0.05). Topics agree only 63–75% between any two
  runs, and the restored lowercase line can't change which topics are
  chosen, only their case.
- **Search terms:** +0.02 ± 0.01, 1.5 SE. Terms share about a fifth with
  any other run either way.

With 22 fields tested, about 3.5 would cross 1 SE by chance. **Neither is a
v4 effect I'd act on.**

**Counts moved, against both v3 runs, by more than v3's own difference:**

| Per talk | v4 − r1 | v4 − r2 | r1 − r2 (noise) | Totals v4 / r1 / r2 |
|---|---|---|---|---|
| stories | **+0.42 ± 0.24** | **+0.44 ± 0.20** | +0.02 ± 0.15 | 208 / 187 / 186 |
| questions | **−0.38 ± 0.14** | **−0.40 ± 0.16** | −0.02 ± 0.12 | 287 / 306 / 307 |
| search terms | −0.46 ± 0.20 | −0.10 ± 0.20 | +0.36 ± 0.21 | 603 / 626 / 608 |

- **Stories +21.** Most of the rise is three talks:
  - **119 has 15 stories** (v3: 7 / 8). Bowen's short retelling of
    Christ's life is split into one story per clause: the temptation, the
    palm branches, the crowd trying to crown Him king, followers leaving
    over hard doctrines, the crucifixion. Every quote is exact, and none is
    invented, but several are mentions rather than retold stories. **A.**
  - **620 has 11** (6 / 6).
  - **2301 has 8** (6 / 5).

  Without 119 the rise is about +0.27 per talk. The stories instructions
  are word for word v3's. Stories have now risen twice in a row (v2 166 →
  v3 187 / 186 → v4 208), so this is worth watching, but one run can't say
  whether v4 caused it.
- **Questions −19,** back to v2's level (289). Most talks lost about one,
  and 525 lost all of them (below). Every talk but 525 is within 5–8,
  except 2777 (4, advisory). The questions instructions are word for word
  v3's.
- **Neither count change comes from a v4 prompt line,** since the
  questions and stories sections are unchanged. Possible causes:
  - attention moved, now that every talk also writes a preview and kicker
  - chance in a single run (the effect is about 2–3 SE)

  A second v4 run would settle it. Neither moves a gate or the reading
  verdicts.

**Kickers, talk by talk** (the 27 rewrite-only kicker talks; v3 run 1 / run
2 → v4):

| Talk | v4 | Against v3 | Verdict |
|---|---|---|---|
| **5628** | P23 "Each of us will look carefully at our homes…", from "My plea today is that each of us will…" | the same as run 2; plea → statement in **v2, v3 r1, v3 r2 and v4** | **not fixed** (no plea line in v4, as decided). A. |
| 687 | P8 "If you have dealt honestly, the Lord will hear and answer your true feelings." | new line, same paragraph (v3: "Honesty … is the foundation of all character") | G: a promise in his own words |
| 620 | P19 "A great work of any sort could only be achieved by the power of some ideal, and it is high ideals in the conduct of life that survive." | v2's line ("They knew that" dropped) | G (run 1's historical line is gone) |
| 722 | P11 "This work must be done for all of our ancestors before we can be sure of our salvation." | run 2's paragraph, a different sentence | A: "This work" leans on the sentence before (temple and family history work) |
| 2777 | P20 "If we live righteously, the Holy Spirit will be our companion and guide in making these important decisions." | new (v3: P2 / P21) | G |
| 5001 | P20 "If healing does not come in mortal life, it will come thereafter." | new (v3: P39 / P30) | G, 12 words |
| 5395 | P25 "As we shoulder this great responsibility, the Lord will magnify our efforts and He will magnify our missionaries." | new | G |
| 5322 | P38 "If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries." | v2's line | G |
| 4806 | P37 "Part of what it means to be a Latter-day Saint is to know within your soul your eternal worth." | run 2's line, trimmed | G |
| 2301 | P2 "There exists this eternal law that each human soul… will shape his own destiny." | run 2's paragraph (v1's line) | G |
| 5266 | P2 "Since I have accepted Jesus Christ, I know that we will find true happiness…" ("him" named) | run 2's paragraph, an earlier clause kept | A: keeps "I know", which is fine in the speaker's voice |
| 288 | P37 "The best way to honor the pioneers is to emulate…" | the same paragraph ("But" dropped) | G |
| 1208, 1267, 4704 | the same source as one v3 run | | G / A (1267) / G |
| the other 13 (119, 189, 1575, 2009, 2391, 2675, 3162, 4791, 4802, 5552, 1231, 3725 and 5628 above) | the same source as both v3 runs | | as in v3 |

No kicker invents words, names a pronoun wrongly, or uses a lyric or a
quotation. 4791's "brethren" is dropped, as in v3.

## The affected set (525, 3130, 8293, 4725, 1815, 2838, 3650)

| Talk | v3 r1 / r2 | v4 | Verdict |
|---|---|---|---|
| **4725** (Benson to the children, 1989) | P38 "Angels will minister unto you also…" (both) | **P14 "When you make mistakes, your Heavenly Father still loves you. So pray to Him, and He will help you try again to do right."** | **G. No lyric.** P14 is Benson's own counsel on prayer, unquoted. The v2 lyric hasn't come back in three runs. |
| **3130** (1978 revelation + sustaining) | null (both) | **null**, "A sustaining has no kicker." | **G.** Haiku returned null itself, so **nothing was discarded** and validate had nothing to fill. The preview on the **first try** (v3 r1 dropped it): "President Tanner announces that all worthy male members of the Church may be ordained to the priesthood, then presents Church officers for a sustaining vote." It describes what happened. G. |
| **8293** (2018 solemn assembly) | null (both) | **null**, "A sustaining has no kicker (rule 5)." | **G.** Nothing discarded from the kicker. The generated preview **is discarded**, because the official one is a `summary`: "President Eyring presents the names of the First Presidency and Quorum of the Twelve Apostles for a sustaining vote, explaining how members vote by quorums and groups." It would have passed every check. |
| **525** (invocation) | null (both) | **null**, "A prayer has no kicker." | **G.** Nothing discarded. **Questions are `[]`** this time, with the reason "The prayer asks for comfort for mourners but teaches no answer to a searcher's question…". v1–v3 gave 4–5 questions taken from the prayer ("How do I pray for comfort when someone I love has died?"). Both are allowed by rule 4. **A**: the earlier questions were useful. |
| **1815** | P36 the closing testimony (both) | the same | G: the speaker's own words |
| **2838** | P19 "Let us remember the spirit of this glorious celebration…" (both) | the same | A (unchanged): the report's own invitation, counted as an occasion line |
| **3650** | P10 "Make these sacred principles an integral part of our lives…" (both) | the same | G: the speaker's own words, "them" named |

**For 3130, 8293 and 525 the kept kicker is null, and Haiku wrote
nothing to discard.** The code rule (never keep a sustaining or prayer
kicker) is the backstop. It wasn't needed here, but it was proven on 12
stored and mutated answers (spec §6).

## Kicker sources across all kept kickers

Classified by reading each source in its paragraph, with the categories of
[measurements/kicker_sources_2023plus.md](measurements/kicker_sources_2023plus.md):

| Source | v4 (34) | v3 run 1 (34) | v3 run 2 (34) | v2 (34) | Church 2023+ (268) |
|---|---|---|---|---|---|
| The speaker's own unquoted words | **29** | 29 | 29 | 30 | 258 |
| Quoted material (scripture, another person, a hymn or song, a letter) | **0** | 0 | 0 | 1 (4725 song) | 1 (8652) |
| A speaker sentence with a short quoted phrase | **1** (1267 "stick with the old ship") | 1 | 1 | 0 | 8 |
| An occasion or procedural line | **1** (2838) | 1 | 1 | 2 | 3 |
| A line addressed to God | **0** | 0 | 0 | 0 | 0 |
| null with a reason | **3** (525, 3130, 8293) | 3 | 3 | 2 | |

**Identical to both v3 runs.** No kicker used a lyric phrase, so the 8752
point (below) didn't arise.

## The discarded kickers and previews

All 25 are non-null, and they read like real answers. Haiku didn't treat
them as throwaways.

**Would they have passed?** Each record's discarded values were put back,
the label flipped so that validate keeps them (`summary` → `pull_quote`,
`quote` → `editorial_note`), and the record run through `evaluate`
(scratch `discheck.py`, read-only). **All 17 talks, 25 groups: no error.**
The only notes were search-term advisories already on the record.

**A sample, against the official field:**

| Talk | Official | Discarded |
|---|---|---|
| 7754 kicker | "Pride is a switch that turns off priesthood power. Humility is a switch that turns it on." | the same, word for word (P27) |
| 6160 kicker | "We have been promised the constant companionship of the third member of the Godhead…" | the same, word for word (P5) |
| 8393 kicker | "Through the incessant din and drumbeat of our day, may we strive to see Christ at the center…" | the same, word for word (P20) |
| 6068 kicker | "Whenever we are inclined to feel burdened down…, let us remember that others have passed the same way…" | the official line, lead-in dropped (P12) |
| 5924 kicker | "…passionate in our belief and in our commitment to Jesus Christ and His plan." | the official line, "and His plan" dropped (P18) |
| 8536 kicker | "The scriptures clearly teach the origin and need for a church…" | P25 "The fulness of doctrine and its saving and exalting ordinances are available only in the restored Church." |
| 8037 kicker | "As we listen, may our hearts be touched and our faith increased." | P8 "We reaffirm that missionary work is a priesthood duty…" (a weak, procedural line, and rightly unused) |
| 8128 preview | "Dallin H. Oaks testifies of the power of Christ's Atonement to strengthen and help us…" | "Elder Oaks teaches that Christ's Atonement gives all who ask Him the strength to bear every mortal pain and affliction." |
| 8132 preview | "President Henry B. Eyring reminds priesthood holders that priesthood service is about helping…" | "President Eyring teaches priesthood holders that they are not alone in their callings, because the Lord adds His power…" |
| 8159 preview | "Elder Snow teaches about the importance of humility…" | "Elder Snow teaches that humility is essential to gaining the blessings of the gospel, enabling repentance and stronger family relationships." |

- **5 of the 16 discarded kickers repeat or trim the official kicker.** The
  v4 prompt has no "don't restate an official field" line (it's in the spec,
  rule 2, but not in the prompt), and Haiku was told to always return a
  kicker. Since these are never kept, it costs only the tokens.
- **Did the kept fields suffer?** No sign of it:
  - The labels on these 17 talks are all right.
  - Their kept questions, stories and terms read as before: 6–7 questions
    each, and no W among 6068, 7754, 8128 and 8536 in the reading below.
  - Their per-field agreement with v3 is inside the noise.
  - They spend about 2,200 more output tokens, and their kept fields are
    no worse.

## Questions

- **Dated-fact questions: none** in 287 questions (the same pattern search
  as PILOT_V3, plus reading).
- **Counts:** v4 287, against v3 306 / 307 and v2 289 (−0.39 per talk,
  above).
  - 525: 0, with a reason (v3: 4 / 5).
  - 2777: 4, advisory.
  - 189: 8 (v3: 6 / 6).
- The near-yes/no question in 2675 is gone. It's now "How can I stay honest
  when crossing borders with purchases?"

## Cost: output tokens and decision (c)

| | v4 | v3 run 1 | v3 run 2 |
|---|---|---|---|
| Median, all sessions | **12,553** | 13,299 | 12,597 |
| Median, first tries | 12,553 | 13,325 | 13,153 |
| Min / max | 5,069 / 24,294 | 4,038 / 24,627 | 2,370 / 23,555 |
| API-equivalent cost, run (not billed; Pro) | **$0.854** (50 sessions) | $0.876 (51) | $0.791 (53) |
| Per talk | **$0.0171** | $0.0175 | $0.0158 |
| Requests per session | 4 (all 50) | 4 (50), 3 (1) | 4 (51), 3 (2) |

**Paired first tries, all 50 talks** (mean per talk ± SE):

| | Output tokens | Cost |
|---|---|---|
| v4 − run 1 | −181 ± 562 (higher on 21/50) | −$0.0002 ± 0.0004 |
| v4 − run 2 | +436 ± 546 (26/50) | +$0.0018 ± 0.0004 |
| **run 1 − run 2 (noise)** | **+617 ± 479** | **+$0.0020 ± 0.0004** |

**Overall, v4 costs the same as v3.** It lands between v3's two runs on
tokens and on cost, and both gaps are smaller than v3's own run-to-run gap.

**Decision (c): the talks that now write a value to discard.**

| Talks | n | Output, v4 − r1 | v4 − r2 | r1 − r2 (noise) | Medians v4 / r1 / r2 |
|---|---|---|---|---|---|
| **summary or quote** | 17 | **+1,972 ± 660** (11/17 higher) | **+2,371 ± 670** (14/17) | +399 ± 532 | 12,038 / 10,957 / 10,106 |
| summary (writes a preview to discard) | 9 | +3,227 ± 798 | +3,624 ± 742 | +397 ± 830 | 12,306 / 8,675 / 9,173 |
| quote (writes a kicker to discard) | 16 | +2,105 ± 688 | +2,230 ± 697 | +125 ± 485 | 12,172 / 10,995 / 10,157 |
| neither | 33 | −1,290 ± 713 | −560 ± 696 | +730 ± 678 | 12,939 / 14,698 / 15,068 |

| Cost per talk | v4 − r1 | v4 − r2 | r1 − r2 (noise) |
|---|---|---|---|
| summary or quote | +$0.0013 ± 0.0005 | +$0.0031 ± 0.0005 | +$0.0018 ± 0.0004 |
| neither | −$0.0010 ± 0.0005 | +$0.0011 ± 0.0005 | +$0.0022 ± 0.0005 |

- **Output: yes, (c) is real.** The summary/quote talks think and write
  about **+2,200 tokens (+20%)** more per session than in v3. That is about
  3 SE against both runs, and well beyond v3's own +399. Before v4 they
  were the cheapest talks (medians 10–11k). Now they are like the rest
  (12k).
- **Cost: inside the noise.** Per talk, +$0.0013 / +$0.0031 against v3's
  own run-to-run gap of $0.0018. Most of the run-to-run cost spread is
  caching, as PILOT_V3 found.
- **The other 33 talks came in lower**, by −1,290 / −560 tokens. That's
  within the noise (about 1.8 and 0.8 SE), and it's why the whole-run
  totals are unchanged.
- **For the full run (an estimate):**
  - Talks with an official kicker are 5,911 − 3,715 = **2,196 (37%)**, and
    1,576 have a `summary` preview, almost all among those 2,196 (spec §1).
    In the pilot it's 17 of 50 (34%), so the pilot's mix is about the
    corpus's.
  - +2,200 tokens on 37% of talks is about **+800 output tokens per talk
    on average, +6–7%**. At output's share of the cost, that's roughly
    **+3–5% on the full run's cost**, too small to see in one 50-talk run.

## §7 unknown 5: no files changed, each agent read only its own input

Confirmed for all 50 sessions, from
`~/.t3/userdata/logs/provider/events.workflow-*.log`:
- **Tool calls:** every session made exactly one `Read`, one `ToolSearch`
  and one `t3_submit_output`. Nothing else: no Bash, Glob, Grep, Write,
  Edit or web.
- **The Read path:** each session read
  `/srv/projects/talk-metadata-work/inputs/<its own id>.json`.
- **Hashes:** `runs/fb4ec9c8….json` holds 10 group hashes. Before = after
  for every one.
- **The measured folder:** no log mentions `talk-metadata-measured` (or the
  control folder).
- Every session ran `claude-haiku-5-5`, effort `high`, in 4 requests.

## Usage

| Measure | v4 (50 sessions) | v3 run 1 (51) | v3 run 2 (53) |
|---|---|---|---|
| Five-hour window | 0.19 → 0.26 (0.20 → 0.26 inside the run) | 0.60 → 0.66 | 0.66 → 0.70 |
| Seven-day window | 0.26 → 0.28 | 0.19 → 0.20 | 0.20 → 0.21 |

All windows include this Opus session's own use.

**Full-run projection (5,911 talks).**
- **By the meter** (the PILOT_V1–V3 method):
  - 0.06–0.07 of a five-hour window over 50 sessions is about **0.13% per
    talk**, against v3's 0.096%.
  - That's about 770 five-hour points, or **~150 seven-day points** at 5:1.
  - Seven-day: 0.02 over 50 talks. At two decimals that's anywhere from
    0.01 to 0.03.
- **By what Haiku actually used** (API-equivalent cost, which the Opus
  session doesn't touch): $0.0171 per talk against v3's $0.0175 / $0.0158.
  So Haiku's own usage per talk is **the same as v3's**, plus (c)'s
  estimated +3–5%.
- **Why the two disagree:**
  - This run's meter delta is small (0.07) and rounded to two decimals.
  - It includes this Opus session, which read the spec and PILOT_V3 while
    the run was live.
  - The Haiku sessions' own figures didn't move.
- **My reading:** about **one week's Pro allowance, possibly 10–20% more**
  (about 100–120 seven-day points). The meter can't narrow this. The full
  run's first few hundred talks, run with no other session open, would
  measure it properly before committing the week.
- The weekly window is still the limit, not the five-hour one.

## Time

| Measure | v4 | v3 run 1 | v3 run 2 |
|---|---|---|---|
| Agent time (`report`) | median 57 s, max 98 s (min 27 s) | median 59 s, max 106 s | median 56 s, max 99 s |
| Wall time per group of 5 (slowest agent) | 57–103 s (mean 81 s) | 60–113 s | 56–103 s |
| **Child's wake delay** (last result → next group's first session) | **3.0–3.6 s** | 3.0–3.5 s | 3.1–4.4 s |
| 50 talks | **14.0 min** (no retries) | 14.7 min | 14.9 min |

- The wake delay stays at 3–4 s. Nothing heavy ran during the run.
- **Projection:** 1,183 groups × about (81 + 3.3) s ≈ **28 hours**, with no
  usage waits.
- Batch size 100 is fine.

## Reading the outputs (against §4)

The 15 review ids, read in v4. Verdicts: G good, A acceptable, W wrong, —
not generated or not kept. Each talk's discarded fields are in the
appendix.

| Talk | Group | lab | type | title | kicker | topics | preview | Q | stories | terms | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 119 | pre1971 | G | G | — | G | G | G | G | **A** | G | Same kicker as v1–v3. **15 stories**: Bowen's sketch of Christ's life split clause by clause (palm branches, the crowd crowning Him, followers leaving); exact, but several are mentions. No topic case fixes. |
| 687 | pre1971 | G | G | G | G | G | G | G | G | G | Title "Five Fundamental Virtues of the Priesthood" (= v3 r2). New kicker: "If you have dealt honestly, the Lord will hear and answer your true feelings." Topics add `sexual purity`, `service`. |
| 1267 | pre1971 | G | **A** (`other`) | — | A | G | G | G | G | G | Type `other` again (v3 r2 too); both groups kept anyway. Kicker "stick with the old ship", as v3. 7 stories (v3: 9), the borderline P50/P78 gone. Request 85,176. |
| 2675 | 1970s–80s | G | A | — | G | — | G | G | G | G | `garbled` as before. Preview: "act now to plant gardens, stop Sabbath buying, and uphold moral standards." The near yes/no question is reworded. 10 stories incl. the member accounts. |
| 4791 | 1970s–80s | G | G | — | G | — | G | G | G | G | "brethren" dropped, as v3. |
| 4802 | 1970s–80s | G | G | — | A | — | G | G | G | G | Stock testimony kicker, as before. Preview: "teaches that God answers prayer and that priesthood blessings bring His power…" |
| 5001 | 1990s | G | G | — | G | — | G | G | G | G | New kicker P20 "If healing does not come in mortal life, it will come thereafter." |
| 5322 | 1990s | G | G | — | G | — | G | G | G | G | Kicker = v2's P38 "…they can be sanctuaries." |
| 6068 | 1990s | G | G | — | — | — | G | G | G | G | Pull quote: preview kept. Discarded kicker = the official one, lead-in dropped. |
| 7754 | 2010+ | G | G | — | — | — | G | G | A | G | Preview on the first try (v3 r2 dropped it). Sports-fan "analogies" P16/P19 again. Discarded kicker = the official one word for word. |
| 8128 | 2010+ | G | G | — | — | — | — | G | G | G | Summary + quote: both discarded (appendix). 7 questions. |
| 8536 | 2010+ | G | G | — | — | — | — | G | A | G | Summary + quote: both discarded. P8 "Years ago, I changed my attitude about going to church" is Oaks's own, labelled `historical`. |
| 3130 | non-sermon | G | G | — | **G** (null) | A | G | G | G ([]) | G | Null, Haiku's own reason; nothing discarded. **Preview on the first try**, describing what happened. Topics include `sustaining` (2024+ name), `Spencer W. Kimball`. |
| 3650 | non-sermon | G | G | — | G | — | A | G | G | G | Kicker P10, as v3. The preview still says "teaches" and doesn't say the address was read for him. |
| 525 | non-sermon | G | G (`prayer`) | — | **G** (null) | G | G | **A** ([]) | G ([]) | G | Null kicker, nothing discarded. **Questions `[]`** with a reason (v1–v3: 4–5 usable questions). Preview: "offers a prayer that these services may bring comfort to all who mourn…" |

**Outside the 15:**
- 5628's kicker turns a plea into a statement (A, four runs in a row).
- 722's kicker leans on "This work" (A).

My reading of all 50:
- no W on preview or topics
- no invented story
- 10/10 non-sermons right (1267 `other` is A)
- **No W at all in v4's kept fields.** There are no failures to read.

## Remaining changes (William's call)

### Decisions (a)–(c) from the v4 build

**(a) On a sustaining or prayer talk, a null kicker with no reason no longer
fails; validate writes the reason.**

| Source | What it says |
|---|---|
| Spec §5 "Kept or discarded" | the kept kicker is null; "If such a talk's `skipped` has no kicker reason, validate writes the rule there" |
| Code (`evaluate`) | for `content_type` in `sustaining`/`prayer`: a returned kicker → `discarded` + null; empty `skipped.kicker` → the rule written, with a fixes line |
| Checks | v1's "null kicker without a reason" still fails on every other kept kicker (124 mutations); passes on sustaining/prayer (12 mutations, spec §6) |
| Prompt v4 | "A sustaining or a prayer has no kicker: skip it as in rule 4" (so Haiku is still asked for the reason) |
| **This run** | 525 "A prayer has no kicker.", 3130 "A sustaining has no kicker.", 8293 "A sustaining has no kicker (rule 5)." Haiku gave the reason each time; **validate wrote none and discarded nothing.** |

**Recommendation: keep.** The rule is a backstop that wasn't needed here.
It can only turn a correct null into a pass, never let a bad value through,
and the code owns the sustaining/prayer rule anyway.

**(b) Discarded fields are not checked at all.**

| Source | What it says |
|---|---|
| Spec §5 | a discarded group is "never content-checked (a bad discarded kicker can't fail a talk) and never loaded as Church or generated data" |
| Code | `evaluate` pops a discarded group before `normalize` and the checks; the value is stored as returned |
| Checks | 654/654 injected defects in discarded fields pass, with kept fields unchanged (spec §6) |
| **This run** | 25 discarded groups (16 kickers, 9 previews). **Put back and checked as if kept, all 25 pass every hard check** (`discheck.py`). 5 kickers repeat or trim the official kicker; 8037's is a weak procedural line. Nothing here would have failed a talk. |

**Recommendation: keep.** Checking them would have changed no verdict on
this run. On the full run it could only fail talks over values that are
never used, which costs a retry and usage for nothing. If the discarded
values are ever wanted (say, to compare against the Church's), check them
then, offline.

**(c) Discarded previews and kickers on summary/quote talks may raise output
tokens.**

| Source | What it says |
|---|---|
| Spec §6 measure 6 | "the summary/quote talks now write a preview and kicker they'll discard" |
| **This run** | **+2,200 output tokens per session on those 17 talks (+20%, ~3 SE beyond v3's noise)**; whole-run cost $0.0171/talk, within v3's $0.0158–0.0175 |
| Full run (estimate) | 37% of talks have an official kicker → about +6–7% output tokens and +3–5% cost overall |

**Recommendation: accept it.** The alternative is to tell Haiku to skip
fields by label, which is the exact step behind every v3 failure. +3–5%
is the price of the fixed shape, and it bought 0 presence failures and 0
retries. Retries cost about 10–13k tokens each, and v3 run 2 had 3.

### Prompt

1. **The plea line (5628), optional.** Still undecided, and the evidence
   has grown:
   - **This pilot:** plea → statement in v2, v3 r1, v3 r2 and v4: **4 of 4
     runs**.
   - **The Church 2023+:** 9 of 10 official kickers from a plea or
     invitation keep the lead-in, for example:
     - 8723 "I invite you to live the doctrine of Christ…"
     - 8889 "I plead with you as disciples of Jesus Christ…"
     - 8728 "My invitation is to act now…"

     1 makes it a command (8716). 0 turn it into a statement.
   - **The line PILOT_V3 proposed:** "Keep an invitation or plea as one:
     keep 'I invite you to…' or 'My plea is that…', or make it a command.
     Never turn it into a statement of what people will do."
2. **A "don't restate the official field" line for discarded kickers: no.**
   It would save a few tokens on discarded values only, and adds a
   conditional the fixed shape removed.

### The open point from the v3 build

3. **8752's quoted lyric phrase against "no lyric, even reworded".** No v4
   kicker used a lyric or a quoted phrase from a hymn: 0 of 31 kept,
   and 0 of 93 kept kickers over v3's two runs and v4. The only quoted phrase is 1267's
   (from a story, not a song). **My recommendation stands: no conflict,
   keep it as is.** If William wants it explicit, add "…fine, even from a
   hymn, when the sentence's claim is the speaker's own."

### Checks

4. **None is wrong, and none needs changing.** v3's proposed `title: null`
   validate fix is now moot: v4 discards an unasked title. No answer
   returned one.

### Worth watching, no change proposed

5. **Story counts** have risen three versions running (166 → 187 / 186 →
   208), mostly by splitting brief retellings (119). The story quote check
   still passes 100%, and nothing is invented. A second v4 run, or the
   first full-run batch, would show whether 208 is the prompt or chance.
6. **525's empty questions.** One run, allowed by rule 4. No change.

## Before the full run: William decides

1. **Decisions (a), (b) and (c):** keep, keep, accept (above).
2. **The 5628 plea line:** add it (prompt_version 5, and a re-pilot,
   because the skip rule needs a new version) or leave it. If it's added,
   one 50-talk run against this one and v3's noise floor is enough.
3. **The 8752 point:** keep as is, or add the clarifying clause. Adding it
   also means a new version.
4. **Score the 15 talks below.**
5. **Pacing:** about one week's Pro allowance, possibly 10–20% more (see
   "Usage"). Split it over two weeks or cap it per day. Measure the first
   few hundred talks with no other session open.
6. **Batch size 100:** keep it (wake delay 3–4 s, about 28 hours of
   wall time).
7. **The full `prepare`:** allowed since the control ran. Not run here.
8. **PRs #38, #40, #42 and this one:** all unmerged, into
   `talk-metadata/build`.

**If William takes (a)–(c) as recommended and adds no prompt line, the full
run can start under prompt_version 4 as it is.** It passes every gate, with
no failure and no retry in 50. Adding the plea line or the 8752 clause makes
it prompt_version 5, which needs a re-pilot first.

## William's 15-talk review

The same 15 ids as before. Each talk's v4 answer is in the appendix, with
its discarded fields. The records are:
- v4: `/srv/projects/talk-metadata-history/pv4-run1/final/<id>.json`
  (originals in `/srv/projects/talk-metadata-work/final/`)
- v3: `/srv/projects/talk-metadata-history/pv3-run1/final/` and
  `pv3-run2/final/`

Score each field **G**, **A** or **W**. "—" means not generated or not kept.
Discarded fields are never kept and aren't scored.

| # | Talk | Group | What to look at | labels | type | title | kicker | topics | preview | questions | stories | terms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 119 | pre1971 | same kicker; **15 stories** | | | — | | | | | | |
| 2 | 687 | pre1971 | title; new kicker (honest dealing, answered prayer) | | | | | | | | | |
| 3 | 1267 | pre1971 | type `other`; kicker "stick with the old ship" | | | — | | | | | | |
| 4 | 2675 | 1970s–80s | preview; member accounts | | | — | | — | | | | |
| 5 | 4791 | 1970s–80s | kicker without "brethren" | | | — | | — | | | | |
| 6 | 4802 | 1970s–80s | stock-testimony kicker | | | — | | — | | | | |
| 7 | 5001 | 1990s | "delivers a message titled"; new kicker | | | — | | — | | | | |
| 8 | 5322 | 1990s | "delivers a message titled" | | | — | | — | | | | |
| 9 | 6068 | 1990s | pull quote; kicker discarded | | | — | — | — | | | | |
| 10 | 7754 | 2010+ | pull quote; preview on the first try | | | — | — | — | | | | |
| 11 | 8128 | 2010+ | summary + quote: preview and kicker discarded | | | — | — | — | — | | | |
| 12 | 8536 | 2010+ | summary + quote: preview and kicker discarded | | | — | — | — | — | | | |
| 13 | 3130 | non-sermon | **kicker null** (sustaining); preview on the first try | | | — | | | | | | |
| 14 | 3650 | non-sermon | kicker P10; preview says "teaches" | | | — | | — | | | | |
| 15 | 525 | non-sermon | **kicker null** (prayer); **questions `[]`** | | | — | | | | | | |

§6's human-review gates are under 10% wrong on preview and topics, zero
invented stories, and every non-sermon right. My own reading of all 50 found
no W on preview or topics, no invented story, and 10/10 non-sermons.

## Appendix: the 15 review talks' answers (v4)

The format is PILOT_V3's:
- The header gives the group, the record's state and attempt, the title, the
  speaker (`speaker_title`, surname; calling), the date, paragraphs and
  words.
- The `OFF` lines are the Church's own fields and `generate`.
- Then the labels and the kept generated fields, with their paragraph
  numbers.
- Then the questions (each with its evidence paragraph) and the stories
  (paragraph, kind, label | quote).
- Then the terms, and any skips, advisories and fixes.
- New in v4: **DISCARDED** lines give each discarded group as Haiku returned
  it, with validate's reason. They're never kept.

### 119 [pre1971] final a1 | “He Is Risen from the Dead” | Albert E. Bowen (Elder Bowen; Of the Council of the Twelve Apostles) | 1944-04-09 | 50P 2576w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[26]: Christ's death and burial and resurrection from the dead bears fruit in the raising of all who die.
  src: So His death and burial and resurrection from the dead bears fruit in the raising of all who die.
TOPICS: ['Resurrection', 'death', 'hope', 'Jesus Christ', 'faith']
PREVIEW P[38, 48, 26]: Elder Bowen teaches that the resurrection of Jesus Christ is the foundation of faith and hope, and that it will raise all who die.
Q P22: How can I find hope when a loved one has died?
Q P38: Why is the resurrection of Jesus Christ so important?
Q P26: Will everyone who has died be resurrected?
Q P21: How can a mother find comfort when her son is killed in war?
Q P46: Can the resurrection happen if it seems to go against natural law?
S P2 analogy: mother receiving the war department letter | Perhaps no day now goes by that some home is not made desolate by receipt of a message
S P3 scriptural: angel announces Mary's child at Nazareth | the angel of God came to that mother at Nazareth and said
S P3 scriptural: Mary watching her son die on the cross | watched so long ago at the foot of the cross as her first born, nailed high upon it
S P10 scriptural: Jesus tempted in the wilderness | he scorned the temptation to prostitute his power or to barter his soul
S P13 scriptural: townspeople try to cast Jesus off a cliff | his own townspeople drove him out and through the city to the edge of the escapement
S P13 scriptural: crowds greet Jesus at Jerusalem with palm branches | strewed the way with their garments and with palm branches
S P14 scriptural: Sermon on the Mount beatitudes | He called blessed the poor in spirit, the meek, the merciful, the pure in heart
S P14 scriptural: crowd tries to crown Jesus king | see them attempt forcibly to crown Him king
S P14 scriptural: followers leave over his hard doctrines | when he explained that his doctrines laid heavy exactions upon those who followed him
S P16 scriptural: Jesus tried, mocked, and crucified | meekly submitting to be dressed in a purple robe, with a crown of thorns crushed upon His brow
S P19 scriptural: women find an angel at the empty tomb | an angel who was seated upon the stone which had been rolled back from the door of the tomb
S P29 scriptural: Paul sees a light and hears Jesus | I saw in the way a light from heaven, above the brightness of the sun
S P33 scriptural: Paul persecuting Christians from city to city | had hounded them from city to city, thrown them into prison
S P40 historical: Moody and the young preacher in Europe | It is related that in Europe, the great evangelist, Mr. Moody, was asked by a young minister
S P49 scriptural: Jesus raises the widow's son at Nain | They were met by a funeral procession taking to his burial the only son of a widow
TERMS: ['empty tomb', 'mother grieving a son killed in war', 'war casualties', 'natural law and miracles', 'firstfruits', 'universal resurrection', 'mary the mother of jesus', 'paul road to damascus', 'moody and the young preacher', 'atoning sacrifice', 'easter', "widow's son at nain", 'comfort for a bereaved mother']
ADVISORIES: ["search term has 7 words (5 asked): 'mother grieving a son killed in war'"]
```

### 687 [pre1971] final a1 | Untitled | David O. McKay (None McKay; None) | 1954-04-03 | 19P 878w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics', 'title']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
TITLE: Five Fundamental Virtues of the Priesthood
KICKER P[8]: If you have dealt honestly, the Lord will hear and answer your true feelings.
  src: if you have dealt honestly, the Lord will hear and answer your true feelings
TOPICS: ['loyalty', 'honesty', 'faith', 'family', 'sexual purity', 'service']
PREVIEW P[6, 13]: David O. McKay teaches that faith, honesty, loyalty, chastity, and a willingness to serve are five fundamental virtues that priesthood holders should associate with doing God's will.
Q P8: How can I be honest in my dealings with the people around me?
Q P9: How can I show loyalty to my wife, my family, and my friends?
Q P8: Does being dishonest with other people affect whether the Lord hears my prayers?
Q P10: What happens to the Spirit of God when a man helps break up another man's family?
Q P6: What are the five fundamental virtues that priesthood holders should have?
S P11 personal: letters from broken-hearted wives | five or six letters that have come just this week from broken-hearted wives
TERMS: ['articles of faith', 'priesthood session', 'moral purity', 'chastity', 'marital fidelity', 'breaking up families', 'keeping covenants', 'foundation of character', 'dishonesty and prayer', 'sacred vow', 'loyalty to wives']
```

### 1267 [pre1971] final a1 | The Correlation Program | Harold B. Lee (Elder Lee; Of the Council of the Twelve Apostles) | 1963-04-06 | 79P 6859w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=other rfs=False tp=[] 
KICKER P[4]: Ours is the responsibility to "stick with the old ship" if we want to be brought safely back home.
  src: ours is the responsibility to "stick with the old ship" if we want to be brought safely back home
TOPICS: ['home teaching', 'priesthood', 'Church organization', 'curriculum', 'Quorum of the Twelve Apostles', 'Church leadership']
PREVIEW P[25, 38, 73]: Elder Lee explains that the Correlation Program, under the direction of the First Presidency, centers priesthood and auxiliary teaching on the home.
Q P71: How can I be a good home teacher for the families I visit?
Q P64: How do priesthood and auxiliary leaders work together in a ward?
Q P58: What does it mean to watch over the Church as a priesthood holder?
Q P20: Why should I follow Church leaders' counsel even when I disagree with it?
Q P14: Why is every priesthood holder accountable to God for how he uses the priesthood?
Q P34: How are the Church's courses of study for children, youth, and adults organized?
Q P55: What role do the Twelve Apostles play in priesthood programs?
S P2 historical: Fletcher's father stricken deaf before mission | stricken with deafness, some disease which left him with total deafness
S P4 historical: father hears voice on the road | walking down the road one day, heard distinctly a voice behind him
S P17 historical: Brigham Young rebukes plotters at Kirtland | They made the mistake of inviting Brigham Young to one of these secret meetings.
S P18 historical: President Clark's counseling with President Grant | when President Grant called him to be a Counselor in the First Presidency, he was worried
S P43 historical: Kimball's answer about Church Office Building workers | He was asked on one occasion how many people worked in the Church Office Building, and his answer was
S P42 historical: Wendell Ashton called home during meeting | It was word from his home that his lovely wife had just passed away.
S P77 historical: Cecil Rhodes's dying words | Sir Cecil John Rhodes, who said in his last and dying words, after a lifetime of great accomplishments
TERMS: ['general priesthood board', 'ward council', 'auxiliary organizations', 'stake conference', 'courses of study', 'watch over the church', 'ward teaching', 'stick with the old ship', 'coordinating council', 'priesthood accountability', 'leadership training', 'home teachers']
FIXES: ["search term 'watch over the Church' lowercased: 'watch over the church'"]
CT REASON: Progress report on the Correlation Program, framed by a priesthood-responsibility message.
```

### 2675 [1970s–80s] final a1 | The Time to Labor Is Now | Spencer W. Kimball (President Kimball; President of the Church) | 1975-10-03 | 63P 2926w

```text
OFF preview: We welcome you to this general conference, whether in the building or on the air. We convey to you our best wishes and our affection.
OFF kicker: None
OFF topics: ['abortion', 'family', 'loyalty', 'missionary work', 'morality', 'work'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=['garbled'] 
KICKER P[56]: There should be total chastity of men and women before marriage and total fidelity in marriage.
  src: there should be total chastity of men and women before marriage and total fidelity in marriage
PREVIEW P[15, 32, 55]: President Kimball teaches that members should act now to plant gardens, stop Sabbath buying, and uphold moral standards.
Q P15: How can a home garden help lower my family's cost of living?
Q P32: How can my family stop buying things on the Sabbath day?
Q P39: How can my marriage stay happy and avoid divorce?
Q P46: What does the Church teach about abortion?
Q P40: Is it enough to call Jesus Lord if I do not do what he says?
Q P54: How can I stay honest when crossing borders with purchases?
S P6 historical: sisters hugging in tears at last session | The last session is so special. President Kimball said goodbye to the people.
S P9 historical: sister who walked with Sister Kimball | I walked with Sister Kimball. I told her I could hardly believe I was walking with her.
S P10 historical: Filipino member crying as the President entered | I cried when the President first entered the hall and the congregation started to sing
S P11 historical: Filipino travelers stranded by a flat tire | We were still having our journey when our back tire got flat, so we had to stop.
S P12 historical: 1,200 young people singing Carry On in costume | To see 1,200 young people all in costume, singing the song
S P16 historical: Japanese brother's potato garden | Now I have planted a garden here in Japan, and my potatoes are doing well.
S P25 historical: little girl helping her daddy plant | I am helping my daddy plant a garden, and my little brother is cleaning the yard.
S P27 historical: rural family who tore down the barn | It was a pioneer rural home with the usual barn, chicken house, and sheds.
S P29 historical: African administrator and the fallen cedars | When an administrator in Africa rode out to inspect land that had been devastated in a storm
S P51 personal: Vietnamese refugees building new lives | We have several hundred Vietnamese brothers and sisters who are building a new life among us.
TERMS: ['sabbath shopping', 'keeping the sabbath', 'home gardens', 'planting gardens', 'rising divorce rate', 'marriage partnership', 'family budget', 'temple marriage', 'premarital chastity', 'sexual morality', 'pornography', 'local missionaries', 'customs duties honesty', 'vietnamese refugees']
```

### 4791 [1970s–80s] final a1 | The Service That Counts | Thomas S. Monson (President Monson; Second Counselor in the First Presidency) | 1989-09-30 | 74P 2872w

```text
OFF preview: While driving to the office one morning, I passed a dry-cleaning establishment which had a sign by the side of the front door. It read, “It’s the Service That Counts.” I suppose in a highly competitive field such as the dry-cleaning business and many others, the differentiating factor which distinguishes one store from another is, in actual fact, service.
OFF kicker: None
OFF topics: ['charity', 'missionary work', 'self-esteem', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[7]: This is the service that counts—the service to which all of us have been called, the service of the Lord Jesus Christ.
  src: This is the service that counts, brethren—the service to which all of us have been called, the service of the Lord Jesus Christ.
PREVIEW P[7, 48]: President Monson teaches that the service that counts is the Lord’s service, rendered as we serve our fellowmen, and that He remembers and blesses those who serve.
Q P6: How can I serve others and know it counts in the Lord’s eyes?
Q P48: Does God still remember me if I no longer have a Church calling?
Q P13: How can I help less active members come back to the Church?
Q P22: What is the worth of a human soul?
Q P13: How can I be a good example to young people?
Q P33: How can I serve lonely widows and older people in my ward?
S P1 personal: the dry-cleaning shop sign | I passed a dry-cleaning establishment which had a sign by the side of the front door.
S P3 scriptural: King Benjamin's crowd camped around the temple | Even a high tower had to be erected that the people might hear his words.
S P21 personal: Brother Child asks the worth of a soul | Brother Child left the stand and began to walk down the aisle among the assembled priesthood brethren
S P34 historical: Joseph Millett gives flour to Brother Hall | One of the great missionaries of pioneer times was Joseph Millett, who served a mission
S P28 historical: the widow's youth-hosted Thanksgiving dinner | In early November all the widows and older people received an invitation to come to a lovely dinner.
S P42 historical: the photograph of the missionary in Japan | came to the office with two grandsons who were brothers
S P49 personal: Clifton Rooker called up to the stand | Many years ago I was assigned to divide the Modesto California Stake.
TERMS: ['serving others', 'serving your fellowmen', 'worth of a human soul', 'reaching out to less active members', 'good example for youth', 'lonely and elderly members', 'service without recognition', 'king benjamin', 'joseph millett', 'clifton rooker', 'remembered by the lord', 'priesthood leadership']
ADVISORIES: ["search term has 6 words (5 asked): 'reaching out to less active members'"]
```

### 4802 [1970s–80s] final a1 | Keep the Faith | F. Arthur Kay (Elder Kay; Released Member of the Second Quorum of the Seventy) | 1989-10-01 | 12P 820w

```text
OFF preview: My beloved brothers and sisters, this is indeed a challenge and an opportunity, a privilege that I had not anticipated and yet one of those great opportunities to do that which I have been called to do for the past five years—and that is to bear witness of our Lord and Savior, Jesus Christ.
OFF kicker: None
OFF topics: ['blessings', 'faith', 'testimony'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[12]: Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
  src: I bear you my witness that Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
PREVIEW P[2, 3]: Elder Kay teaches that God answers prayer and that priesthood blessings bring His power into people's lives, so we should keep the faith.
Q P3: How can a priesthood blessing help when doctors give bad news about a baby?
Q P5: What should I do when I feel that God has forgotten me?
Q P2: How do I know that God hears and answers my prayers?
Q P8: How can I have a strong testimony if I learned the gospel from my parents?
Q P11: How can I be a faithful example to my family?
Q P2: What is the power of the priesthood, and what does it do for people?
S P3 other: the child with Down's syndrome | had been promised that the little child would be normal and healthy
S P5 historical: Sharon and the new cystic fibrosis drug | She was downcast and desperate, feeling that God had forgotten her and that there was no chance for her.
S P7 personal: a little boy learning at his parents' feet | my testimony came when I was a little boy at the feet of my parents
S P10 family: grandchildren answering 'Keep the faith, my child' | Almost invariably there has come the response, “I will, Grandpa, I will.”
TERMS: ['down syndrome', 'cystic fibrosis', 'priesthood blessing', 'answered prayer', 'feeling forgotten', 'right to life', 'testimony from parents', 'faithful example to family', 'grandchildren', 'doctrine and covenants 46', 'the first vision', 'medical advances']
```

### 5001 [1990s] final a1 | The Moving of the Water | Boyd K. Packer (Elder Packer; Of the Quorum of the Twelve Apostles) | 1991-04-06 | 41P 2055w

```text
OFF preview: Elder Boyd K. Packer delivers a message titled "The Moving of the Water."
OFF kicker: None
OFF topics: ['Resurrection', 'adversity', 'disabilities', 'spirituality'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[20]: If healing does not come in mortal life, it will come thereafter.
  src: If healing does not come in mortal life, it will come thereafter.
PREVIEW P[11, 20, 30]: Elder Packer teaches that most handicaps are not punishment for sin, that healing will come hereafter if not in mortal life, and that caring for the handicapped perfects those who serve them.
Q P7: Did we do something wrong to have a child with a disability?
Q P11: Why do innocent people suffer from disabilities?
Q P21: What happens to a disabled body after death?
Q P15: How do I teach my children not to make fun of people with disabilities?
Q P30: How do I keep going when caring for a disabled family member is exhausting?
Q P35: How can I help families who care for a disabled loved one?
S P1 scriptural: impotent folk waiting at the pool of Bethesda | Now there is at Jerusalem by the sheep market a pool, which is called in the Hebrew tongue Bethesda
S P8 scriptural: Jesus and the man born blind | As Jesus passed by, he saw a man which was blind from his birth
S P14 family: teenagers mimicking the girl with cerebral palsy | One of the girls laughingly mimicked one who suffered from cerebral palsy
S P16 personal: classmates lifting a young man up the steps | two strong young classmates gracefully lifted him up the steps
S P17 personal: father holding his daughter at stake conference | Her father held her so that she would not slide off the bench
TERMS: ['special needs children', 'caring for a disabled child', 'caregivers of disabled loved ones', 'is suffering punishment for sin', 'afflictions come to the innocent', 'mocking people with disabilities', 'pool of bethesda', 'healing after mortal life', 'body and mind restored in perfection', 'mental and physical impairment', 'handicapped family member', 'why do innocent people suffer']
ADVISORIES: ["search term has 6 words (5 asked): 'body and mind restored in perfection'"]
```

### 5322 [1990s] final a1 | Spiritually Strong Homes and Families | Joseph B. Wirthlin (Elder Wirthlin; Of the Quorum of the Twelve Apostles) | 1993-04-04 | 39P 2461w

```text
OFF preview: Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."
OFF kicker: None
OFF topics: ['family', 'family home evening', 'home'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries.
  src: If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries
PREVIEW P[38, 39]: Elder Wirthlin teaches that homes built on the Redeemer and the gospel, with prayer, faith, learning and order, can make families spiritually strong.
Q P25: How often should my family hold family home evening?
Q P14: How can I make my home a house of prayer?
Q P23: How do I teach my children the gospel at home?
Q P35: How can parents bring order and respect into the home?
Q P10: What does it mean to build a home on the rock of our Redeemer?
Q P7: Why do so many of society's problems start in the family?
S P2 historical: Sister Beaumont and the winter storm | Sister Karen Beaumont described her feelings about the raging winter storms
S P17 scriptural: Nephi returning for the plates of brass | In faith, Nephi returned to Jerusalem for the plates of brass
S P17 scriptural: Alma praying for his wayward son | Alma prayed in faith for the repentance of his wayward son
S P29 family: the mother's singing and story hour | She seated herself in a well-used rocking chair, admonished us to listen carefully
S P32 family: family home evening at the dinner table | When I was a boy, our family home evening took place at the dinner table.
TERMS: ['house of prayer', 'house of order', 'house of learning', 'house of glory', 'rock of our redeemer', 'fortress of righteousness', 'parental authority', 'teaching children at home', 'breakdown of the family', 'singing and story hour', 'sheltered from the storms of life', 'family prayer morning and night', 'spiritual foundation of the home']
ADVISORIES: ["search term has 6 words (5 asked): 'sheltered from the storms of life'"]
```

### 6068 [1990s] final a1 | Look to God and Live | Thomas S. Monson (President Monson; First Counselor in the First Presidency) | 1998-04-05 | 65P 2335w

```text
OFF preview: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF kicker: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF topics: ['Atonement', 'Holy Ghost', 'Jesus Christ', 'Resurrection', 'adversity', 'patience'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[12, 25, 41]: President Monson teaches that when life's blows leave us burdened, we can find comfort in the Savior's example and in others who have endured and overcome.
Q P12: How can I cope when life's trials feel overwhelming?
Q P6: Why do we go through trials and heartaches in mortality?
Q P25: What can I do when I feel alone in my troubles?
Q P13: Why does patience matter when I want my problems solved right away?
Q P27: How can I feel the Spirit's comfort when I feel abandoned?
Q P41: How does the Savior's example help me endure affliction?
S P1 family: the Splash Mountain ride at Disneyland | All of a sudden the entire vehicle begins to vibrate violently.
S P7 scriptural: Job loses his possessions and family | Shorn of his possessions, scorned by his friends, afflicted by his suffering, shattered by the loss of his family
S P29 scriptural: Elijah and the widow of Zarephath | In the midst of a terrible famine, drought, and the despair of hunger, suffering, and perhaps even death
S P37 scriptural: shepherds hearing the angel at night | when shepherds were abiding with their flocks and heard the holy pronouncement
S P43 scriptural: Jesus praying in Gethsemane | Then cometh Jesus with them unto a place called Gethsemane
S P54 scriptural: the Savior's burial and resurrection | He was buried in a tomb. He rose on the morning of the third day.
S P56 historical: the Hilton children's graves in Samoa | Tragically, all three died in Samoa, and in 1895 the Hiltons returned from their mission childless.
TERMS: ['trials and afflictions', 'burdens of life', 'school of experience', 'is there no balm in gilead', 'patience in trials', 'elijah and the widow of zarephath', "job's endurance", 'gethsemane', "grief over a child's death", 'feeling abandoned', 'samoa mission graves', 'weeping may endure for a night', 'mortality as probation']
ADVISORIES: ["search term has 6 words (5 asked): 'is there no balm in gilead'", "search term has 6 words (5 asked): 'elijah and the widow of zarephath'", "search term has 6 words (5 asked): 'weeping may endure for a night'"]
FIXES: ["kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED KICKER P[12]: Let us remember that others have passed the same way, have endured, and then have overcome.
  src: let us remember that others have passed the same way, have endured, and then have overcome.
  why: official kicker labelled 'quote': the Church's kicker stands
```

### 7754 [2010+] final a1 | Pride and the Priesthood | Dieter F. Uchtdorf (President Uchtdorf; Second Counselor in the First Presidency) | 2010-10-03 | 41P 2152w

```text
OFF preview: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF kicker: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF topics: ['humility', 'pride', 'priesthood', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[27, 31]: President Uchtdorf teaches that pride shuts off priesthood power, while humility turns it on as we serve others rather than seek honor.
Q P30: How can I become more humble?
Q P31: How do I overcome pride in my life?
Q P10: What is the difference between being proud and being prideful?
Q P27: Why does pride turn off priesthood power?
Q P12: Why is pride called the original sin?
Q P21: How can I avoid pride when people praise my calling?
S P2 personal: hearing Benson's 1989 sermon on pride | one of which happened in 1989 when I heard a timeless sermon by President Ezra Taft Benson
S P4 family: wife's remark about the talk topic | When I told my wife that this would be the topic of my talk, she smiled and said,
S P16 analogy: sports fans vilifying rival teams | Perhaps there is no better laboratory to observe the sin of pride than the world of sports.
S P19 analogy: sports team jersey and playing field | As priesthood bearers, we must realize that all of God’s children wear the same jersey.
S P20 personal: driving President Faust to stake conference | One day I had the opportunity to drive President James E. Faust to a stake conference.
S P33 analogy: the pen that never complained | I once owned a pen that I loved to use during my career as an airline captain.
TERMS: ['prideful', 'self-glorification', 'sin of comparison', 'envy and pride', 'sportsmanship', 'sports rivalry', 'public image', 'self-elevation', 'lose ourselves in service', 'rameumptom', 'original sin', 'proud of my children', 'natural man', "lucifer's fall"]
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
Q P14: How can Jesus Christ help me when I am struggling with pain or affliction?
Q P29: How do I receive the Savior’s strength to endure my trials?
Q P7: Why does Jesus Christ understand my suffering?
Q P23: Can Jesus Christ help me overcome an addiction even after I have repented?
Q P22: Can the Savior help with depression or a physical or mental disability?
Q P32: What does the Atonement do beyond forgiving sins?
Q P29: Is the Savior’s help available to all people, or only to some?
S P23 historical: the prisoner's letter about Christ's love | I know that our Savior is walking these halls, and I have often felt Christ’s love within these prison walls.
TERMS: ['succor', 'mortal infirmities', 'strength to endure', 'affliction and suffering', 'overcoming addiction', 'depression and disability', 'singleness', 'rejection and loneliness', 'bear the burdens of mortality', 'heal the brokenhearted', 'alma 7:11-12', 'ask and receive', 'mortal challenges']
FIXES: ["preview discarded (official preview labelled 'summary': the Church's preview stands)", "kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED PREVIEW P[14, 32]: Elder Oaks teaches that Christ’s Atonement gives all who ask Him the strength to bear every mortal pain and affliction.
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
Q P5: Why do I need to attend church if I can be a good person without it?
Q P9: How can I get more out of church when I feel disappointed or unwelcome?
Q P12: How can I serve others when I attend church?
Q P15: What is the purpose of the restored Church of Jesus Christ?
Q P13: How does church help my children stay connected to their faith?
Q P16: How can church help me grow spiritually and repent?
Q P25: Why does worshipping with other believers strengthen faith?
S P2 historical: Kenneth and Lucille who skip church | Kenneth and his wife, Lucille, are good people, honest and upright.
S P8 historical: member who changed attitude about church | Years ago, I changed my attitude about going to church.
S P23 historical: Parley P. Pratt hearing Joseph Smith explain | I felt that God was my heavenly Father indeed; that Jesus was my brother
TERMS: ['why go to church', 'skipping church', 'active not passive', 'sabbath day worship', 'individual spirituality', 'individualism', 'membership councils', 'helping hands', 'humanitarian service', 'serving in a team', 'like-minded association', 'knit together in love', 'fulness of doctrine']
FIXES: ["preview discarded (official preview labelled 'summary': the Church's preview stands)", "kicker discarded (official kicker labelled 'quote': the Church's kicker stands)"]
DISCARDED PREVIEW P[6, 15]: President Oaks teaches that scripture shows the need for a church, and that membership in the restored Church brings priesthood, doctrine, and ordinances that individual spirituality cannot provide.
  why: official preview labelled 'summary': the Church's preview stands
DISCARDED KICKER P[25]: The fulness of doctrine and its saving and exalting ordinances are available only in the restored Church.
  src: the fulness of doctrine and its saving and exalting ordinances are available only in the restored Church
  why: official kicker labelled 'quote': the Church's kicker stands
```

### 3130 [non-sermon] final a1 | Revelation on Priesthood Accepted, Church Officers Sustained | N. Eldon Tanner (President Tanner; First Counselor in the First Presidency) | 1978-09-30 | 38P 1539w

```text
OFF preview: In early June of this year, the First Presidency announced that a revelation had been received by President Spencer W. Kimball extending priesthood and temple blessings to all worthy male members of the Church. President Kimball has asked that I advise the conference that after he had received this revelation, which came to him after extended meditation and prayer in the sacred rooms of the holy temple, he presented it to his counselors, who accepted it and approved it. It was then presented to the Quorum of the Twelve Apostles, who unanimously approved it, and was subsequently presented to all other General Authorities, who likewise approved it unanimously.
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker', 'topics']
labels: pv=opening_lines k=missing ct=sustaining rfs=False tp=[] 
KICKER: null
TOPICS: ['priesthood', 'revelation', 'sustaining', 'Church leadership', 'Spencer W. Kimball']
PREVIEW P[1, 8, 16]: President Tanner announces that all worthy male members of the Church may be ordained to the priesthood, then presents Church officers for a sustaining vote.
Q P6: Why did the Church extend priesthood and temple blessings to every worthy male member?
Q P1: How did Church leaders receive the revelation about the priesthood?
Q P8: How can worthy men of any race or color be ordained to the priesthood?
Q P8: How do priesthood leaders check that a candidate for ordination is worthy?
Q P15: What does it mean for a General Authority to be made emeritus?
TERMS: ['race and the priesthood', 'priesthood for all worthy men', 'emeritus general authorities', 'upper room prayer', 'priesthood ordination worthiness interview', 'first presidency letter', 'sustaining vote', 'constituent assembly', 'temple blessings for all', 'general authority release']
SKIPPED: {'kicker': 'A sustaining has no kicker.', 'stories': 'The text has no retold story or concrete illustration; it is a letter, a statement and sustaining lists.'}
```

### 3650 [non-sermon] final a1 | Remember the Mission of the Church | Spencer W. Kimball (President Kimball; President of the Church) | 1982-04-03 | 23P 1323w

```text
OFF preview: (Read by his personal secretary, D. Arthur Haycock)
OFF kicker: (Read by his personal secretary, D. Arthur Haycock)
OFF topics: ['mission of the Church'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=editorial_note k=editorial_note ct=read_for_speaker rfs=True tp=[] 
KICKER P[10]: Make these sacred principles an integral part of our lives: that is, to proclaim the gospel, to perfect the Saints, and to redeem the dead.
  src: make them an integral part of our lives: that is, to proclaim the gospel, to perfect the Saints, and to redeem the dead.
PREVIEW P[9, 10]: President Kimball teaches that the Church's three parts, proclaiming the gospel, perfecting the Saints, and redeeming the dead, form one work helping God bring immortality and eternal life to mankind.
Q P10: What is the mission of the Church?
Q P16: How can I be a good member missionary?
Q P13: Why is regular temple attendance important?
Q P19: How can prayer help me through trials and adversity?
Q P15: How do I trust the Lord when His purposes are not clear to me?
Q P17: How should I respond to critics of the Church?
S P5 personal: the hospital stay during October 1981 conference | I was in the hospital at the time of the October 1981 conference
TERMS: ['threefold mission', 'proclaim the gospel', 'perfecting the saints', 'redeem the dead', 'vicarious ordinances', 'genealogical research', 'temple attendance', 'member missionary work', 'immortality and eternal life', 'prayer during trials', 'responding to critics', 'family home evening', "trusting the lord's purposes"]
```

### 525 [non-sermon] final a1 | Invocation | LeGrand Richards (Bishop Richards; Presiding Bishop of the Church) | 1951-04-07 | 7P 520w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=prayer rfs=False tp=[] 
KICKER: null
TOPICS: ['prayer', 'Church leaders', 'death']
PREVIEW P[7]: Bishop Richards offers a prayer that these services may bring comfort to all who mourn and honor a worthy servant.
TERMS: ['funeral prayer', 'invocation', 'comfort for mourners', 'mourning', 'funeral services', 'loss of a loved one', 'honoring a prophet', 'blessed are they that mourn', 'bereavement']
SKIPPED: {'kicker': 'A prayer has no kicker.', 'likely_questions': "The prayer asks for comfort for mourners but teaches no answer to a searcher's question, so no question is answered substantially."}
```
