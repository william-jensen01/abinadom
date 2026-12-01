# Talk metadata re-pilot, prompt_version 2 (2026-12-01)

The §6 pilot again, under prompt_version 2, on the same 50 talks
(`/srv/projects/talk-metadata-measured/sample/pilot50.json`) and the same loop
([PILOT.md](PILOT.md) "The run"): T3 workflow `talk-meta` (v5) → one
`talk-batch` child → one Haiku 5.5 agent per talk, effort `high`,
`full-access`, in the work-folder project → `raw/` → `validate` → `final/`.
Spec: [GENERATION_SPEC.md](GENERATION_SPEC.md) §4 (v2: §4.2 kicker sources,
§4.5 questions), §6 "Gates under prompt_version 2", §7 (workflow v5), §8 step
7. The v1 results this is compared with are PILOT_V1.md (PR #38, unmerged).

The topics control was **not** rerun: v2 doesn't change the topics
instructions, and William decided the control doesn't drive the prompt.

**Verdict:** every mechanical gate **passes**:
- 50 of 50 talks passed on the first try (48 needed), so no retry ran.
- Labels agree with the measurement on 57 of 57.
- Every non-sermon is classified right (10/10).
- No crash and no question for a person.

**What v2 was meant to change:**

| v1 problem | v2 | |
|---|---|---|
| 3130 kicker from the First Presidency letter read aloud | null, with a true reason | **fixed**, but see below: a rule-following line was there |
| 525 kicker from a prayer's tribute addressed to God | null, with a true reason | **fixed** |
| 4725 kicker from the Primary song "I Am a Child of God" | the same song lines, reworded into "you" as the talk does | **not fixed** |
| 8037/8293 dated-fact questions ("How many members… today?", "Who is the current prophet…") | none, in any of the 50 talks | **fixed** |

No check was wrong, and no code bug turned up. The open points are two prompt
gaps in the kicker source rules (4725, and 3130 against 8293) and a few kickers
that got weaker by chance. Each is below with the text.

## The run

| | |
|---|---|
| Key | `pilot-pv2-1` (never used before) |
| Payload | `{"ids": <the 50>}` |
| Parent run | `196c764a4b60dcbaeedd530a968ab8bb` (`talk-meta pv2: 50 chosen talks`), completed |
| Child run | `3bffc55a43f0644499060fb0bcdf7b46` (`talk-batch 119… (50 talks, attempt 1)`), completed, done 50, failed 0 |
| Started / last agent ended | 22:15:15 / 22:28:37 UTC (15:15–15:28 MST), 13.4 min |
| Agent sessions | **50**, no retry |
| Outright agent failures, `usage_blocked`, `quality_stop`, `save_failed`, parked talks | none |

**Before, checked:**
- The v1 answers were copied out of the work folder before the run overwrote
  them: `/srv/projects/talk-metadata-history/pv1/final/` (50) and
  `/srv/projects/talk-metadata-history/pv1-control/final/` (20), all
  prompt_version 1.
- The stable worktree `/srv/projects/lds-sci-mcp-talk-metadata` is clean at
  `db49904` (the merge of #39).
- `~/.t3/workflows/talk-meta.ts` is byte-identical to the repo copy.
- `talk_metadata.py version` reports `api 4, prompt_version 2, schema_version 2`.
- The manifest names `prompt_v2.md` (sha `dce14abf…`), and `next --ids <the 50>`
  gave 50 pending.
- No workflow run was running or waiting. The only other Claude session was
  the v1 re-pilot thread, idle.

Nothing was changed while the run was live: not the workflow, prompt,
script, inputs or labels. No database was written, Weaviate wasn't touched, and
no Haiku session ran beyond these 50.

**Usage meter** (`rate_limit_info` in the provider logs, as in PILOT.md):

| When | Five-hour | Seven-day |
|---|---|---|
| Before the run (22:14 UTC) | 0.25 | 0.12 |
| After the run (22:28 UTC) | 0.30 | 0.13 |

The five-hour window resets at 01:50 UTC (2 Dec), the seven-day one at 04:00 UTC
on 8 Dec.

## Where the 50 ended up

| State | Count |
|---|---|
| `final/`, first try | 50 |
| `final/`, after retry | 0 |
| `failed/` | 0 |
| `raw/` waiting | 0 |

## §6 mechanical gates (under the v1/v2 checks)

"First try" means no `validate` error. Advisories and fixes don't count against it.

| Gate | Target | Result | Pass? |
|---|---|---|---|
| Schema-valid on the first try | ≥ 48/50 | **50/50** (v1: 49/50). T3's `returns` shape: 50/50 sessions submitted once. | **yes** |
| No talk fails after its retry | 0 | no retry was needed | **yes** |
| Kicker source check after retry | 100% | 0 failures in 34 kicker answers (32 kickers, 2 null with a reason: 525, 3130) | **yes** |
| Story quote check after retry | 100% | 0 failures in 166 stories (v1: 1 first-try failure, 6068) | **yes** |
| Topics all on the list | 100% | 14/14 answers; no case fix needed | **yes** |
| Largest request < 100k | record | **89,985 tokens, 1267** (the longest talk; v1 84,396) | **yes**, 10k to spare |
| Usage per talk | record | see "Usage" | recorded |
| Time per talk, wake delay | record | see "Time" | recorded |

The largest request grew by 5.6k against v1. The prompt is only slightly longer,
so most of that is how much of its own work 1267's session kept in context.
At 90k it's still under the limit, but it's the closest any pilot has come.

### Advisories (7 in 7 talks; none in 43)

| Kind | Count | Talks and values |
|---|---|---|
| search term of 6 words | 6 | 119 'death of a son in war', 288 "taking the lord's name in vain", 5395 'mission as a solution to problems', 5552 'small steps in the wrong direction', 8393 'book of mormon jesus central figure', 2301 'parents teaching children right from wrong' |
| likely_questions 1–4 | 1 | 2838 (4) |
| everything else | 0 | |

v1 had 13 advisories (11 long terms). All six long terms read as search
phrases; 8393's is the weakest (a phrase, not something a person types).

### Fixes validate made (9 in 6 talks)

All 9 lowercased a search term with a proper noun: 189 ×3 ('robbing God',
'offerings to the Lord', 'financial obligations of the Church'), 8132 ×2
('Cherokee Nation mission', 'Brigham Young'), 687, 8393, 1231, 8037 ('KSL
radio') ×1. No topic case fix, no dropped duplicate, no added "?", and no
`null` group without its keys.

## Failures, every one

**No `validate` failure.** No retry, no code bug and no check fault. The
findings below come from reading the answers. Each one passed every check, and
each is classified:

| Talk | Field | What | Kind |
|---|---|---|---|
| 4725 | kicker | "Rich blessings are in store, and if you learn to do His will, you will live with Him once more." P6 is the Primary song "I Am a Child of God" reworded into "you", with the hymnbook citation in the same paragraph: `(See "I Am a Child of God," Hymns, 1985, no. 301.)`. It's still the song lyric. | **Prompt gap.** The v2 rule bans "a hymn or song lyric", and Haiku read the reworded, unquoted lines as the speaker's sentence. The prompt doesn't say that a lyric reworded into the speaker's sentence is still a lyric. |
| 3130 / 8293 | kicker | Two sustainings, decided opposite ways. 3130: null ("the speaker's own sentences are procedural"). 8293: the sustaining motion "It is proposed that the First Presidency sustain Russell Marion Nelson as prophet, seer, and revelator…" (P8). v1 was the reverse: 3130 had a (banned) kicker and 8293 was null. | **Prompt gap.** The occasion-line exception is for "a short procedural address (an introduction or closing remarks)". It doesn't say whether a sustaining counts. |
| 1267, 3650 | kicker | The kicker doesn't stand on its own: "…a bishop's assignment to work in **this program**" (1267 P74), "**All three** are part of one work…" (3650 P9). | **Haiku slip.** The prompt asks for a line "able to stand on its own". v1 picked self-contained lines in both talks. |
| 5628 | kicker | "My plea today is that each of us will look carefully…" became "**Each of us will** look carefully at our homes…": a plea turned into a statement. v1 wrote "Look carefully…". | **Haiku slip**, minor ("changing the speaker's claim" isn't allowed). |
| 687, 189 | text_problems | 687 `garbled` (only a one-letter typo, "he Eternal Father"); 189 `mostly_quotation` (about 19% of its text is in quotation marks). Neither is borne out; v1 had `[]` for both. | **Haiku slip**, labels only. |

## Label check (`score-labels --ids <the 50>`)

| | Final answers | All attempts |
|---|---|---|
| Preview kind | **37 agree, 0 disagree** | 37 / 0 |
| Kicker kind | **20 agree, 0 disagree** | 20 / 0 |

Confusion: preview opening_lines 12/12, editorial_note 8/8, pull_quote 8/8,
summary 9/9; kicker quote 16/16, editorial_note 4/4. There are no
disagreements to read. `input_changed_since_measured` lists the same five as
v1 (8100, 8128, 8130, 8132, 8037: the trailing `end #primary` paragraphs).
Their labels are the same as v1's, which were read by hand then (`summary`
and `quote`, all right).

## What v2 changed, against v1, talk by talk

The v1 answers are in `/srv/projects/talk-metadata-history/pv1/final/`.

### Kicker sources across all kickers

Classified by reading each source in its paragraph, using the same categories as
[measurements/kicker_sources_2023plus.md](measurements/kicker_sources_2023plus.md):

| Source | v1 (33 kickers) | v2 (32 kickers) | Church 2023+ (268) |
|---|---|---|---|
| The speaker's own unquoted words | 29 | **30** | 258 |
| Quoted material: scripture, another person, a hymn or song, a letter | **2** (3130 letter, 4725 song) | **1** (4725 song, reworded) | 1 (8652) |
| A speaker sentence with a short quoted phrase | 0 | 0 | 8 |
| An occasion or procedural line | 1 (2838, see below) | **2** (2838; 8293 the sustaining motion) | 3, all in short procedural addresses |
| A line addressed to God | **1** (525) | **0** | 0 |
| null with a reason | 1 (8293) | **2** (525, 3130) | |

- **2838** (a report on the Bicentennial) is the same in v1 and v2: "Let us
  remember the spirit of this glorious celebration with renewed determination
  to perpetuate the gift of our great heritage." The report's subject *is* the
  celebration, so this is its invitation more than an occasion line. I count it
  as an occasion line to be strict.
- **2391's v1 kicker** paraphrased Moroni 10:4–5 with a "(See Moro. 10:4–5.)"
  citation next to it ("Any man who will read the book with a contrite heart…
  will receive a witness"). The 2023+ measurement counts an unquoted
  paraphrase as the speaker's own (8859), so it isn't counted as quoted above.
  v2 moved to the speaker's own testimony in the same paragraph ("Jesus Christ
  is the God of this earth…"), which is cleaner.

### The talks the brief named

| Talk | v1 | v2 | Verdict |
|---|---|---|---|
| **525** (invocation) | "Thy worthy servant has kept thy commandments…" (P3, a tribute addressed to God) | **null**: "Every line that reads as a message is a petition or tribute addressed to God within the prayer" | **G.** I read all 7 paragraphs: every one is addressed to "Father" (P2–P7), or is the heading (P1). No rule-following line exists, so null is right even under "any content beats none". |
| **3130** (letter + sustaining) | "The long-promised day has come when every faithful, worthy man…" (P8, the First Presidency letter) | **null**: "the central message appears only in the letter and statement read aloud" | **A.** The letter is banned, and v2 obeyed. But Tanner's own words carry the same announcement: P1 "…the First Presidency announced that a revelation had been received by President Spencer W. Kimball extending priesthood and temple blessings to all worthy male members of the Church", and P11 "…it is proposed that we as a constituent assembly accept this revelation as the word and will of the Lord." Under the procedural exception (its "main announcement… is the source"), P1 would do, so **a rule-following line could have filled it.** Whether a sustaining counts as procedural is the gap above. |
| **4725** (song) | "If you learn to do Heavenly Father's will, you will live with Heavenly Father once more." | "Rich blessings are in store, and if you learn to do His will, you will live with Him once more." | **W.** The same song lines, now with "His/Him" not named. See the prompt gap above. |
| **2301** (testimony line, editorial-note kicker) | P2 "Our success or failure, peace or discontent, happiness or misery, depend on the choices we make each day." | P47 "Every day of our lives we are determining by our choices whether we shall reap good or evil, whether salvation or destruction." | **G.** Both are own words on the same theme; v2 is off the first paragraph, which §4.2 says almost never works. |
| **4802** (testimony lines) | "Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God." | the same | **A**, as in v1: a stock closing testimony, allowed as a testimony. P12's next line, "Ezra Taft Benson is a prophet of God", was rightly left out (a dated name). |
| **8293** (solemn assembly) | null ("Only procedural and occasion lines") | "It is proposed that the First Presidency sustain Russell Marion Nelson as prophet, seer, and revelator and President of The Church of Jesus Christ of Latter-day Saints." (P8) | **A.** It's procedural, and the Church's own solemn-assembly introduction (8835, Oaks) used an occasion line. But it's a motion, not a principle or testimony, and it names an officeholder of 2018. The alternative is null (v1). This is William's call along with 3130. |
| **8037** (welcome) | official kicker is a `quote`, so none generated | the same | right |
| **3650** (read for the speaker) | P10 "Keep these sacred principles in mind…: to proclaim the gospel, to perfect the Saints, and to redeem the dead." | P9 "All three are part of one work—to assist our Father in Heaven and His Son, Jesus Christ, in their grand and glorious mission." | **A.** Own words, cut before the Moses 1:39 quotation (right), but "All three" needs P8. v1's was better. |
| **3725** (read for the speaker) | P24 "Jesus Christ is the Son of the living God, and He was crucified…" | P10 "The Lord expects of us righteousness and obedience to His commandments in return for the bounties of life He has so richly bestowed upon us." | **G.** Own words, right after (not inside) the Luke 12:48 quotation. |
| **1231** (report) | P6 "Each subdivision is of equal importance…" | P6 "The Church will perform as a perfectly organized human body with every member functioning as it was intended." | **G.** Lee's own reading of D&C 84 (P4–P5), not the verse. |

### Kickers that became null

| Talk | Reason given | Could a rule-following line have filled it? |
|---|---|---|
| 525 | every message line is addressed to God | **No.** Right. |
| 3130 | the speaker's own lines are procedural; the message is only in the letter | **Yes, if a sustaining counts as a procedural address:** P1 (the announcement in Tanner's words). Flagged for William. |

No other kicker became null. 8293 went the other way (null → the motion).

### Other kickers that changed (15 of 32 differ from v1)

| Talk | v1 → v2 | Better / same / worse |
|---|---|---|
| 1208 | P39 "All things… should be judged according to the words of the prophets…" → P22 "We must protect this base of operations from every threat…" | same (the title is "The Lord's Base of Operations", so it stands) |
| 1267 | P73 "a home-centered, priesthood-centered responsibility…" → P74 "…exempt from a bishop's assignment to work in this program" | **worse** ("this program") |
| 1815 | P32 → P34 "The Aaronic Priesthood is a segment of the government of the kingdom of God on the earth." ("It" named from the sentence before) | same |
| 2009 | "It is a destroyer" → "Anger is a destroyer" | same (pronoun named right) |
| 2391 | Moroni promise paraphrase → own testimony | **better** |
| 2777 | P20 "If we live righteously, the Holy Spirit will be our companion…" → P17 "The plan of Jesus would allow individuals to make a choice…" (the premortal council, retold) | slightly worse (closer to a story beat; v1 was a promise) |
| 4704 | P30 "We are miracles in our own right…" → P13 "There will always be plenty of miracles if we have eyes to see and ears to hear." | same |
| 4725 | song → song | still W |
| 4791 | "The service that counts is…" → "This is the service that counts, **brethren**—…" | slightly worse (keeps the vocative) |
| 5395 | P25 promise → P24 "…each accept the personal responsibility for preparing worthy, able, and committed volunteers…" | same |
| 5628 | "Look carefully at our homes…" → "Each of us will look carefully…" | slightly worse (plea → statement) |
| 2301, 3650, 3725, 5266, 1231 | (above) | 2301 better, 3650 worse, the rest same |

**Net on kickers:** the two banned sources v2 targeted (letter, prayer) are
gone. The song isn't, and four kickers got weaker by chance (1267, 3650, 5628,
4791). None of the four is a rule v2 changed: it's run-to-run variation, as
the topics are below.

### Questions

- **Dated-fact questions: none left.** I read all 289 questions and found no
  count, no "current", no "today", and no officeholder.
  - 8037: v1 7 questions (3 dated: members today, missionaries now, temples when
    finished) → **v2 5**, none dated. Two are thin: "How do Church leaders
    prepare their messages for general conference?" (P1 says only that they
    "sought heaven's help") and "What happens at a temple dedication?" (P4
    reports one dedication). **A.** 8037 didn't drop to `[]`; the rule allows
    questions the text answers, and these mostly are.
  - 8293: "Who is the current prophet…" and "Who are the members of the
    Quorum…" are gone; v2 asks only about the procedure (what a solemn
    assembly is, how to vote, a contrary vote, who stands, how leaders are
    presented). **G.**
- **Counts:** 289 questions in v2 against 294 in v1. No talk changed by more
  than 2: −2 on 8037, 2301 and 8393, +2 on 2675, 4802 (4 → 6) and 8536. 2838 has
  4 (an advisory).
- One near yes/no question: 4704 "Have miracles stopped since Christ ascended
  into heaven?" (v1 had one in 6068).

### Anything else that changed for the worse, field by field

- **Preview:** no title or surname error (41/41 pass). One regression:
  **3650** is `read_for_speaker`, and v2 wrote "President Kimball teaches that…".
  v1 said "reaffirms in this address, read for him by his secretary…", which
  is what "for anything other than sermon, describe what happened" asks. **A.**
  Improved: **3130** now says Tanner "reads the First Presidency's letter…"
  (v1: "explains that…"). The rest are rewordings of the same message.
- **Topics:** the topics prompt is unchanged, yet 11 of the 14 topic answers
  changed content (2 only changed order, 1 is the same). That's run-to-run
  variation, which the control can't see. The post-2023 names v1 measured
  still appear: `priesthood authority` on 1267 and now also 1815, and
  `sustaining` on 3130 (plus `Church leaders`). I didn't measure the usage
  years of the new picks (`virtue`, `heroes`, `Church callings`, `Church
  leaders`).
- **Stories:** 166 against 178. The drops are mostly borderline items v1 had
  (the scriptural mentions in 119, the sports analogies in 7754, 1208's
  "ancient Greece" mention, 8536's member who greets people), so mostly
  better. **2675** lost three real short accounts from members' letters (the
  potato garden, the little girl planting, the Filipino member crying): **A**.
  None is invented; every quote is checked.
- **Terms:** comparable. 119 has 'moody advice to young preacher' (odd).

## Reading the outputs (against §4)

The 15 review ids cover 3 per group. Verdicts: G good, A acceptable, W wrong,
— not generated. Columns: labels, type (content_type and text_problems),
title, kicker, topics, preview, questions, stories, terms.

| Talk | Group | lab | type | title | kicker | topics | preview | Q | stories | terms | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 119 | pre1971 | G | G | — | G | A | G | G | A | A | Same kicker as v1. 7 stories (v1 9); the P2 "war department telegram" is a general statement labelled `analogy`. 'faith' is broad. |
| 687 | pre1971 | G | A | G | A | A | G | G | A | G | `garbled` not borne out. Same title and kicker as v1. `virtue` added, `faith` and `service` dropped (both are among the five virtues). The P11 letters are a mention, kind `personal`. |
| 1267 | pre1971 | G | G | — | **A** | A | G | G | G | G | The kicker says "this program" (v1's P73 line was self-contained). `prophets` added on P20. 89,985 tokens: the largest request. |
| 2675 | 1970s–80s | G | A | — | G | — | G | G | A | G | `garbled` again. The preview is now focused (Sabbath, chastity, fidelity). 3 real member accounts dropped from stories. |
| 4791 | 1970s–80s | G | G | — | A | — | G | G | G | G | The kicker keeps "brethren—". |
| 4802 | 1970s–80s | G | G | — | A | — | A | G | A | A | Stock testimony kicker, as v1. The preview covers P2–P3 only. 6 questions (v1 4), none awkward now. P3 story kind `historical` (a relative's blessing). |
| 5001 | 1990s | G | G | — | G | — | G | G | G | G | |
| 5322 | 1990s | G | G | — | G | — | G | G | G | G | |
| 6068 | 1990s | G | G | — | — | — | G | G | G | G | First try this time (v1 needed a retry for the story paragraph). |
| 7754 | 2010+ | G | G | — | — | — | G | G | G | G | The sports-fan "analogy" v1 mislabelled is gone. |
| 8128 | 2010+ | G | G | — | — | — | — | G | G | A | Generic terms ('mercy', 'temptation'). |
| 8536 | 2010+ | G | G | — | — | — | — | G | G | G | |
| 3130 | non-sermon | G | G | — | **A** (null) | A | G | G | G ([]) | A | Null obeys the letter ban, but P1 would have served (see above). `sustaining` is a 2024+ name. The preview now says he reads the letter. |
| 3650 | non-sermon | G | G | — | A | — | A | G | G ([]) | G | "All three…" kicker. The preview says "teaches" and drops that it was read for him. |
| 525 | non-sermon | G | G (`prayer`) | — | **G** (null) | A | G | A | G ([]) | A | Null is right. Questions still come from the prayer ("How can I live a faithful life and serve others?" P3). |

Outside the 15: **4725 kicker W** (the song). My reading of all 50 found no W
on preview or topics, no invented story, and 10/10 non-sermons right (3130 and
8293 `sustaining`, 1231 and 2838 `report`, 3650 and 3725 `read_for_speaker`
with the flag, 8037 `brief_remarks`, 525 `prayer`, 2301 and 5266 sermons
with editorial notes).

## §7 unknowns

**5. No files changed, and each agent read only its own input: confirmed for
all 50 sessions.**
- **Hashes:** `runs/3bffc55a43f0644499060fb0bcdf7b46.json` holds 10 group
  hashes, and before = after for all 10.
- **Tool calls**, from `~/.t3/userdata/logs/provider/events.workflow-*.log`:
  every session made exactly one `Read` and one `t3_submit_output`; 47 also
  made one `ToolSearch`. Nothing else: no Bash, Glob, Grep, Write, Edit or
  web.
- **The Read path:** each session read
  `/srv/projects/talk-metadata-work/inputs/<its own id>.json` (50/50).
- **The measured folder:** no log mentions `talk-metadata-measured` (or the
  control folder).
- Every session ran `claude-haiku-5-5`, effort `high`.

## Usage

| Measure | v2 (50 sessions) | v1 (51 sessions) |
|---|---|---|
| Five-hour window | 0.25 → 0.30 (includes this Opus session) | 0.32 → 0.36 over ~47, then a reset |
| Seven-day window | 0.12 → 0.13 | 0.06 → 0.07 |
| API-equivalent cost (not billed; Pro) | **$0.832, $0.0166 per talk** | $0.828, $0.0166 per talk |
| Output tokens per session | median 12,314, max 19,899 | median 11,448, max 20,990 |
| Requests per session | 4 (47), 3 (3) | 4 (48), 3 (3) |

The first group of 5 ran at $0.021 per session (output median 16.9k), but the
run as a whole matched v1 exactly. **v2 costs the same per talk as v1** and
needed no retry.

**Full-run projection** (5,911 talks, the PILOT_V1 method): about 0.08–0.10%
of a five-hour window per talk, so about **480–530 five-hour points**, and at
~5 five-hour points per seven-day point, about **95–105 seven-day points:
roughly one whole week's Pro allowance**. That's the same as v1. The weekly
window is the limit, not the five-hour one.

## Time

| Measure | v2 | v1 |
|---|---|---|
| Agent time (`report`) | median 57 s, max 89 s | median 53 s, p90 75 s, max 90 s |
| Wall time per group of 5 (slowest agent) | 45–93 s | 58–95 s |
| Groups | 10, 50 talks in 13.4 min (16 s per talk) | 10 + 1 retry round, 13.6 min |
| **Child's wake delay** (last agent's result → next group's first session) | **6.6–8.6 s** | 3.0–3.5 s |
| Projection | 1,183 groups × ~(73 + 7.5) s ≈ **26.5 hours** with no usage waits | ≈ 26 hours |

The wake delay doubled against v1, but at about 7 s against a 73 s group it's
still small (≈ 10%). This Opus session was running analysis scripts on the
same machine during the run, which may account for part of it. It's no reason
to change the batch size of 100.

## Remaining changes (William's call)

**Prompt** (each would be prompt_version 3; none is needed for the gates):

1. **Song or scripture lines reworded into the speaker's sentence (4725).**
   Add: "A hymn, song or scripture line stays quoted material when the speaker
   rewords it into their own sentence, especially when a citation (`See …`,
   `Hymns, no. …`) follows it in the paragraph." Evidence: the Church used 0
   hymn kickers in 2023+ even though about 40 of those talks quote one.
   Against it: the 2023+ measurement counted 8859, an unquoted paraphrase of
   Exodus 19:5 in the speaker's words, as own words. The line between "own
   paraphrase" and "reworded lyric" needs drawing. My suggestion is that a
   citation in the same paragraph decides it: 4725 has one, and 8859 doesn't.
2. **Sustainings and the procedural exception (3130 vs 8293).** Say whether a
   sustaining or solemn assembly counts as a "short procedural address":
   - **Yes:** 3130 gets its P1 announcement (own words), and 8293 keeps its
     motion (or better, P2/P3 on what the solemn assembly is). This matches
     "any generated content beats none", and the Church's 8835 (Oaks
     introducing a solemn assembly) used an occasion line.
   - **No:** both are null. That's v2's 3130 and v1's 8293.
   - Either way, a kicker shouldn't name a then-current officeholder ("Russell
     Marion Nelson as prophet…"), for the same reason as the dated-fact
     question rule.
3. **"Stands on its own" (1267, 3650):** optional. The rule is already there,
   so it's a Haiku slip, and v1 got both right. An example might help: "not
   'this program' or 'all three' when the thing named is in another
   paragraph".

**Checks:** none needs changing. The overlap check can't see a source's kind
(4725 passes at 100%), so the prompt and review are the only guard, as §4.2
already says.

## Before the full run: William decides

1. **Prompt changes 1–2 above:** take them as prompt_version 3 (a re-pilot of
   the touched talks only: 4725, 3130, 8293, plus a few kicker talks, about
   10 sessions), or run v2 as is and accept 4725-type kickers as a known gap.
2. **Score the 15 talks below.**
3. **Pacing against the weekly window:** about one whole week's Pro
   allowance (95–105 seven-day points), the same as v1. Split it over two or
   more weeks, or cap it per day.
4. **Batch size 100:** keep it (wake delay ≈ 7 s).
5. **The full `prepare`:** allowed since the control ran (PILOT_V1). Not run
   here.
6. **PR #38 (v1 results) and this PR:** both are unmerged, into
   `talk-metadata/build`.

## William's 15-talk review

The same 15 ids as PILOT.md and PILOT_V1.md. Each talk's full answer is in the
appendix, and the records are in
`/srv/projects/talk-metadata-work/final/<id>.json` (v1's in
`/srv/projects/talk-metadata-history/pv1/final/<id>.json`). Score each field
**G**, **A** or **W**; "—" means not generated.

| # | Talk | Group | What to look at | labels | type | title | kicker | topics | preview | questions | stories | terms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 119 | pre1971 | 7 stories, mostly scriptural; same kicker | | | — | | | | | | |
| 2 | 687 | pre1971 | generated title; `garbled` label | | | | | | | | | |
| 3 | 1267 | pre1971 | kicker "this program"; largest request | | | — | | | | | | |
| 4 | 2675 | 1970s–80s | focused preview; fewer stories | | | — | | — | | | | |
| 5 | 4791 | 1970s–80s | kicker keeps "brethren" | | | — | | — | | | | |
| 6 | 4802 | 1970s–80s | stock-testimony kicker; 6 questions | | | — | | — | | | | |
| 7 | 5001 | 1990s | "delivers a message titled" | | | — | | — | | | | |
| 8 | 5322 | 1990s | "delivers a message titled" | | | — | | — | | | | |
| 9 | 6068 | 1990s | first try now | | | — | — | — | | | | |
| 10 | 7754 | 2010+ | pull-quote preview | | | — | — | — | | | | |
| 11 | 8128 | 2010+ | summary: questions, stories, terms only | | | — | — | — | — | | | |
| 12 | 8536 | 2010+ | summary: questions, stories, terms only | | | — | — | — | — | | | |
| 13 | 3130 | non-sermon | **kicker null** (letter banned; P1 unused) | | | — | | | | | | |
| 14 | 3650 | non-sermon | kicker "All three…"; preview says "teaches" | | | — | | — | | | | |
| 15 | 525 | non-sermon | **kicker null** (prayer); questions from a prayer | | | — | | | | | | |

§6's human-review gates: below 10% wrong on preview and topics, zero
invented stories, every non-sermon right. My own reading of all 50: no W on
preview or topics, no invented story, 10/10 non-sermons. My one W is the 4725
kicker.

## Appendix: the 15 review talks' answers

Format as in PILOT_V1.md: the header gives the group, the record's state and
attempt, the title, the speaker (`speaker_title`, surname; calling), the date,
paragraphs and words. The `OFF` lines are the Church's own fields and
`generate`. Then the labels, the generated fields with their paragraph numbers,
the questions (each with its evidence paragraph), the stories (paragraph, kind,
label | quote), the terms, and any skips, advisories and fixes.

### 119 [pre1971] final a1 | “He Is Risen from the Dead” | Albert E. Bowen (Elder Bowen; Of the Council of the Twelve Apostles) | 1944-04-09 | 50P 2576w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[26]: Christ's death and burial and resurrection from the dead bears fruit in the raising of all who die.
  src: His death and burial and resurrection from the dead bears fruit in the raising of all who die.
TOPICS: ['Resurrection', 'Jesus Christ', 'death', 'hope', 'faith']
PREVIEW P[26, 22]: Elder Bowen teaches that because Christ rose from the dead, all who die will be raised, giving hope to grieving mothers.
Q P22: How can I find hope when someone I love has died?
Q P26: What does Jesus Christ's resurrection mean for everyone who has died?
Q P38: Why is the resurrection so central to Christianity?
Q P50: What happens to the body of a loved one lost at sea or buried far away?
Q P44: How can I know the resurrection really happened when others doubt it?
S P3 scriptural: the angel announces the birth to Mary | the angel of God came to that mother at Nazareth
S P2 analogy: mother receiving the war department telegram | some home is not made desolate by receipt of a message from the war or navy department
S P13 scriptural: townspeople of Nazareth drive Jesus out | his own townspeople drove him out and through the city to the edge of the escapement
S P33 scriptural: Paul's conversion on the road to Damascus | He was on such mission to Damascus when the light appeared before him in the way
S P40 historical: Moody questions a young preacher | It is related that in Europe, the great evangelist, Mr. Moody, was asked by a young minister
S P49 scriptural: Jesus raises the widow's son at Nain | Having compassion upon that mother, Jesus bade her cease weeping
S P19 scriptural: the women find the empty tomb | an angel who was seated upon the stone which had been rolled back from the door of the tomb
TERMS: ['empty tomb', 'resurrection of the dead', 'grieving mothers', 'death of a son in war', 'losing a loved one', 'bodies lost at sea', 'universal resurrection', 'natural law and miracles', 'road to damascus', 'doubting the resurrection', 'christian hope', 'war casualties', 'hope after death', 'moody advice to young preacher']
ADVISORIES: ["search term has 6 words (5 asked): 'death of a son in war'"]
```

### 687 [pre1971] final a1 | Untitled | David O. McKay (None McKay; None) | 1954-04-03 | 19P 878w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics', 'title']
labels: pv=missing k=missing ct=sermon rfs=False tp=['garbled'] 
TITLE: Five Fundamental Virtues for Priesthood Holders
KICKER P[8]: Honesty, a childish sincerity, honest in dealing with our fellow men, is the foundation of all character.
  src: The second is honesty, a childish sincerity, honest in dealing with our fellow men. It is the foundation of all character.
TOPICS: ['virtue', 'honesty', 'loyalty', 'Articles of Faith']
PREVIEW P[6, 13]: David O. McKay teaches that five fundamental virtues should be associated with priesthood holders' sacred vow to do better: faith, honesty, loyalty, chastity, and a willingness to serve.
Q P6: What five virtues should a priesthood holder live by?
Q P8: What is the foundation of good character?
Q P8: How does being dishonest with people affect my prayers?
Q P9: How can I be loyal to my wife, my family, and my friends?
Q P10: What happens to the Spirit of God when a man helps break up another man's family?
Q P16: What does the Thirteenth Article of Faith teach about how to live?
S P11 personal: letters from broken-hearted wives | five or six letters that have come just this week from broken-hearted wives of some men
TERMS: ['priesthood holders', 'keeping covenants', 'marital loyalty', 'broken families', 'dishonest dealings', 'clean living', 'chastity', 'willingness to serve', 'honesty and prayer', 'sacred vow', 'withdrawal of the spirit']
FIXES: ["search term 'withdrawal of the Spirit' lowercased: 'withdrawal of the spirit'"]
```

### 1267 [pre1971] final a1 | The Correlation Program | Harold B. Lee (Elder Lee; Of the Council of the Twelve Apostles) | 1963-04-06 | 79P 6859w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[74]: No one holding the priesthood is to be exempt from a bishop's assignment to work in this program.
  src: No one holding the priesthood is to be exempt from a bishop's assignment to work in this program.
TOPICS: ['Church organization', 'priesthood authority', 'home teaching', 'prophets', 'curriculum']
PREVIEW P[13, 73, 74]: Elder Lee teaches that every priesthood holder is accountable for his stewardship and is expected to serve in the home-centered plan of the Correlation Program.
Q P13: What does it mean that priesthood holders are accountable for their stewardship?
Q P20: Why should priesthood holders support the decisions of the Church President?
Q P68: How do I prepare to be a home teacher to my assigned families?
Q P75: How can older priesthood holders still serve in the Church?
Q P34: How does the Church keep its priesthood and auxiliary programs working together?
S P2 historical: Fletcher's father hears a voice on the road | the father was called to go out with not much support from home
S P17 historical: Brigham Young rebukes secret meeting in Kirtland | They made the mistake of inviting Brigham Young to one of these secret meetings.
S P18 historical: President Clark counsels with President Grant | when President Grant called him to be a Counselor in the First Presidency, he was worried.
S P42 historical: Wendell Ashton leaves his wife's bedside | It was word from his home that his lovely wife had just passed away.
S P43 historical: J. Golden Kimball on Church Office Building staff | He was asked on one occasion how many people worked in the Church Office Building
TERMS: ['stick with the old ship', 'stewardship', 'general priesthood board', 'all-church coordinating council', 'auxiliary organizations', 'ward council', 'stake conferences', 'watch over the church', 'courses of study', 'priesthood correlation', 'leadership training', 'decentralized priesthood']
```

### 2675 [1970s–80s] final a1 | The Time to Labor Is Now | Spencer W. Kimball (President Kimball; President of the Church) | 1975-10-03 | 63P 2926w

```text
OFF preview: We welcome you to this general conference, whether in the building or on the air. We convey to you our best wishes and our affection.
OFF kicker: None
OFF topics: ['abortion', 'family', 'loyalty', 'missionary work', 'morality', 'work'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=['garbled'] 
KICKER P[56]: There should be total chastity of men and women before marriage and total fidelity in marriage.
  src: there should be total chastity of men and women before marriage and total fidelity in marriage
PREVIEW P[33, 35, 56]: President Kimball teaches that members must now do what the Lord has commanded, especially keeping the Sabbath, maintaining chastity, and being faithful in marriage.
Q P32: How can my family stop shopping on the Sabbath day?
Q P39: How can a husband and wife keep their marriage strong?
Q P46: What does the Church teach about abortion?
Q P56: What is God's standard for morality before and during marriage?
Q P15: Why should families plant gardens and trees?
Q P54: How can I stay honest about customs duties when crossing national borders?
Q P53: How can members help refugees who arrive with very little?
S P6 historical: sister's farewell at the last session | The last session is so special. President Kimball said goodbye to the people.
S P9 historical: sister who walked with Sister Kimball | I walked with Sister Kimball. I told her I could hardly believe I was walking with her.
S P11 historical: Filipino family stranded at gas station | We were still having our journey when our back tire got flat, so we had to stop.
S P27 historical: rural family tore down the old barn | It was a pioneer rural home with the usual barn, chicken house, and sheds.
S P29 historical: administrator and uprooted cedars in Africa | he came to a place where giant cedars had been uprooted and destroyed
S P51 personal: meeting Vietnamese refugees and remembering pioneers | we remembered our own people of the schooner days and the handcart days
TERMS: ['sabbath shopping', 'divorce rate', 'temple marriage', 'marriage partnership', 'home gardening', 'planting trees', 'area conferences', 'local missionaries', 'vietnamese refugees', 'customs duties', 'honesty', 'pornography', 'television violence', 'home evening']
```

### 4791 [1970s–80s] final a1 | The Service That Counts | Thomas S. Monson (President Monson; Second Counselor in the First Presidency) | 1989-09-30 | 74P 2872w

```text
OFF preview: While driving to the office one morning, I passed a dry-cleaning establishment which had a sign by the side of the front door. It read, “It’s the Service That Counts.” I suppose in a highly competitive field such as the dry-cleaning business and many others, the differentiating factor which distinguishes one store from another is, in actual fact, service.
OFF kicker: None
OFF topics: ['charity', 'missionary work', 'self-esteem', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[7]: This is the service that counts, brethren—the service to which all of us have been called, the service of the Lord Jesus Christ.
  src: This is the service that counts, brethren—the service to which all of us have been called, the service of the Lord Jesus Christ.
PREVIEW P[2, 6]: President Monson teaches that the service that counts is the Lord’s service, and that serving our fellow beings is serving God.
Q P7: How can I make my service to others count in the Lord's eyes?
Q P22: Why is the worth of a human soul so great in God's sight?
Q P13: How can I help less-active members come back to the service of the Lord?
Q P48: How can I know the Lord remembers me after I am released from a Church calling?
Q P12: What does the Lord promise those who go forth in His service?
Q P25: How can young men start learning the joy of service?
S P1 personal: dry-cleaning shop sign: service counts | While driving to the office one morning, I passed a dry-cleaning establishment
S P3 scriptural: King Benjamin's tents around the temple | pitched their tents round about the temple, every man having his tent with the door thereof towards the temple
S P21 personal: Brother Child's question about a soul's worth | Brother Child left the stand and began to walk down the aisle among the assembled priesthood brethren
S P26 historical: widow's letter about the youth dinner | Following Thanksgiving time a year or so ago, I received a letter from a widow
S P34 historical: Joseph Millett and the flour for Brother Hall | One of the great missionaries of pioneer times was Joseph Millett, who served a mission
S P42 historical: photo of a missionary found in Scotland | Let me share with you a wonderful experience which came to these grandsons of mine
S P49 personal: Clifton Rooker's seat at the Modesto conference | Many years ago I was assigned to divide the Modesto California Stake
TERMS: ['worth of a soul', 'less-active members', 'good example to youth', 'aaronic priesthood youth', 'widows and older members', 'released from callings', 'king benjamin', 'service to fellow beings', 'the lord remembers members', 'joseph millett', 'clifton rooker', 'missionary photograph', 'stake division']
```

### 4802 [1970s–80s] final a1 | Keep the Faith | F. Arthur Kay (Elder Kay; Released Member of the Second Quorum of the Seventy) | 1989-10-01 | 12P 820w

```text
OFF preview: My beloved brothers and sisters, this is indeed a challenge and an opportunity, a privilege that I had not anticipated and yet one of those great opportunities to do that which I have been called to do for the past five years—and that is to bear witness of our Lord and Savior, Jesus Christ.
OFF kicker: None
OFF topics: ['blessings', 'faith', 'testimony'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[12]: Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
  src: I bear you my witness that Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
PREVIEW P[2, 3]: Elder Kay teaches that God hears and answers prayer and that priesthood power brings great things into people's lives.
Q P5: What can a priesthood blessing do for someone facing a serious illness?
Q P2: How can I know that God hears and answers my prayers?
Q P2: What is the power of the priesthood, and what does it do in people's lives?
Q P5: What should I do when I feel that God has forgotten me?
Q P7: How can parents help their children build their own testimony of the gospel?
Q P11: How can I be a faithful example to my family?
S P3 historical: a child told to have Down's syndrome | had been promised that the little child would be normal and healthy
S P5 historical: Sharon with cystic fibrosis in Brisbane | a priesthood blessing told her to trust in the Lord with all of her heart
S P7 personal: a little boy at his parents' feet | my testimony came when I was a little boy at the feet of my parents.
S P10 family: grandchildren answering I will, Grandpa | Almost invariably there has come the response, “I will, Grandpa, I will.”
TERMS: ['down syndrome', 'cystic fibrosis', 'prenatal diagnosis', 'abortion decision', 'blessing of health', 'medical advances', 'trust in the lord', 'family testimony', 'parents teaching children', 'grandparents', 'first vision', 'restoration']
```

### 5001 [1990s] final a1 | The Moving of the Water | Boyd K. Packer (Elder Packer; Of the Quorum of the Twelve Apostles) | 1991-04-06 | 41P 2055w

```text
OFF preview: Elder Boyd K. Packer delivers a message titled "The Moving of the Water."
OFF kicker: None
OFF topics: ['Resurrection', 'adversity', 'disabilities', 'spirituality'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
  src: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
PREVIEW P[7, 29, 38]: Elder Packer teaches that handicaps are not a punishment for sin, that bodies and minds will be made perfect after this life, and that we should help the handicapped now.
Q P7: Why do some people have disabilities if it is not because of sin?
Q P20: What happens to a disabled body or mind after this life?
Q P35: How can I help a family that cares for a disabled member?
Q P15: How can I keep from teasing or making fun of people with disabilities?
Q P16: How can I help a classmate with a disability feel accepted?
Q P6: How can gospel truths help me endure a disability with courage?
S P14 family: teenagers mocking a girl with cerebral palsy | One of the girls laughingly mimicked one who suffered from cerebral palsy
S P8 scriptural: Jesus and the man born blind | As Jesus passed by, he saw a man which was blind from his birth
S P1 scriptural: the pool at Bethesda and its waiting folk | Now there is at Jerusalem by the sheep market a pool, which is called in the Hebrew tongue Bethesda
S P16 personal: classmates lifting a boy up the steps | As the class marched in, two strong young classmates gracefully lifted him up the steps.
S P17 personal: Heidi buried in her father's shoulder | The father turned so that I could see Heidi’s face, which was buried into his shoulder
S P27 analogy: droplet of water compared to the oceans | If a microscopic droplet of water should represent the length of mortal life
TERMS: ['cerebral palsy', 'physical impairment', 'mental illness', 'caregivers of disabled family members', 'ridiculing the handicapped', 'suffering not caused by sin', 'pool of bethesda', 'healing after death', 'perfect frame', 'premortal existence', 'compassion for the handicapped', 'deaf child']
```

### 5322 [1990s] final a1 | Spiritually Strong Homes and Families | Joseph B. Wirthlin (Elder Wirthlin; Of the Quorum of the Twelve Apostles) | 1993-04-04 | 39P 2461w

```text
OFF preview: Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."
OFF kicker: None
OFF topics: ['family', 'family home evening', 'home'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries.
  src: If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries
PREVIEW P[9, 11]: Elder Wirthlin teaches that families can build spiritually secure homes by making them gospel centered and houses of prayer, faith, learning, and order.
Q P14: How can I make my home a place of prayer?
Q P26: What blessings come from holding family home evening faithfully?
Q P38: How can I build a home that shelters my family from the storms of life?
Q P23: How do I teach my children the gospel at home?
Q P35: How should parents set limits and order for their children at home?
Q P38: What does it mean for a home to become a house of God?
S P2 historical: Sister Beaumont and the winter storm | Sister Karen Beaumont described her feelings about the raging winter storms that come to their area.
S P17 scriptural: Nephi returning for the brass plates | In faith, Nephi returned to Jerusalem for the plates of brass
S P17 scriptural: Alma praying for his wayward son | Alma prayed in faith for the repentance of his wayward son
S P29 family: the mother's singing and story hour | She seated herself in a well-used rocking chair, admonished us to listen carefully, to sing well, and to ask questions.
S P32 family: family home evening at the dinner table | When I was a boy, our family home evening took place at the dinner table.
TERMS: ['family prayer', 'scripture study at home', 'parental authority', 'teaching children at home', 'single-parent families', 'storms of life', 'foundation rock', 'family traditions', 'pioneer heritage', 'nephi and alma', 'missionary preparation', 'temple worthiness']
```

### 6068 [1990s] final a1 | Look to God and Live | Thomas S. Monson (President Monson; First Counselor in the First Presidency) | 1998-04-05 | 65P 2335w

```text
OFF preview: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF kicker: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF topics: ['Atonement', 'Holy Ghost', 'Jesus Christ', 'Resurrection', 'adversity', 'patience'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[13, 25, 41]: President Monson teaches that when life's blows feel overwhelming, we can draw comfort and patience from the Savior's example and the gospel.
Q P25: How can I cope when life's blows feel overwhelming?
Q P27: How can I feel the Lord's comfort when I am going through hard times?
Q P6: Why do faithful people have to go through trials and afflictions?
Q P13: How can I be patient when I expect answers right away?
Q P35: How do I trust the Lord when His promise seems impossible?
Q P64: How can I find peace when I am grieving the loss of a loved one?
S P1 family: family Disneyland trip and Splash Mountain | My wife and I a few years ago joined our children, their companions, and the grandchildren at Disneyland
S P7 scriptural: Job shorn of possessions and family | Shorn of his possessions, scorned by his friends, afflicted by his suffering, shattered by the loss of his family
S P29 scriptural: Elijah and the widow at Zarephath | behold, I have commanded a widow woman there to sustain thee
S P56 historical: the Hilton family's graves in Samoa | Tragically, all three died in Samoa, and in 1895 the Hiltons returned from their mission childless.
TERMS: ['trials and afflictions', 'burdens', 'heartache', 'grief', 'losing a child', 'tragedy', 'book of job', 'elijah and the widow', 'gethsemane', 'samoa', 'time of probation', 'instant solutions', 'spiritual comfort', 'mortal life']
```

### 7754 [2010+] final a1 | Pride and the Priesthood | Dieter F. Uchtdorf (President Uchtdorf; Second Counselor in the First Presidency) | 2010-10-03 | 41P 2152w

```text
OFF preview: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF kicker: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF topics: ['humility', 'pride', 'priesthood', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[27, 31]: President Uchtdorf teaches that pride turns off priesthood power, while humility, found in losing ourselves in service to others, turns it back on.
Q P30: How can I become more humble in my priesthood service?
Q P21: How do I avoid pride when I am praised or given a position?
Q P12: What is pride, and why is it called the original sin?
Q P8: What is the difference between being proud of someone and being prideful?
Q P27: Why does pride turn off priesthood power?
Q P15: Why does pride make people envy or tear down others?
S P4 family: his wife's reply about the talk topic | It is so good that you talk about things you know so much about.
S P20 personal: President Faust's advice about inhaling praise | Dieter, be thankful for this. But don’t you ever inhale it.
S P33 analogy: the airline captain's pen that never complained | The pen did not complain when I wanted to use red ink instead of blue.
TERMS: ['self-elevation', 'personal rameumptom', 'original sin', 'self-glorification', 'self-importance', 'public image', 'envy and vanity', 'tearing others down', 'sports rivalry', 'service to others', 'selfishness', 'contention', 'humble service']
```

### 8128 [2010+] final a1 | Strengthened by the Atonement of Jesus Christ | Dallin H. Oaks (Elder Oaks; Of the Quorum of the Twelve Apostles) | 2015-10-03 | 33P 1807w

```text
OFF preview: Dallin H. Oaks testifies of the power of Christ’s Atonement to strengthen and help us in the pains, afflictions, and infirmities of mortality.
OFF kicker: Because of His Atonement, the Savior has the power to succor—to help—every mortal pain and affliction.
OFF topics: ['Atonement', 'Jesus Christ', 'addiction', 'disabilities', 'healing'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P7: Why does Jesus Christ understand the pain I go through?
Q P14: If the Savior does not heal my illness, how does He help me?
Q P31: What can I do to receive the Savior's strength when I am struggling?
Q P22: How can I cope with depression or a physical or mental disability?
Q P29: Who can receive the Savior's strength through His Atonement?
Q P23: How can the Savior's Atonement help someone overcome an addiction?
S P23 historical: prisoner's letter about Christ's love | I know that our Savior is walking these halls, and I have often felt Christ’s love within these prison walls.
TERMS: ['succor', 'descended below all things', 'sustaining strength', 'bear the burdens', 'temptation', 'sorrow', 'depression', 'singleness', 'rejection', 'mercy', 'asking for help', 'lift us up']
```

### 8536 [2010+] final a1 | The Need for a Church | Dallin H. Oaks (President Oaks; First Counselor in the First Presidency) | 2021-10-02 | 25P 1648w

```text
OFF preview: President Oaks teaches the blessings of belonging to the Church of Jesus Christ.
OFF kicker: The scriptures clearly teach the origin and need for a church directed by and with the authority of our Lord, Jesus Christ.
OFF topics: ['Church attendance', 'Church membership', 'priesthood', 'service', 'unity', 'worship'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P6: Why did Jesus Christ organize a church?
Q P24: Why does the Church matter if I can be a good person without it?
Q P7: Why should I keep going to church if I feel offended or don't learn anything?
Q P9: How can I make the most of going to church each week?
Q P16: How does going to church help me repent and grow spiritually?
Q P12: How can church help me learn to serve others?
Q P13: How can church help my children stay in the faith?
S P2 historical: Kenneth and Lucille who skip church | Kenneth and his wife, Lucille, are good people, honest and upright.
S P23 historical: Parley P. Pratt learning from Joseph Smith | I felt that God was my heavenly Father indeed; that Jesus was my brother
TERMS: ['sabbath meetings', 'declining religious attendance', 'individualism', 'spiritual growth', 'repentance', 'missionary service', 'humanitarian efforts', 'associating with other believers', 'raising spiritually strong children', 'saving ordinances', 'good works outside organized religion', 'cooperative efforts', 'membership councils', 'belonging']
```

### 3130 [non-sermon] final a1 | Revelation on Priesthood Accepted, Church Officers Sustained | N. Eldon Tanner (President Tanner; First Counselor in the First Presidency) | 1978-09-30 | 38P 1539w

```text
OFF preview: In early June of this year, the First Presidency announced that a revelation had been received by President Spencer W. Kimball extending priesthood and temple blessings to all worthy male members of the Church. President Kimball has asked that I advise the conference that after he had received this revelation, which came to him after extended meditation and prayer in the sacred rooms of the holy temple, he presented it to his counselors, who accepted it and approved it. It was then presented to the Quorum of the Twelve Apostles, who unanimously approved it, and was subsequently presented to all other General Authorities, who likewise approved it unanimously.
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker', 'topics']
labels: pv=opening_lines k=missing ct=sustaining rfs=False tp=[] 
KICKER: null
TOPICS: ['priesthood', 'revelation', 'sustaining', 'Church leaders']
PREVIEW P[8, 16]: President Tanner reads the First Presidency's letter extending priesthood and temple blessings to all worthy male members, then presents Church officers for a sustaining vote.
Q P1: How did Church leaders approve a revelation extending the priesthood to all worthy men?
Q P8: Who can be ordained to the priesthood regardless of race or color?
Q P6: Why did the Church extend priesthood and temple blessings to all worthy men?
Q P8: How does a priesthood leader decide whether a man is worthy to be ordained?
Q P9: How can I prepare myself to receive the priesthood and the blessings of the gospel?
Q P15: What does it mean to be an emeritus member of the First Quorum of the Seventy?
TERMS: ['priesthood for all worthy men', 'race or color priesthood', 'priesthood ordination worthiness', 'emeritus member of the seventy', 'upper room of the temple', 'temple blessings for all members', 'expansion of the church worldwide', 'general authorities sustaining', 'first presidency letter', 'unanimous approval revelation', 'aaronic priesthood ordination', 'presiding bishopric']
SKIPPED: {'kicker': "The speaker's own sentences are procedural or about the occasion; the central message appears only in the letter and statement read aloud (P8-P9, P14-P15), which cannot be a source.", 'stories': 'No story or concrete illustration in the text; it is a letter read aloud, statements, and officer lists.'}
```

### 3650 [non-sermon] final a1 | Remember the Mission of the Church | Spencer W. Kimball (President Kimball; President of the Church) | 1982-04-03 | 23P 1323w

```text
OFF preview: (Read by his personal secretary, D. Arthur Haycock)
OFF kicker: (Read by his personal secretary, D. Arthur Haycock)
OFF topics: ['mission of the Church'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=editorial_note k=editorial_note ct=read_for_speaker rfs=True tp=[] 
KICKER P[9]: All three are part of one work—to assist our Father in Heaven and His Son, Jesus Christ, in their grand and glorious mission.
  src: All three are part of one work—to assist our Father in Heaven and His Son, Jesus Christ, in their grand and glorious mission
PREVIEW P[6, 9]: President Kimball teaches that the three parts of the Church's mission form one work, assisting God in bringing about the immortality and eternal life of mankind.
Q P6: What are the three parts of the mission of the Church?
Q P15: How do I trust the Lord when His purposes are not clear to me?
Q P18: How can I get through personal trials and challenges?
Q P19: How does prayer help me during adversity and hard times?
Q P13: Why is regular temple attendance important?
Q P17: How should I treat critics of the Church?
TERMS: ['vicarious ordinances', 'temple attendance', 'genealogical research', 'temple building', 'member missionaries', 'respond to critics', 'peacemakers', "trusting the lord's purposes", 'personal trials', 'prayer in adversity', 'family home evening', 'growth in righteousness']
SKIPPED: {'stories': 'No story or concrete illustration is told; the talk gives quotations and general counsel only.'}
```

### 525 [non-sermon] final a1 | Invocation | LeGrand Richards (Bishop Richards; Presiding Bishop of the Church) | 1951-04-07 | 7P 520w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=prayer rfs=False tp=[] 
KICKER: null
TOPICS: ['death', 'prayer', 'prophets']
PREVIEW P[2, 7]: Bishop Richards offers an invocation asking that these services comfort all who mourn and honor the life of a prophet, seer, and revelator.
Q P4: How do I pray for people who are grieving?
Q P7: How can I find comfort when someone I love has died?
Q P7: What does the Savior promise to those who mourn?
Q P3: How can I live a faithful life and serve others?
Q P2: How can I show honor to someone who has died?
TERMS: ['mourning', 'grief', 'the bereaved', 'loss of a loved one', 'comfort in sorrow', 'consolation', 'funeral prayer', 'holy spirit', 'tribute', 'honoring a family name', 'unselfish service', 'keeping the commandments', 'example of a faithful life']
SKIPPED: {'kicker': "Every line that reads as a message is a petition or tribute addressed to God within the prayer, so no line stands alone as the talk's central message.", 'stories': 'The talk is a prayer and tells no story or illustration.'}
```
