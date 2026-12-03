# Blind quality review: pv5 harness vs three single-call setups (50 talks, 2026-12-02)

This review asks whether the answers are better, worse or just different, not how many items
they have. It covers the same 50 talks (pilot50) and four setups, all on `prompt_v5.md`:

| | Setup | Folder |
|---|---|---|
| **A** | pv5 harness (T3 `agent.try`), effort high | `talk-metadata-history/pv5-run1/final` |
| **B** | single `claude -p` call, rules as system prompt, effort high | `talk-metadata-minimal-pilot/final` |
| **C** | single call, rules in the user message, effort high | `talk-metadata-minimal-pilot-user/final` |
| **D** | single call, system prompt, effort max | `talk-metadata-minimal-pilot-max/final` |
| R1 / R2 | control: pv3 run 1 and run 2 (same harness, same prompt v3) | `pv3-run1/final`, `pv3-run2/final` (2009 missing from run 2, so n = 49) |

Raw judgments, key and scripts: `/srv/projects/talk-metadata-history/quality-review-4setups/`
(see its README). No Haiku runs and no pipeline changes were made.

## Summary

**Overall, B, C and D score the same as A.** On the mean of all fields, none differs from A by
more than two runs of the same setup differ from each other. The fields that do move, move in
opposite directions:

- **Stories: B and C are *better*, not worse** (+0.42 and +0.38, beyond calibration). The earlier
  count drop (172 → 130) is mostly A's padding going away. Blind judges flagged 17 non-stories in A
  and 1 in B. A lost 1 real story to B's 3, all minor.
- **Kicker: B is worse** (−0.35, beyond calibration). In 11 of 34 talks its kicker source is
  weaker or its cut is rougher. C (−0.18) and D (−0.03) are within noise.
- **Search terms and questions: B is slightly worse** (−0.20, −0.14). Both are within noise.
- **D (effort max) ranks best overall.** It is first among A–D on average and beats A in 31 of 47
  talk-level comparisons. That is suggestive, not proven: its mean score lead (+0.06) is inside the
  calibration band.

**Recommendation:** for the remaining 4,692 talks, quality does not argue against the single-call
step. If B is the choice, its weaker kickers are the one difference a site reader could notice,
on about 1 talk in 5 of those that get a generated kicker. The difference is "less central line",
not "wrong line". **C is the best quality per dollar** ($0.0071/talk). It matches A everywhere
and is better on stories. **D** has the best quality but costs more than A ($0.0238 vs $0.0171),
so it buys little. The "real stories lost" worry is not supported. The talks named as losses
(5001, 8037, 3130, 288) were, on blind reading, mostly *non*-stories that the single-call setups
correctly left out.

## Method

1. **Blinding.** `scripts/build_packets.py` writes one packet per talk with:
   - the input (metadata, the official fields, the numbered paragraphs, and the topic list when
     topics are generated);
   - every answer for that talk, under a letter shuffled per talk (seed 20261202). The answers
     are A–D plus R1 and R2, so 6 per talk.

   Provenance and validator advisories are removed, so nothing names a setup. The key was moved
   out of the review folder while judging ran. The judgment files were hashed
   (`judgments.sha256`) before the key was opened.
2. **Judges.** 8 Claude subagents, one per batch of 6–7 talks. In total, 8 subagents were used.
   Each got the rubric, `prompt_v5.md` as the rules, §2's 2023+ kicker convention and its
   packets, and nothing else. The judge did the following:
   - read the whole talk;
   - wrote its own reference list of real stories, marking the borderline ones;
   - scored each answer's fields 1–5 with a reason: kicker, preview, stories (with any missing
     stories and non-stories named), likely_questions, search_terms, topics and labels/content_type;
   - ranked all answers overall.

   The rubric says that more items is not better: a non-story or a generic term counts as a
   defect.
3. **Calibration in the same packets.** The control pair was judged by the same judges in the same
   packets as the four setups, so it shares their scale. It answers one question: how different
   do two runs of the same setup look? A setup difference counts as *beyond calibration* when
   both of these hold:
   - |mean paired difference vs A| > 2 × max(its own SE, the control's SD/√n);
   - it is larger than the control's own mean difference.
4. **Scope of kicker and preview.** `final/` keeps the official kicker or preview when the talk
   has a usable one, so a generated one exists only where the site would show it. That is 34
   talks for kicker and 40 for preview. These are the same 34 kept kicker answers as in
   PILOT_MINIMAL.md.

## Calibration: two runs of the same setup (pv3 run 1 vs run 2, n = 49)

| Field | Mean R1−R2 | SD of R1−R2 | Mean \|diff\| | Talks where the score differs |
|---|---|---|---|---|
| kicker | −0.09 | 0.77 | 0.33 | 21% |
| preview | +0.05 | 0.93 | 0.60 | 50% |
| stories | +0.06 | 1.18 | 0.71 | 45% |
| likely_questions | +0.10 | 0.62 | 0.39 | 39% |
| search_terms | −0.18 | 0.86 | 0.59 | 51% |
| topics (n 14) | +0.07 | 0.73 | 0.50 | 50% |
| labels | −0.02 | 0.14 | 0.02 | 2% |
| **mean of fields** | **+0.01** | 0.35 | 0.26 | 76% |

On the overall rank, R1 beats R2 in 20 talks, loses in 27 and ties in 2. **Two identical setups
differ talk by talk about as much as any two setups here do.** Only averages over 50 talks can
separate them, and the noise SE on a field mean is about 0.09–0.17.

## Results

Mean score (1–5) ± SE:

| Field | A | B | C | D | R1 | R2 |
|---|---|---|---|---|---|---|
| kicker (n 34) | 4.47 ± .14 | 4.12 ± .17 | 4.29 ± .13 | 4.44 ± .11 | 4.47 | 4.55 |
| preview (n 40) | 4.46 ± .09 | 4.54 ± .10 | 4.54 ± .09 | 4.56 ± .09 | 4.54 | 4.50 |
| stories | 4.22 ± .12 | **4.64 ± .08** | **4.60 ± .08** | 4.48 ± .09 | 4.02 | 3.96 |
| likely_questions | 4.22 ± .10 | 4.08 ± .08 | 4.10 ± .10 | 4.30 ± .10 | 4.14 | 4.04 |
| search_terms | 4.10 ± .08 | 3.90 ± .08 | 4.02 ± .08 | 4.08 ± .09 | 4.08 | 4.27 |
| topics (n 14) | 4.50 ± .17 | 4.36 ± .17 | 4.21 ± .15 | 4.36 ± .17 | 4.43 | 4.36 |
| labels | 4.96 ± .04 | 4.88 ± .06 | 4.94 ± .04 | 4.94 ± .04 | 4.96 | 4.98 |
| **mean of fields** | 4.41 | 4.38 | 4.42 | **4.47** | 4.37 | 4.36 |
| rank among A–D (1 best) | 2.60 | 2.60 | 2.67 | **2.13** | | |

Paired difference vs A, with worse/better talk counts. ✔ means beyond calibration:

| Field | B − A | C − A | D − A |
|---|---|---|---|
| kicker | **−0.35 ± .14 ✔** (11 worse / 3 better) | −0.18 ± .11 (8/3) | −0.03 ± .12 (6/5) |
| preview | +0.07 (6/10) | +0.07 (6/9) | +0.10 (8/12) |
| stories | **+0.42 ± .14 ✔** (6/19) | **+0.38 ± .12 ✔** (4/15) | +0.26 ± .10 (4/14), 1.5 noise SE |
| likely_questions | −0.14 ± .10 (13/6) | −0.12 (12/8) | +0.08 (11/14) |
| search_terms | −0.20 ± .11 (14/7) | −0.08 (16/13) | −0.02 (12/10) |
| topics (n 14) | −0.14 (4/2) | −0.29 ± .13 (4/0) | −0.14 (3/2) |
| labels | −0.08 (4/1) | −0.02 (2/1) | −0.02 (2/1) |
| mean of fields | −0.03 ± .05 | +0.01 ± .04 | +0.06 ± .04 |
| overall rank, wins/losses vs A | 20 / 25 | 23 / 23 | **31 / 16** (control: 20 / 27) |

Story items the judges named, summed over 50 talks:

| | A | B | C | D | R1 | R2 |
|---|---|---|---|---|---|---|
| real stories missing | 1 | 3 | 1 | 0 | 3 | 4 |
| non-stories listed | **17** | **1** | 5 | 9 | 21 | 23 |

## Where a setup is worse

### Kicker (B; C's smaller dip has the same causes)

B's kicker losses come from two causes:
- **(a) A less central source paragraph.** This was earlier noted as "a weaker paragraph" and is
  confirmed.
- **(b) A rougher cut.** A connector or pronoun is left in, or the cut leaves a fragment.

| Talk | A | B (or C) | Judge |
|---|---|---|---|
| 2777 | P21 "Through the medium of prayer we can receive a solution to our problems and know what decisions to make." (5) | B P2 "We are here upon this earth and possess wonderful mortal bodies because we chose wisely…" (3) | B: own words, but not the talk's point. C and D took P20, which is fine |
| 2838 | P19 "Let us remember the spirit of this glorious celebration with renewed determination…" (5) | B P3 "The credit for the accomplishment belongs to the individual families, the wards, the stakes…" (3) | B: a report's acknowledgement, not a principle. C and D match A |
| 119 | P26 "Christ's death and burial and resurrection…" (5) | B and D "So His death and burial…" (3) | same source, but "So His" left in, so it doesn't stand alone |
| 5001 | P38 "I bear witness of the restoration which will come. Each body and mind will be restored in perfect frame." (5) | B and C "The restoration which will come: each body and mind…" (3) | a colon fragment, not a sentence an editor would print |
| 1267 | P73, with the "Here, then, you will see" lead-in kept (3) | B P74 "No one holding the priesthood is to be exempt from a bishop's assignment…" (2) | an administrative rule, not the message. D's P4 "stick with the old ship" scored 4 |

**620**, named earlier as a weaker move (the narrated belief of the seventies, P19): all setups
score 4. A and D took P11, the present-tense charge, and B and C took P19. The judge preferred
P11 only slightly. This is a *different* line, not a worse one.

### Search terms (B, within noise)

- **7754.** A has `rameumptom`, `press clippings`, `stumbling block to zion` (5). B adds
  `priesthood power`, `pride and humility` and `priesthood session`, which repeat the title or are
  useless for search (3). D keeps the distinctive phrases: `believe our own press clippings`,
  `civility in sports` (judged equal to A).
- **1208, 2777.** B repeats topic words ("free agency", "patriotism and the constitution") where A
  had distinctive phrases ("force no man to heaven", "wolves in sheep's clothing").

### Likely questions (B and C, within noise)

- **1575.** B: 3 of 7 questions are yes/no ("Can new laws…", "Does a nation's freedom depend…").
- **8293.** B asks who is sustained as the First Presidency. That is a fact that changes over
  time, against the rules.

### Labels

- **3725** (read by his secretary): B, C and D all say `content_type: sermon` with
  `read_for_speaker: true`. A says `read_for_speaker`.
- **3650:** B alone says `sermon`.

The §6 non-sermon gate passes these because the flag is true, but by the prompt's own table the
content type is wrong. A reader sees the flag, so the harm is small. It is a systematic
single-call slip, though: 4 of 6 read-for-speaker answers are wrong across B, C and D.

### Stories missed by a single-call setup (all minor)

- **5395 (B):** the grandson's airport send-off that frames the talk.
- **7837 (B):** the Gethsemane sleeping disciples.
- **2675 (B):** the Vietnamese refugees, borderline.

## Where a setup is better

### Stories (B and C, beyond calibration; D directionally)

The single-call setups apply v5's line that a passing mention is not a story, and general advice
is not a story. The harness lists reported facts and one-line remarks as stories.

| Talk | A | B / C / D |
|---|---|---|
| 8037 (welcome remarks) | broadcast history P2, Fort Lauderdale P4 and Ogden P5 listed as stories (2) | B and C: none (5). D lists the two temples (3) |
| 3130 (revelation on priesthood) | "the revelation presented to the General Authorities", a procedural report (3) | B, C and D: none (5) |
| 288 | adds the West High students' thank-you letter (3) | B: exactly the two told accounts, Elk Horn P4 and 1848 crickets P6 (5). C and D keep the letter (3) |
| 4725 | adds the children's letters, a passing remark (3) | B and D: the one real story (5) |
| 3725 | lists a P5 list of outings as a "family" story (3) | D: Moses only (5) |

### Kicker (D, a few talks)

- **1815.** D took P32, "No greater opportunity or blessing can come into the life of a young man
  than to be called and ordained to the Aaronic Priesthood" (5). The talk's thesis.
- **3650.** D took P10, the three-fold mission (4), where A had a generic closing testimony (3).

## The earlier claims, checked

| Talk | Claim | Blind finding |
|---|---|---|
| 5001 | Bethesda (title story) lost | **Not a loss under the rules.** P1–P3 are John 5:2–4 read verbatim, not retold. The judge marks it borderline. A, B, C and D all have the three real stories (P14, P16, P17). The real 5001 defect is B and C's colon-fragment *kicker* |
| 8037 | 3 stories lost | **Not a loss.** A's three are factual reports (broadcast history, two temple events). B and C's 0 scored 5, and A scored 2 |
| 3130 | 1 lost, borderline | **Not a loss.** A's item is a procedural report. A scored 3, and B, C and D scored 5 |
| 2675 | 10 → 5, mostly lost | **Mixed, not worse.** B has 5 clean real stories and misses only the borderline refugees (4). A split the one Filipino letter into two and listed the P12 youth choir (3). C scored 4 and D scored 3 (the same splits as A) |
| 288 | mixed | **B best (5).** The West High letter is a quoted letter, not a story, and B alone left it out. Aunt Sally and the dedication prayer are borderline |
| "weaker kicker paragraph" | B moves to weaker lines | **Confirmed for B** (2777, 2838, 1267), plus rougher cuts (119, 5001). **620 is a sideways move.** C and D move less, and D sometimes moves to a better line (1815, 3650) |

## Bottom line per setup (vs A)

| Setup | Better | Same | Worse | Would a site reader notice? |
|---|---|---|---|---|
| **B** system, high | stories (cleaner lists) | preview, topics, labels | **kicker** (beyond noise); search terms and questions (slight, within noise); 1 extra read_for_speaker label slip | **Kicker: yes, sometimes.** About 1 in 5 generated kickers is a less central or rougher line. Stories: a reader notices less clutter. Search terms: no |
| **C** user, high | stories (cleaner lists) | kicker (−0.18, noise), preview, questions, search terms, labels | topics (−0.29, n 14, within noise) | No |
| **D** system, max | stories (directional), best overall rank (31/16 vs A) | kicker, preview, questions, search terms, topics | the 3725 label | No. Slightly better on average, but not beyond the calibration band |

The differences William should care about:
- **B's kicker.** It is real and visible, though modest. The kicker is the one field shown on the
  talk page.
- **The `read_for_speaker` content-type slip in the single-call setups.** It is small, but a
  one-line check in validate could catch it: `read_for_speaker` true while `content_type` is
  `sermon`.

The story "drop" is an improvement, not a loss. Everything else is run-to-run variation.

## Limits

- **One judge per talk.** The judges are a Claude model, not Church editors. Ceiling effects
  compress the scale (most scores are 4–5).
- **Two fields have small samples.** Topics has n 14 and kicker n 34.
- **The control pair used prompt v3, not v5.** It measures how much two runs of one setup differ,
  not v5's absolute level.
- **Strict rubric.** The rubric tells judges that padding is a defect, which matches the prompt's
  rules. A reader who wants every mention listed as a story would weigh the stories result
  differently.
