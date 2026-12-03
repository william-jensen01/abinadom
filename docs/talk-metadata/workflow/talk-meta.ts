// talk-meta: talk metadata generation (lds-sci-mcp docs/talk-metadata/GENERATION_SPEC.md §7).
//   Parent `talk-meta` (concurrency 1) picks the pending talks and invokes one `talk-batch` child per 100.
//   Each child runs one Haiku agent per talk in the work folder, POOL at a time as a rolling pool (a new talk
//   starts as soon as any talk ends; v8), writes raw/<id>.json from the typed result, and runs
//   `talk_metadata.py validate` on that talk. Files in the work folder are the truth.
//   v9 (the full run's version; prompt_version stays 5): an interrupted save keeps its retry; usage waits sleep
//   until the blocked window resets (`usage-reset`), probe with one talk, and stop only after 9 days blocked; only
//   talk-specific agent failures count against a talk, once per run and attempt; a final pass runs whatever the
//   batches left pending. A probe (one talk after a usage wait) is never counted against its talk, and only a probe
//   that produced an answer lets the pool go; any outright failure is still blocked (v9 review fix 1).
//   GENERATION_SPEC.md §7 and §8 step 11.
//   v10 (the minimal agent step; prompt_version stays 5): each talk is one `claude -p` call on the Pro login, run by
//   `talk_metadata.py agent` inside the journaled step `talk-<id>-a<attempt>` (no T3 agent session): prompt_v5.md is
//   the whole system prompt, the talk's input file is the user message, the only tool is claude's StructuredOutput
//   with the talk's §5 schema. The script words its failures like T3's agent reasons, so the v9 classification
//   (usage, talk-specific, outage), the streak, the probe and the waits are unchanged; usage-reset reads the calls'
//   rate-limit events from the work folder's sessions/ logs. GENERATION_SPEC.md §7 "Each agent call" and §8 step 12.
//   start (full run):  t3 workflow start talk-meta --input '{}' --key run-pv5
//   start (some ids):  t3 workflow start talk-meta --input '{"ids":[1158,2459,8844]}' --key pilot-pv5-1
//   topics control:    t3 workflow start talk-meta --input '{"work":"/srv/projects/talk-metadata-control","ids":[…]}' --key …
//     (§6: its own work folder, so its answers never reach the real final/ the loader copies; only the two
//     folders in WORKS are accepted)
//   Progress: talk_metadata.py report (not `t3 workflow show --json` in a loop).
//   Plumbing tests, no agents and no usage: `talk-meta-test` / `talk-batch-test` below run the same bodies
//   with a fake agent in a throwaway work folder made by `talk_metadata.py testwork` (SMOKE_TEST.md).
// PYTHON and SCRIPT point at the stable worktree /srv/projects/lds-sci-mcp-talk-metadata (branch
// talk-metadata/build) and the main checkout's venv. They stay there for the pilot and the full run;
// pull that worktree to update the script. The script must report api >= SCRIPT_API (`version`).
import { execFile } from "node:child_process";
import { promises as fs } from "node:fs";
import * as path from "node:path";
import { createHash } from "node:crypto";

const { workflow, step, agent, invoke, sleep, ask, title } = T3;

const WORK = "/srv/projects/talk-metadata-work";
const CONTROL_WORK = "/srv/projects/talk-metadata-control"; // §6 topics control: inputs with the official topics hidden
// v10 pilot: the minimal agent's 50-talk pilot, in a folder of its own so the real final/ is never touched.
const MINIMAL_PILOT_WORK = "/srv/projects/talk-metadata-minimal-pilot";
const WORKS = [WORK, CONTROL_WORK, MINIMAL_PILOT_WORK]; // the folders talk-meta / talk-batch accept as `work`
const PYTHON = "/home/wbjen/.local/share/virtualenvs/lds-sci-mcp-xl04c7JH/bin/python";
const SCRIPT = "/srv/projects/lds-sci-mcp-talk-metadata/scripts/talk_metadata.py";
const SCI_DB_DIR = "/srv/projects/lds-sci-mcp/db"; // only `prepare`/`labels`/`sample` open the dbs; none run here
const SCRIPT_API = 11; // talk_metadata.py `version` api: claim's jobs carry `generate` (5); `hash --without-outputs` (6);
// validate's `already` verdicts carry the stored record's `run_id`, `attempt` and `thread_id` (7); `usage-reset`,
// release with several --run and with --attempt, `version` reporting surname_words (8); `agent`, the minimal agent
// step, and usage-reset/report reading the work folder's sessions/ (9); `agent --framing` (10); `agent --effort` (11)
const PV = 5; // prompt_version, matches talk_metadata.py
const BATCH = 100;
// Agents at once, as a rolling pool (v8; v7 ran fixed groups of 5, each waiting for its slowest agent). Every
// agent that ends wakes the child, and a wake costs ~3–3.6 s (pv4 pilot); with ~57 s agents a pool of 10 wakes
// about every 6 s, so the child is replaying roughly half the time. Much past 10 the wakes would queue. Total
// usage per talk doesn't depend on it; at 10 a five-hour window fills in ~2–2.5 h, and the usage wait takes over.
const POOL = 10;
const FAIL_STREAK = 3; // outright agent failures in a row (no success between) read as usage running out
// v9 usage waits (review B3): the parent sleeps until the blocked window resets (`usage-reset` reads resetsAt from
// T3's provider logs) plus USAGE_MARGIN, or USAGE_WAIT when no reset time is known (an overloaded API, an outage).
// After a wait one talk goes first (a probe) before the pool of 10. The run stops only when usage has been blocked
// for MAX_BLOCKED_MS with no batch getting through: longer than a seven-day window's block.
const USAGE_WAIT = "30 minutes";
const USAGE_MARGIN_S = 120;
// One sleep is at most this long, then a probe checks again: a seven-day block can report a reset days away, and a
// window reset early by hand (William holds a weekly reset) is noticed within it. A blocked probe costs one agent.
const USAGE_WAIT_MAX_S = 6 * 3600;
const MAX_BLOCKED_MS = 9 * 24 * 3600_000;
// A timeout counts against the talk only when the agent's wall time was about the timeout (15 minutes plus the
// engine's ~15 s check): a far longer one means the machine slept or the server was down (review B4).
const TIMEOUT_WALL_MAX_S = 20 * 60;
// v10: the agent step's own limit on `talk_metadata.py agent`, which stops its claude call at 15 minutes (the v9 agent
// timeout) and then answers; this only catches the script itself hanging.
const AGENT_STEP_TIMEOUT_MS = 18 * 60_000;

// What a failed agent carries as `reason`. v10: `talk_metadata.py agent` words its failures the same way (classify_call),
// so these rules read the minimal step's reasons unchanged. From T3 0.1.14 (agent.try, v9): "the agent's turn was cut short: <detail>",
// "the agent's turn was stopped: <detail>", "the agent could not be started: <detail>", or "the agent did not
// return a result…". On a usage limit the Claude provider's detail is "Claude API rate limit reached. Try again
// later.", "API Error: Request rejected (429) …", or Claude Code's own "…hit your limit…" line; an overloaded
// API (529) is waited out the same way. A timeout reads "it was not done after 15m".
const USAGE_RE = /rate.?limit|usage.?limit|hit your (?:\w+ )?limit|limit reached|\b429\b|\b529\b|overloaded|resets? (?:at|in)\b/i;
const looksLikeUsage = (reason: string | null | undefined) => USAGE_RE.test(reason ?? "");
// v9 (review B4): only a failure about the talk itself counts against it (2 park it for the run). From T3 0.1.14:
// the 15-minute timeout ("it was not done after 15m"), no result ("the agent did not return a result: its turn
// ended with none accepted"), a result that never fit the schema ("the agent's result did not fit: …"), and the
// talk overflowing the context window ("…exceeds the model's context window…", "The prompt is too long…").
// Everything else (API connection errors, "Claude gave up after repeated API errors.", an expired login, "could not
// be started", a usage limit) is about the service or the machine: released, never counted. FAIL_STREAK still reads
// a run of any outright failures as usage_blocked, so an outage is waited out like usage.
const TIMEOUT_RE = /it was not done after/i;
const TALK_FAILURE_RE = /it was not done after|did not return a result|result did not fit|context window|prompt is too long/i;
const talkSpecific = (reason: string | null | undefined) => !looksLikeUsage(reason) && TALK_FAILURE_RE.test(reason ?? "");

// v10: the model and effort are `talk_metadata.py`'s MODEL and EFFORT (claude-haiku-5-5, high), passed to `claude -p`;
// a run's optional `effort` (script api 11) overrides the effort.

// ---------------------------------------------------------------------------------------------------------
// §5 output schema (validate in talk_metadata.py checks the same shape plus every §4 check)
// ---------------------------------------------------------------------------------------------------------

// prompt_version 4 (William, 2026-12-02: one fixed shape, code decides what to keep). Every talk returns the
// preview and kicker groups, so they're required here: T3's submit tool checks the result against this schema
// as a closed JSON Schema (missing keys and keys not listed are both rejected) and has the agent fix it in the
// same session. v1–v3 had them optional, and four v3 answers that dropped a label-driven preview got through
// to fail validate. `title` and `topics` are listed only for the talks whose input `generate` asks for them,
// so an unasked `"title": null` (3130 v3 run 1, 2009 v3 run 2) is bounced too. validate keeps or discards.
const STORY = Schema.Struct({
  label: Schema.String,
  kind: Schema.Literals(["personal", "family", "historical", "scriptural", "analogy", "other"]),
  paragraph: Schema.Number,
  quote: Schema.String,
});
const talkResultFor = (withTopics: boolean, withTitle: boolean) =>
  Schema.Struct({
    talk_id: Schema.Number,
    official_preview_kind: Schema.Literals(["summary", "pull_quote", "opening_lines", "editorial_note", "missing"]),
    official_kicker_kind: Schema.Literals(["quote", "editorial_note", "missing"]),
    content_type: Schema.Literals(["sermon", "sustaining", "report", "read_for_speaker", "brief_remarks", "prayer", "other"]),
    content_type_reason: Schema.optional(Schema.NullOr(Schema.String)),
    read_for_speaker: Schema.Boolean,
    text_problems: Schema.Array(Schema.Literals(["garbled", "truncated", "multiple_speakers", "mostly_quotation"])),
    kicker: Schema.NullOr(Schema.String),
    kicker_source: Schema.NullOr(Schema.String),
    kicker_paragraphs: Schema.Array(Schema.Number),
    ...(withTopics ? { topics: Schema.Array(Schema.String) } : {}),
    ...(withTitle ? { title: Schema.NullOr(Schema.String) } : {}),
    preview: Schema.NullOr(Schema.String),
    preview_paragraphs: Schema.Array(Schema.Number),
    likely_questions: Schema.Array(Schema.Struct({ q: Schema.String, evidence: Schema.Number })),
    stories: Schema.Array(STORY),
    search_terms: Schema.Array(Schema.String),
    skipped: Schema.Record(Schema.String, Schema.String),
  });
const TALK_RESULTS = {
  plain: talkResultFor(false, false),
  topics: talkResultFor(true, false),
  title: talkResultFor(false, true),
  topicsTitle: talkResultFor(true, true),
};
// The schema for one talk, from its input's `generate` (claim passes it on each job).
const talkResult = (generate: readonly string[]) => {
  const topics = generate.includes("topics");
  const title = generate.includes("title");
  return topics && title ? TALK_RESULTS.topicsTitle : topics ? TALK_RESULTS.topics : title ? TALK_RESULTS.title : TALK_RESULTS.plain;
};

// ---------------------------------------------------------------------------------------------------------
// Helpers (kept in this file: a helper in lib/ needs a server restart)
// ---------------------------------------------------------------------------------------------------------

const execJson = (file: string, args: string[], timeout: number = 5 * 60_000) =>
  Effect.tryPromise({
    try: () =>
      new Promise<any>((resolve, reject) =>
        execFile(
          file,
          args,
          { maxBuffer: 64 << 20, timeout, env: { ...process.env, SCI_DB_DIR } },
          (err, stdout, stderr) => {
            if (err) return reject(new Error(`${path.basename(file)} ${args[3] ?? ""} failed: ${err.message}\n${stderr}`));
            try {
              resolve(JSON.parse(stdout));
            } catch (e) {
              reject(new Error(`not JSON from ${path.basename(file)}: ${stdout.slice(0, 500)}`));
            }
          },
        ),
      ),
    catch: (e) => (e instanceof Error ? e : new Error(String(e))),
  });

// talk_metadata.py against one work folder: [SCRIPT, --work, WORK, command, ...]
const tmIn = (script: string, work: string) => (...args: string[]) => execJson(PYTHON, [script, "--work", work, ...args]);
// The same, for the agent step's one long command (v10).
const tmLongIn = (script: string, work: string) => (...args: string[]) =>
  execJson(PYTHON, [script, "--work", work, ...args], AGENT_STEP_TIMEOUT_MS);

let tmpSeq = 0; // overlapping talks can write in the same millisecond (v8)
const writeAtomic = async (file: string, data: string) => {
  await fs.mkdir(path.dirname(file), { recursive: true });
  const tmp = `${path.dirname(file)}/.${path.basename(file)}.${process.pid}.${Date.now()}.${tmpSeq++}.tmp`;
  await fs.writeFile(tmp, data, "utf8");
  await fs.rename(tmp, file);
};

// v10: no T3 thread. The model that actually ran is read from the call's own stream (`model_actual`), and the user
// message (the input file, and on a retry the errors and the previous answer, worded as v9's brief) is built by
// `talk_metadata.py agent` (agent_message), so a pytest checks it.

const Setup = Schema.Struct({ prompt: Schema.String, prompt_sha256: Schema.String, started_at: Schema.String });
const Job = Schema.Struct({
  id: Schema.Number,
  attempt: Schema.Number,
  errors: Schema.Array(Schema.String),
  previous: Schema.optional(Schema.Unknown), // a retry's previous answer (failed/<id>.json raw)
  generate: Schema.Array(Schema.String), // the input's `generate`: picks the talk's `returns` schema (SCRIPT_API 5)
});
type JobT = { id: number; attempt: number; errors: readonly string[]; previous?: unknown; generate: readonly string[] };
const Verdict = Schema.Struct({
  talk_id: Schema.Number,
  status: Schema.String,
  errors: Schema.Array(Schema.String),
  attempt: Schema.optional(Schema.Number),
  retry: Schema.optional(Schema.Boolean),
  already: Schema.optional(Schema.Boolean),
  run_id: Schema.optional(Schema.NullOr(Schema.String)), // SCRIPT_API 7, on `already`: the run that wrote the stored record
  thread_id: Schema.optional(Schema.NullOr(Schema.String)), // SCRIPT_API 7, on `already`: its agent thread (null for the fake)
});
// validated: answers a failed save left in raw/, which claim validates before claiming (counted like a save's).
// stopped: the pool had stopped (usage, a failed save, the quality stop) when this talk's turn came, so it
// wasn't claimed (v8). The decision is in the journaled step, so a replay makes the same one.
const Claim = Schema.Struct({
  jobs: Schema.Array(Job),
  skipped: Schema.Record(Schema.String, Schema.String),
  validated: Schema.Array(Verdict),
  at: Schema.String,
  stopped: Schema.optional(Schema.String),
});
const Hash = Schema.Struct({ sha256: Schema.String, files: Schema.Number });
const Validated = Schema.Array(Verdict);
const RawWritten = Schema.Struct({ ended_at: Schema.String, model_actual: Schema.NullOr(Schema.String) });

const TalkLog = Schema.Struct({
  id: Schema.Number,
  attempt: Schema.Number,
  agent: Schema.String, // done | failed
  reason: Schema.NullOr(Schema.String),
  thread: Schema.NullOr(Schema.String),
  model_actual: Schema.NullOr(Schema.String),
  started_at: Schema.String,
  ended_at: Schema.NullOr(Schema.String),
  status: Schema.NullOr(Schema.String), // validate's verdict
  counted: Schema.optional(Schema.Boolean), // v9: an outright failure counted against the talk (talk-specific)
});
// v8: one hash over the work folder without the folders the workflow writes, before and after the whole batch
// (`group` is "batch"); v7 hashed around each group of 5, which can't work with overlapping agents.
const HashLog = Schema.Struct({ group: Schema.String, before: Schema.String, after: Schema.String, same: Schema.Boolean });
const StopKind = Schema.Literals(["usage_blocked", "save_failed", "quality_stop"]);
// The pool's decision after one attempt (journaled, so a replay makes the same one), and the run log write.
const After = Schema.Struct({ stop: Schema.NullOr(StopKind), streak: Schema.Number, log_error: Schema.NullOr(Schema.String) });

const BatchResult = Schema.Struct({
  run_id: Schema.String, // v9: the child's run id, whose claims the parent's final pass drops
  outcome: Schema.Literals(["done", "usage_blocked", "quality_stop", "save_failed"]),
  done: Schema.Number,
  failed: Schema.Number,
  reasons: Schema.Array(Schema.String),
  skipped: Schema.Record(Schema.String, Schema.String), // claim: talks another run holds, or already done
  talks: Schema.Array(TalkLog),
  hashes: Schema.Array(HashLog),
});

// Fake agent for the plumbing tests (talk-batch-test only). It answers with fake/<id>.json from the test work
// folder (a recorded answer that passes every check), or fails the way a real agent would.
const Fake = Schema.Struct({
  agent_fail_below_batch_attempt: Schema.optional(Schema.Number), // every agent fails (usage) while batch attempt < N
  agent_fail_ids: Schema.optional(Schema.Array(Schema.Number)), // these agents fail outright (a timeout), every time
  // v9 review: every agent fails with a timeout (a hanging outage) while batch attempt < N.
  timeout_below_batch_attempt: Schema.optional(Schema.Number),
  bad_ids: Schema.optional(Schema.Array(Schema.Number)), // these answers fail our checks (search_terms ["faith"])
  bad_attempts: Schema.optional(Schema.Number), // ...on talk attempts up to N (default 2: both tries)
  retry_fail_ids: Schema.optional(Schema.Array(Schema.Number)), // these agents fail outright on talk attempt 2…
  retry_fail_reason: Schema.optional(Schema.Literals(["usage", "timeout", "outage"])), // …with this reason (default timeout)…
  retry_fail_below_batch_attempt: Schema.optional(Schema.Number), // …while batch attempt < N (default always)
  answers: Schema.optional(Schema.Record(Schema.String, Schema.Unknown)), // id -> this answer instead of fake/<id>.json
  delays: Schema.optional(Schema.Record(Schema.String, Schema.String)), // id -> a durable sleep ("20 seconds") before it answers (v8: overlapping agents)
  // v9: these talks' save steps run validate twice and keep the second result, as the engine does when it runs
  // an interrupted step again after its command finished (PILOT_V5, 1386: the retry was lost).
  save_twice_ids: Schema.optional(Schema.Array(Schema.Number)),
  // v9 review: these agents fail with an outage reason (API connection error), while batch attempt < N (default
  // always); never counted against the talk.
  outage_ids: Schema.optional(Schema.Array(Schema.Number)),
  outage_below_batch_attempt: Schema.optional(Schema.Number),
  // These talks' release steps run release twice, as the engine does when it runs an interrupted step again: the
  // failure is counted once.
  release_twice_ids: Schema.optional(Schema.Array(Schema.Number)),
  // These talks' first claim step writes its claim and then fails, once (a marker in runs/): the talk is left
  // pending under a claim, for the parent's final pass.
  claim_fail_ids: Schema.optional(Schema.Array(Schema.Number)),
  timeout_wall_max_s: Schema.optional(Schema.Number), // TIMEOUT_WALL_MAX_S for the test (0: every timeout "slept")
});
// The fake's failures read like the real ones (see USAGE_RE).
const FAKE_USAGE = "the agent's turn was cut short: Claude API rate limit reached. Try again later. (fake agent)";
const FAKE_TIMEOUT = "the agent's turn was stopped: it was not done after 15m (fake agent)";
const FAKE_OUTAGE = "the agent's turn was cut short: API Error: Connection error. (fake agent)";

// framing: where the agent step puts the prompt (`talk_metadata.py agent --framing`): "system" (the default) makes
// prompt_v5.md the system prompt; "user" sends v9's brief (the prompt, then the talk) as the user message
// (PILOT_MINIMAL.md "Fallback framing"). Absent means system, and the flag isn't passed.
const Framing = Schema.Literals(["system", "user"]);
// effort: the agent step's thinking effort (`talk_metadata.py agent --effort`): absent means the script's EFFORT
// (high), and the flag isn't passed; "max" is PILOT_MINIMAL.md "Effort max". validate records the call's own level.
const Effort = Schema.Literals(["high", "max"]);

// probe: the parent's one-talk check after a usage wait. Its agent's failure is never counted against the talk
// (release only), and any outright failure stops it as usage_blocked (v9 review fix 1).
const BatchPayload = Schema.Struct({
  ids: Schema.Array(Schema.Number),
  attempt: Schema.Number,
  work: Schema.optional(Schema.String),
  probe: Schema.optional(Schema.Boolean),
  framing: Schema.optional(Framing),
  effort: Schema.optional(Effort),
});
const TestBatchPayload = Schema.Struct({
  ids: Schema.Array(Schema.Number),
  attempt: Schema.Number,
  work: Schema.String,
  script: Schema.String,
  fake: Fake,
  pool: Schema.optional(Schema.Number), // test only: a smaller pool, so a few talks show it rolling
  probe: Schema.optional(Schema.Boolean),
  // v10: run the real agent step (`talk_metadata.py agent`) with this executable instead of claude: the fake
  // (tests/fixtures/fake_claude.py) answers in claude's stream-json shapes, per <work>/fake_claude.json. Without it
  // the in-workflow fake below stands in for the whole step, as in v9.
  claude: Schema.optional(Schema.String),
  agent_timeout_s: Schema.optional(Schema.Number), // test only: the agent step's timeout (15 minutes otherwise)
  framing: Schema.optional(Framing),
  effort: Schema.optional(Effort),
});

// ---------------------------------------------------------------------------------------------------------
// Child: one batch of talk ids
// ---------------------------------------------------------------------------------------------------------

const batchBody = (test: boolean) =>
  Effect.fn(function* (payload: any, run: { id: string }) {
    const work: string = test ? payload.work : (payload.work ?? WORK);
    if (test && WORKS.includes(path.resolve(work))) {
      return { run_id: run.id, outcome: "done" as const, done: 0, failed: 0, reasons: [`talk-batch-test refuses the real work folder ${work}`], skipped: {}, talks: [], hashes: [] };
    }
    if (!test && !WORKS.includes(path.resolve(work))) {
      return { run_id: run.id, outcome: "done" as const, done: 0, failed: 0, reasons: [`talk-batch only runs in ${WORKS.join(" or ")}, not ${work}`], skipped: {}, talks: [], hashes: [] };
    }
    const tm = tmIn(test ? (payload.script ?? SCRIPT) : SCRIPT, work);
    const tmLong = tmLongIn(test ? (payload.script ?? SCRIPT) : SCRIPT, work);
    const probe = payload.probe === true;
    yield* title(
      `${probe ? "probe " : ""}${test ? "talk-batch-test" : "talk-batch"}${path.resolve(work) === CONTROL_WORK ? " (topics control)" : ""} ${payload.ids[0] ?? ""}… (${payload.ids.length} talks, attempt ${payload.attempt})`,
    );

    const setup = yield* step(
      "setup",
      { returns: Setup },
      Effect.gen(function* () {
        const manifest = yield* Effect.tryPromise(() => fs.readFile(`${work}/manifest.json`, "utf8")).pipe(Effect.map(JSON.parse));
        const prompt = yield* Effect.tryPromise(() => fs.readFile(`${work}/${manifest.prompt_file}`, "utf8"));
        const sha = createHash("sha256").update(Buffer.from(prompt, "utf8")).digest("hex");
        if (sha !== manifest.prompt_sha256) return yield* Effect.fail(new Error(`prompt hash ${sha} != manifest ${manifest.prompt_sha256}`));
        if (manifest.prompt_version !== PV) return yield* Effect.fail(new Error(`manifest prompt_version ${manifest.prompt_version} != ${PV}`));
        return { prompt, prompt_sha256: sha, started_at: new Date().toISOString() };
      }),
    );

    const talks: Array<typeof TalkLog.Type> = [];
    const hashes: Array<typeof HashLog.Type> = [];
    const reasons: string[] = [];
    const skipped: Record<string, string> = {};
    const pool: number = test ? (payload.pool ?? POOL) : POOL;
    let done = 0;
    let failed = 0;
    let validatedCount = 0;
    // The pool's stop: set from the journaled `after-` steps (never from anything else), read live only inside
    // the claim steps, whose results are journaled. A talk whose turn comes after a stop isn't claimed; agents
    // already running finish, and their answers are saved.
    let stop: string | null = null;
    const stops = new Set<string>();
    let streak = 0; // outright agent failures in a row, live

    // The whole batch's hash check (§7 unknown 5, v8): the work folder without raw/, final/, failed/, claims/,
    // runs/ and agent_failures/ (v10: and sessions/, the calls' own logs), before the first agent and after the last.
    // Each session's tool calls are the per-talk check: `report`'s `tools` (v10: StructuredOutput only; v9's
    // sessions: one Read of its own input, ToolSearch, the submit tool).
    const before = yield* step.try("hash-before", { returns: Hash }, tm("hash", "--without-outputs"));

    // The agent for one talk (v10): one `claude -p` call, run by `talk_metadata.py agent` inside this journaled step.
    // The script prints the structured output, or a failure worded like T3's agent reasons (classify_call), which
    // becomes the step's failure reason, so everything after reads it as v9 read agent.try's. The value is checked
    // here against the talk's `returns` schema, closed, as T3's submit tool checked it (claude's --json-schema already
    // held the call to the same shape). A replay returns the journaled value; a step cut off mid-call (a server
    // restart) runs again, with a new call. The test workflow runs the same step with a fake claude (`claude`), or
    // the in-workflow fake below.
    const framing: string | undefined = payload.framing;
    const effort: string | undefined = payload.effort;
    const minimalAgent = (job: JobT, returns: any, claude?: string, timeoutS?: number) =>
      step.try(
        `talk-${job.id}-a${job.attempt}`,
        { returns: Schema.Struct({ session: Schema.String, model_actual: Schema.NullOr(Schema.String), value: returns }) },
        Effect.gen(function* () {
          const r: any = yield* tmLong(
            "agent", "--run", run.id, "--attempt", String(job.attempt),
            "--job", JSON.stringify({ errors: job.errors, previous: job.previous ?? null }),
            ...(claude ? ["--claude", claude] : []),
            ...(timeoutS ? ["--timeout", String(timeoutS)] : []),
            ...(framing ? ["--framing", framing] : []),
            ...(effort ? ["--effort", effort] : []),
            String(job.id),
          );
          if (r.outcome !== "done") return yield* Effect.fail(new Error(`${r.reason} [session ${r.session}]`));
          const value = yield* Schema.decodeUnknownEffect(returns)(r.value, { onExcessProperty: "error", errors: "all" }).pipe(
            Effect.mapError((e) => new Error(`the agent's result did not fit: ${String(e)} [session ${r.session}]`)),
          );
          return { session: String(r.session), model_actual: r.model_actual ?? null, value };
        }),
      ).pipe(
        Effect.map((s: any) =>
          s.outcome === "done"
            ? { outcome: "done" as const, value: s.value.value, thread: { threadId: s.value.session }, model_actual: s.value.model_actual }
            : { outcome: "failed" as const, reason: s.reason, thread: null },
        ),
      );

    // The agent for one talk: the minimal step, or in the test workflow the fake. Both give agent.try's shape
    // (plus model_actual).
    const runAgent = (job: JobT) => {
      const { id, attempt } = job;
      const returns = talkResult(job.generate);
      if (!test) return minimalAgent(job, returns);
      if (payload.claude) return minimalAgent(job, returns, payload.claude, payload.agent_timeout_s);
      const fake = payload.fake;
      const delay = (fake.delays ?? {})[String(id)];
      return Effect.gen(function* () {
        // A durable sleep stands in for a real agent's time: the run waits on it as on an agent, other talks
        // go on, and the end wakes the run.
        if (delay) yield* sleep(`fake-${id}-a${attempt}`, delay);
        return yield* step.try(
          `talk-${id}-a${attempt}`,
          { returns },
          Effect.gen(function* () {
            if (fake.agent_fail_below_batch_attempt && payload.attempt < fake.agent_fail_below_batch_attempt) {
              return yield* Effect.fail(new Error(FAKE_USAGE));
            }
            if ((fake.agent_fail_ids ?? []).includes(id)) return yield* Effect.fail(new Error(FAKE_TIMEOUT));
            if (fake.timeout_below_batch_attempt && payload.attempt < fake.timeout_below_batch_attempt) {
              return yield* Effect.fail(new Error(FAKE_TIMEOUT));
            }
            if ((fake.outage_ids ?? []).includes(id) && payload.attempt < (fake.outage_below_batch_attempt ?? Infinity)) {
              return yield* Effect.fail(new Error(FAKE_OUTAGE));
            }
            if (
              attempt >= 2 &&
              (fake.retry_fail_ids ?? []).includes(id) &&
              payload.attempt < (fake.retry_fail_below_batch_attempt ?? Infinity)
            ) {
              const why = fake.retry_fail_reason === "usage" ? FAKE_USAGE : fake.retry_fail_reason === "outage" ? FAKE_OUTAGE : FAKE_TIMEOUT;
              return yield* Effect.fail(new Error(why));
            }
            const given = (fake.answers ?? {})[String(id)];
            const good = given !== undefined
              ? (given as any)
              : yield* Effect.tryPromise(() => fs.readFile(`${work}/fake/${id}.json`, "utf8")).pipe(Effect.map(JSON.parse));
            const answer = (fake.bad_ids ?? []).includes(id) && attempt <= (fake.bad_attempts ?? 2) ? { ...good, search_terms: ["faith"] } : good;
            // As T3's submit tool checks a real agent's result: against the talk's schema, closed (a key it doesn't
            // list is an error, not dropped). A real agent gets up to 2 corrections; the fake fails at once.
            return yield* Schema.decodeUnknownEffect(returns)(answer, { onExcessProperty: "error", errors: "all" }).pipe(
              Effect.mapError((e) => new Error(`the agent's result did not fit: ${String(e)} (fake agent)`)),
            );
          }),
        );
      }).pipe(
        Effect.map((r: any) =>
          r.outcome === "done" ? { outcome: "done" as const, value: r.value, thread: null } : { outcome: "failed" as const, reason: r.reason, thread: null },
        ),
      );
    };

    // One agent for one talk, then its raw file. A failed agent writes nothing: the talk stays pending.
    const oneTalk = (job: JobT, startedAt: string) =>
      Effect.gen(function* () {
        const { id, attempt } = job;
        const r: any = yield* runAgent(job);
        const thread: string | null = r.thread?.threadId ?? null;
        let written: { ended_at: string; model_actual: string | null } | null = null;
        if (r.outcome === "done") {
          const w = yield* step.try(
            `raw-${id}-a${attempt}`,
            { returns: RawWritten },
            Effect.gen(function* () {
              const ended_at = new Date().toISOString();
              const model_actual: string | null = r.model_actual ?? null; // v10: from the call's own stream
              yield* Effect.tryPromise(async () => {
                await writeAtomic(`${work}/raw/${id}.meta.json`, JSON.stringify({ attempt, thread_id: thread, run_id: run.id, started_at: startedAt, ended_at, model_actual }, null, 1));
                await writeAtomic(`${work}/raw/${id}.json`, JSON.stringify(r.value, null, 1));
              });
              return { ended_at, model_actual };
            }),
          );
          if (w.outcome === "done") written = w.value;
        }
        return {
          id,
          attempt,
          agent: r.outcome,
          reason: r.outcome === "failed" ? String(r.reason) : null,
          thread,
          model_actual: written?.model_actual ?? null,
          started_at: startedAt,
          ended_at: written?.ended_at ?? null,
          status: null as string | null,
        };
      });

    // The run's log on disk, for `talk_metadata.py report` (agent failures, wall time, agents in flight).
    // Writes are chained so overlapping talks never rename an older snapshot over a newer one.
    let logChain: Promise<void> = Promise.resolve();
    const writeLog = () => {
      const next = logChain.then(() =>
        writeAtomic(`${work}/runs/${run.id}.json`, JSON.stringify({ run_id: run.id, ids: payload.ids, attempt: payload.attempt, pool, talks, hashes, reasons, skipped, updated_at: new Date().toISOString() }, null, 1)),
      );
      logChain = next.catch(() => undefined);
      return next;
    };

    // Claim one talk (or its retry), unless the pool has stopped.
    const claimStep = (name: string, id: number) =>
      step.try(
        name,
        { returns: Claim },
        Effect.gen(function* () {
          const at = new Date().toISOString();
          if (stop) return { jobs: [], skipped: {}, validated: [], at, stopped: stop };
          const c: any = yield* tm("claim", "--run", run.id, String(id));
          if (test && (payload.fake.claim_fail_ids ?? []).includes(id)) {
            const marker = `${work}/runs/fake-claim-failed-${id}`;
            const first = yield* Effect.promise(() => fs.access(marker).then(() => false, () => true));
            if (first) {
              yield* Effect.tryPromise(() => writeAtomic(marker, run.id));
              return yield* Effect.fail(new Error(`claim ${id} written, then the step failed (fake)`));
            }
          }
          return { jobs: c.jobs, skipped: c.skipped, validated: c.validated ?? [], at };
        }),
      );

    // Done and failed count only verdicts validated in this run. A verdict marked `already` is a record from
    // before (the agent wrote nothing this time), so it's in neither count.
    const count = (verdicts: ReadonlyArray<{ status: string; already?: boolean; talk_id: number; errors: readonly string[] }>) => {
      for (const v of verdicts) {
        if (v.already) continue;
        if (v.status === "final") done++;
        if (v.status === "failed") {
          failed++;
          reasons.push(`${v.talk_id}: ${v.errors.join("; ")}`);
        }
        if (v.status === "final" || v.status === "failed") validatedCount++;
      }
    };

    // One attempt: the agent, its raw file, then validate for this talk alone (or, with no raw/ file, the
    // claim dropped and an outright failure counted against the talk; at 2 it's parked, so one talk that always
    // times out can't hold up the run).
    const attemptTalk = (job: JobT, startedAt: string) =>
      Effect.gen(function* () {
        const { id, attempt } = job;
        const log = yield* oneTalk(job, startedAt);
        let verdict: typeof Verdict.Type | null = null;
        let saveFailed: string | null = null;
        let counted: boolean | null = null;
        if (log.ended_at !== null) {
          const twice = test && (payload.fake.save_twice_ids ?? []).includes(id);
          const saved = yield* step.try(
            `save-${id}-a${attempt}`,
            { returns: Validated },
            twice ? tm("validate", String(id)).pipe(Effect.flatMap(() => tm("validate", String(id)))) : tm("validate", String(id)),
          );
          if (saved.outcome === "done") {
            verdict = saved.value.find((v) => v.talk_id === id) ?? null;
            // v9 (PILOT_V5, 1386): the engine runs a step again when the run was interrupted after the step's
            // command finished but before its result was journaled (pool fibers are cut off when the run suspends).
            // A second `validate` then finds raw/ gone and returns the stored record as `already`. When that record
            // was written by this run's own attempt (its provenance names this run and this attempt), it's this
            // attempt's verdict: retry it if it failed, count it if final. Any other `already` stays an old record.
            if (verdict?.already && verdict.run_id === run.id && verdict.attempt === attempt) {
              verdict = { ...verdict, already: false };
            }
          }
          else {
            saveFailed = `save-${id}-a${attempt}: ${saved.reason}`;
            reasons.push(saveFailed);
            // validate failed: the answer waits in raw/ under this run's claim. Drop the claim so the next
            // attempt's claim validates it at once (a fresh claim from another run would make it skip the talk).
            const rr = yield* step.try(`release-raw-${id}-a${attempt}`, { returns: Schema.Unknown }, tm("release", "--run", run.id, "--with-raw", String(id)));
            if (rr.outcome === "failed") reasons.push(`release-raw-${id}-a${attempt}: ${rr.reason}`);
          }
        } else {
          // v9 (review B4, S1): only a talk-specific failure counts, decided inside the journaled step (a timeout
          // reads its wall time there), and release records it once per (run, talk, attempt), so the engine running
          // this step again can't count it twice.
          const twice = test && (payload.fake.release_twice_ids ?? []).includes(id);
          const wallMax: number = test ? (payload.fake.timeout_wall_max_s ?? TIMEOUT_WALL_MAX_S) : TIMEOUT_WALL_MAX_S;
          const rel = yield* step.try(
            `release-${id}-a${attempt}`,
            { returns: Schema.Struct({ released: Schema.Array(Schema.Number), parked: Schema.Array(Schema.Number), counted: Schema.Boolean }) },
            Effect.gen(function* () {
              const wall = (Date.now() - Date.parse(startedAt)) / 1000;
              const slept = TIMEOUT_RE.test(log.reason ?? "") && wall > wallMax;
              // A probe's failure is never counted: it reads the service, not the talk (v9 review fix 1).
              const counted = log.agent === "failed" && talkSpecific(log.reason) && !slept && !probe;
              const args = [
                "release", "--run", run.id, "--attempt", String(attempt), String(id),
                "--count-failure", ...(counted ? [String(id)] : []),
                "--reason", counted ? `${id}: ${log.reason}`.slice(0, 400) : "",
              ];
              if (twice) yield* tm(...args);
              const r: any = yield* tm(...args);
              return { released: r.released, parked: r.parked, counted };
            }),
          );
          if (rel.outcome === "failed") reasons.push(`release-${id}-a${attempt}: ${rel.reason}`);
          else {
            counted = rel.value.counted;
            if (rel.value.parked.length) reasons.push(`parked after 2 outright agent failures: ${rel.value.parked.join(", ")}`);
          }
        }
        talks.push({ ...log, status: verdict ? verdict.status : null, ...(counted === null ? {} : { counted }) });
        return { log, verdict, saveFailed };
      });

    // The pool's decision after an attempt, made live and journaled; plus the run log. Usage ran out: a failed
    // agent whose reason looks like a usage or rate limit, or FAIL_STREAK outright failures in a row. One talk
    // that times out on its own (1267) is not evidence; it's counted against the talk and parked at 2. Quality
    // stop (§7): more than 20% of the talks validated in this run failed their checks, from 10 on.
    // v9 (review S1): the streak this attempt makes is worked out from the journaled streak before the step and
    // returned by it; the step body changes nothing outside itself, so running it again can't count it twice.
    const decide = (name: string, log: { agent: string; reason: string | null }, saveFailed: string | null) =>
      Effect.gen(function* () {
        const nextStreak = log.agent === "failed" ? streak + 1 : 0;
        const a = yield* step(
          name,
          { returns: After },
          Effect.gen(function* () {
            const s: "usage_blocked" | "save_failed" | "quality_stop" | null = saveFailed
              ? "save_failed"
              : log.agent === "failed" && (probe || looksLikeUsage(log.reason) || nextStreak >= FAIL_STREAK)
                ? "usage_blocked"
                : validatedCount >= 10 && failed / validatedCount > 0.2
                  ? "quality_stop"
                  : null;
            const logError = yield* Effect.promise(() => writeLog().then(() => null, (e) => String(e)));
            return { stop: s, streak: nextStreak, log_error: logError };
          }),
        );
        streak = a.streak;
        if (a.log_error) reasons.push(`${name}: run log not written: ${a.log_error}`);
        if (a.stop) {
          stops.add(a.stop);
          stop ??= a.stop;
        }
      });

    // One talk, start to end: claim, try 1, and the one retry carrying its errors (§3) when the checks failed.
    const oneTalkPipeline = (id: number) =>
      Effect.gen(function* () {
        const claim = yield* claimStep(`claim-${id}`, id);
        if (claim.outcome === "failed") {
          reasons.push(`claim-${id}: ${claim.reason}`);
          return;
        }
        if (claim.value.stopped) return;
        Object.assign(skipped, claim.value.skipped);
        // A waiting raw/ answer that claim validated and gave a retry job is counted when its retry is, not twice.
        count(claim.value.validated.filter((v) => !claim.value.jobs.some((j) => j.id === v.talk_id)));
        const job = claim.value.jobs[0];
        if (!job) return;
        const first = yield* attemptTalk(job, claim.value.at);
        const v = first.verdict;
        // A verdict marked `already` is an old record (this agent wrote nothing), so it isn't retried here:
        // retrying it would repeat its step name. Validate dropped the claim, so the retry claims again.
        const wantsRetry = !!v && v.status === "failed" && !!v.retry && !v.already && !first.saveFailed;
        if (!wantsRetry) count(v ? [v] : []);
        yield* decide(`after-${id}-a${job.attempt}`, first.log, first.saveFailed);
        if (!wantsRetry) return;
        const reclaim = yield* claimStep(`claim-${id}-retry`, id);
        if (reclaim.outcome === "failed") {
          reasons.push(`claim-${id}-retry: ${reclaim.reason}`);
          return;
        }
        if (reclaim.value.stopped) return; // the retry waits for the batch's next attempt
        Object.assign(skipped, reclaim.value.skipped);
        const job2 = reclaim.value.jobs[0];
        if (!job2) return;
        const second = yield* attemptTalk(job2, reclaim.value.at);
        count(second.verdict ? [second.verdict] : []);
        yield* decide(`after-${id}-a${job2.attempt}`, second.log, second.saveFailed);
      });

    yield* Effect.all(payload.ids.map((id: number) => oneTalkPipeline(id)), { concurrency: pool, discard: true });

    const after = yield* step.try("hash-after", { returns: Hash }, tm("hash", "--without-outputs"));
    if (before.outcome === "done" && after.outcome === "done") {
      const same = before.value.sha256 === after.value.sha256;
      hashes.push({ group: "batch", before: before.value.sha256, after: after.value.sha256, same });
      if (!same) reasons.push("hash: the work folder outside the workflow's own folders changed during the batch");
    } else {
      reasons.push(`hash: ${before.outcome === "failed" ? before.reason : ""} ${after.outcome === "failed" ? after.reason : ""}`.trim());
    }
    yield* step.try("log-end", { returns: Schema.Void }, Effect.tryPromise(() => writeLog()));

    // A failed save comes first (a person decides; its answers wait in raw/), then usage, then the quality stop.
    const failedAgents = talks.filter((l) => l.agent === "failed").map((l) => `${l.id}: ${l.reason}`);
    if (stops.has("save_failed")) return { run_id: run.id, outcome: "save_failed" as const, done, failed, reasons, skipped, talks, hashes };
    if (stops.has("usage_blocked")) return { run_id: run.id, outcome: "usage_blocked" as const, done, failed, reasons: [...reasons, ...failedAgents], skipped, talks, hashes };
    if (stops.has("quality_stop")) return { run_id: run.id, outcome: "quality_stop" as const, done, failed, reasons, skipped, talks, hashes };
    return { run_id: run.id, outcome: "done" as const, done, failed, reasons, skipped, talks, hashes };
  });

const talkBatch = workflow("talk-batch", { version: 10, payload: BatchPayload, returns: BatchResult }, batchBody(false));
const talkBatchTest = workflow("talk-batch-test", { version: 10, payload: TestBatchPayload, returns: BatchResult }, batchBody(true));

// ---------------------------------------------------------------------------------------------------------
// Parent: pick pending talks, one child per 100
// ---------------------------------------------------------------------------------------------------------

const UsageReset = Schema.Struct({ now: Schema.Number, reset_at: Schema.NullOr(Schema.Number), blocked: Schema.Array(Schema.String), error: Schema.NullOr(Schema.String) });

// The probe's talk: the first pending talk not yet probed in this batch. None left: [] (no probe, the pool runs)
// when usage showed no block, else the first pending talk again. Nothing pending: [] (the pool runs; claim skips).
const probePick = (left: readonly number[], probed: readonly number[], usageClear: boolean): number[] => {
  const fresh = left.filter((id) => !probed.includes(id));
  if (fresh.length) return fresh.slice(0, 1);
  return usageClear ? [] : left.slice(0, 1);
};

const parentBody = (test: boolean, child: any) =>
  Effect.fn(function* (payload: any, run: { id: string }) {
    const work: string = test ? payload.work : (payload.work ?? WORK);
    const script: string = test ? (payload.script ?? SCRIPT) : SCRIPT;
    if (test && WORKS.includes(path.resolve(work))) return { error: `talk-meta-test refuses the real work folder ${work}` };
    if (!test && !WORKS.includes(path.resolve(work))) return { error: `talk-meta only runs in ${WORKS.join(" or ")}, not ${work}` };
    const tm = tmIn(script, work);
    const usageWait: string = payload.usage_wait ?? USAGE_WAIT;
    yield* title(
      `${test ? "talk-meta-test" : "talk-meta"} pv${PV}${path.resolve(work) === CONTROL_WORK ? " topics control" : ""}: ${payload.ids ? `${payload.ids.length} chosen talks` : "all pending"}`,
    );
    const nextArgs = (): string[] => (payload.ids ? ["next", "--ids", ...payload.ids.map(String)] : ["next"]);
    const pending = yield* step.try(
      "pick",
      { returns: Schema.Array(Schema.Number) },
      Effect.gen(function* () {
        const v: any = yield* tm("version");
        if (!(v.api >= SCRIPT_API)) return yield* Effect.fail(new Error(`${script} reports api ${v.api}; this workflow needs ${SCRIPT_API}. Pull the worktree.`));
        // v9 (review S5): without surname_words.json the speaker check would quietly get stricter.
        if (!v.surname_words) return yield* Effect.fail(new Error(`${script} has no surname_words.json (docs/talk-metadata/measurements); run \`talk_metadata.py surname-words\``));
        const next: any = yield* tm(...nextArgs());
        return next as number[];
      }),
    );
    if (pending.outcome === "failed") return { error: `pick: ${pending.reason}` };

    const results: Array<{ batch: string; attempt: number; outcome: string; value?: unknown }> = [];
    const childRuns: string[] = []; // every child's run id, for the final pass's release
    let done = 0;
    let failed = 0;
    // Usage waits (v9, review B3): the journaled `now` of the first wait since a child last got through. The run
    // stops when usage has been blocked for MAX_BLOCKED_MS, never after a count of waits.
    let blockedSince: number | null = null;
    // The latest journaled `usage-reset` (v9 review: probe stall). Set from a journaled step, so a replay sees the same.
    let lastReset: { reset_at: number | null; blocked: readonly string[]; error: string | null } | null = null;

    const childPayload = (ids: readonly number[], attempt: number, probe = false) => ({
      ...(test
        ? {
            ids, attempt, work, script, fake: payload.fake ?? {},
            ...(payload.pool ? { pool: payload.pool } : {}),
            ...(payload.claude ? { claude: payload.claude } : {}),
            ...(payload.agent_timeout_s ? { agent_timeout_s: payload.agent_timeout_s } : {}),
          }
        : { ids, attempt, work }),
      ...(payload.framing ? { framing: payload.framing } : {}),
      ...(payload.effort ? { effort: payload.effort } : {}),
      ...(probe ? { probe: true } : {}),
    });
    const took = (label: string, attempt: number, v: any, blocked: boolean = v.outcome === "usage_blocked") => {
      done += v.done;
      failed += v.failed;
      childRuns.push(v.run_id);
      results.push({ batch: label, attempt, outcome: blocked && v.outcome !== "usage_blocked" ? `${v.outcome} (probe: no answer)` : v.outcome, value: v });
      if (!blocked) blockedSince = null;
    };

    // One usage wait: until the blocked window resets (+ USAGE_MARGIN_S), or usageWait when no reset time is known.
    // The reset time and the clock are read in a journaled step, so a replay sleeps the same sleep. Returns a stop
    // reason when usage has been blocked too long.
    const usageWaitFor = (label: string, attempt: number) =>
      Effect.gen(function* () {
        const u = yield* step(
          `usage-reset-${label}-a${attempt}`,
          { returns: UsageReset },
          Effect.gen(function* () {
            const now = Math.floor(Date.now() / 1000);
            const logs: string[] = test && payload.provider_logs ? ["--provider-logs", payload.provider_logs] : [];
            // A failing `usage-reset` must not pause the run: it falls back to the fixed wait.
            return yield* tm("usage-reset", ...logs).pipe(
              Effect.match({
                onFailure: (e: Error) => ({ now, reset_at: null, blocked: [] as string[], error: String(e.message).slice(0, 300) }),
                onSuccess: (v: any) => ({ now, reset_at: typeof v.reset_at === "number" ? v.reset_at : null, blocked: (v.blocked ?? []) as string[], error: null }),
              }),
            );
          }),
        );
        lastReset = u;
        blockedSince ??= u.now;
        if ((u.now - blockedSince) * 1000 > MAX_BLOCKED_MS) {
          return `${label}: usage still blocked after ${Math.round((u.now - blockedSince) / 3600)} h`;
        }
        const wait =
          u.reset_at !== null && u.reset_at > u.now ? `${Math.min(u.reset_at - u.now + USAGE_MARGIN_S, USAGE_WAIT_MAX_S)} seconds` : usageWait;
        results.push({ batch: label, attempt, outcome: "usage_wait", value: { wait, reset_at: u.reset_at, blocked: u.blocked, error: u.error } });
        yield* sleep(`usage-wait-${label}-a${attempt}`, wait);
        return null;
      });

    // One batch of talk ids, to the end: usage waits (with a one-talk probe after each), the save and quality
    // asks. Returns a stop reason, or null when the batch is done.
    const runBatch = (label: string, ids: readonly number[]) =>
      Effect.gen(function* () {
        let attempt = 1;
        let probe = false; // after a usage wait: one talk first
        // Talks this batch has already probed (from journaled picks, so a replay picks the same). A probe's failure
        // isn't counted, so a talk that always times out on its own would block every probe if it were picked
        // again and again: each probe takes the first pending talk not yet probed. All probed: if the latest
        // usage-reset showed no block (no reset time, nothing blocked, no error), every pending talk failed on its own
        // as a probe, so no probe: the pool runs and counts its failures (those talks park at 2, the run moves on).
        // Otherwise (a known block) start over with the first pending talk.
        const probed: number[] = [];
        for (;;) {
          if (probe) {
            probe = false;
            const usageClear = lastReset !== null && lastReset.reset_at === null && lastReset.blocked.length === 0 && lastReset.error === null;
            const first = yield* step(
              `probe-pick-${label}-a${attempt}`,
              { returns: Schema.Array(Schema.Number) },
              tm("next", "--ids", ...ids.map(String)).pipe(Effect.map((v: any) => probePick(v as number[], probed, usageClear))),
            );
            probed.push(...first);
            if (first.length) {
              const pr = yield* invoke(`probe-${label}-a${attempt}`, child, childPayload(first, attempt, true), {
                key: `${run.id}/pv${PV}/${label}/a${attempt}/probe/`,
              });
              if (pr.outcome !== "completed") {
                results.push({ batch: `${label} probe`, attempt, outcome: pr.outcome, value: pr.reason });
                return `${label} probe: ${pr.outcome}`;
              }
              // v9 review fix 1: only a probe whose agent produced an answer (raw/ written) lets the pool go. Any
              // outright failure (a usage limit, a timeout in a hanging outage, a connection error) or an answer
              // that couldn't be written is still blocked: wait again (never counted against the talk: the child
              // runs it as a probe). A probe whose talk ran no agent (claim skipped it) is no evidence: the pool goes.
              const probeTalks: ReadonlyArray<{ ended_at: string | null }> = pr.value.talks;
              const blocked = probeTalks.length > 0 && probeTalks.every((t) => t.ended_at === null);
              took(`${label} probe`, attempt, pr.value, blocked);
              if (blocked) {
                const why = yield* usageWaitFor(label, attempt);
                if (why) return why;
                attempt++;
                probe = true;
                continue;
              }
              // An answer (final, failed, or a failed save the batch's claim will validate) lets the pool go.
            }
          }
          const ended = yield* invoke(`${label}-a${attempt}`, child, childPayload(ids, attempt), {
            key: `${run.id}/pv${PV}/${label}/a${attempt}/`,
          });
          if (ended.outcome !== "completed") {
            results.push({ batch: label, attempt, outcome: ended.outcome, value: ended.reason });
            return `${label}: ${ended.outcome}`;
          }
          const v = ended.value;
          took(label, attempt, v);
          if (v.outcome === "usage_blocked") {
            const why = yield* usageWaitFor(label, attempt);
            if (why) return why;
            attempt++;
            probe = true;
            continue; // the same batch again; talks already in final/ are skipped by claim
          }
          if (v.outcome === "save_failed") {
            // validate failed inside the child: its talks wait in raw/. A person decides; continue runs the same
            // batch again, whose claim validates the waiting raw/ first.
            const answer = yield* ask(`save-${label}-a${attempt}`, {
              title: `Talk metadata ${label}: validate failed (${v.reasons.filter((r: string) => r.startsWith("save-")).length} save step). Continue?`,
              choices: ["continue", "stop"],
              kind: "save",
              data: { batch: label, attempt, reasons: v.reasons.slice(-10) },
            });
            if (Option.isNone(answer) || answer.value.choice === "stop") return `save failed at ${label}`;
            attempt++;
            continue;
          }
          if (v.outcome === "quality_stop") {
            const answer = yield* ask(`quality-${label}-a${attempt}`, {
              title: `Talk metadata ${label}: ${v.failed} of ${v.done + v.failed} talks failed their checks. Continue?`,
              choices: ["continue", "stop"],
              kind: "quality",
              data: { batch: label, attempt, reasons: v.reasons.slice(0, 30) },
            });
            if (Option.isNone(answer) || answer.value.choice === "stop") return `quality stop at ${label}`;
            attempt++;
            continue; // the rest of the same batch, counting afresh; finished and exhausted talks are skipped by claim
          }
          return null;
        }
      });

    for (let n = 0; n * BATCH < pending.value.length; n++) {
      const why = yield* runBatch(`batch-${n}`, pending.value.slice(n * BATCH, (n + 1) * BATCH));
      if (why) return { done, failed, stopped: why, results };
    }

    // v9 (review S4): one bounded final pass. A talk can be left pending by its batch's last attempt (its claim step
    // failed, or a claim step run again journaled `stopped` after writing a claim file, which blocks the talk for
    // 30 minutes). Drop every child's claims (all children have ended), pick what is still pending (never parked or
    // exhausted), and run those once more, the same way.
    const sweepIds = yield* step(
      "sweep-pick",
      { returns: Schema.Array(Schema.Number) },
      Effect.gen(function* () {
        const left: number[] = yield* tm(...nextArgs());
        if (left.length && childRuns.length) yield* tm("release", ...childRuns.flatMap((r) => ["--run", r]), "--with-raw", ...left.map(String));
        return left;
      }),
    );
    for (let n = 0; n * BATCH < sweepIds.length; n++) {
      const why = yield* runBatch(`sweep-${n}`, sweepIds.slice(n * BATCH, (n + 1) * BATCH));
      if (why) return { done, failed, stopped: why, results, swept: sweepIds.length };
    }
    const left = yield* step("left", { returns: Schema.Array(Schema.Number) }, tm(...nextArgs()).pipe(Effect.map((v: any) => v as number[])));
    return { done, failed, results, swept: sweepIds.length, left };
  });

const ParentPayload = Schema.Struct({
  ids: Schema.optional(Schema.Array(Schema.Number)),
  usage_wait: Schema.optional(Schema.String),
  work: Schema.optional(Schema.String), // WORK (default) or CONTROL_WORK (§6 topics control)
  framing: Schema.optional(Framing), // the agent step's framing (default system)
  effort: Schema.optional(Effort), // the agent step's effort (default the script's EFFORT, high)
});
const TestParentPayload = Schema.Struct({
  ids: Schema.optional(Schema.Array(Schema.Number)),
  usage_wait: Schema.optional(Schema.String),
  work: Schema.String,
  script: Schema.optional(Schema.String),
  fake: Schema.optional(Fake),
  pool: Schema.optional(Schema.Number), // test only: the child's pool size
  provider_logs: Schema.optional(Schema.String), // test only: `usage-reset --provider-logs` (a fake reset time)
  claude: Schema.optional(Schema.String), // test only (v10): the fake claude for the real agent step
  agent_timeout_s: Schema.optional(Schema.Number), // test only (v10): the agent step's timeout
  framing: Schema.optional(Framing), // the agent step's framing (default system)
  effort: Schema.optional(Effort), // the agent step's effort (default the script's EFFORT, high)
});

workflow(
  "talk-meta",
  { version: 10, payload: ParentPayload, concurrency: 1, asks: { quality: "Talk metadata quality stop", save: "Talk metadata validate failed" } },
  parentBody(false, talkBatch),
);

// Plumbing tests only: the parent and child bodies above with a fake agent, in a throwaway work folder.
//   t3 workflow start talk-meta-test --key <fresh> --input '{"work":"<dir from testwork>","script":"<talk_metadata.py>",
//     "usage_wait":"1 minute","fake":{"agent_fail_below_batch_attempt":2}}'
//   "provider_logs":"<dir>" points the usage wait's `usage-reset` at a folder holding a fake rate_limit_info.'
workflow(
  "talk-meta-test",
  { version: 10, payload: TestParentPayload, concurrency: 1, asks: { quality: "Talk metadata quality stop (test)", save: "Talk metadata validate failed (test)" } },
  parentBody(true, talkBatchTest),
);
