# Talk metadata pilot, minimal agent step (workflow v10), 50 talks (2026-12-02)

This is the 50-talk pilot of workflow v10's minimal agent step. The prompt
(`prompt_v5.md`, sha `c9f068d2…`) and the checks are unchanged. Only the way
Haiku is called changes:
- v9: T3's `agent.try`, the full Claude Code harness, ~4 requests per talk
  (Read + ToolSearch + submit).
- v10: one `claude -p` call per talk, run by `talk_metadata.py agent` inside a
  journaled workflow step.
  - `prompt_v5.md` is the whole system prompt.
  - The talk's input file is the user message.
  - No tools but StructuredOutput, with the talk's §5 schema.
  - `--model claude-haiku-5-5 --effort high`, Pro login, clean environment.

The 50 are pilot50 (`pilot200.json` `sets.pilot50`), byte for byte the inputs
pv5 answered (`input_sha256` checked). Key `tmcand-pilot50-1` (candidate copy
`tmcand-meta` of v10), child run `dd19a70f…`, started 23:34:15Z. Work folder
`/srv/projects/talk-metadata-minimal-pilot`. Raw numbers and scripts:
`/srv/projects/talk-metadata-history/minimal-pilot50/`.

## Summary

**The step works, and it is much cheaper and faster. But Haiku now thinks
about half as much, and the answers changed beyond noise: about 25% fewer
stories than pv5, fewer search terms, and different kicker sentences.**

| | v10 minimal (50) | pv5 pilot (same 50) | full-pv5-1 (982) |
|---|---|---|---|
| Done / failed | **50 / 0** | 50 / 0 | — |
| First try | **49/50** (3130) | 49/50 (4704) | 1,206/1,219 |
| Tokens per talk | **25.1k** | 263k | 270k |
| List price per talk | **$0.0053** | $0.0171 | $0.0183 |
| Output per talk (thinking) | **7.5k (6.2k)** | 13.3k | 14.3k (12.8k) |
| Requests per call | 1 (42), 2 (9) | 4 | ~4 |
| Largest request | **26,306** (288) | 93,146 (1267, of 200) | — |
| Agent time, median | **30 s** | 60 s | — |
| Throughput | **17.0 talks/min** | 7.56 (200 talks) | — |
| Stories on the 50 | **130** | 172 | — |

- **Cost: −71% against the full run's $0.0183, −69% against pv5's $0.0171.**
  Tokens fall 90%.
- **Every §6 gate passes.** Labels 37/0 and 20/0. Non-sermons 10/10. Measure 5:
  0 violations.
- **Quality: 9 of 22 fields move beyond 1 SE** (about 3.5 expected by chance).
  Stories are the clear one, at 3.6 SE. Some dropped stories are borderline
  and some are real.
- **The meter can't tell us the usage saving.** Other sessions on the account
  moved the five-hour window more than the pilot did.
- **Recommendation: keep the v10 step, but don't resume the full run yet.**
  First run one cheap A/B on the same 50 to see whether the story drop comes
  from where the prompt sits or from the thinking level (see
  "Recommendation").

## What Haiku receives

Captured with a local logging proxy on smoke talk 3130. Redacted copy:
`minimal-pilot50/smoke_request_3130.redacted.json`. One `POST /v1/messages`:

| Part | Contents | Size |
|---|---|---|
| system[0] | billing header `x-anthropic-billing-header: cc_version=…; cc_entrypoint=sdk-cli;` | 1 line, not cached |
| system[1] | `You are a Claude agent, built on Anthropic's Claude Agent SDK.` (the CLI adds it) | 1 line, 1-hour cache |
| system[2] | `prompt_v5.md` verbatim | 17.7k chars, 1-hour cache |
| user[0] | a system-reminder the CLI adds with the account's email address | ~150 tokens |
| user[1] | our message: the talk line and the input JSON verbatim | the talk |
| system message | "# Environment": cwd, platform, model, date | ~250 tokens, 1-hour cache |
| tools | DeferredToolPlaceholder (`defer_loading`) + StructuredOutput (the talk's schema) | |
| settings | thinking adaptive (`display: updates`), `output_config.effort: high`, `max_tokens` 128000, `context_management` | |

- The 1-hour cache point on the Environment message sits after the talk, so
  **the talk text is written to the 1-hour cache** on every call. It is
  read back only by a retry or an in-call schema bounce.
- The system prompt is the same for every talk, so it is a cache read
  (~7.7k tokens) on nearly every call.
- With the coordinator's own environment the CLI also made a
  `generate_session_title` request. With the clean environment it doesn't.
  The agent command passes only HOME, USER, LOGNAME, LANG, LC_ALL, TZ, XDG_*,
  PATH, CLAUDE_CODE_DISABLE_CLAUDE_MDS, CLAUDE_CODE_DISABLE_AUTO_MEMORY and
  DISABLE_AUTOUPDATER.
- Every session log has `apiKeySource: "none"` (Pro login),
  `model_actual` claude-haiku-5-5, and tools `["StructuredOutput"]` only.
  `report`'s tools: StructuredOutput ×42, StructuredOutput twice ×9;
  `unexpected` none.

## Proofs before the pilot

**Fake-agent runs** (no usage). Candidate `tmcand-meta-test` with
`tests/fixtures/fake_claude.py`, which emits claude's stream-json shapes.
Folders `/srv/projects/talk-metadata-minimal-fake/A` and `B`.

| Run | Set-up | Result |
|---|---|---|
| `tmcand-fake-A-1` | 12 talks, pool 4, agent timeout 20 s | done 9, failed 0, no claims or raw left |
| | 900189 bad first answer | retry final at a2 |
| | 900288 timeout, 902009 no-fit (`error_max_structured_output_retries`) | each counted once per run (900288's release ran twice); parked at 2 by the final pass |
| | 900620 outage | never counted; its streak → `usage_blocked` → 1-min wait → probe blocked → wait → probe-pick `[]` → pool → left `[900620]` |
| | 900687 save run twice | final |
| `tmcand-fake-B-2` | 12 talks, every call refused by a fake five-hour limit until start + 90 s | done 12, failed 0, nothing counted |
| | | attempt 1 `usage_blocked` → `usage-reset` read `reset_at` 1796254442 (five_hour) from the sessions logs → slept 206 s → probe of one talk done → pool at a2 done 11 |
| | | 900189's retry final at a2; 900620's double save final |

**Smoke** (real Haiku, `/srv/projects/talk-metadata-minimal-smoke`):

| Talk | Request | Output (thinking) | List $ | Outcome |
|---|---|---|---|---|
| 3130 a1 | 15.7k, 1 request | 6,170 (5,225) | $0.0062 | failed an existing check: "skipped names an unknown field 'kicker_source'" |
| 3130 a2 | 2 requests | | $0.0055 | final (the CLI had Haiku correct its StructuredOutput in-call) |
| 1267 (longest talk) | 24.8k | 12,988 | $0.0100 | final |
| 7754 | — | — | — | refused by the real five-hour limit; classified `usage` |
| 7754 rerun after the reset | | | $0.0062 | final |

The 7754 refusal is saved as `tests/fixtures/real_usage_limit.log`:
- a `rate_limit_event` rejected,
- an assistant error `rate_limit` / `api_error` `usage_limit_reached` with
  `api_error_params.rate_limit_info`,
- a `result` with `is_error`.

`usage-reset` read reset 1796254200 (16:30 MST) from it.

**Unit tests** (`tests/test_talk_metadata_gen.py`, the v10 tests):
- the schema is the workflow's `returns`;
- the message is v9's, retry lines included;
- the flags and the environment;
- classification against the workflow's own `USAGE_RE` / `TALK_FAILURE_RE`;
- fake-claude end to end;
- a timeout or SIGTERM kills claude;
- the real usage-limit fixture.

## §6 gates

| Gate | Target | v10 minimal (50) | pv5 (the same 50) |
|---|---|---|---|
| First try (no `validate` error) | ≥ 48/50 | **49/50**. 3130: "skipped names an unknown field 'kicker_source'" (the same slip as in the smoke) | 49/50 (4704) |
| No talk fails after its retry | 0 | **0**. 3130's a2 final | 0 |
| Kicker source check | 100% | **pass**: 34 kept kicker answers (31 kickers, 3 null) | pass |
| Story quote check | 100% | **pass**: 130 stories | pass |
| Topics on the list | 100% | **pass** | pass |
| Largest request | < 100k | **26,306** (288); then 620 25,585, 4791 25,357, 1267 24,850, 189 24,723 | 86–93k |
| Labels (`score-labels`) | ≥ measured | **preview 37/0, kicker 20/0** (all attempts 38/0, 20/0). 3162 is now `opening_lines`, which is right; pv5's `editorial_note` was a slip | 3162 wrong |
| Non-sermons | 10/10 | **10/10** (below) | 10/10 |
| Discards never kept (measure 5) | 0 | **0 violations**. 16 kickers on `quote`, 9 previews on `summary` discarded | 0 |
| Batch hash before = after | same | **same** | same |

**In-call schema bounces: 9 of 51 calls**, against 2 of 203 in pv5:
- `title` in all 9, plus `topics` in 4 (4725, 6152, 4791, 8100) and invented
  fields in 2 (189 `preview_check`, 288 `preview_paragraphs_note`).
- The CLI's StructuredOutput check rejects them and Haiku fixes them in the
  same call. They cost a second request (~+$0.0006 each) and are harmless.

**Non-sermons:**
- 3130 and 8293 (sustaining) and 525 (prayer) have a null kicker with
  Haiku's own reason.
- 1231 and 2838 are `report`, and 8037 is `brief_remarks` (its kicker is
  discarded as `quote`).
- 3650 and 3725 are now `sermon` with `read_for_speaker: true` (pv5:
  `read_for_speaker`). §4.1 allows both forms.
- 2301 and 5266 are `sermon`, as before.

## Cost

Per talk, from each sessions log's `result` (attempts summed, so 3130's
retry is in). The prices are derived exactly from the CLI's
`total_cost_usd`; my recomputation matches it to 1e-18.

| Tokens per talk | v10 minimal | full-pv5-1 | change |
|---|---|---|---|
| Fresh input | 2 | 8 | |
| Cache writes (1 h) | **7,163** | 44,727 | −84% |
| Cache reads | **10,453** | 211,164 | −95% |
| Output | **7,484** | 14,302 | −48% |
| of which thinking | **6,223** | 12,796 | −51% |
| **Total** | **25,103** | 270,201 | **−90.7%** (pv5's 263k: −90.5%) |

| List $ per talk | v10 minimal | full-pv5-1 | saved |
|---|---|---|---|
| Cache writes ($0.20/M) | $0.0014 | $0.0089 | $0.0075 |
| Cache reads ($0.01/M) | $0.0001 | $0.0021 | $0.0020 |
| Output ($0.50/M) | $0.0037 | $0.0072 | $0.0034 |
| **Total** | **$0.0053** | **$0.0183** | **−71%** (pv5 $0.0173: −69%; pv5's same 50 $0.0171: −69%) |

**Paired first tries against pv5 on the same 50:**
- output −5,897 ± 395 tokens per talk
- cost −$0.0117 ± 0.0003

**Why it's cheaper:**
- **About two thirds of the saving is the harness.** pv5 wrote ~45k tokens
  of system prompt, tools and history to the cache per talk, then re-read it
  on each of ~4 requests. Now there is one request, and the only per-talk
  write is the talk itself plus ~400 tokens the CLI adds.
- **About one third is Haiku thinking less:** 6.2k thinking tokens against
  12.8k. That part is not free (see "Quality"). The visible answer is about
  the same size (1.26k against 1.5k tokens).

**The 4,692 talks left** would cost about $25 at list price, against about $86
with the harness. Pro isn't billed per token, so the number that matters is
the meter.

## Usage (meter)

| Reading (account-wide) | Five-hour | Seven-day |
|---|---|---|
| 23:31:37Z, the window had just reset | 0.00 | 0.69 |
| 23:33:56Z, before the pilot | 0.10 | 0.71 |
| 23:37:13Z, the newest reading in the pilot's own logs (the last call ended) | 0.15 | 0.71 |
| 23:45:11Z | 0.15 | 0.71 |

- **The delta, 0.05 on five-hour and 0.00 on seven-day, is an upper bound,
  and here it's useless:**
  - From 23:31:37 to 23:32:40, with no pilot running, other T3 sessions on
    the account (the coordinator and two delegated tasks) moved the window
    **0 → 0.09**.
  - That is more in one minute than the pilot's whole 3 minutes.
  - The readings inside the pilot's logs also go back and forth (0.10–0.14
    interleaved), at 0.01 resolution.
- Read as an upper bound, 0.05 ÷ 50 = 0.10% of a five-hour window per talk.
  PILOT_V5 measured 0.075% on a clean run, so this bound can't even show the
  saving.
- **If the meter tracks list price**, we'd expect ~0.023% per talk, which is
  ~0.012 for these 50, one rounding step. The 4,692 talks left would then be
  ~1.1 five-hour windows and ~0.2 of a week, against ~3.5 windows and ~0.7 of
  a week with the harness. **This is unproven.** Pro may weigh thinking,
  cache or requests differently.
- To measure it: read the five-hour window before and after ~200 talks with
  no other session open on the account (`tools/meter.py`).

## Wall time and throughput

| Measure | v10 minimal (50) | pv5 pilot (200) |
|---|---|---|
| Agent time per call (`duration_ms`) | **median 30.1 s, max 50.6 s** | median 61 s, max 124 s (the same 50: median 60 s, max 109 s) |
| Wall per talk (`started_at` → `ended_at`) | median 31.7 s, max 55.1 s | — |
| In flight | **mean 9.17, max 10**; ≥ 9 for 86% of seconds, 10 for 79% | mean 9.1; ≥ 9 for 81% |
| Next start after an end | **median 0.24 s**, p90 0.30 s, max 0.44 s | wake delay median 2.8–2.9 s |
| Wall | 50 talks in **176.9 s** | 200 talks in 26.4 min |
| Throughput | **17.0 talks/min** | 7.56 talks/min |

- **Calls are twice as fast.** There is one request instead of four, and
  half the thinking.
- The agent is now a code step, so the run doesn't suspend and replay each
  time an agent finishes. The ~3 s wake per agent end (v9) is gone.
- The last ~30 s is the drain (10 → 3 in flight). On 100-talk children it
  matters less.
- **Ignoring usage limits, the 4,692 talks left take about 4.6 h.** With
  limits, it depends on the unmeasured meter above.

## Quality against pv5 on the same 50 (noise floor = v3's two runs)

`tools/compare_minimal.py`, which wraps PILOT_V5's `noise.py`; pv5 against
itself gives 0 everywhere. "v5−m" is pv5's agreement with v3 minus the
minimal step's, paired per talk (n = 49: 2009's v3 r2 answer is excluded, as
before).

| Field | r1~r2 (noise) | pv5~v3 | **m~v3** | v5−m ± SE | n | m~pv5 | SE |
|---|---|---|---|---|---|---|---|
| content_type | 0.96 | 0.97 | 0.94 | +0.03 ± 0.03 | 49 | 0.94 | 1.0 |
| preview kind | 1.00 | 0.98 | 1.00 | −0.02 ± 0.02 | 49 | 0.98 | −1.0 |
| kicker kind / read_for_speaker / nulls | 1.00 | 1.00 | 1.00 | 0 | | 1.00 | 0 |
| text_problems | 1.00 | 1.00 | 0.98 | +0.02 ± 0.02 | 49 | 0.98 | 1.0 |
| kicker paragraphs | 0.76 | 0.79 | 0.74 | +0.05 ± 0.07 | 33 | 0.65 | 0.65 |
| **kicker source** | 0.58 | 0.61 | **0.47** | **+0.14 ± 0.09** | 33 | 0.41 | **1.6** |
| **kicker source near** | 0.70 | 0.77 | **0.61** | **+0.17 ± 0.07** | 33 | 0.56 | **2.4** |
| **kicker text similarity** | 0.79 | 0.83 | **0.73** | **+0.11 ± 0.05** | 33 | 0.70 | **2.0** |
| preview paragraphs | 0.56 | 0.58 | 0.56 | +0.02 ± 0.05 | 40 | 0.56 | 0.5 |
| preview text similarity | 0.59 | 0.64 | 0.66 | −0.02 ± 0.02 | 40 | 0.67 | −0.9 |
| **topics** | 0.75 | 0.68 | 0.61 | **+0.08 ± 0.04** | 14 | 0.67 | **1.8** |
| question count equal | 0.43 | 0.47 | 0.49 | −0.02 ± 0.07 | 49 | 0.56 | −0.3 |
| question count within 1 | 0.94 | 0.95 | 0.95 | 0 ± 0.03 | 49 | 0.98 | 0 |
| **question evidence** | 0.55 | 0.59 | 0.55 | **+0.04 ± 0.02** | 49 | 0.55 | **1.7** |
| **story count equal** | 0.51 | 0.58 | **0.38** | **+0.20 ± 0.06** | 49 | 0.40 | **3.6** |
| **story paragraphs** | 0.77 | 0.81 | **0.68** | **+0.13 ± 0.04** | 49 | 0.70 | **3.7** |
| **term count within 2** | 0.90 | 0.93 | **0.84** | **+0.09 ± 0.05** | 49 | 0.82 | **2.0** |
| **search terms** | 0.23 | 0.22 | 0.20 | **+0.02 ± 0.01** | 49 | 0.22 | **1.1** |

(`title` is 1 talk and isn't read. The full output is in
`minimal-pilot50/compare_minimal.out`.)

**9 of 22 fields are beyond 1 SE, against ~3.5 by chance. This is a real
change, not noise.** Field by field:
- **Stories (3.6 and 3.7 SE): real.**
  - 130 stories against pv5's 172, −0.84 ± 0.15 per talk.
  - That is below every earlier run: v2 166, v3 187 / 183, v4 208.
  - 29 talks have fewer than pv5 and 1 has more. 24 talks have fewer than
    both v3 runs.
  - The minimal step agrees with v3 less often than v3 agrees with itself
    (0.38 against 0.51).
  - Stories sharing a paragraph: 0 (pv5 1).
- **Search terms (count within 2 at 2.0 SE, overlap at 1.1 SE): real but
  small.** 574 against 613, −0.78 ± 0.24 per talk. Fewer terms per talk; the
  overlap in kind is about the same.
- **Kicker (1.6–2.4 SE): probably real.**
  - 12 of 34 kicker answers moved paragraph against pv5.
  - The kicker class mix is unchanged: 31 own words, 3 null, in both.
  - The minimal step agrees with v3 less than v3 agrees with itself
    (source 0.47 against 0.58).
  - The new choices are acceptable but often weaker. 2777 takes the
    opening P2 line over the P21 conclusion. 620 takes a narrated belief of
    the seventies, "A great work of any sort could only be achieved by the
    power of some ideal".
- **Topics (1.8 SE, n 14): noise.** The same field crossed 1 SE in v4 and v5,
  and the numbers are small.
- **Question evidence (1.7 SE): borderline.** Counts are unchanged: 296
  questions against 299 (−0.06 ± 0.10).
- **Not moved:** content type, the labels, preview paragraphs and preview
  text, question counts.

**Are the dropped stories real stories? Some are, some aren't.**

| Talk | pv5 → minimal | Dropped | Read |
|---|---|---|---|
| 5001 | 5 → 3 | the pool of Bethesda (P1), the man born blind (P8) | **lost.** Bethesda is the talk's title story ("The Moving of the Water"), told from scripture |
| 2675 | 10 → 5 | the Filipino member who cried (P10), 1,200 youths singing (P12), the Japanese brother's potatoes, the girl helping plant | **mostly lost.** P10 is a told event in a letter; P12 is a scene, borderline |
| 8037 | 3 → 0 | broadcasts, two temple celebrations | **lost.** PILOT_V5 read these as separate told events (G) |
| 3130 | 1 → 0 | the revelation presented to the General Authorities | borderline |
| 288 | 5 → 2 | sego roots, West High thanks, the dedication prayer, Aunt Sally's gossip chain | mixed. Aunt Sally is a hypothetical, but the West High thanks is told |
| 2301 | 4 → 1 | the council in heaven, Noah, the child | **fine.** Passing mentions, the target of v5's stories line |
| 3162 | 3 → 1 | the tennis match, jogging | **fine.** Hypothetical and habitual, not events |
| 1208 | 3 → 1 | war strategy, the fall of Greece | **fine.** Mentions |

So the minimal step applies v5's "a passing mention isn't a story" line more
strictly. That removes some mentions pv5 kept, but it also removes real told
stories. Nothing is invented: every story quote passes.

**Spot-reads, side by side:**
- **119:** the same 7 stories, the same kicker (now with its "So"), a near
  identical preview. G.
- **1267:** `sermon` (pv5 `report`; earlier runs `sermon`). The same 5
  stories. The kicker moved to P74's policy line ("No one holding the
  priesthood is to be exempt…") from pv5's P73 summary line. A. The terms now
  include "stick with the old ship".
- **5628:** the plea is turned into a statement again, so 6 of 6 runs do it.
  The kicker is the same as pv5's. The preview is fine.
- **4725:** P38 "Angels will minister unto you also…", as pv5. G. The letters
  story was dropped (1 story).
- **3130:** null kicker, sustaining, good preview. The questions are a bit
  more neutral, and "without regard for race or color" moves into the terms.
  The first try failed the `skipped` check, as in the smoke (2 of 2).
- **687:** now `text_problems: ["garbled"]` (pv5 `[]`). It's the one
  `text_problems` change. I didn't read it in full.

## Recommendation

**Adopt the v10 step as the mechanism, but don't resume the full run on it as
it is.** It is proven:
- the fake runs, the smoke and the unit tests;
- every gate on the 50;
- −71% list price and −91% tokens;
- 2.2× throughput and no wake delay.

What it isn't yet is equivalent: the stories moved at 3.6 SE and lost real
stories.

The next step is one cheap A/B on the same 50: about $0.30 list and ~3 minutes
each. It changes nothing in `prompt_v5.md`:
1. **The prompt as the user message, as v9 sent it** (v9's `brief`: the
   prompt, then the talk), with a one-line system prompt. v9 gave the
   prompt as the user turn, and Haiku read the talk with Read. v10 moved the
   prompt to the system prompt, and that is the largest change in what
   Haiku sees.
2. **`--effort max`** on the current layout, if (1) doesn't bring the
   thinking back.

**Adopt if** stories and story agreement come back within noise of pv5
(≈ 170 stories; story count equal ≥ 0.5) while cost stays well under the
harness.

If neither does, William chooses:
- **(a) Accept** the stricter stories. Cost about $0.005 per talk; 1,219 pv5
  answers and ~4,700 minimal answers would differ in story density.
- **(b) Revert** the remaining 4,692 to v9's harness. About 0.7 of a week, and
  the five-hour window binds.

## Open points for William

1. **The story drop:** accept, test (above), or revert.
2. **Mixed provenance.** Minimal answers carry `prompt_version` 5, like the
   1,219 harness answers. Only the `thread_id` prefix `minimal-` tells them
   apart. If the outputs differ, record the agent step in `provenance` (or
   count it as a new version) before a resume.
3. **What the CLI adds that we didn't write:**
   - the identity line;
   - a system-reminder with the account's email address (~150 tokens, sent
     to the model with every talk);
   - the "# Environment" block (~250 tokens: cwd, platform, date);
   - the billing header.
   - None is under our control with `claude -p` on the Pro login (`--bare`
     needs an API key). The email reaching the model is a privacy point
     rather than a cost point.
4. **Caching the talk text.** The CLI's 1-hour cache point after the
   Environment message makes every talk a 1-hour cache write at $0.20/M (2×
   fresh input). It is read back only by a retry or an in-call bounce (10 of
   51 calls).
   - With no cache on the talk, the cost would be ~$0.0005 less per talk
     (~10%).
   - A 5-minute TTL (1.25× instead of 2×) would save about the same, ~$0.0005.
   - Neither is a CLI flag today. It would need the API or a CLI option.
   - How Pro meters cache writes is unknown.
5. **In-call schema bounces rose to 9 of 51** (pv5 2 of 203). They are
   unasked `title` / `topics` and invented fields. Harmless (the CLI catches
   them) but cost a second request.
6. **3130's `skipped.kicker_source` slip** happened on both of its minimal
   first tries (smoke and pilot); pv5 had none. The retry fixes it. Watch it
   on sustaining talks.
7. **The usage saving is unmeasured.** Take a clean five-hour reading over
   ~200 talks with nothing else running on the account before planning the
   full run's windows.

## Fallback framing: the prompt as the user message (2026-12-03)

This tests the "where the prompt sits" hypothesis above, on the same pilot50,
with `prompt_v5.md`, the checks, the schema and the effort unchanged.
- `talk_metadata.py agent --framing user` (script api 10). The default
  `system` is PR #48's step, unchanged.
- The workflow passes an optional `framing` from the parent's payload to each
  child and each call.
- Candidate `tmcand-meta-user`, key `tmcand-pilot50-user-1`, parent
  `cb7139c8…`, child `f37c4a59…`, started 00:13:48Z. The candidate was
  removed afterwards.
- Work folder: `/srv/projects/talk-metadata-minimal-pilot-user`.
- Numbers and scripts (the same scripts, copied):
  `/srv/projects/talk-metadata-history/minimal-pilot50-user/`.

### What Haiku receives

Captured with a logging proxy on smoke talk 3130:
`minimal-pilot50-user/smoke_request_3130_user.redacted.json`.

| Part | Contents |
|---|---|
| system[1] | `You are a Claude agent, built on Anthropic's Claude Agent SDK.` (the CLI adds it) |
| system[2] | `You fill in metadata for General Conference talks.` (`--system-prompt`) |
| user[0] | the CLI's system-reminder with the account's email address, as before |
| user[1] | v9's brief: `prompt_v5.md` verbatim, then `---`, then the talk line and the input file |
| settings | unchanged: thinking adaptive, effort high, `max_tokens` 128000, tools StructuredOutput only |

user[1] is v9's `brief` with only the talk line adapted. v9 said "Read
`<work>/inputs/<id>.json`, by that absolute path, and submit the result. It
is the only file to read; ignore any other inputs/ folder." It now reads:

````
<prompt_v5.md, trailing whitespace trimmed>

---

Your talk: talk_id 3130. Here is inputs/3130.json in full; submit the result with StructuredOutput.

```json
<the input file>
```
````

A retry appends v9's retry lines after the closing fence, as in the system
framing.

### Results (same 50, first tries paired where marked)

| | pv5 (harness) | system framing | **user framing** |
|---|---|---|---|
| Done / failed | 50 / 0 | 50 / 0 | **50 / 0** |
| First try | 49/50 | 49/50 (3130) | **49/50** (525: the same `skipped.kicker_source` slip) |
| Output per talk (thinking) | 13.3k (12.8k full run) | 7.5k (6.2k) | **8.9k (7.7k)** |
| Thinking, user − system, paired | | | **+1,487 ± 227** |
| Tokens per talk | 263k | 25.1k | **25.0k** |
| Cache writes per talk | 44.7k | 7.2k | **13.0k** |
| List price per talk | $0.0171 | $0.0053 | **$0.0071** (+$0.0018 ± 0.0002 paired) |
| Requests per call | 4 | 1 (42), 2 (9) | **1 (45), 2 (6)** |
| Largest request | 93k | 26.3k | **24.8k** (1267) |
| Agent time, median / max | 60 / 109 s | 30 / 51 s | **33 / 59 s** |
| Throughput | 7.56 talks/min | 17.0 | **14.2** (210.8 s) |
| **Stories** | **172** | 130 | **143** |
| Stories vs pv5 per talk | | −0.84 ± 0.15 | **−0.58 ± 0.14** |
| Stories, user − system, paired | | | **+0.26 ± 0.15** |
| Search terms | 613 | 574 | **581** |
| Questions | 299 | 296 | **297** |

The cost rises because the prompt now sits in the user message after the
CLI's email reminder. The CLI's cache point after the talk makes the prompt
part of each talk's 1-hour cache write (~13k instead of ~7k tokens). It is no
longer a cache read.

### §6 gates

| Gate | Result |
|---|---|
| First try | **49/50**. 525 (prayer): "skipped names an unknown field 'kicker_source'"; a2 final |
| No talk fails after its retry | **0** |
| Kicker source, story quote, topics | **pass** (all 50 final) |
| Largest request < 100k | **24,846** |
| Labels | **preview 37/0, kicker 20/0** (all attempts too) |
| Non-sermons 10/10 | **10/10**. 3650 back to `read_for_speaker`; 3725 `sermon` with `read_for_speaker: true`, as in the system framing |
| Measure 5 | **0 violations** (16 kickers on `quote`, 9 previews on `summary` discarded) |
| Batch hash before = after | **the run reported a change, and it was my mistake.** I copied the analysis scripts into the work folder's `analysis/` while the batch ran. With `analysis/` put back as it was at the start, `hash --without-outputs` gives `e8a98559…`, the batch's "before" hash, so the inputs, prompt and manifest are unchanged. The analysis now lives in the history folder |
| In-call schema bounces | 6 of 51 (system framing 9 of 51) |

### Quality against pv5 (noise floor = v3's two runs)

`compare_minimal.py` (in `minimal-pilot50-user/compare_user.out`), n = 49:

| Field | r1~r2 (noise) | pv5~v3 | system~v3 | **user~v3** | v5−user ± SE | **SE** (system's) |
|---|---|---|---|---|---|---|
| story count equal | 0.51 | 0.58 | 0.38 | **0.47** | +0.11 ± 0.06 | **2.0** (3.6) |
| story paragraphs | 0.77 | 0.81 | 0.68 | **0.75** | +0.06 ± 0.03 | **2.3** (3.7) |
| kicker source | 0.58 | 0.61 | 0.47 | 0.52 | +0.09 ± 0.08 | 1.2 (1.6) |
| kicker source near | 0.70 | 0.77 | 0.61 | 0.62 | +0.15 ± 0.07 | **2.3** (2.4) |
| kicker text similarity | 0.79 | 0.83 | 0.73 | 0.74 | +0.10 ± 0.05 | **2.0** (2.0) |
| kicker paragraphs | 0.76 | 0.79 | 0.74 | 0.71 | +0.08 ± 0.07 | 1.0 (0.7) |
| term count within 2 | 0.90 | 0.93 | 0.84 | 0.89 | +0.04 ± 0.03 | 1.3 (2.0) |
| search terms | 0.23 | 0.22 | 0.20 | 0.22 | +0.00 ± 0.01 | 0.3 (1.1) |
| topics (n 14) | 0.75 | 0.68 | 0.61 | 0.66 | +0.03 ± 0.05 | 0.6 (1.8) |
| question evidence | 0.55 | 0.59 | 0.55 | 0.55 | +0.04 ± 0.03 | 1.5 (1.7) |
| question count equal | 0.43 | 0.47 | 0.49 | 0.38 | +0.09 ± 0.07 | 1.3 (−0.3) |
| preview paragraphs | 0.56 | 0.58 | 0.56 | 0.54 | +0.04 ± 0.04 | 1.0 (0.5) |
| preview text similarity | 0.59 | 0.64 | 0.66 | 0.66 | −0.01 ± 0.02 | −0.7 (−0.9) |
| content type, labels, text_problems | | | | | within 1 SE | |

**9 of 22 fields are still beyond 1 SE, the same count as the system
framing.** Field by field:
- **Stories move about a third of the way back, but not to pv5.**
  - 143 stories, against 130 (system) and 172 (pv5).
  - Against pv5: −0.58 ± 0.14 per talk, still about 4 SE. 20 talks have
    fewer and 3 have more.
  - Story agreement with v3 (0.47) is now just under v3's own run-to-run
    agreement (0.51), but still 2 SE below pv5's.
  - The talks read before: 2675 is back to 8 (pv5 10, system 5), 288 to 5
    (pv5 5), 3162 to 4. But 5001 still drops the pool of Bethesda (3), and
    8037 (0) and 3130 (0) are as in the system framing.
- **Kicker: unchanged** from the system framing (near 2.3 SE, text 2.0 SE).
- **Search terms: count closer** (581, within 2 at 1.3 SE); overlap at noise.
- **Topics: noise**, as before. **Questions:** counts unchanged (297);
  evidence 1.5 SE, as before.

### Verdict

**User framing narrows the drift but doesn't remove it.** Thinking rises by a
quarter (6.2k → 7.7k), still 40% below the harness's 12.8k. Stories recover 13
of the 42 lost, and the kicker drift is untouched. The cost rises by a third
($0.0053 → $0.0071), still −61% against the full run's $0.0183.

Across the three set-ups, thinking and stories move together (12.8k / 172,
7.7k / 143, 6.2k / 130). That points at how much Haiku thinks, not where the
prompt sits.

### Recommendation

Don't adopt the user framing on its own: it costs more and still fails the
adopt bar (≈ 170 stories, story count equal ≥ 0.5). As instructed, no other
variant was run. William chooses:
1. **One `--effort max` A/B on the system framing** (the cheaper layout, ~$0.30
   to $0.50 list, ~3 minutes). It is the one pre-registered test left, and it
   aims straight at the thinking gap. Same adopt bar. If it fails, take (2).
2. **Finish on v9's harness.** The remaining 4,692 talks match the 1,219
   already made, at about 3.5× the cost per talk.
3. **Accept** the system framing's stricter stories at $0.0053 a talk, with
   the agent step recorded in `provenance`.

My recommendation is (1), then (2) if it fails. The kicker drift matters as
much as the stories, and neither framing fixed it.

## Effort max (2026-12-03)

This is the last pre-registered test: the **system** framing (PR #48's layout)
at `--effort max`, on the same pilot50. `prompt_v5.md`, the checks and the
schema are unchanged.
- `talk_metadata.py agent --effort high|max` (script api 11). The default is
  `high`, so PR #48's behaviour is unchanged. `claude --help` (2.1.332) lists
  low, medium, high, xhigh and max. The script accepts only high and max.
- The workflow passes an optional `effort` from the parent's payload to each
  child and each call, the same way as `framing`. If it is absent, the flag
  isn't passed.
- **Provenance:** each call's `minimal.start` log line now records `effort`.
  `validate` reads it from the session log into `provenance.effort`; before
  this it always wrote the constant `high`. All 50 records here say `max`.
  Older records keep `high`, which is what they ran at. `revalidate` keeps the
  stored value.
- Candidate `tmcand-meta-max`, key `tmcand-pilot50-max-1`. Parent `0f2736fe…`
  and child `9cf7711f…`, started 00:42:49Z. The candidate was removed
  afterwards.
- Work folder: `/srv/projects/talk-metadata-minimal-pilot-max`. Nothing was
  written there during the batch.
- Numbers and scripts:
  `/srv/projects/talk-metadata-history/minimal-pilot50-max/`.

### Proof that max was sent

One real call each at high and at max on smoke talk 3130, through the real
`agent` command, with a wrapper that sets `ANTHROPIC_BASE_URL` to a local
logging proxy. Redacted copies are
`minimal-pilot50-max/smoke_request_3130_{high,max}.redacted.json`.

The two request bodies differ only in these places:
- `output_config.effort`: "high" → **"max"**, both top-level and on the
  Environment message;
- the cwd in the Environment text (the two smoke folders);
- `metadata.user_id`'s session id.

Every other field is identical: system prompt, tools, `thinking: adaptive`,
`max_tokens` 128000 and `context_management`. Both calls had
`apiKeySource: "none"` (Pro login).

| Smoke 3130 | Thinking | Output | List $ | Time |
|---|---|---|---|---|
| high | 4,182 | 5,151 | $0.0055 | 22 s |
| max | **42,780** | 43,740 | **$0.0221** | 173 s |

### Results (same 50)

| | pv5 (harness) | system, high | user, high | **system, max** |
|---|---|---|---|---|
| Done / failed | 50 / 0 | 50 / 0 | 50 / 0 | **50 / 0** |
| First try | 49/50 | 49/50 | 49/50 | **50/50** |
| Output per talk (thinking) | 13.3k (12.8k full run) | 7.5k (6.2k) | 8.9k (7.7k) | **45.0k (43.9k)** |
| Tokens per talk | 263k | 25.1k | 25.0k | **58.6k** |
| **List price per talk** | **$0.0171** (full run $0.0183) | $0.0053 | $0.0071 | **$0.0238** |
| Paired vs pv5, cost | | −$0.0117 | | **+$0.0068 ± 0.0005** |
| Requests per call | 4 | 1 (42), 2 (9) | 1 (45), 2 (6) | **1 (50)**: no in-call bounces |
| Largest request | 93k | 26.3k | 24.8k | **24,852** (1267) |
| Agent time, median / max | 60 / 109 s | 30 / 51 s | 33 / 59 s | **171 / 296 s** |
| Throughput | 7.56 talks/min | 17.0 | 14.2 | **3.1** (977.8 s) |
| **Stories** | **172** | 130 | 143 | **162** |
| Stories vs pv5 per talk | | −0.84 ± 0.15 | −0.58 ± 0.14 | **−0.20 ± 0.09** |
| Story count equal (vs v3; noise 0.51, pv5 0.58) | 0.58 | 0.38 | 0.47 | **0.57** |
| Search terms | 613 | 574 | 581 | **617** |
| Questions | 299 | 296 | 297 | **318** (+0.38 ± 0.11) |
| Fields beyond 1 SE (of 22) | — | 9 | 9 | **7** |

Output is 96% of the cost ($0.0225 of $0.0238). That makes max **39% dearer
per talk than pv5's harness** and 30% dearer than the full run's $0.0183. It
is also 4.5× the system framing at high. At list price, the 4,692 talks left
would cost about $112, against about $86 on the harness. They would take
about 25 h at this throughput, against about 10 h.

### §6 gates

| Gate | Result |
|---|---|
| First try | **50/50** (3130's `skipped.kicker_source` slip didn't recur) |
| No talk fails after its retry | **0** |
| Kicker source, story quote, topics | **pass** (all 50 final) |
| Largest request < 100k | **24,852** |
| Labels | **preview 37/0, kicker 20/0** (all attempts too); 3162 `opening_lines`, as before |
| Non-sermons 10/10 | **10/10**. 3650 `read_for_speaker`. 3725 `sermon` with `read_for_speaker: true`. 525, 3130 and 8293 have a null kicker with a reason. 8037's kicker was discarded (`quote`) |
| Measure 5 | **0 violations** (16 kickers on `quote`, 9 previews on `summary` discarded) |
| Batch hash before = after | **same** (`18c911cf…`, 53 files) |
| Tools | StructuredOutput ×50; `unexpected` none |

### Quality against pv5 (noise floor = v3's two runs)

From `compare_minimal.py` (`minimal-pilot50-max/compare_max.out`), n = 49.

| Field | r1~r2 (noise) | pv5~v3 | sys-high | user-high | **sys-max** | v5−max ± SE | **SE** |
|---|---|---|---|---|---|---|---|
| story count equal | 0.51 | 0.58 | 0.38 | 0.47 | **0.57** | +0.01 ± 0.05 | 0.2 |
| story paragraphs | 0.77 | 0.81 | 0.68 | 0.75 | **0.78** | +0.04 ± 0.02 | **1.6** |
| kicker source | 0.58 | 0.61 | 0.47 | 0.52 | **0.47** | +0.14 ± 0.08 | **1.8** |
| kicker source near | 0.70 | 0.77 | 0.61 | 0.62 | **0.59** | +0.18 ± 0.08 | **2.2** |
| kicker text similarity | 0.79 | 0.83 | 0.73 | 0.74 | **0.73** | +0.11 ± 0.06 | **1.8** |
| kicker paragraphs | 0.76 | 0.79 | 0.74 | 0.71 | 0.68 | +0.11 ± 0.08 | **1.3** |
| preview paragraphs | 0.56 | 0.58 | 0.56 | 0.54 | 0.51 | +0.07 ± 0.05 | **1.5** |
| preview text similarity | 0.59 | 0.64 | 0.66 | 0.66 | 0.64 | +0.00 ± 0.02 | 0.2 |
| topics (n 14) | 0.75 | 0.68 | 0.61 | 0.66 | 0.62 | +0.06 ± 0.05 | **1.2** |
| term count within 2 | 0.90 | 0.93 | 0.84 | 0.89 | 0.95 | −0.02 ± 0.03 | −0.6 |
| search terms | 0.23 | 0.22 | 0.20 | 0.22 | 0.21 | +0.01 ± 0.01 | 0.4 |
| question evidence | 0.55 | 0.59 | 0.55 | 0.55 | 0.59 | −0.01 ± 0.03 | −0.2 |
| question count equal | 0.43 | 0.47 | 0.49 | 0.38 | 0.48 | −0.01 ± 0.08 | −0.1 |
| content type, labels, text_problems | | | | | | within 1 SE | |

- **Stories: back within noise of pv5.** Story count equal is 0.57: above
  v3's run-to-run 0.51 and within 0.2 SE of pv5. The count is 162 against
  172, −0.20 ± 0.09 per talk (about 2 SE on the raw count). That is inside the
  range of earlier runs (v2 166, v3 187 / 183). Per talk: 29 equal, 15 fewer
  and 6 more. Story paragraphs are at 1.6 SE.
- **Search terms and questions: fully back.** Terms are at noise. Questions
  are slightly more (318), but question agreement is at noise.
- **Kicker: still off, the same as at high.** Source near is at 2.2 SE and
  source / text at 1.8 SE. These are the system framing's own numbers, so more
  thinking does not move the kicker choice. 1267, 1208, 2301 and 4725 still
  take a different paragraph. 1267 is `sermon` again (pv5 `report`).
- **7 of 22 fields are beyond 1 SE** (about 3.5 are expected by chance). Six
  of the seven are kicker, preview-paragraph or topics fields, not stories.

### The stories lost at high

| Talk | pv5 | sys-high | user-high | **sys-max** | Read |
|---|---|---|---|---|---|
| 5001 | 5 | 3 | 3 | **4** | **Bethesda (P1) still dropped**, so the title story is lost in all three minimal runs. The man born blind (P8) is back |
| 8037 | 3 | 0 | 0 | **2** | both temple celebrations are back; the broadcasts (P2) are still dropped |
| 3130 | 1 | 0 | 0 | **0** | still 0; borderline, as before. v3 r2 also has 0 |
| 2675 | 10 | 5 | 8 | **10** | **all 10 back, the same paragraphs as pv5** (P10's Filipino member, P12's 1,200 youths) |
| 288 | 5 | 2 | 5 | **5** | **all 5, the same paragraphs as pv5** (sego roots P6, West High P14, Aunt Sally P65) |

### Usage (meter)

| Reading (account-wide) | Five-hour | Seven-day |
|---|---|---|
| 00:36:37Z, before the smoke | 0.34 | 0.75 |
| 00:42:12Z, just before the pilot | 0.38 | 0.76 |
| 00:59:07Z, the pilot's last call | 0.51 | 0.77 |

- **The delta is 0.13 five-hour for 50 talks (0.26% per talk) and 0.01
  seven-day. It is an upper bound, and it is confounded.** During the pilot
  this coordinator session (Opus) was mostly waiting. The parent thread's log
  shows no readings in the window. Even so, other sessions share the account,
  and 0.34 → 0.38 moved before the pilot (which includes the two smoke calls).
- Even read generously, it is **about 3.5× PILOT_V5's clean 0.075% per talk on
  the harness.** That fits the list price: output tokens dominate. At that
  rate, the 4,692 talks left would need about 12 five-hour windows.

### Verdict

**Effort max meets the story half of the adopt bar but fails the cost half,
and it doesn't fix the kicker.**
- Stories: 162 against 172, story count equal 0.57 ≥ 0.5. **Pass.**
- Cost "well under the harness": $0.0238 against $0.0171–0.0183 list, with
  the meter about 3.5× pv5 per talk, agents 2.9× slower and throughput 2.4×
  lower than the harness. **Fail.**
- The kicker drift (1.8–2.2 SE) is the same as at high in both framings.
  It is not a thinking effect.

Across the four set-ups, stories track thinking (6.2k / 130, 7.7k / 143,
12.8k / 172, 43.9k / 162). Max overshoots the harness's thinking by 3.4× to
recover stories the harness got at 12.8k.

### Recommendation

**Don't adopt system-max. Finish the remaining 4,692 talks on v9's harness.**
It is the only set-up that matches the 1,219 answers already made on both
stories and kicker, and it is cheaper than max per talk.

If William prefers cost to consistency, the alternative is to **accept
system-high**: $0.0053 a talk, stricter stories (130 against 172) and the
same kicker drift, with `provenance.effort` and the `minimal-` thread prefix
marking those answers.

`xhigh` sits between high and max. It wasn't tried, because only one run was
approved. It could land near pv5's thinking at below-harness cost, but it
would not fix the kicker drift either.
