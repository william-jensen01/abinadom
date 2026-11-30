# Talk metadata smoke test (2026-11-30, prompt_version 0)

Three talks, run through the real loop: `talk_metadata.py prepare` → T3
workflow `talk-meta` → `talk-batch` → one Haiku agent per talk → `raw/` →
`validate` → `final/`. Spec: [GENERATION_SPEC.md](GENERATION_SPEC.md) §7–8.
Work folder: `/srv/projects/talk-metadata-work`, registered as the T3 project
`talk-metadata-work`.

## The talks

| talk_id | Group | Why | Generated |
|---|---|---|---|
| 1158 | before 1971 | Henry D. Moyle, October 1961, "The Spirit of Conversion". No Church preview, kicker or topics. | everything |
| 2459 | 1970s–80s | H. Burke Peterson, April 1974, "Mother, Catch the Vision of Your Call". The official preview is P1 word for word; no kicker; has topics. | kicker, plus a preview alongside the opening-lines one |
| 8844 | recent, full Church data | Gary E. Stevenson, April 2026, "Lost Luggage, Redeemed Souls". | search-only fields and the two labels |

## Runs

| Run | Key | Talks | Result | What changed afterwards |
|---|---|---|---|---|
| 1 | `smoke-pv0-1` | 3 | 3 final. 2459 failed once and passed on its retry. | Prompt: a label can call for a preview that isn't in `generate`. Story kinds defined. `validate` keeps failed attempts in the final record. |
| 2 | `smoke-pv0-2` | 3 | 3 final on the first try | Read against §4: 1158 had "henry d. moyle" and "semi-annual conference 1961" as search terms. Added the speaker-name and year checks (§4.7). |
| 3 | `smoke-pv0-3` | 1158 | failed twice: first the speaker's name plus a 6-word term, then the year "1961 missionary converts". The retry path worked end to end. | Prompt: the search-term rules spelled out, with examples. |
| 4 | `smoke-pv0-4` | 1158 | final on the first try | none |

The outputs below are run 4 for 1158 and run 2 for 2459 and 8844. The prompt
change between them only touches the search-term rules, and the run-2 outputs
for 2459 and 8844 pass the final checks. Workflow version 1 throughout; its
body never changed. Every run used a fresh key.

**Fixed on the way:**

- Run 1, 2459. The agent labelled the official preview `opening_lines`, then
  left out the generated preview. In its own words: "I left out `preview`…
  because the official preview is present and not in the generate list." The
  prompt now says `generate` isn't the whole list. This would have cost a
  retry on every one of the ~2,500 opening-line and pull-quote talks.
- Run 1. Retold accounts (a newspaper story, missionaries in Germany) all came
  back as `kind: "other"`. The prompt now defines each kind. Run 2 labels them
  `historical`.
- Runs 2–3. Speaker names and years in `search_terms` passed the §4.7 checks
  as first written. The new checks catch exactly those terms and flag nothing
  else in any of the 9 stored answers.
- `validate` deleted `failed/<id>.json` on a successful retry, which threw
  away the first answer that the §6 label check needs. Failed answers now go
  into `provenance.earlier_attempts`.

## §7 unknowns

1. **Usage running out:** not observed. The five-hour window stood at 2–25%
   during the runs, so this stays open for the pilot.
2. **Effort `high`:** confirmed. Every one of the 10 agent sessions opened
   with `"model":"claude-haiku-5-5"`, `"effort":"high"` and
   `"permissionMode":"bypassPermissions"` (provider log `query.open`,
   `~/.t3/userdata/logs/provider/events.workflow-<thread>.log`).
3. **The model that actually ran:** visible. The thread's run record has
   `executedModel: "claude-haiku-5-5"` (`t3_thread_read`), and
   `t3 thread show --json` gives `thread.model`, which the workflow stores as
   `provenance.model_actual`. Every request in the provider logs names
   `claude-haiku-5-5`. **Largest request: 77,227 tokens** (1158, run 2,
   2,771 words). Each session's first request is about 49k tokens before the
   talk: the Claude Code system prompt plus the user-level skills, plugins and
   MCP tools that every agent loads. Each session makes 4 requests (read, load
   the submit tool, submit, final reply), and each request grows by the input
   and by the thinking. Talks at p99 (3,904 words) and max (6,859 words) are
   expected to land around 85–95k, close to the 100k gate.
4. **Time and Pro usage:** see the table below. On the five-hour window,
   utilization went 0.02 → 0.04 over runs 2–4 (six Haiku sessions, with this
   Opus build session in the same window); run 1 read 0.24 → 0.25 before the
   window reset. The meter moves in whole percent, so the best estimate is an
   upper bound of about 0.3% of the window per talk: roughly 300 talks per
   window at most. The pilot should measure this with nothing else running.
5. **No files changed:** confirmed. `talk_metadata.py hash` over the whole work
   folder was identical before and after each of the 6 agent groups (10
   agents), not counting the files the workflow writes itself (that talk's
   `raw/` and `claims/` entries). Each agent made exactly one Read
   (`inputs/<id>.json`), one ToolSearch (to load `t3_submit_output`) and one
   submit; nothing else. Outside the folder, Claude Code wrote its own session
   transcripts to `~/.claude/projects/-srv-projects-talk-metadata-work/` and
   created an empty `memory/` there. That is expected and harmless, but it's
   about 0.6 MB per talk, so roughly 3.6 GB over 5,911 talks.
6. **Thousands of hidden threads:** only watched during the pilot. This run
   created 10 workflow threads, all reachable from the workflow runs.

### Time and usage per agent

| Run | Talk | Try | Agent time | Requests | Output tokens | Cache read | Cache write | Result |
|---|---|---|---|---|---|---|---|---|
| 1 | 1158 | 1 | 43 s | 4 | 9,200 | 202k | 43k | final |
| 1 | 2459 | 1 | 36 s | 4 | 7,980 | 191k | 38k | failed: no preview |
| 1 | 8844 | 1 | 37 s | 4 | 8,418 | 192k | 39k | final |
| 1 | 2459 | 2 | 32 s | 4 | 7,112 | 195k | 32k | final |
| 2 | 1158 | 1 | 71 s | 4 | 17,410 | 215k | 47k | final (later rejected by the new checks) |
| 2 | 2459 | 1 | 36 s | 4 | 8,296 | 197k | 34k | final |
| 2 | 8844 | 1 | 34 s | 4 | 7,552 | 197k | 33k | final |
| 3 | 1158 | 1 | 42 s | 4 | 10,026 | 215k | 34k | failed: speaker name, 6-word term |
| 3 | 1158 | 2 | 43 s | 3 | 10,241 | 140k | 40k | failed: year |
| 4 | 1158 | 1 | 54 s | 4 | 12,979 | 211k | 43k | final |

Agent time is the session's own `duration_ms`. Wall time from the workflow,
claim to `raw/` written, was 38–74 s. A whole batch of 3 in parallel took
about 90 s, a retry included. The API-equivalent cost the SDK reports is
$0.013–0.017 per session; on Pro that only matters as a share of the window.

**Engine note:** in every batch, one `raw-<id>` step shows "(2 tries)" in
`t3 workflow show`. Steps can run more than once, and this one writes the same
bytes, so the result is unchanged. The workflow already treats every step as
repeatable.

## Verdicts (read against §4)

Scale: good / acceptable / wrong.

### 1158 (run 4)

| Field | Verdict | Note |
|---|---|---|
| labels | good | both `missing`, matching the input |
| content_type | good | sermon |
| kicker | acceptable | P20 with the lead-in "I have become more and more convinced… that" dropped, which is allowed. It states the talk's idea (people are converted by the Spirit at the first contact) but reads like an observation, not a principle or promise. |
| topics | good | missionary work, conversion, Holy Ghost, Church growth. Run 2 had added Word of Wisdom, tithing and Sabbath, which are passing mentions in P9's list of convert commitments, and that was wrong under §4.3. Topic quality varies from run to run; the pilot's 15-talk review should watch it. |
| preview | good | 28 words, `President Moyle teaches that…`, the central message (P18–19, P25) |
| likely_questions | good | 6; practical and doctrinal; all answered by their paragraph |
| stories | good | the four retold missionary accounts (P21–24), all `historical`. One label puts the funeral "in France", but P21 places the officer in Algeria and the conversions in France: a small slip. |
| search_terms | good | 10; no names, no years |

### 2459 (run 2)

| Field | Verdict | Note |
|---|---|---|
| labels | good | preview `opening_lines` (it's P1 word for word), kicker `missing` |
| content_type | good | sermon |
| kicker | good | "Mother is more important in the home than money or the things money can buy." An exact P20 sentence; the talk's thesis. |
| preview | good | 31 words. "unless the Holy Ghost confirms it" matches P21 ("unless the Holy Ghost has given you a confirmation"). |
| likely_questions | good | 6; one ("Why is mother more important in the home than money?") is close to the kicker but asks it as a searcher would |
| stories | acceptable | 3; the young mother in P23 is someone the speaker knows, so `historical` fits the new definition. The P1 newspaper story label is fine. |
| search_terms | good | modern wording (working mothers, latchkey children, second income) |
| topics | good | absent, because the talk has official topics |

### 8844 (run 2)

| Field | Verdict | Note |
|---|---|---|
| labels | good | `summary`, `quote`; so preview, kicker and topics are rightly absent |
| content_type | good | sermon |
| likely_questions | good | 5; ministering, youth, the Holy Ghost, redemption, feeling forgotten |
| stories | good | the carry-on bag (personal), Kansai airport (historical), the farewell at the curb and children as precious luggage (analogies) |
| search_terms | good | kansai airport, christlike caring, rising generation… |

Nothing invented, no wrong labels, no non-sermons misread. All three
`final/` records pass every check in the final `talk_metadata.py`.

## Checks proven on real data

- **Kicker overlap:** `validate`'s `norm`, `STOPWORDS`, `content`, `named`
  and `score` are the measurement scripts' code. A test compares the ASTs, so
  the two copies can't drift.
- **Preview title and surname:** 752 of the 761 official 2014+ summaries in
  `<Title> <Surname>` form pass. The 9 that don't are Church typos or data
  errors (spec §4.4). The data showed that auxiliary general presidents
  became "President" in April 2022 (Sister Johnson 2021 → President Bingham
  2022).
- **Speaker names in search terms:** 67 of 473 GC surnames are ordinary words
  (Child, Strong, Golden). For those, a bare surname isn't counted as a name
  when the talk uses the word in lowercase.

## Before the 50-talk pilot

Status on 2026-11-30, after the pilot-prep branch and PR #34's review fixes.
No Haiku talk was run for any of it.

- **Paths: done.** `talk-meta.ts` runs `SCRIPT` from the stable worktree
  `/srv/projects/lds-sci-mcp-talk-metadata` (`talk-metadata/build`) and
  `PYTHON` from the main checkout's venv, which has everything the script
  imports. The workflows are at version 3 (the test pair at 2). The parent
  first checks `talk_metadata.py version` and stops if the script is older
  than the workflow (`api` < 3), so pull that worktree after a merge. The
  repo copy in `workflow/talk-meta.ts` is the live file.
- **Sample and measured labels: done.** Both are in
  `/srv/projects/talk-metadata-measured/`, outside the agents' folder.
  - `sample` drew the 50 (seed `20261130`) into `sample/pilot50.json`, and
    `prepare --ids` wrote their inputs.
  - `labels` wrote `labels.json` (heuristic version 2) for the 4,086 talks
    with an official preview or kicker. `score-labels` compares Haiku's
    labels with it.
  - Groups, the non-sermon heuristic, the validation against the spec's
    counts, the redraw's diff and the ambiguous cases are in
    GENERATION_SPEC.md §6.
- **Prompt:** the editorial_note row now gives a 1990s "delivers a message
  titled" line as an example (William's decision). It's still prompt version
  0. `prepare` copied it into the work folder, and the manifest carries its
  new hash, `980fe4cb…`, which the workflow checks.
- **The 100k gate:** the sample includes 1267, the longest GC talk (6,859
  words), forced in because the draw missed all 10 of the longest. The ~49k
  overhead per request isn't cut. The pilot records the largest request
  (`report` → `usage.largest_request_tokens`).
- **Kicker text: done.** The db was rebuilt with the #29 and #32 kicker fixes
  (main 8420d75). 29 stored kickers changed, no label kind changed, and every
  pilot input's hash matches its label's.
- **Untested paths: tested with a fake agent** (below). Usage running out on
  a real agent (§7 unknown 1) is still only seen at pilot scale. The
  workflow now recognizes it by the reason text T3 gives a failed agent
  (GENERATION_SPEC.md §7), and the fake uses that text.
- **Pro usage per talk:** still to measure in the pilot, in a window with
  nothing else running. `report` reads each session's time, request sizes
  and the five-hour utilization from T3's provider logs.
- **`next` and `report`: done.** `next --ids` with an empty list means no
  talks. `report` breaks failures down by reason, lists agent failures from
  `runs/*.json` and parked talks with their reasons, and gives time and usage.
  `raw_waiting` respects `--ids`.

### Plumbing tests in T3 (fake agent, no usage)

`talk-meta-test` runs the real parent and child bodies with a fake agent.
Each run had its own throwaway work folder from `talk_metadata.py testwork`
(copies of the three smoke-test talks under new ids, with their recorded
answers). Every run used a fresh key. The workflow was loaded from a dev copy
of the file while testing, then from the installed `talk-meta.ts`.

First round (workflow v2):

| Key | Set-up | Result |
|---|---|---|
| `pilotprep-claims-1` | 6 talks. 901158 has a fresh claim from another run, 902459 a 31-minute-old one, and 911158's agent fails outright. | As intended. 901158 skipped ("claimed by other-run"), its claim left alone. 902459 taken and final. 911158 pending, its claim released. 4 final. |
| `pilotprep-usage-1` | 6 talks, `usage_wait` "1 minute". Every agent fails while the batch attempt is below 2. | `usage_blocked`, a 70 s sleep (the engine checks every ~15 s), then attempt 2 finished all 6. |
| `pilotprep-qstop-1` | 15 talks; 4 of the first 10 answer badly on both tries | `quality_stop` at 4 of 10. Answered **stop**: the run ended. |
| `pilotprep-qcont-1` | The same, answered **continue** | Batch attempt 2 did the other 5: 11 final, 4 failed. |
| `pilotprep-empty-1`, `pilotprep-final-1`, `pilotprep-live-final-1` | `ids: []`; ids already in `final/` | No batch. |
| `pilotprep-prod-guard-1` | Production `talk-meta` v2 before the stable worktree had the new script | Stopped at `pick` with the version error, started nothing. |

After the review (workflow v3, test pair v2):

| Key | Set-up | Result |
|---|---|---|
| `pp2-refuse-1` | `talk-meta-test` with `work` set to the real work folder | Refused, no batch. |
| `pp2-onetalk-1` | 6 talks; 918844 is alone in the last group and its agent times out every time | Before the fix this was `usage_blocked` and a wait loop. Now: no wait, 5 final, 918844 pending with 1 counted failure, claim released. |
| `pp2-onetalk-2` | The same folder again | 918844 times out again and is parked ("parked after 2 outright agent failures"). |
| `pp2-onetalk-3` | The same folder again | `next` leaves the parked talk out: no batch. |
| `pp2-retryusage-1` | 6 talks; all of group 0 fail our checks on try 1, and their retry agents hit the usage limit (batch attempt 1 only) | The retry round returned `usage_blocked` with 0 failed counted, so no quality question. After the 1-minute wait, attempt 2 claimed them as attempt 2 with their errors, and all 6 were final. 901158's final record keeps its first answer in `earlier_attempts`. |
| `pp2-retrytimeout-1` | 15 talks; 5 fail our checks on try 1, and 3 of their retries time out (never all of a retry round) | 12 final, 0 failed, no quality stop. The old counting would have stopped at 3 failed of 10. The 3 are left failed-once with 1 counted failure each, no claims behind. |
| `pp2-retrytimeout-2` | The same folder again: the 3 start at attempt 2 and time out | The bug-3 scenario. Their verdicts come back `already` and aren't retried, so no duplicate step names. All 3 agents of the round failed, so the ≥2 rule gave one `usage_blocked` and one wait. By then all 3 were parked, so attempt 2 skipped them and ended. |
| `pp2-usage-1` | As `pilotprep-usage-1`, with T3's real reason text | `usage_blocked`, one wait, then all 6 final. |
| `pp2-claims-1` | As `pilotprep-claims-1` | The same result: fresh claim skipped and kept, stale one taken, failed agent's claim released. |
| `pp2-qstop-1` / `pp2-qcont-1` | As before | Stop: ended at 6 final, 4 failed. Continue: 11 final, 4 failed. |
| `pp2-prod-guard-1` | Production `talk-meta` v3 before the pull | Stopped at `pick` with the version error. After the pull the same start with a fresh key should give `{done: 0}`. |
| `pp2-live-onetalk-1` | The one-talk case from the installed file | 5 final, no wait. |

Python tests cover the same logic: claim jobs and stale/fresh claims at the
30-minute edge, `release` and parking, an empty `next`, `report`'s reasons,
parked talks, provider-log usage and `raw_waiting` with `--ids`, the labels
and citations, the non-sermon kinds (including the vote count and the new
titles), the sample draw and `_force`, the measured folder refusing a path
inside the work folder, `score-labels` with earlier attempts, and `testwork`.

## The outputs

The `final/` records, without `provenance`.

### 1158 (run 4)

```json
{
 "talk_id": 1158,
 "official_preview_kind": "missing",
 "official_kicker_kind": "missing",
 "content_type": "sermon",
 "read_for_speaker": false,
 "text_problems": [],
 "kicker": "Most people are touched by the Spirit of the Lord upon the occasion of the missionary's first contact.",
 "kicker_source": "most people are touched by the Spirit of the Lord upon the occasion of the missionary's first contact.",
 "kicker_paragraphs": [
  20
 ],
 "topics": [
  "missionary work",
  "conversion",
  "Holy Ghost",
  "Church growth"
 ],
 "preview": "President Moyle teaches that missionaries convert people by the Spirit, not by man's learning, and that the Lord blesses young missionaries who are in tune with the Spirit.",
 "preview_paragraphs": [
  18,
  19,
  25
 ],
 "likely_questions": [
  {
   "q": "Why do so many people join the Church after their first meeting with missionaries?",
   "evidence": 20
  },
  {
   "q": "How can a simple, direct presentation of the gospel lead someone to baptism?",
   "evidence": 19
  },
  {
   "q": "How can a young missionary lead older people to baptism?",
   "evidence": 16
  },
  {
   "q": "What must a new convert commit to before being baptized?",
   "evidence": 9
  },
  {
   "q": "What does it take to be in tune with the Spirit?",
   "evidence": 18
  },
  {
   "q": "How can I stop worrying about my missionary son or daughter in the field?",
   "evidence": 25
  }
 ],
 "stories": [
  {
   "label": "army officer's baby funeral in France",
   "kind": "historical",
   "paragraph": 21,
   "quote": "his wife had a baby, and it died"
  },
  {
   "label": "missionary who ran a red light",
   "kind": "historical",
   "paragraph": 22,
   "quote": "who ran a red light, and by so doing got the name and address of the traffic officer"
  },
  {
   "label": "missionaries and the mayor of Zollingen",
   "kind": "historical",
   "paragraph": 23,
   "quote": "went to the mayor to give him a Book of Mormon, made friends with him"
  },
  {
   "label": "elders visiting Hamburg's chief of police",
   "kind": "historical",
   "paragraph": 24,
   "quote": "two missionaries in Hamburg, Germany, went to the chief of police to make themselves known"
  }
 ],
 "search_terms": [
  "missionary first contact",
  "simplicity of missionary teaching",
  "young missionaries",
  "mission field",
  "parents of missionaries",
  "infant baptism funeral",
  "convert baptisms",
  "mission presidents",
  "touched by the spirit",
  "missionary protection"
 ],
 "skipped": {}
}
```

### 2459 (run 2)

```json
{
 "talk_id": 2459,
 "official_preview_kind": "opening_lines",
 "official_kicker_kind": "missing",
 "content_type": "sermon",
 "read_for_speaker": false,
 "text_problems": [],
 "kicker": "Mother is more important in the home than money or the things money can buy.",
 "kicker_source": "Mother is more important in the home than money or the things money can buy.",
 "kicker_paragraphs": [
  20
 ],
 "preview": "Bishop Peterson teaches that a mother’s presence in the home is more important than money, and that mothers should not work outside it for hire unless the Holy Ghost confirms it.",
 "preview_paragraphs": [
  20,
  21
 ],
 "likely_questions": [
  {
   "q": "How do I know if I should work outside the home when I have young children?",
   "evidence": 7
  },
  {
   "q": "Why is mother more important in the home than money?",
   "evidence": 20
  },
  {
   "q": "How can I become a better mother in my home?",
   "evidence": 15
  },
  {
   "q": "How can my husband support his wife who is raising children at home?",
   "evidence": 22
  },
  {
   "q": "How can a mother develop her talents while raising her children?",
   "evidence": 23
  },
  {
   "q": "Why do children feel afraid when no mother is at home?",
   "evidence": 3
  }
 ],
 "stories": [
  {
   "label": "delinquent boy from the newspaper story",
   "kind": "historical",
   "paragraph": 1,
   "quote": "Interviews with the boy’s neighbors began to supply at least part of the answer."
  },
  {
   "label": "tot running to the neighbor lady's home",
   "kind": "historical",
   "paragraph": 2,
   "quote": "Because there is no mommy at my house."
  },
  {
   "label": "young mother giving lessons to four children",
   "kind": "historical",
   "paragraph": 23,
   "quote": "Every week she gives a lesson to each of her four little children."
  }
 ],
 "search_terms": [
  "working mothers",
  "mother working outside the home",
  "latchkey children",
  "children left home alone",
  "second income",
  "stay-at-home mother",
  "juvenile delinquency",
  "delinquent teenagers",
  "mother's influence on children",
  "day nursery",
  "husband support for wife",
  "counting the cost of working",
  "mothers developing talents"
 ],
 "skipped": {}
}
```

### 8844 (run 2)

```json
{
 "talk_id": 8844,
 "official_preview_kind": "summary",
 "official_kicker_kind": "quote",
 "content_type": "sermon",
 "read_for_speaker": false,
 "text_problems": [],
 "likely_questions": [
  {
   "q": "What can I do as a ministering brother or sister to care for the people I visit?",
   "evidence": 31
  },
  {
   "q": "How can I help young people come to know, love, and follow Jesus Christ?",
   "evidence": 36
  },
  {
   "q": "How can I help a child learn to recognize the promptings of the Holy Ghost?",
   "evidence": 38
  },
  {
   "q": "What is redemption, and does it apply to ordinary people like me?",
   "evidence": 45
  },
  {
   "q": "How can I know God has not forgotten me when I feel lost?",
   "evidence": 20
  }
 ],
 "stories": [
  {
   "label": "carry-on bag taken before the flight",
   "kind": "personal",
   "paragraph": 4,
   "quote": "Recently, while traveling for a weekend assignment, I realized my carry-on bag wouldn’t fit in the overhead space."
  },
  {
   "label": "Kansai airport's record of no lost bags",
   "kind": "historical",
   "paragraph": 7,
   "quote": "this airport has not lost one item of luggage."
  },
  {
   "label": "parent bidding farewell at the curb",
   "kind": "analogy",
   "paragraph": 19,
   "quote": "a mother—father—at a curb or platform, bidding farewell to their student, soldier, or missionary."
  },
  {
   "label": "God's children as precious luggage",
   "kind": "analogy",
   "paragraph": 16,
   "quote": "send His most precious belongings, His children, away from their heavenly home"
  }
 ],
 "search_terms": [
  "rising generation",
  "christlike caring",
  "stewardship over children",
  "helping others return home",
  "kansai airport",
  "hearing the holy ghost",
  "heavenly father's children",
  "feeling forgotten or alone",
  "small acts of kindness",
  "missionary farewell"
 ],
 "skipped": {}
}
```
