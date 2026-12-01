# Talk metadata re-pilot, prompt_version 1 (2026-12-01)

The §6 pilot again, under prompt_version 1, plus the topics control that the v0
pilot couldn't run. The same 50 talks
(`/srv/projects/talk-metadata-measured/sample/pilot50.json`) and the same loop
([PILOT.md](PILOT.md) "The run"): T3 workflow `talk-meta` (v4) → one
`talk-batch` child → one Haiku 5.5 agent per talk, effort `high`,
`full-access`, in the work-folder project → `raw/` → `validate` → `final/`.
Then the 20 control talks
(`/srv/projects/talk-metadata-measured/sample/topics_control.json`) in their
own folder, `/srv/projects/talk-metadata-control`, with the official topics
hidden. Spec: [GENERATION_SPEC.md](GENERATION_SPEC.md) §4 (v1), §6 "Gates
under prompt_version 1", §7 (workflow v4), §8 step 6.

**Verdict:** every mechanical gate **passes**:
- 49 of 50 talks passed on the first try (48 needed).
- The one failure passed on its retry, and the retry kept every other field.
- Labels agree with the measurement on 57 of 57.
- Every non-sermon is classified right.
- No crash and no question for a person.

The **topics control fails one of its two targets**:
- 50% of the generated topics are in the official list (60% needed).
- 55% of the official topics were recovered (50% needed).

The failure has two causes, both shown below with data:
- The topic list carries era renames. `Atonement of Jesus Christ` is a 2026
  name, and Haiku chose it on 5 of 20 talks.
- The Church gave several control talks fewer topics than we ask Haiku for.

No check was wrong in the pilot. The control target isn't changed here; it's
William's call (below). My read of the outputs found three kickers taken from a
source §4.2 bans: 525, 3130 and 4725.

## The runs

| | Pilot | Control |
|---|---|---|
| Key | `pilot-pv1-1` (never used before) | `control-pv1-1` (never used before) |
| Payload | `{"ids": <the 50>}` | `{"work": "/srv/projects/talk-metadata-control", "ids": <the 20>}` |
| Parent run | `a942f6ba5f566f9df656bc316bd53512`, completed | `3076cb642f98e30838fda6ffe4d63fbd`, completed |
| Child run | `5126e0c765d99429972f4f8254c8328d` (`talk-batch 119… (50 talks, attempt 1)`), outcome `done`, done 50, failed 0 | `a0ae38ef59cb10ba8c16a47181d7f230` (`talk-batch (topics control) 7783… (20 talks, attempt 1)`), `done`, done 20, failed 0 |
| Started / last agent ended | 20:36:54 / 20:50:31 UTC (13:36–13:50 MST), 13.6 min | 20:52:57 / 20:57:36 UTC, 4.6 min |
| Agent sessions | **51**: 50 first tries plus 1 retry (6068) | **20**, no retry |
| Outright agent failures, `usage_blocked`, `quality_stop`, `save_failed`, parked talks | none | none |

**Before, checked:**
- The stable worktree `/srv/projects/lds-sci-mcp-talk-metadata` is at
  `2b01cfa`, which is `origin/talk-metadata/build` (the merge of #37).
- `~/.t3/workflows/talk-meta.ts` is byte-identical to the repo copy.
- `talk_metadata.py version` reports `api 4, prompt_version 1, schema_version 2`.
- `next` gave 50 pending in the work folder and 20 pending in the control folder.
- No workflow run was running or waiting. The only other Claude sessions were
  the thread that built v1 (`mcp:b2381f96…`) and one other (`mcp:c0ec2ba9…`,
  last active 13:09 MST), both idle.

Nothing was changed while either run was live: not the workflow, prompt,
script, inputs or labels. No database was written, Weaviate wasn't touched, and
no Haiku session ran beyond these 71.

**Usage meter** (`rate_limit_info` in the provider logs, as in PILOT.md):

| When | Five-hour | Seven-day |
|---|---|---|
| Before the pilot (20:36 UTC) | 0.32 | 0.06 |
| Last pilot agent before the window reset | 0.36 | 0.07 |
| The five-hour window reset at 20:50 UTC, during the pilot's last group (`resetsAt` 1796158200 → 1796176200) | 0.00 | 0.07 |
| Before the control (20:52 UTC) | 0.00 | 0.07 |
| After the control (20:59 UTC) | 0.05 | 0.08 |

## Where the 70 ended up

| State | Pilot | Control |
|---|---|---|
| `final/`, first try | 49 | 20 |
| `final/`, after retry | 1 (6068) | 0 |
| `failed/` | 0 | 0 |
| `raw/` waiting | 0 | 0 |

`report` in the work folder still shows 3 pending: the smoke-test inputs (1158,
2459, 8844), which aren't in the pilot. The v0 records in `final/`/`failed/`
were superseded (same file names, now prompt_version 1). `v0-leftover/` still
holds 5266's v0 raw answer.

## §6 mechanical gates (under the v1 checks)

"First try" means no `validate` error. Advisories and fixes don't count against it.

| Gate | Target | Result | Pass? |
|---|---|---|---|
| Schema-valid on the first try | ≥ 48/50 | **49/50** (control: 20/20). T3's `returns` shape: 71/71 sessions submitted once. | **yes** |
| No talk fails after its retry | 0 | 6068 passed on retry | **yes** |
| Kicker source check after retry | 100% | 0 failures in 34 kicker answers (33 kickers, 1 null with a reason: 8293) | **yes** |
| Story quote check after retry | 100% | 1 first-try failure (6068), passed on retry | **yes** |
| Topics all on the list | 100% | 14/14 pilot and 20/20 control answers; **no case fix was needed** (v0: 3 of 14 failed on case) | **yes** |
| Largest request < 100k | record | **84,396 tokens, 1267** (the longest talk). Next: 288 83,428; 1815 81,833. Median 69,191. Control max 77,108 (7997). | **yes**, 15.6k to spare |
| Usage per talk | record | see "Usage" | recorded |
| Time per talk, wake delay | record | see "Time" | recorded |

### Advisories (13 in 12 talks; none in 38)

| Kind | Count | Talks and values |
|---|---|---|
| search term of 6–8 words | 11 | 119 'paul on the road to damascus', 189 'bring all the tithes into the storehouse' (7), 4704 'eyes to see and ears to hear' (7), 4791 'lord is mindful of his servants', 5001 'caring for a disabled family member', 5552 'reading the book of mormon together', 5552 'small steps in the wrong direction', 5924 'small stone at the front gate', 8128 "earth has no sorrow that heav'n cannot cure" (8), 8393 'christ in the book of mormon', 3130 'priesthood extended to all worthy males' |
| likely_questions 1–4 | 2 | 2777 (4), 4802 (4) |
| everything else (kicker or preview words, preview paragraphs, term count, topics count) | 0 | |

Control advisories: 2, both 6–7-word terms (7844 'here a little and there a
little', 7997 'instruments in the hands of god').

**The long terms read well.** They are a scripture phrase (189, 4704), a hymn
line (8128) or a specific search phrase (5001, 5552). None is a sentence about
the talk, so none would have been worth a retry. Under v0, all 11 would
have failed the talk; v0's 6160 and 525 failures were exactly this kind.

### Fixes validate made (12 in 5 talks)

All 12 lowercased a search term that had a proper noun: 6068 ×5 ('widow of
Zarephath', 'Gethsemane', …), 8393 ×3, 8037 ×2 ('KSL radio'), 8132 ×1, 525
×1. Control: 4 more (8374, 8646). No topic case fix, no dropped duplicate, no
added "?", and no `null` group without its keys were needed.

## Failures, every one

| Talk | Try | Reason | Cause | Kind |
|---|---|---|---|---|
| 6068 | 1 | story "Christ's agony in Gethsemane" quote is not copied exactly from P43 | The story starts in P43 (the Gethsemane account Monson reads out), but the quote "his sweat was as it were great drops of blood falling down to the ground" is in **P49**. The words are exact, but the paragraph is wrong. | **Haiku slip.** The prompt says the quote is copied "from that paragraph" (the one where the story starts). The check is right: a quote has to point into its own paragraph. |

**The retry kept every field that passed** (`provenance.earlier_attempts`
compared with the final record): the labels, content type, preview,
preview_paragraphs, all 6 questions, skipped, and the other 4 stories are
identical. Only the Gethsemane story changed (P43 with a quote from P43). The
search terms differ only by validate's lowercasing of the stored answer. v0's
retries redid the talk (6160 dropped its preview, 525 broke a term); v1's retry
brief fixed that.

No code bug and no check fault turned up. The v0 crash (5266) and the "save
failed but done" path didn't recur. 5266 returned a complete answer.

## Label check (`score-labels --ids <the 50>`)

| | Final answers | All attempts |
|---|---|---|
| Preview kind | **37 agree, 0 disagree** | 38 / 0 |
| Kicker kind | **20 agree, 0 disagree** | 21 / 0 |

Confusion: preview opening_lines 12/12, editorial_note 8/8, pull_quote 8/8,
summary 9/9; kicker quote 16/16, editorial_note 4/4.

- **8293 is fixed:** "In a solemn assembly, President Eyring presents the
  names…" is now `summary` (the v0 miss). The non-sermon summary line in
  prompt v1 did it.
- **`input_changed_since_measured`: 8100, 8128, 8130, 8132, 8037.** These are
  the five inputs that lost their trailing `end #primary` / `end #secondary`
  paragraphs. Their official preview and kicker are unchanged, so I read them by
  hand. All five previews are third-person summaries ("Bishop Gérald Caussé
  invites us…", "Dallin H. Oaks testifies…", "Randall K. Bennett describes…",
  "President Henry B. Eyring reminds…", "President Thomas S. Monson
  welcomes…"), and all five kickers are lines from the talk. Haiku's
  `summary`/`quote` is right on all 10. Each input now ends on real text.
- The five "delivers a message titled" previews (5001, 5322, 5395, 5552, 5628)
  are all `editorial_note` with a generated preview, as decided.

**Haiku keeps the labelling job.** It's 57/57 here, against the measurement's
57/57. That's "at least as accurate", the §6 rule.

## Topics control (`--work /srv/projects/talk-metadata-control score-topics`)

**Overall: 94 generated, 85 official, 47 matched.**

| Target | Result | Pass? |
|---|---|---|
| ≥ 60% of generated topics in the official list | **50.0%** (47/94) | **no** |
| ≥ 50% of official topics recovered | **55.3%** (47/85) | yes |

Per talk (bold = matched):

| Talk | Year | Official | Generated | In official | Recovered |
|---|---|---|---|---|---|
| 7783 | 2011 | Atonement, Jesus Christ, **adversity**, **healing**, humility, opposition, patience | Atonement of Jesus Christ, **healing**, **adversity**, repentance | 0.50 | 0.29 |
| 7844 | 2011 | **Holy Ghost**, **teaching** | **teaching**, **Holy Ghost**, learning, agency | 0.50 | 1.00 |
| 7881 | 2012 | **Jesus Christ**, **discipleship**, **faith** | **discipleship**, **Jesus Christ**, **faith**, love, miracles | 0.60 | 1.00 |
| 7905 | 2012 | **priesthood**, spirituality, talents, **youth** | spiritual gifts, **youth**, **priesthood**, service, patriarchal blessings | 0.40 | 0.50 |
| 7994 | 2013 | **agency**, family, **marriage**, plan of salvation | choices, **agency**, spiritual growth, self-control, **marriage** | 0.40 | 0.50 |
| 7997 | 2013 | activation, **covenants**, fellowshipping | **covenants**, service, ministering, love, missionary work | 0.20 | 0.33 |
| 8011 | 2014 | **communication**, love, marriage | **communication**, anger, understanding, compassion, listening | 0.20 | 0.33 |
| 8044 | 2014 | Jesus Christ, **contention**, kindness, **love**, religious freedom, **respect**, truth | **love**, **contention**, nonmembers, family, **respect** | 0.60 | 0.43 |
| 8046 | 2014 | education, family, **home**, **parents**, **prayer**, teaching | **parents**, **home**, **prayer**, children, example | 0.60 | 0.50 |
| 8066 | 2014 | **family**, **family history**, home, **temple work** | **family history**, **temple work**, plan of salvation, **family**, ordinances | 0.60 | 0.75 |
| 8104 | 2015 | Jesus Christ, **agency**, missionary work, **plan of salvation**, **religious freedom** | **religious freedom**, **agency**, freedom, premortal existence, **plan of salvation** | 0.60 | 0.60 |
| 8183 | 2016 | Easter, **Jesus Christ**, **Resurrection**, adversity, **death**, **hope**, plan of salvation | **Resurrection**, **death**, **hope**, **Jesus Christ** | 1.00 | 0.57 |
| 8191 | 2016 | **prayer** | **prayer**, faith, Godhead, Holy Ghost, Jesus Christ | 0.20 | 1.00 |
| 8223 | 2017 | Atonement, **Holy Ghost**, **Jesus Christ**, **covenants**, divine nature | holiness, **covenants**, **Jesus Christ**, **Holy Ghost** | 0.75 | 0.60 |
| 8337 | 2018 | **Book of Mormon**, **prophets**, revelation, **testimony** | **prophets**, **testimony**, Jesus Christ, **Book of Mormon**, sustaining, Russell M. Nelson | 0.50 | 0.75 |
| 8374 | 2019 | **Aaronic Priesthood**, **discipleship**, spirituality | priesthood, temptation, preparation, **discipleship**, **Aaronic Priesthood** | 0.40 | 0.67 |
| 8388 | 2019 | **Jesus Christ** | **Jesus Christ**, ministering, gathering, Atonement of Jesus Christ | 0.25 | 1.00 |
| 8646 | 2023 | Book of Mormon, Jesus Christ, **forgiveness**, **healing**, redemption | **healing**, Atonement of Jesus Christ, **forgiveness**, compassion | 0.50 | 0.40 |
| 8819 | 2025 | Atonement, Jesus Christ, **forgiveness**, **healing**, **repentance** | Atonement of Jesus Christ, **forgiveness**, **healing**, **repentance** | 0.75 | 0.60 |
| 8858 | 2026 | Jesus Christ, **adversity**, **covenants**, discipleship, **joy**, love | **covenants**, Atonement of Jesus Christ, Heavenly Father, **joy**, **adversity** | 0.60 | 0.50 |

All 20 control answers are otherwise normal: 20/20 first try, topics on the
list, previews and labels as in the pilot. 8191's preview is `summary`, so
it's left out.

### Why it misses, measured

Topic use was counted from `core.55.db` (`talk_topic` joined to
`conference_topic`, dumped with `scripts/db_schema_extractor.py -t … -s N`):
16,508 assignments, and every one of the 335 names is used at least once.

1. **Era renames in the list.** `Atonement of Jesus Christ` is on 8 talks, all
   from 2026. `Atonement` is on 305 talks, from 1971 to 2025. Haiku chose the
   2026 name on 5 of the 20 control talks (7783, 8388, 8646, 8819, 8858) and
   never chose `Atonement`. In those 5 it also left out `Jesus Christ`, which
   the official list has (6 of the 38 misses are `Jesus Christ`). The same
   pattern holds elsewhere in the list:
   - 19 names are first used in 2023 or later: `spiritual growth` (5 talks,
     2024+) beside `spirituality` (289, through 2022); `priesthood authority`
     (2, 2025) beside `authority` (24); `sustaining` (3, 2024+); `missionary
     service` (9, 2024+); `priesthood power` (5); and others.
   - 103 names were last used in 2019 or earlier: `home teaching`,
     `Godhead`, `Word of Wisdom`, `self-esteem` and others.

   Rare or recent names among the generated topics: 13 of 94 in the control,
   and 4 of 61 in the pilot (1267 `priesthood authority`, 3130 `sustaining`,
   620 `literature`, 1231 `Doctrine and Covenants`). **For the full run this
   matters beyond the gate.** 1,842 talks need topics, mostly from 1942–1970.
   If Haiku spreads them over a 2026 name and its 1971–2025 twin, the same
   subject is split in two across the corpus.
   - Counting `Atonement of Jesus Christ` as `Atonement`: 49/94 = **52.1%** in
     official, 57.6% recovered. That's still under 60%.
2. **Short official lists cap the score.** We ask for 2–6 topics. The Church
   gave 8191 and 8388 one topic each, and 7844, 7881, 7997, 8011 and 8374
   three or fewer. A talk can't score above official ÷ generated. With
   Haiku's counts, **the best possible score on these 20 talks is 72/94 =
   76.6%**, even if every official topic were found. Many of the extras
   are defensible on the text. 8191 ("The Soul's Sincere Desire") is a prayer
   talk built on "Prayer is essential to developing faith", and Haiku added
   `faith`, `Holy Ghost`, `Jesus Christ`, `Godhead`; the Church gave only
   `prayer`.
3. **Real misses.** Some talks lose the main subject. 8011 is about a husband
   and wife (the semi-truck story, then marital communication), and Haiku
   gave `anger`, `understanding`, `compassion`, `listening` but not
   `marriage` or `love`. 7997's `ministering` is the post-2018 word where the
   Church tagged `activation`/`fellowshipping`.

**Is the check wrong?** The arithmetic is right: `score-topics` counts exactly
what §6 says. The 60%/50% targets have no recorded source in the spec, so they
are estimates. §6 says a wrong check is fixed and proven on real data, never loosened to pass. The 76.6%
ceiling shows the 60% precision target leaves little room when Haiku is asked
for 2–6 and the Church often gave 1–3. I have **not** changed the target or
the scoring. Options are below for William.

## Reading the outputs (against §4)

I read all 70 answers and checked the doubtful ones against the talk text.
Verdicts: G good, A acceptable, W wrong, — not generated. Columns: labels,
type, title, kicker, topics, preview, questions, stories, terms.

| Talk | Group | lab | type | title | kicker | topics | preview | Q | stories | terms | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 119 | pre1971 | G | G | — | G | A | G | G | A | G | "His" → "Christ's", right (P25–26). 'faith' is broad. 9 stories; P33 (Paul hounding Christians) is a quotation from Acts, not a retelling. |
| 687 | pre1971 | G | G | G | A | A | G | G | A | G | **Title:** "Five Fundamental Virtues for Priesthood Holders", on the text (P6). The kicker joins "honesty… It is the foundation of all character" (an allowed join); it's one of five virtues, not the thesis. The preview starts **"David O. McKay"**: `speaker_title` is null and the text never says "President", so the full name is what v1 asks. v0 wrote "President McKay", correct for 1954 but from outside knowledge. P11 "letters" is a mention. |
| 1267 | pre1971 | G | G | — | G | G | G | G | G | G | The kicker now comes from P73 ("a home-centered, priesthood-centered responsibility"), the correlation message itself. v0 took the Fletcher story. |
| 2675 | 1970s–80s | G | A | — | G | — | A | G | G | G | `garbled` again, not borne out. The preview lists three counsels. The story kinds are now `historical` for members' letters (v0: personal/family); the v1 kind definitions did it. |
| 4791 | 1970s–80s | G | G | — | G | — | G | G | G | A | The kicker is now a full sentence ("The service that counts is the service…"; v0 was a fragment). |
| 4802 | 1970s–80s | G | G | — | A | — | A | A | A | A | Stock testimony kicker, as in v0. 4 questions, one awkward ("What does the Doctrine and Covenants teach about how a person comes to know…"). The P3 story kind is `other` (a relative's blessing). The term 'doctrine and covenants 46' is a reference. |
| 5001 | 1990s | G | G | — | G | — | G | G | G | G | |
| 5322 | 1990s | G | G | — | G | — | G | G | G | G | |
| 6068 | 1990s | G | G | — | — | — | G | A | G | G | One near yes/no question ("Is there hope when my sorrow…"). The retry fixed only the story. |
| 7754 | 2010+ | G | G | — | — | — | G | G | A | A | Sports fans "vilify their rivals" labelled `analogy` (an observation). Some generic terms. |
| 8128 | 2010+ | G | G | — | — | — | — | G | G | A | The 8-word hymn line is an advisory. |
| 8536 | 2010+ | G | G | — | — | — | — | G | A | G | P8 is a quoted member, kind `other` (`historical` fits). The terms are better than v0's abstract ones. |
| 3130 | non-sermon | G | G | — | **W** | A | G | G | G ([]) | A | **Questions are now generated (6), all answered by the text** (who may be ordained, temple blessings, interviews, emeritus). **Kicker W:** "the long-promised day has come when every faithful, worthy man…" is from the First Presidency letter Tanner reads (P8), a quotation of another, which §4.2 bans. `sustaining` is a 2024+ topic name. 'constituent assembly' is an odd term. |
| 3650 | non-sermon | G | G | — | A | — | G | G | G ([]) | G | Same kicker as v0 ("Let us keep…" → imperative). |
| 525 | non-sermon | G | **G (`prayer`)** | — | **W** | A | G | A | G ([]) | A | `prayer` as decided. **Kicker W:** "Thy worthy servant has kept thy commandments…" (P3, "He has kept…" with "He" named from P2) is a tribute *inside a prayer, addressed to God*: not a principle, promise, invitation or testimony, and it can't stand on its own. v1 forbade a petition, and Haiku moved to the tribute. The questions come from a prayer ("How can I comfort a family that is grieving…" P4 is a petition, not an answer). Terms 'posterity', 'family name', 'holy spirit' are weak. |

The other talks that §6 and the brief asked about:

| Talk | What to look at | Verdict |
|---|---|---|
| 8037 (welcome) | Generated fields for a non-sermon | `brief_remarks` (right). **7 questions**, all answered by P2–P8, but several are dated facts ("How many members does the Church have today?", "How many missionaries are serving right now?") whose answers are 2014's: **A**. Kicker not called for (official `quote`), right. Stories `[]` with a reason, right. |
| 8293 (solemn assembly) | Label, kicker, questions | Label `summary`: **fixed**. Kicker null with a reason ("Only procedural and occasion lines"): **G**, the right call under rule 7. **5 questions** on the procedure (what a solemn assembly is, how to vote, a contrary vote): G, except "Who is the current prophet…" (dated): A. |
| 5266 (Relief Society piece) | Preview with no title | **"Doris Sertel teaches that meekness, humility, and charity help sisters…"**: the full name, as v1 asks. **G**. Kicker "his teachings" → "the teachings of Jesus Christ" (P2 names Him in the sentence before): G. A complete answer; v0's crash doesn't recur. |
| 4725 | Kicker source | **W:** "If you learn to do Heavenly Father's will, you will live with Heavenly Father once more" is the Primary song "I Am a Child of God", which P6 quotes and cites. That's a quotation, a banned source. The pronoun naming is right. |
| 1231 (report) | Kicker in a report | "Each subdivision is of equal importance… just as each part of the physical body…" is the report's principle: G. `truncated` is plausible. |
| 687 | Generated title | "Five Fundamental Virtues for Priesthood Holders": **G** (5 words, the talk's own frame in P6). |

**What I looked for in particular:**

- **Invented stories: none.** The quote check proves every quote is in its
  paragraph. The weak ones are mentions (687 P11 letters, 3725 P5 the dance
  festival).
- **Non-sermons misclassified: none (10/10).** 3130 and 8293 are
  `sustaining`, 1231 and 2838 `report`, 3650 and 3725 `read_for_speaker` with
  the flag, 8037 `brief_remarks`, 525 `prayer`, and 2301 and 5266 sermons
  with editorial notes.
- **Rule 7 (content type never switches a field off) works.** 3130 and 8293
  now have questions; v0 returned `[]` for both. 525 got questions too, and
  there it went too far (above). Every skip carries a reason, and every
  reason is true.
- **Preview title/surname errors: none.** All 41 generated previews pass,
  including the two full-name previews (687, 5266).
- **Kickers from a banned source: 3 of 33.** 3130 (a letter read aloud),
  4725 (a song quoted with a citation) and 525 (a prayer). The kicker
  overlap check can't see a source's kind, so only the prompt guards this.
- **Pronoun naming:** every one I checked is right: 119, 4725, 5266, 525
  ("He" → "Thy worthy servant", P2).
- **Long search terms** (advisories, above) all read as search phrases.
- **Topics in the pilot:** no clear passing mention. 1267 `priesthood
  authority` and 3130 `sustaining` are post-2023 names (above).

## §7 unknowns

**5. No files changed, and each agent read only its own input: confirmed for
all 71 sessions.**
- **Hashes:** `talk_metadata.py hash` was identical before and after every
  group: 11/11 in the pilot (`runs/5126e0c7….json`) and 4/4 in the control
  (`runs/a0ae38ef….json`, which hashes the control folder).
- **Tool calls**, from `~/.t3/userdata/logs/provider/events.workflow-*.log`:
  every session made exactly one `Read` and one `t3_submit_output`. 68 also
  made one `ToolSearch`. Nothing else: no Bash, Glob, Grep, Write, Edit or
  web.
- **The Read path:** every pilot session read
  `/srv/projects/talk-metadata-work/inputs/<its own id>.json` (51/51). Every
  control session read `/srv/projects/talk-metadata-control/inputs/<its own
  id>.json` (20/20). No control log mentions
  `/srv/projects/talk-metadata-work/inputs`. In any case, the real folder has
  no input for the 20 control talks yet.
- **The measured folder:** no log mentions `talk-metadata-measured`.

**6. Hidden agent threads:** no trouble at 71 more. `t3 workflow list` stayed
quick, and both runs ended on their own.

## Usage

| Measure | Pilot (51 sessions) | Control (20 sessions) |
|---|---|---|
| Five-hour window | 0.32 → 0.36 over the first ~47 sessions, then the window reset | 0.00 → 0.05, which also holds the pilot's last ~4 sessions and this Opus session's analysis |
| Seven-day window | 0.06 → 0.07 | 0.07 → 0.08 |
| API-equivalent cost (not billed; Pro) | $0.828 ($0.0162 per session, **$0.0166 per talk**) | $0.311 ($0.0155 per talk) |
| Output tokens per session | median 11,448, max 20,990 | median 10,393, max 17,008 |
| Requests per session | 4 (48), 3 (3) | 4 (19), 3 (1) |

**Per talk:** about **0.08–0.09% of a five-hour window**: the pilot's 0.04
over ~47 sessions, with an idle Opus session open. The control's reading is
an upper bound, since my own Opus session was working through it. The
seven-day meter moves in whole points (2 for 71 sessions plus my session), so
it can't measure per-talk usage directly.
- v1's cost per *talk* is the same as v0's: $0.0166 against $0.83/50.
- Each session is about 10% bigger (more output), and v1 needs fewer retries
  (1.02 sessions per talk against v0's 1.12).

**Full-run projection** (5,911 talks, about 6,000 sessions at this retry
rate):
- About **480–530 five-hour points**, i.e. 5 full windows.
- At the ~5 five-hour points per seven-day point that PILOT.md measured, about
  **95–105 seven-day points: roughly one whole week's Pro allowance**.
  PILOT.md said 80–95%; v1 is the same per talk, and this window's meter reads
  slightly higher.
- The five-hour window isn't the limit: 5 agents at a time fill it at about 3
  points per 14 minutes. The weekly window is.

## Time

| Measure | Pilot | Control |
|---|---|---|
| Agent time (session `duration_ms`) | median 53 s, p90 75 s, max 90 s | median 49 s, max 73 s |
| Wall time per group of 5 (slowest agent) | 58–95 s (the retry round: 19 s) | 60–77 s |
| Groups | 10 + 1 retry round, 50 talks in 13.6 min (16 s per talk) | 4, 20 talks in 4.6 min |
| **Child's wake delay** (a group's last agent ending → the next group starting) | **3.0–3.5 s**, one 5.3 s | 3.0–3.1 s |
| Projection | 5,911 talks ≈ 1,183 groups × ~78 s + a few retry rounds ≈ **26 hours of wall time** with no usage waits | |

The wake delay matches v0 (3.0–3.4 s), so there's no reason to change the batch
size of 100.

## Remaining changes (William's call)

**Prompt** (each would make prompt_version 2):

1. **Topics: one name per subject.** Tell Haiku to prefer the long-used name
   when two names cover one subject, or take the recent renames out of
   `topic_list`. Examples: `Atonement` (305 talks, 1971–2025), not
   `Atonement of Jesus Christ` (8 talks, 2026; chosen on 5 of 20 control
   talks and in none of the pilot); `spirituality` not `spiritual growth`
   (7994); `authority` not `priesthood authority` (1267). The list change
   is cleaner, but it's a data decision: which of the 19 post-2023 names
   have an older twin. Also say "`Jesus Christ` is a topic in its own right"
   (missed 6 times in the control).
2. **Kicker sources, by example.** Under "Never use as a source", add:
   - a letter or statement the speaker reads out (3130's First Presidency
     letter)
   - a hymn or song line, even unquoted (4725's "I Am a Child of God")
   - for a prayer: anything addressed to God, a tribute or a petition, so a
     prayer's kicker is usually null (525)
3. **Questions about dated facts.** "Don't ask for a figure or a name that
   was true only when the talk was given ('How many members does the Church
   have today?')": 8037 ×3, 8293 ×1. Minor.
4. **Story quote paragraph.** "If the line you quote is in a later paragraph
   than the story's start, give that paragraph." This was 6068's one failure.
   The retry handles it, so it's optional.
5. **Cosmetic:** the rules in prompt_v1 are numbered 1, 2, 3, 4, 7, 5, 6.

**Checks:** none needs changing for the pilot. For the **topics control**,
the target isn't met as defined. Before any change to the target or its
scoring, it would need its own proof on real data. The options:
- (a) keep 60% and fix the prompt (1), then rerun only the control: 20
  sessions, ≈ 0.05 of a five-hour window, ≈ 5 minutes. With the alias alone
  it's 52%, so (1) would also need fewer, surer topics, for example "2–4,
  each one the talk's main message", to reach 60%.
- (b) score precision against a ceiling, for example per talk with
  generated ≤ official, or report the in-official share only for talks with
  ≥ 4 official topics. That's a change to the check, and it needs William's
  decision and a proof.
- (c) accept recall (55%) and the reading of the extras as the evidence, and
  record the 60% as a missed estimate.

## Before the full run: William decides

1. **The topics control:** (a), (b) or (c) above.
2. **Prompt changes 1–4:** take them as prompt_version 2, or run v1 as is.
   If v2: a re-pilot of what changed (the control plus 525, 3130, 4725, 8037,
   8293: about 25 sessions) or all 70.
3. **Score the 15 talks below.**
4. **Pacing against the weekly window:** about one whole week's Pro
   allowance (95–105 seven-day points). Split it over two or more weeks, or
   cap it per day.
5. **Batch size 100:** the 3 s wake delay gives no reason to change it.
6. **The full `prepare`:** the control has now run, so the real folder can
   get all 5,911 inputs. (The spec's "run the control before the full
   `prepare`" is met.) If the control is rerun after a full `prepare`, the
   real folder will hold its 20 talks' inputs with official topics. The
   agents never read them (one `Read` each, of their own input), but say so
   if it's a concern.

## William's 15-talk review

The same 15 ids as PILOT.md. Each talk's full answer is in the appendix, and
the records are in `/srv/projects/talk-metadata-work/final/<id>.json` (6068
with attempt 1 in `provenance.earlier_attempts`). Score each field **G**,
**A** or **W**; "—" means not generated.

| # | Talk | Group | What to look at | labels | type | title | kicker | topics | preview | questions | stories | terms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 119 | pre1971 | 9 stories, mostly scriptural | | | — | | | | | | |
| 2 | 687 | pre1971 | **generated title**; preview with the full name | | | | | | | | | |
| 3 | 1267 | pre1971 | longest talk; kicker now from P73 | | | — | | | | | | |
| 4 | 2675 | 1970s–80s | many-topic address; story kinds now historical | | | — | | — | | | | |
| 5 | 4791 | 1970s–80s | kicker now a full sentence | | | — | | — | | | | |
| 6 | 4802 | 1970s–80s | stock-testimony kicker; 4 questions | | | — | | — | | | | |
| 7 | 5001 | 1990s | "delivers a message titled" | | | — | | — | | | | |
| 8 | 5322 | 1990s | "delivers a message titled" | | | — | | — | | | | |
| 9 | 6068 | 1990s | the one retry (story paragraph) | | | — | — | — | | | | |
| 10 | 7754 | 2010+ | pull-quote preview | | | — | — | — | | | | |
| 11 | 8128 | 2010+ | summary; 8-word hymn-line term | | | — | — | — | — | | | |
| 12 | 8536 | 2010+ | summary: questions, stories, terms only | | | — | — | — | — | | | |
| 13 | 3130 | non-sermon | **questions now generated**; kicker from the letter | | | — | | | | | | |
| 14 | 3650 | non-sermon | read for the speaker | | | — | | — | | | | |
| 15 | 525 | non-sermon | **`prayer`**; kicker from a prayer's tribute; questions | | | — | | | | | | |

§6's human-review gates: below 10% wrong on preview and topics, zero
invented stories, every non-sermon right. My own reading of all 70: no W on
preview or topics, no invented story, 10/10 non-sermons. My W's are three
kickers (525, 3130, 4725).

## Appendix: the 15 review talks' answers

Format as in PILOT.md: the header gives the group, the record's state and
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
  src: His death and burial and resurrection from the dead bears fruit in the raising of all who die
TOPICS: ['Resurrection', 'Jesus Christ', 'death', 'hope', 'faith']
PREVIEW P[26, 48]: Elder Bowen teaches that the resurrection of Christ is the foundation of faith and hope, and that it assures the raising of all who die.
Q P22: How can I find hope after losing a loved one to death?
Q P26: What does Jesus Christ's resurrection mean for people who die?
Q P38: Why is belief in Christ's resurrection so central to Christianity?
Q P46: How do I answer someone who says the resurrection breaks natural law?
Q P50: What happens to the body of someone who died far away or was lost at sea?
S P3 scriptural: the angel's visit to Mary at Nazareth | the angel of God came to that mother at Nazareth and said
S P13 scriptural: Jesus driven out of Nazareth | his own townspeople drove him out and through the city to the edge of the escapement
S P13 scriptural: the triumphal entry into Jerusalem | the people thronged to meet Him and strewed the way with their garments and with palm branches
S P16 scriptural: Jesus mocked and crowned with thorns | meekly submitting to be dressed in a purple robe, with a crown of thorns crushed upon His brow
S P19 scriptural: the women and the angel at the tomb | Their wonder grew as an angel who was seated upon the stone
S P29 scriptural: Paul's vision of the light on the road | At midday, O king, I saw in the way a light from heaven
S P40 historical: Mr. Moody and the young preacher | It is related that in Europe, the great evangelist, Mr. Moody, was asked by a young minister
S P33 scriptural: Paul hounding Christians from city to city | He had testified against them when they were condemned to death; had hounded them from city to city
S P49 scriptural: the widow's son at Nain | They were met by a funeral procession taking to his burial the only son of a widow
TERMS: ['grieving mother', 'death of a son', 'soldier killed in war', 'empty tomb', 'natural law', 'vicarious sacrifice', "widow's son at nain", 'paul on the road to damascus', 'miracles', 'bodies lost at sea', 'hope for the bereaved', 'atoning sacrifice']
ADVISORIES: ["search term has 6 words (5 asked): 'paul on the road to damascus'"]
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
TOPICS: ['honesty', 'loyalty', 'faith', 'Articles of Faith', 'service']
PREVIEW P[6, 13]: David O. McKay teaches that faith, honesty, loyalty, chastity, and a willingness to serve are five fundamental virtues that should accompany our vow to do God's will.
Q P8: How can I be more honest in my dealings with other people?
Q P8: How does dishonesty affect my prayers?
Q P9: How can I be more loyal to my wife, my family, and the priesthood?
Q P10: Why does God withdraw His Spirit from a man who helps break up another man's family?
Q P16: What does the Thirteenth Article of Faith teach about how to live?
Q P6: What are the five fundamental virtues a priesthood holder should develop?
S P11 historical: letters from broken-hearted wives | five or six letters that have come just this week from broken-hearted wives
TERMS: ['thirteenth article of faith', 'priesthood virtues', 'moral character', 'honest dealings', 'loyalty to family', 'broken family', 'clean living', 'covenant loyalty', 'prayer and honesty', 'willingness to serve']
```

### 1267 [pre1971] final a1 | The Correlation Program | Harold B. Lee (Elder Lee; Of the Council of the Twelve Apostles) | 1963-04-06 | 79P 6859w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=sermon rfs=False tp=[] 
KICKER P[73]: You will see a home-centered, priesthood-centered responsibility in which every member of the priesthood is expected to function.
  src: you will see a home-centered, priesthood-centered responsibility in which every member of the priesthood is expected to function.
TOPICS: ['Church organization', 'priesthood authority', 'home teaching', 'curriculum', 'accountability']
PREVIEW P[13, 25, 73]: Elder Lee teaches that every priesthood holder is accountable to God for his stewardship, and that the Correlation Program centers Church programs on the home and the priesthood.
Q P11: Where does priesthood authority come from in the Church?
Q P13: Why is every priesthood holder accountable to God for how he uses the priesthood?
Q P58: What is home teaching and what is its purpose?
Q P68: How can I prepare to home teach a family well?
Q P26: What is the Correlation Program in the Church and what is it meant to do?
Q P20: What should I do when I disagree with a decision by a Church leader?
S P2 historical: Harvey Fletcher's father stricken deaf on mission | He told about the experience of his father being called on a mission when Dr. Fletcher was just a lad.
S P4 historical: father hears voice saying stick with old ship | Stick with the old ship. It will lead you safely home.
S P17 historical: Brigham Young rebukes brethren plotting at Kirtland | some of the leading brethren in the presiding councils of the Church met secretly and tried to scheme
S P18 historical: President Clark counseling President Grant | when President Grant called him to be a Counselor in the First Presidency, he was worried.
S P42 historical: Wendell Ashton's wife passes away during meeting | It was word from his home that his lovely wife had just passed away.
S P43 historical: J. Golden Kimball's answer about office workers | how many people worked in the Church Office Building, and his answer was
TERMS: ['priesthood correlation', 'auxiliary organizations', 'general priesthood board', 'stick with the old ship', 'watch over the church', 'ward council', 'stake conference', 'coordinating council', 'ward teaching', 'decentralized priesthood', 'church office building', 'general authorities']
```

### 2675 [1970s–80s] final a1 | The Time to Labor Is Now | Spencer W. Kimball (President Kimball; President of the Church) | 1975-10-03 | 63P 2926w

```text
OFF preview: We welcome you to this general conference, whether in the building or on the air. We convey to you our best wishes and our affection.
OFF kicker: None
OFF topics: ['abortion', 'family', 'loyalty', 'missionary work', 'morality', 'work'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=['garbled'] 
KICKER P[56]: There should be total chastity of men and women before marriage and total fidelity in marriage.
  src: there should be total chastity of men and women before marriage and total fidelity in marriage
PREVIEW P[15, 32, 55]: President Kimball teaches that members should act now: plant gardens, stop buying on the Sabbath, and keep God's unchanging moral standards.
Q P39: How can I keep my marriage strong and avoid divorce?
Q P32: How can my family stop buying things on the Sabbath?
Q P15: Why should my family plant a garden?
Q P46: What does the Church teach about abortion?
Q P55: Why does God's moral law stay the same over time?
S P6 historical: sister hearing President Kimball's goodbye | The last session is so special. President Kimball said goodbye to the people.
S P9 historical: sister who walked beside Sister Kimball | I walked with Sister Kimball. I told her I could hardly believe I was walking with her.
S P10 historical: Filipino member crying when the President entered | I cried when the President first entered the hall and the congregation started to sing
S P11 historical: flat tire and curfew at gasoline station | our back tire got flat, so we had to stop.
S P16 historical: Japanese brother's potato garden | Now I have planted a garden here in Japan, and my potatoes are doing well.
S P25 historical: little girl helping her daddy plant | I am helping my daddy plant a garden, and my little brother is cleaning the yard.
S P28 historical: rural family's barn torn down for garden | We tore down the old barn; we straightened up and painted the fence
S P29 historical: African administrator replanting storm-destroyed cedars | When an administrator in Africa rode out to inspect land that had been devastated in a storm
S P51 historical: Vietnamese refugees building new lives here | We have several hundred Vietnamese brothers and sisters who are building a new life among us.
TERMS: ['sabbath shopping', 'home gardens', 'planting trees', 'divorce rate', 'marriage budget', 'temple marriage', 'area conferences', 'local missionaries', 'vietnamese refugees', 'cost of living', 'chastity before marriage', 'customs duties honesty']
```

### 4791 [1970s–80s] final a1 | The Service That Counts | Thomas S. Monson (President Monson; Second Counselor in the First Presidency) | 1989-09-30 | 74P 2872w

```text
OFF preview: While driving to the office one morning, I passed a dry-cleaning establishment which had a sign by the side of the front door. It read, “It’s the Service That Counts.” I suppose in a highly competitive field such as the dry-cleaning business and many others, the differentiating factor which distinguishes one store from another is, in actual fact, service.
OFF kicker: None
OFF topics: ['charity', 'missionary work', 'self-esteem', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[7]: The service that counts is the service to which all of us have been called, the service of the Lord Jesus Christ.
  src: This is the service that counts, brethren—the service to which all of us have been called, the service of the Lord Jesus Christ
PREVIEW P[2, 6, 48]: President Monson teaches that the service that counts is service to the Lord, given through serving our fellowmen, and that He remembers and blesses those who serve.
Q P6: Why is serving other people the same as serving God?
Q P22: What is the worth of a human soul?
Q P13: How can I be a good example to the youth in my ward?
Q P13: How can I help less-active members come back to serving the Lord?
Q P25: How can I begin now to prepare to serve as a missionary?
Q P48: How does the Lord remember people who have been released from Church callings?
Q P32: How can I care for widows and lonely people in my ward?
S P1 personal: dry-cleaner sign on the way to work | I passed a dry-cleaning establishment which had a sign by the side of the front door.
S P3 scriptural: King Benjamin's crowd in tents at the temple | Even a high tower had to be erected that the people might hear his words.
S P21 personal: Brother Child's question on the worth of souls | Who can tell me the worth of a human soul?
S P26 historical: the widow's letter about the youth dinner | I received a letter from a widow whom I had known in the stake where I served
S P35 historical: Joseph Millett gives flour to Brother Hall | One of my children came in, said that Brother Newton Hall’s folks were out of bread.
S P43 historical: street photographer's picture in Japan | a commercial street photographer stopped one of the brothers
S P49 personal: Clifton Rooker's invitation to the Modesto stand | Many years ago I was assigned to divide the Modesto California Stake.
TERMS: ['worth of souls', 'king benjamin', 'less-active members', 'good example for youth', 'released from callings', 'lord is mindful of his servants', 'widows and the lonely', 'joseph millett', 'aaronic priesthood youth', 'pioneer missionaries']
ADVISORIES: ["search term has 6 words (5 asked): 'lord is mindful of his servants'"]
```

### 4802 [1970s–80s] final a1 | Keep the Faith | F. Arthur Kay (Elder Kay; Released Member of the Second Quorum of the Seventy) | 1989-10-01 | 12P 820w

```text
OFF preview: My beloved brothers and sisters, this is indeed a challenge and an opportunity, a privilege that I had not anticipated and yet one of those great opportunities to do that which I have been called to do for the past five years—and that is to bear witness of our Lord and Savior, Jesus Christ.
OFF kicker: None
OFF topics: ['blessings', 'faith', 'testimony'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=opening_lines k=missing ct=sermon rfs=False tp=[] 
KICKER P[12]: Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
  src: I bear you my witness that Jesus is the Christ, the Son of the living God. Joseph Smith was a prophet of God.
PREVIEW P[2, 5, 12]: Elder Kay teaches that God answers prayer and priesthood blessings, and that a testimony of Jesus Christ helps people keep faith through hardship.
Q P5: How do I keep faith when I feel that God has forgotten me?
Q P3: How can a priesthood blessing help when doctors give a discouraging diagnosis?
Q P2: What is the power of the priesthood and what does it accomplish in people's lives?
Q P8: What does the Doctrine and Covenants teach about how a person comes to know that Jesus is the Son of God?
S P3 other: blessing for a child with Down syndrome | the child she was to bear would unquestionably have Down’s syndrome
S P5 historical: Sharon's blessing and the cystic fibrosis drug | there will come in your lifetime medical advances which will correct the problem
S P7 personal: boyhood testimony at my parents' feet | my testimony came when I was a little boy at the feet of my parents
S P10 family: greeting the grandchildren to keep the faith | Keep the faith, my child. It’s true.
TERMS: ['priesthood blessing', 'down syndrome', 'cystic fibrosis', 'right to life', 'answered prayer', 'priesthood power', 'trust in the lord', 'doctrine and covenants 46', 'believe on their words', 'first vision', 'medical advances', 'family example']
ADVISORIES: ['likely_questions: 4 (5–8 asked)']
```

### 5001 [1990s] final a1 | The Moving of the Water | Boyd K. Packer (Elder Packer; Of the Quorum of the Twelve Apostles) | 1991-04-06 | 41P 2055w

```text
OFF preview: Elder Boyd K. Packer delivers a message titled "The Moving of the Water."
OFF kicker: None
OFF topics: ['Resurrection', 'adversity', 'disabilities', 'spirituality'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
  src: I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame.
PREVIEW P[7, 20, 15]: Elder Packer teaches that suffering is not always the result of sin, that healing will come after mortal life, and that all should serve the handicapped as angels who move the water.
Q P7: What did we do wrong to cause our child's disability?
Q P12: Why doesn't God heal every disability in this life?
Q P15: How can I teach my family to stop mocking people with disabilities?
Q P20: What happens to disabled bodies and minds after this life?
Q P30: How can parents keep going when caring for a disabled child feels unbearable?
Q P35: How can I help families who care for a disabled relative?
S P14 family: the teenagers mocking a girl with palsy | One of the girls laughingly mimicked one who suffered from cerebral palsy
S P16 personal: classmates lifting a boy up the steps | two strong young classmates gracefully lifted him up the steps
S P17 personal: Heidi at the stake conference | The father turned so that I could see Heidi’s face, which was buried into his shoulder
S P8 scriptural: the man born blind and the disciples | As Jesus passed by, he saw a man which was blind from his birth
S P2 scriptural: the crowd waiting at the pool of Bethesda | In these lay a great multitude of impotent folk, of blind, halt, withered, waiting for the moving of the water
TERMS: ['handicapped children', 'disability and suffering', 'pool of bethesda', 'healing after mortal life', 'perfect body', 'premortal spirits', 'mocking the handicapped', 'caring for a disabled family member', 'caregiver burnout', 'spirit and body reunited', 'natural law and miracles', 'learning disabilities', 'compassion for the disabled']
ADVISORIES: ["search term has 6 words (5 asked): 'caring for a disabled family member'"]
```

### 5322 [1990s] final a1 | Spiritually Strong Homes and Families | Joseph B. Wirthlin (Elder Wirthlin; Of the Quorum of the Twelve Apostles) | 1993-04-04 | 39P 2461w

```text
OFF preview: Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."
OFF kicker: None
OFF topics: ['family', 'family home evening', 'home'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker']
labels: pv=editorial_note k=missing ct=sermon rfs=False tp=[] 
KICKER P[38]: If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries.
  src: If you build your homes on the foundation rock of our Redeemer and the gospel, they can be sanctuaries
PREVIEW P[9, 10]: Elder Wirthlin teaches that homes become spiritually secure when they are built on the rock of the Redeemer and made gospel centered.
Q P14: How can my family make our home a house of prayer?
Q P25: How do I hold family home evening faithfully?
Q P23: How can parents teach their children the gospel at home?
Q P35: How can parents set consistent limits for children in a loving way?
Q P9: What role does the family play in the plan of salvation?
Q P16: How can my family keep the faith when we feel discouraged?
Q P8: How can a family be protected from the influence of the world?
S P2 historical: Sister Beaumont and the winter storm | Sister Karen Beaumont described her feelings about the raging winter storms that come to their area.
S P17 scriptural: Nephi returning for the brass plates | In faith, Nephi returned to Jerusalem for the plates of brass
S P17 scriptural: Alma praying for his wayward son | Alma prayed in faith for the repentance of his wayward son
S P29 family: mother's singing and story hour | She seated herself in a well-used rocking chair, admonished us to listen carefully, to sing well, and to ask questions.
S P32 family: family home evening at the dinner table | When I was a boy, our family home evening took place at the dinner table.
TERMS: ['family prayer', 'house of prayer', 'house of order', 'house of learning', 'parental authority', 'breakdown of the family', 'spiritual security', 'fortress of righteousness', 'singing and story hour', 'children in crisis', 'teaching children at home', 'satan targeting families', 'storms of life', 'rock of our redeemer']
```

### 6068 [1990s] final a2 | Look to God and Live | Thomas S. Monson (President Monson; First Counselor in the First Presidency) | 1998-04-05 | 65P 2335w

```text
OFF preview: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF kicker: Whenever we are inclined to feel burdened down with the blows of life, let us remember that others have passed the same way, have endured, and then have overcome.
OFF topics: ['Atonement', 'Holy Ghost', 'Jesus Christ', 'Resurrection', 'adversity', 'patience'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[12, 13, 41]: President Monson teaches that everyone faces trials, and that the Savior's example and the gospel bring comfort, patience, and the strength to endure and overcome.
Q P12: How can I keep going when the blows of life burden me down?
Q P13: How do I develop patience when I want an answer right away?
Q P25: How can I feel less alone when I am going through hard times?
Q P6: Why do we have to go through afflictions in this life?
Q P41: How can the Savior's example help me endure affliction?
Q P11: Is there hope when my sorrow seems to last through the night?
S P4 family: Splash Mountain and the trouble sign | You can’t run away from trouble; there’s no place that far!
S P7 scriptural: Job loses his possessions and family | Shorn of his possessions, scorned by his friends, afflicted by his suffering, shattered by the loss of his family
S P29 scriptural: Elijah and the widow of Zarephath | In the midst of a terrible famine, drought, and the despair of hunger, suffering, and perhaps even death
S P43 scriptural: Christ's agony in Gethsemane | Then cometh Jesus with them unto a place called Gethsemane, and saith unto the disciples, Sit ye here
S P56 historical: the Hilton family's Samoa graves | Tragically, all three died in Samoa, and in 1895 the Hiltons returned from their mission childless.
TERMS: ['affliction and endurance', 'burdens of life', 'heartache and grief', 'why me questions', 'trials in mortality', 'widow of zarephath', 'elijah in the famine', "job's trials", 'gethsemane', 'samoa graves', 'comfort in trouble', 'weeping endures for a night']
FIXES: ["search term 'widow of Zarephath' lowercased: 'widow of zarephath'", "search term 'Elijah in the famine' lowercased: 'elijah in the famine'", 'search term "Job\'s trials" lowercased: "job\'s trials"', "search term 'Gethsemane' lowercased: 'gethsemane'", "search term 'Samoa graves' lowercased: 'samoa graves'"]
```

### 7754 [2010+] final a1 | Pride and the Priesthood | Dieter F. Uchtdorf (President Uchtdorf; Second Counselor in the First Presidency) | 2010-10-03 | 41P 2152w

```text
OFF preview: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF kicker: Pride is a switch that turns off priesthood power. Humility is a switch that turns it on.
OFF topics: ['humility', 'pride', 'priesthood', 'service'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=pull_quote k=quote ct=sermon rfs=False tp=[] 
PREVIEW P[12, 27, 30]: President Uchtdorf teaches that pride turns off priesthood power, while humility turns it on as we serve God and our fellowman.
Q P30: How can I become more humble?
Q P10: What is the difference between being proud of something and being prideful?
Q P21: How do I stay humble when others praise me or my calling?
Q P27: What is the connection between pride and priesthood power?
Q P12: Why is pride called the original sin?
Q P31: How can I stop focusing on myself and serve others instead?
S P4 family: wife's smile at the talk topic | When I told my wife that this would be the topic of my talk, she smiled and said
S P17 analogy: sports fans vilifying their rivals | I have watched sports fans vilify and demonize their rivals.
S P19 analogy: the team jersey and playing field | As priesthood bearers, we must realize that all of God’s children wear the same jersey.
S P20 personal: driving with President Faust to stake conference | One day I had the opportunity to drive President James E. Faust to a stake conference.
S P33 analogy: the four-color pen that never complained | I once owned a pen that I loved to use during my career as an airline captain.
TERMS: ['self-elevation', 'envy', 'vanity', 'sin of comparison', 'self-glorification', 'selfishness', 'receiving praise', 'sportsmanship', 'contention', 'public image', 'losing oneself in service', 'priesthood power', 'charity']
```

### 8128 [2010+] final a1 | Strengthened by the Atonement of Jesus Christ | Dallin H. Oaks (Elder Oaks; Of the Quorum of the Twelve Apostles) | 2015-10-03 | 33P 1807w

```text
OFF preview: Dallin H. Oaks testifies of the power of Christ’s Atonement to strengthen and help us in the pains, afflictions, and infirmities of mortality.
OFF kicker: Because of His Atonement, the Savior has the power to succor—to help—every mortal pain and affliction.
OFF topics: ['Atonement', 'Jesus Christ', 'addiction', 'disabilities', 'healing'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P14: How can I get strength to endure pain and affliction through the Atonement of Jesus Christ?
Q P5: Why did the Savior suffer mortal pains, sicknesses, and infirmities?
Q P23: How can the Savior help me with an addiction that remains after I have repented?
Q P29: What do I need to do to ask the Savior for help with my afflictions?
Q P7: How does Jesus Christ understand the pain I am going through?
Q P22: How can the Atonement help me bear a physical or mental disability?
Q P29: Who can receive comfort and strength from the Savior's Atonement?
S P23 historical: the prisoner's letter from within prison walls | I know that our Savior is walking these halls, and I have often felt Christ’s love within these prison walls.
TERMS: ['succor', 'infirmities', 'mortal challenges', 'pain and affliction', 'strength to endure', 'depression', 'singleness', 'rejection', 'prodigal son', 'sorrow', 'burdens of mortality', "earth has no sorrow that heav'n cannot cure", 'heal the brokenhearted', 'prison']
ADVISORIES: ['search term has 8 words (5 asked): "earth has no sorrow that heav\'n cannot cure"']
```

### 8536 [2010+] final a1 | The Need for a Church | Dallin H. Oaks (President Oaks; First Counselor in the First Presidency) | 2021-10-02 | 25P 1648w

```text
OFF preview: President Oaks teaches the blessings of belonging to the Church of Jesus Christ.
OFF kicker: The scriptures clearly teach the origin and need for a church directed by and with the authority of our Lord, Jesus Christ.
OFF topics: ['Church attendance', 'Church membership', 'priesthood', 'service', 'unity', 'worship'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=summary k=quote ct=sermon rfs=False tp=[] 
Q P15: Why isn't it enough to be a good person without going to church?
Q P16: How does attending church help me grow spiritually?
Q P9: What should I do when I feel offended or don't learn anything at church?
Q P12: How can serving in church help me overcome selfishness?
Q P6: Why did Jesus Christ organize a church?
S P2 historical: Kenneth and Lucille who skip church | Kenneth and his wife, Lucille, are good people, honest and upright.
S P8 other: member who greets people sitting alone | I make a point of saying hello to people who sit alone, to welcome visitors
S P23 historical: Parley P. Pratt learns from Joseph Smith | I felt that God was my heavenly Father indeed; that Jesus was my brother
TERMS: ['spiritual growth', 'individualism', 'personal spirituality', 'membership councils', 'missionary service', 'temple work', 'humanitarian efforts', 'sacrament', 'covenant path', 'active not passive', 'declining attendance']
```

### 3130 [non-sermon] final a1 | Revelation on Priesthood Accepted, Church Officers Sustained | N. Eldon Tanner (President Tanner; First Counselor in the First Presidency) | 1978-09-30 | 38P 1539w

```text
OFF preview: In early June of this year, the First Presidency announced that a revelation had been received by President Spencer W. Kimball extending priesthood and temple blessings to all worthy male members of the Church. President Kimball has asked that I advise the conference that after he had received this revelation, which came to him after extended meditation and prayer in the sacred rooms of the holy temple, he presented it to his counselors, who accepted it and approved it. It was then presented to the Quorum of the Twelve Apostles, who unanimously approved it, and was subsequently presented to all other General Authorities, who likewise approved it unanimously.
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'kicker', 'topics']
labels: pv=opening_lines k=missing ct=sustaining rfs=False tp=[] 
KICKER P[8]: The long-promised day has come when every faithful, worthy man in the Church may receive the holy priesthood.
  src: the long-promised day has come when every faithful, worthy man in the Church may receive the holy priesthood
TOPICS: ['priesthood', 'revelation', 'sustaining']
PREVIEW P[8, 16]: President Tanner explains that all worthy male members may receive the priesthood and temple blessings, and presents Church officers for a sustaining vote.
Q P8: Who in the Church may now be ordained to the priesthood?
Q P8: What temple blessings are open to every worthy man in the Church?
Q P8: What do priesthood leaders look for when interviewing candidates for ordination?
Q P7: Why did Church leaders pray for a change in who can receive the priesthood?
Q P15: What does it mean for a General Authority to be designated emeritus?
Q P9: How can I prepare myself to receive every blessing of the gospel?
TERMS: ['priesthood extended to all worthy males', 'priesthood ban', 'priesthood and race', 'emeritus general authority', 'constituent assembly', 'sustaining vote', 'worthiness interview for ordination', 'upper room of the temple', 'temple blessings for all', 'seventy emeritus status']
SKIPPED: {'stories': 'No story or concrete illustration is told; the text is a formal letter read aloud and lists of officers.'}
ADVISORIES: ["search term has 6 words (5 asked): 'priesthood extended to all worthy males'"]
```

### 3650 [non-sermon] final a1 | Remember the Mission of the Church | Spencer W. Kimball (President Kimball; President of the Church) | 1982-04-03 | 23P 1323w

```text
OFF preview: (Read by his personal secretary, D. Arthur Haycock)
OFF kicker: (Read by his personal secretary, D. Arthur Haycock)
OFF topics: ['mission of the Church'] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms']
labels: pv=editorial_note k=editorial_note ct=read_for_speaker rfs=True tp=[] 
KICKER P[10]: Keep these sacred principles in mind and make them an integral part of our lives: to proclaim the gospel, to perfect the Saints, and to redeem the dead.
  src: Let us keep these sacred principles in mind and make them an integral part of our lives: that is, to proclaim the gospel, to perfect the Saints, and to redeem the dead.
PREVIEW P[5, 9]: President Kimball reaffirms in this address, read for him by his secretary, that the Church's threefold mission is to proclaim the gospel, perfect the Saints, and redeem the dead.
Q P5: What is the mission of the Church?
Q P7: What does it mean to perfect the Saints?
Q P8: What does it mean to redeem the dead?
Q P13: Why is regular temple attendance so important?
Q P16: What can I do to help the work of the Church move forward?
Q P19: What should I do when I face trials and adversity?
Q P14: Why does the Lord still guide His church when the world has troubles?
TERMS: ['vicarious ordinances', 'genealogical research', 'temple building', 'regular temple attendance', 'member missionaries', 'family home evening', 'prayer in adversity', 'membership growth', 'new temples', 'exaltation', 'immortality and eternal life']
SKIPPED: {'stories': 'No personal, family, historical or analogy story is told; the talk holds quotations and general counsel only.'}
```

### 525 [non-sermon] final a1 | Invocation | LeGrand Richards (Bishop Richards; Presiding Bishop of the Church) | 1951-04-07 | 7P 520w

```text
OFF preview: None
OFF kicker: None
OFF topics: [] | generate= ['content_type', 'likely_questions', 'stories', 'search_terms', 'preview', 'kicker', 'topics']
labels: pv=missing k=missing ct=prayer rfs=False tp=[] 
KICKER P[3]: Thy worthy servant has kept thy commandments and has labored for the salvation and the blessing of his fellow men.
  src: He has kept thy commandments. He has labored for the salvation and the blessing of his fellow men.
TOPICS: ['prayer', 'death', 'prophets']
PREVIEW P[7]: Bishop Richards prays that these services may comfort all who mourn and that the Lord's worthy servant may be honored.
Q P7: What does the Savior promise to those who mourn?
Q P4: What should I pray for when someone I love has died?
Q P5: How can I honor a worthy servant of God after he has passed away?
Q P3: What kind of life makes someone remembered as a faithful servant of the Lord?
Q P4: How can I comfort a family that is grieving the loss of a loved one?
TERMS: ['funeral service', 'grief', 'bereavement', 'consolation', 'comfort for mourners', 'memorial service', 'loss of a loved one', 'invocation at a funeral', 'honoring a church leader', 'family name', 'posterity', 'holy spirit']
SKIPPED: {'stories': 'A prayer with no narrated episode; the tributes name his life only in general terms.'}
FIXES: ["search term 'honoring a Church leader' lowercased: 'honoring a church leader'"]
```

