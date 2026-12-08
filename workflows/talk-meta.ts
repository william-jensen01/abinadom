// talk-meta: talk metadata generation. The design is docs/talk-metadata/GENERATION_SPEC.md §7.
//   start (full run):  t3 workflow start talk-meta --key run-pv1 --input '{"work":"<work folder>","python":"<venv>/bin/python",
//                        "script":"<checkout>/scripts/talk_metadata/driver.py","t3_bin":"<path to t3>"}'
//   start (some ids):  the same input plus "ids":[1158,2459,8844], with a fresh --key
import { execFile } from "node:child_process";
import { promises as fs } from "node:fs";
import * as path from "node:path";
import { createHash } from "node:crypto";

const { workflow, step, agent, invoke, sleep, ask, title } = T3;

const SCRIPT_API = 8;
const PV = 1;
const BATCH = 100;
const POOL = 10;
const FAIL_STREAK = 3;
const USAGE_WAIT = "30 minutes";
const USAGE_MARGIN_S = 120;
const USAGE_WAIT_MAX_S = 6 * 3600;
const MAX_BLOCKED_MS = 9 * 24 * 3600_000;
const TIMEOUT_WALL_MAX_S = 20 * 60;

// What a failed agent.try carries as `reason` (T3 0.1.14 server): "the agent's turn was cut short: <detail>",
// "the agent's turn was stopped: <detail>", "the agent could not be started: <detail>", or "the agent did not
// return a result…". On a usage limit the Claude provider's detail is "Claude API rate limit reached. Try again
// later.", "API Error: Request rejected (429) …", or Claude Code's own "…hit your limit…" line; an overloaded
// API (529) is waited out the same way. A timeout reads "it was not done after 15m".
const USAGE_RE = /rate.?limit|usage.?limit|hit your (?:\w+ )?limit|limit reached|\b429\b|\b529\b|overloaded|resets? (?:at|in)\b/i;
const looksLikeUsage = (reason: string | null | undefined) => USAGE_RE.test(reason ?? "");
const TIMEOUT_RE = /it was not done after/i;
const TALK_FAILURE_RE = /it was not done after|did not return a result|result did not fit|context window|prompt is too long/i;
const talkSpecific = (reason: string | null | undefined) => !looksLikeUsage(reason) && TALK_FAILURE_RE.test(reason ?? "");

const HAIKU = { instanceId: "claudeAgent", model: "claude-haiku-5-5", options: [{ id: "effort", value: "high" }] };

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
const talkResult = (generate: readonly string[]) => {
  const topics = generate.includes("topics");
  const title = generate.includes("title");
  return topics && title ? TALK_RESULTS.topicsTitle : topics ? TALK_RESULTS.topics : title ? TALK_RESULTS.title : TALK_RESULTS.plain;
};

const execJson = (file: string, args: string[]) =>
  Effect.tryPromise({
    try: () =>
      new Promise<any>((resolve, reject) =>
        execFile(
          file,
          args,
          { maxBuffer: 64 << 20, timeout: 5 * 60_000 },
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

type Paths = { work: string; python: string; script: string; t3_bin: string };
const PathFields = { work: Schema.String, python: Schema.String, script: Schema.String, t3_bin: Schema.String };
const pathsOf = (payload: any): Paths => ({ work: payload.work, python: payload.python, script: payload.script, t3_bin: payload.t3_bin });
const tmIn = (p: Paths) => (...args: string[]) => execJson(p.python, [p.script, "--work", p.work, ...args]);

const folderKind = (work: string, test: boolean) =>
  Effect.tryPromise(() => fs.readFile(`${work}/manifest.json`, "utf8")).pipe(
    Effect.map((text) => JSON.parse(text).kind),
    Effect.flatMap((kind) => {
      const want = test ? "test" : "real";
      return kind === want ? Effect.void : Effect.fail(new Error(`${work} is a ${kind ?? "unmarked"} work folder; this workflow runs only in a ${want} one (manifest.json "kind")`));
    }),
  );

let tmpSeq = 0;
const writeAtomic = async (file: string, data: string) => {
  await fs.mkdir(path.dirname(file), { recursive: true });
  const tmp = `${path.dirname(file)}/.${path.basename(file)}.${process.pid}.${Date.now()}.${tmpSeq++}.tmp`;
  await fs.writeFile(tmp, data, "utf8");
  await fs.rename(tmp, file);
};

const threadModel = (t3Bin: string, threadId: string) =>
  Effect.promise(
    () =>
      new Promise<string | null>((resolve) =>
        execFile(t3Bin, ["thread", "show", threadId, "--json", "--messages", "0"], { maxBuffer: 16 << 20, timeout: 60_000 }, (err, stdout) => {
          if (err) return resolve(null);
          try {
            resolve(JSON.parse(stdout)?.thread?.model ?? null);
          } catch {
            resolve(null);
          }
        }),
      ),
  );

const brief = (prompt: string, work: string, id: number, errors: readonly string[], previous?: unknown) =>
  [
    prompt.trimEnd(),
    "",
    "---",
    "",
    `Your talk: talk_id ${id}. Read ${work}/inputs/${id}.json, by that absolute path, and submit the result. It is the only file to read; ignore any other inputs/ folder.`,
    ...(errors.length
      ? [
          "",
          "This is a retry. Your previous answer for this talk failed these checks:",
          ...errors.map((e) => `- ${e}`),
          ...(previous !== undefined && previous !== null
            ? [
                "",
                "Your previous answer:",
                "```json",
                typeof previous === "string" ? previous : JSON.stringify(previous, null, 1),
                "```",
                "",
                "Keep every field that passed; change only what these errors name. Submit the whole answer again.",
              ]
            : ["", "Fix every one."]),
        ]
      : []),
  ].join("\n");

const Setup = Schema.Struct({ prompt: Schema.String, prompt_sha256: Schema.String, started_at: Schema.String });
const Job = Schema.Struct({
  id: Schema.Number,
  attempt: Schema.Number,
  errors: Schema.Array(Schema.String),
  previous: Schema.optional(Schema.Unknown),
  generate: Schema.Array(Schema.String),
});
type JobT = { id: number; attempt: number; errors: readonly string[]; previous?: unknown; generate: readonly string[] };
const Verdict = Schema.Struct({
  talk_id: Schema.Number,
  status: Schema.String,
  errors: Schema.Array(Schema.String),
  attempt: Schema.optional(Schema.Number),
  retry: Schema.optional(Schema.Boolean),
  already: Schema.optional(Schema.Boolean),
  run_id: Schema.optional(Schema.NullOr(Schema.String)),
  thread_id: Schema.optional(Schema.NullOr(Schema.String)),
});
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
  agent: Schema.String,
  reason: Schema.NullOr(Schema.String),
  thread: Schema.NullOr(Schema.String),
  model_actual: Schema.NullOr(Schema.String),
  started_at: Schema.String,
  ended_at: Schema.NullOr(Schema.String),
  status: Schema.NullOr(Schema.String),
  counted: Schema.optional(Schema.Boolean),
});
const HashLog = Schema.Struct({ group: Schema.String, before: Schema.String, after: Schema.String, same: Schema.Boolean });
const StopKind = Schema.Literals(["usage_blocked", "save_failed", "quality_stop"]);
const After = Schema.Struct({ stop: Schema.NullOr(StopKind), streak: Schema.Number, log_error: Schema.NullOr(Schema.String) });

const BatchResult = Schema.Struct({
  run_id: Schema.String,
  outcome: Schema.Literals(["done", "usage_blocked", "quality_stop", "save_failed"]),
  done: Schema.Number,
  failed: Schema.Number,
  reasons: Schema.Array(Schema.String),
  skipped: Schema.Record(Schema.String, Schema.String),
  talks: Schema.Array(TalkLog),
  hashes: Schema.Array(HashLog),
});

// talk-meta-test's fake agent. It answers with fake/<id>.json from the testwork folder, or fails as a real agent would.
const Fake = Schema.Struct({
  agent_fail_below_batch_attempt: Schema.optional(Schema.Number), // every agent fails (usage) while batch attempt < N
  agent_fail_ids: Schema.optional(Schema.Array(Schema.Number)), // these agents fail outright (a timeout), every time
  timeout_below_batch_attempt: Schema.optional(Schema.Number), // every agent times out (a hanging outage) while batch attempt < N
  bad_ids: Schema.optional(Schema.Array(Schema.Number)), // these answers fail the checks (search_terms ["faith"])
  bad_attempts: Schema.optional(Schema.Number), // ...on talk attempts up to N (default 2: both tries)
  retry_fail_ids: Schema.optional(Schema.Array(Schema.Number)), // these agents fail outright on talk attempt 2...
  retry_fail_reason: Schema.optional(Schema.Literals(["usage", "timeout", "outage"])), // ...with this reason (default timeout)...
  retry_fail_below_batch_attempt: Schema.optional(Schema.Number), // ...while batch attempt < N (default always)
  answers: Schema.optional(Schema.Record(Schema.String, Schema.Unknown)), // id -> this answer instead of fake/<id>.json
  delays: Schema.optional(Schema.Record(Schema.String, Schema.String)), // id -> a durable sleep ("20 seconds") before answering
  save_twice_ids: Schema.optional(Schema.Array(Schema.Number)), // save runs validate twice, as the engine re-running a step does
  outage_ids: Schema.optional(Schema.Array(Schema.Number)), // these agents fail with an outage reason (never counted)...
  outage_below_batch_attempt: Schema.optional(Schema.Number), // ...while batch attempt < N (default always)
  release_twice_ids: Schema.optional(Schema.Array(Schema.Number)), // release runs twice; the failure must count once
  claim_fail_ids: Schema.optional(Schema.Array(Schema.Number)), // the first claim writes its claim then fails, once (marker in runs/)
  timeout_wall_max_s: Schema.optional(Schema.Number), // TIMEOUT_WALL_MAX_S for the test (0: every timeout reads as "slept")
});
const FAKE_USAGE = "the agent's turn was cut short: Claude API rate limit reached. Try again later. (fake agent)";
const FAKE_TIMEOUT = "the agent's turn was stopped: it was not done after 15m (fake agent)";
const FAKE_OUTAGE = "the agent's turn was cut short: API Error: Connection error. (fake agent)";

const BatchPayload = Schema.Struct({
  ids: Schema.Array(Schema.Number),
  attempt: Schema.Number,
  ...PathFields,
  probe: Schema.optional(Schema.Boolean),
});
const TestBatchPayload = Schema.Struct({
  ids: Schema.Array(Schema.Number),
  attempt: Schema.Number,
  ...PathFields,
  fake: Fake,
  pool: Schema.optional(Schema.Number),
  probe: Schema.optional(Schema.Boolean),
});

const batchBody = (test: boolean) =>
  Effect.fn(function* (payload: any, run: { id: string }) {
    const paths = pathsOf(payload);
    const work = paths.work;
    const tm = tmIn(paths);
    const probe = payload.probe === true;
    yield* title(
      `${probe ? "probe " : ""}${test ? "talk-batch-test" : "talk-batch"} ${payload.ids[0] ?? ""}… (${payload.ids.length} talks, attempt ${payload.attempt})`,
    );

    const setup = yield* step(
      "setup",
      { returns: Setup },
      Effect.gen(function* () {
        yield* folderKind(work, test);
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
    // T3 re-runs an interrupted step, and a replay must make the same decisions. So `stop` and `streak` are set only
    // from the journaled `after-` steps' results; `stop` is read live only inside the claim steps (journaled too), and
    // each `after-` step works out its streak from the one journaled before it.
    let stop: string | null = null;
    const stops = new Set<string>();
    let streak = 0;

    const before = yield* step.try("hash-before", { returns: Hash }, tm("hash", "--without-outputs"));

    const runAgent = (job: JobT) => {
      const { id, attempt, errors, previous } = job;
      const returns = talkResult(job.generate);
      if (!test) {
        return agent.try(`talk-${id}-a${attempt}`, {
          project: work,
          brief: brief(setup.prompt, work, id, errors, previous),
          returns,
          model: HAIKU,
          runtimeMode: "full-access",
          workspace: { type: "root" },
          timeout: "15 minutes",
          title: `talk ${id} a${attempt}`,
        });
      }
      const fake = payload.fake;
      const delay = (fake.delays ?? {})[String(id)];
      return Effect.gen(function* () {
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
              const model_actual = thread ? yield* threadModel(paths.t3_bin, thread) : null;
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

    // Chained, so overlapping talks never rename an older snapshot of the run log over a newer one.
    let logChain: Promise<void> = Promise.resolve();
    const writeLog = () => {
      const next = logChain.then(() =>
        writeAtomic(`${work}/runs/${run.id}.json`, JSON.stringify({ run_id: run.id, ids: payload.ids, attempt: payload.attempt, pool, talks, hashes, reasons, skipped, updated_at: new Date().toISOString() }, null, 1)),
      );
      logChain = next.catch(() => undefined);
      return next;
    };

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
            // v9: the engine runs a step again when the run was interrupted after the step's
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
            const rr = yield* step.try(`release-raw-${id}-a${attempt}`, { returns: Schema.Unknown }, tm("release", "--run", run.id, "--with-raw", String(id)));
            if (rr.outcome === "failed") reasons.push(`release-raw-${id}-a${attempt}: ${rr.reason}`);
          }
        } else {
          const twice = test && (payload.fake.release_twice_ids ?? []).includes(id);
          const wallMax: number = test ? (payload.fake.timeout_wall_max_s ?? TIMEOUT_WALL_MAX_S) : TIMEOUT_WALL_MAX_S;
          const rel = yield* step.try(
            `release-${id}-a${attempt}`,
            { returns: Schema.Struct({ released: Schema.Array(Schema.Number), parked: Schema.Array(Schema.Number), counted: Schema.Boolean }) },
            Effect.gen(function* () {
              // Decided inside the journaled step, and `release` records it once per (run, talk, attempt), so the engine
              // re-running this step can't count one failure twice.
              const wall = (Date.now() - Date.parse(startedAt)) / 1000;
              const slept = TIMEOUT_RE.test(log.reason ?? "") && wall > wallMax;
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

    const oneTalkPipeline = (id: number) =>
      Effect.gen(function* () {
        const claim = yield* claimStep(`claim-${id}`, id);
        if (claim.outcome === "failed") {
          reasons.push(`claim-${id}: ${claim.reason}`);
          return;
        }
        if (claim.value.stopped) return;
        Object.assign(skipped, claim.value.skipped);
        count(claim.value.validated.filter((v) => !claim.value.jobs.some((j) => j.id === v.talk_id)));
        const job = claim.value.jobs[0];
        if (!job) return;
        const first = yield* attemptTalk(job, claim.value.at);
        const v = first.verdict;
        const wantsRetry = !!v && v.status === "failed" && !!v.retry && !v.already && !first.saveFailed;
        if (!wantsRetry) count(v ? [v] : []);
        yield* decide(`after-${id}-a${job.attempt}`, first.log, first.saveFailed);
        if (!wantsRetry) return;
        const reclaim = yield* claimStep(`claim-${id}-retry`, id);
        if (reclaim.outcome === "failed") {
          reasons.push(`claim-${id}-retry: ${reclaim.reason}`);
          return;
        }
        if (reclaim.value.stopped) return;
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

    const failedAgents = talks.filter((l) => l.agent === "failed").map((l) => `${l.id}: ${l.reason}`);
    if (stops.has("save_failed")) return { run_id: run.id, outcome: "save_failed" as const, done, failed, reasons, skipped, talks, hashes };
    if (stops.has("usage_blocked")) return { run_id: run.id, outcome: "usage_blocked" as const, done, failed, reasons: [...reasons, ...failedAgents], skipped, talks, hashes };
    if (stops.has("quality_stop")) return { run_id: run.id, outcome: "quality_stop" as const, done, failed, reasons, skipped, talks, hashes };
    return { run_id: run.id, outcome: "done" as const, done, failed, reasons, skipped, talks, hashes };
  });

const talkBatch = workflow("talk-batch", { version: 13, payload: BatchPayload, returns: BatchResult }, batchBody(false));
const talkBatchTest = workflow("talk-batch-test", { version: 13, payload: TestBatchPayload, returns: BatchResult }, batchBody(true));

const UsageReset = Schema.Struct({ now: Schema.Number, reset_at: Schema.NullOr(Schema.Number), blocked: Schema.Array(Schema.String), error: Schema.NullOr(Schema.String) });

// A probe's failure isn't counted, so a talk that always times out on its own would block every probe if picked again
// and again: take the first pending talk not yet probed. All probed and usage showed no block: no probe, the pool runs
// and those talks park at 2. All probed under a known block: start over with the first pending talk.
const probePick = (left: readonly number[], probed: readonly number[], usageClear: boolean): number[] => {
  const fresh = left.filter((id) => !probed.includes(id));
  if (fresh.length) return fresh.slice(0, 1);
  return usageClear ? [] : left.slice(0, 1);
};

const parentBody = (test: boolean, child: any) =>
  Effect.fn(function* (payload: any, run: { id: string }) {
    const paths = pathsOf(payload);
    const { work, script } = paths;
    const tm = tmIn(paths);
    const usageWait: string = payload.usage_wait ?? USAGE_WAIT;
    yield* title(
      `${test ? "talk-meta-test" : "talk-meta"} pv${PV}: ${payload.ids ? `${payload.ids.length} chosen talks` : "all pending"}`,
    );
    const nextArgs = (): string[] => (payload.ids ? ["next", "--ids", ...payload.ids.map(String)] : ["next"]);
    const pending = yield* step.try(
      "pick",
      { returns: Schema.Array(Schema.Number) },
      Effect.gen(function* () {
        yield* folderKind(work, test);
        const v: any = yield* tm("version");
        if (!(v.api >= SCRIPT_API)) return yield* Effect.fail(new Error(`${script} reports api ${v.api}; this workflow needs ${SCRIPT_API}. Pull the worktree.`));
        const next: any = yield* tm(...nextArgs());
        return next as number[];
      }),
    );
    if (pending.outcome === "failed") return { error: `pick: ${pending.reason}` };

    const results: Array<{ batch: string; attempt: number; outcome: string; value?: unknown }> = [];
    const childRuns: string[] = [];
    let done = 0;
    let failed = 0;
    let blockedSince: number | null = null;
    let lastReset: { reset_at: number | null; blocked: readonly string[]; error: string | null } | null = null;

    const childPayload = (ids: readonly number[], attempt: number, probe = false) => ({
      ...(test
        ? { ids, attempt, ...paths, fake: payload.fake ?? {}, ...(payload.pool ? { pool: payload.pool } : {}) }
        : { ids, attempt, ...paths }),
      ...(probe ? { probe: true } : {}),
    });
    const took = (label: string, attempt: number, v: any, blocked: boolean = v.outcome === "usage_blocked") => {
      done += v.done;
      failed += v.failed;
      childRuns.push(v.run_id);
      results.push({ batch: label, attempt, outcome: blocked && v.outcome !== "usage_blocked" ? `${v.outcome} (probe: no answer)` : v.outcome, value: v });
      if (!blocked) blockedSince = null;
    };

    const usageWaitFor = (label: string, attempt: number) =>
      Effect.gen(function* () {
        const u = yield* step(
          `usage-reset-${label}-a${attempt}`,
          { returns: UsageReset },
          Effect.gen(function* () {
            // The clock and the reset time are read in this journaled step, so a replay sleeps the same sleep.
            const now = Math.floor(Date.now() / 1000);
            const logs: string[] = test && payload.provider_logs ? ["--provider-logs", payload.provider_logs] : [];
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

    const runBatch = (label: string, ids: readonly number[]) =>
      Effect.gen(function* () {
        let attempt = 1;
        let probe = false;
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
            continue;
          }
          if (v.outcome === "save_failed") {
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
            continue;
          }
          return null;
        }
      });

    for (let n = 0; n * BATCH < pending.value.length; n++) {
      const why = yield* runBatch(`batch-${n}`, pending.value.slice(n * BATCH, (n + 1) * BATCH));
      if (why) return { done, failed, stopped: why, results };
    }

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
  ...PathFields,
});
const TestParentPayload = Schema.Struct({
  ids: Schema.optional(Schema.Array(Schema.Number)),
  usage_wait: Schema.optional(Schema.String),
  ...PathFields,
  fake: Schema.optional(Fake),
  pool: Schema.optional(Schema.Number),
  provider_logs: Schema.optional(Schema.String),
});

workflow(
  "talk-meta",
  { version: 13, payload: ParentPayload, concurrency: 1, asks: { quality: "Talk metadata quality stop", save: "Talk metadata validate failed" } },
  parentBody(false, talkBatch),
);

//   t3 workflow start talk-meta-test --key <fresh> --input '{"work":"<dir from testwork>","python":"<venv>/bin/python",
//     "script":"<talk_metadata/driver.py>","t3_bin":"<path to t3>",
//     "usage_wait":"1 minute","fake":{"agent_fail_below_batch_attempt":2}}'
//   "provider_logs":"<dir>" points the usage wait's `usage-reset` at a folder holding a fake rate_limit_info.'
workflow(
  "talk-meta-test",
  { version: 13, payload: TestParentPayload, concurrency: 1, asks: { quality: "Talk metadata quality stop (test)", save: "Talk metadata validate failed (test)" } },
  parentBody(true, talkBatchTest),
);
