// talk-meta: talk metadata generation (lds-sci-mcp docs/talk-metadata/GENERATION_SPEC.md §7).
//   Parent `talk-meta` (concurrency 1) picks the pending talks and invokes one `talk-batch` child per 100.
//   Each child runs one Haiku agent per talk, 5 at a time, in the work folder, writes raw/<id>.json from
//   the typed result, and runs `talk_metadata.py validate`. Files in the work folder are the truth.
//   start (full run):  t3 workflow start talk-meta --input '{}' --key run-pv4
//   start (some ids):  t3 workflow start talk-meta --input '{"ids":[1158,2459,8844]}' --key pilot-pv4-1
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
const WORKS = [WORK, CONTROL_WORK]; // the folders talk-meta / talk-batch accept as `work`
const PYTHON = "/home/wbjen/.local/share/virtualenvs/lds-sci-mcp-xl04c7JH/bin/python";
const SCRIPT = "/srv/projects/lds-sci-mcp-talk-metadata/scripts/talk_metadata.py";
const SCI_DB_DIR = "/srv/projects/lds-sci-mcp/db"; // only `prepare`/`labels`/`sample` open the dbs; none run here
const SCRIPT_API = 5; // talk_metadata.py `version` api: claim's jobs carry `generate`, which picks each talk's `returns` schema
const T3_BIN = "/home/wbjen/.local/bin/t3";
const PV = 4; // prompt_version, matches talk_metadata.py
const BATCH = 100;
const GROUP = 5;
const MAX_USAGE_WAITS = 48; // usage waits in a row (30 minutes each: a day) before the run stops
const USAGE_WAIT = "30 minutes";

// What a failed agent.try carries as `reason` (T3 0.1.14 server): "the agent's turn was cut short: <detail>",
// "the agent's turn was stopped: <detail>", "the agent could not be started: <detail>", or "the agent did not
// return a result…". On a usage limit the Claude provider's detail is "Claude API rate limit reached. Try again
// later.", "API Error: Request rejected (429) …", or Claude Code's own "…hit your limit…" line; an overloaded
// API (529) is waited out the same way. A timeout reads "it was not done after 15m".
const USAGE_RE = /rate.?limit|usage.?limit|hit your (?:\w+ )?limit|limit reached|\b429\b|\b529\b|overloaded|resets? (?:at|in)\b/i;
const looksLikeUsage = (reason: string | null | undefined) => USAGE_RE.test(reason ?? "");

const HAIKU = { instanceId: "claudeAgent", model: "claude-haiku-5-5", options: [{ id: "effort", value: "high" }] };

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

const execJson = (file: string, args: string[]) =>
  Effect.tryPromise({
    try: () =>
      new Promise<any>((resolve, reject) =>
        execFile(
          file,
          args,
          { maxBuffer: 64 << 20, timeout: 5 * 60_000, env: { ...process.env, SCI_DB_DIR } },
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

const writeAtomic = async (file: string, data: string) => {
  await fs.mkdir(path.dirname(file), { recursive: true });
  const tmp = `${path.dirname(file)}/.${path.basename(file)}.${process.pid}.${Date.now()}.tmp`;
  await fs.writeFile(tmp, data, "utf8");
  await fs.rename(tmp, file);
};

// The model the thread was created with, as T3 reports it (catches a quiet switch to a fallback model).
const threadModel = (threadId: string) =>
  Effect.promise(
    () =>
      new Promise<string | null>((resolve) =>
        execFile(T3_BIN, ["thread", "show", threadId, "--json", "--messages", "0"], { maxBuffer: 16 << 20, timeout: 60_000 }, (err, stdout) => {
          if (err) return resolve(null);
          try {
            resolve(JSON.parse(stdout)?.thread?.model ?? null);
          } catch {
            resolve(null);
          }
        }),
      ),
  );

// A retry carries the previous answer and asks for only the named fixes: without it, 6160's retry dropped a
// preview it had on try 1, and 525's retry broke a search term that had passed (pilot, prompt_version 0).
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
});
// validated: answers a failed save left in raw/, which claim validates before claiming (counted like a save's)
const Claim = Schema.Struct({ jobs: Schema.Array(Job), skipped: Schema.Record(Schema.String, Schema.String), validated: Schema.Array(Verdict), at: Schema.String });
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
});
const HashLog = Schema.Struct({ group: Schema.String, before: Schema.String, after: Schema.String, same: Schema.Boolean });

const BatchResult = Schema.Struct({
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
  bad_ids: Schema.optional(Schema.Array(Schema.Number)), // these answers fail our checks (search_terms ["faith"])
  bad_attempts: Schema.optional(Schema.Number), // ...on talk attempts up to N (default 2: both tries)
  retry_fail_ids: Schema.optional(Schema.Array(Schema.Number)), // these agents fail outright on talk attempt 2…
  retry_fail_reason: Schema.optional(Schema.Literals(["usage", "timeout"])), // …with this reason (default timeout)…
  retry_fail_below_batch_attempt: Schema.optional(Schema.Number), // …while batch attempt < N (default always)
  answers: Schema.optional(Schema.Record(Schema.String, Schema.Unknown)), // id -> this answer instead of fake/<id>.json
});
// The fake's failures read like the real ones (see USAGE_RE).
const FAKE_USAGE = "the agent's turn was cut short: Claude API rate limit reached. Try again later. (fake agent)";
const FAKE_TIMEOUT = "the agent's turn was stopped: it was not done after 15m (fake agent)";

const BatchPayload = Schema.Struct({ ids: Schema.Array(Schema.Number), attempt: Schema.Number, work: Schema.optional(Schema.String) });
const TestBatchPayload = Schema.Struct({
  ids: Schema.Array(Schema.Number),
  attempt: Schema.Number,
  work: Schema.String,
  script: Schema.String,
  fake: Fake,
});

// ---------------------------------------------------------------------------------------------------------
// Child: one batch of talk ids
// ---------------------------------------------------------------------------------------------------------

const batchBody = (test: boolean) =>
  Effect.fn(function* (payload: any, run: { id: string }) {
    const work: string = test ? payload.work : (payload.work ?? WORK);
    if (test && WORKS.includes(path.resolve(work))) {
      return { outcome: "done" as const, done: 0, failed: 0, reasons: [`talk-batch-test refuses the real work folder ${work}`], skipped: {}, talks: [], hashes: [] };
    }
    if (!test && !WORKS.includes(path.resolve(work))) {
      return { outcome: "done" as const, done: 0, failed: 0, reasons: [`talk-batch only runs in ${WORKS.join(" or ")}, not ${work}`], skipped: {}, talks: [], hashes: [] };
    }
    const tm = tmIn(test ? (payload.script ?? SCRIPT) : SCRIPT, work);
    yield* title(
      `${test ? "talk-batch-test" : "talk-batch"}${path.resolve(work) === CONTROL_WORK ? " (topics control)" : ""} ${payload.ids[0] ?? ""}… (${payload.ids.length} talks, attempt ${payload.attempt})`,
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
    let done = 0;
    let failed = 0;
    let validatedCount = 0;

    // The agent for one talk: Haiku, or in the test workflow the fake. Both give agent.try's shape.
    const runAgent = (job: JobT) => {
      const { id, attempt, errors, previous } = job;
      const returns = talkResult(job.generate);
      if (!test) {
        // The agents always run in the WORK project (the registered T3 project); the brief names the input by
        // its absolute path, so a control run's agents read the control folder's input.
        return agent.try(`talk-${id}-a${attempt}`, {
          project: WORK,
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
      return step
        .try(
          `talk-${id}-a${attempt}`,
          { returns },
          Effect.gen(function* () {
            if (fake.agent_fail_below_batch_attempt && payload.attempt < fake.agent_fail_below_batch_attempt) {
              return yield* Effect.fail(new Error(FAKE_USAGE));
            }
            if ((fake.agent_fail_ids ?? []).includes(id)) return yield* Effect.fail(new Error(FAKE_TIMEOUT));
            if (
              attempt >= 2 &&
              (fake.retry_fail_ids ?? []).includes(id) &&
              payload.attempt < (fake.retry_fail_below_batch_attempt ?? Infinity)
            ) {
              return yield* Effect.fail(new Error(fake.retry_fail_reason === "usage" ? FAKE_USAGE : FAKE_TIMEOUT));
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
        )
        .pipe(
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
              const model_actual = thread ? yield* threadModel(thread) : null;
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

    const runGroup = (label: string, jobs: ReadonlyArray<JobT>) =>
      Effect.gen(function* () {
        const ids = jobs.map((j) => String(j.id));
        const before = yield* step.try(`hash-before-${label}`, { returns: Hash }, tm("hash", "--skip-written", ...ids));
        const startedAt = yield* step(`start-${label}`, { returns: Schema.String }, Effect.sync(() => new Date().toISOString()));
        const logs = yield* Effect.all(
          jobs.map((j) => oneTalk(j, startedAt)),
          { concurrency: GROUP },
        );
        const after = yield* step.try(`hash-after-${label}`, { returns: Hash }, tm("hash", "--skip-written", ...ids));
        if (before.outcome === "done" && after.outcome === "done") {
          hashes.push({ group: label, before: before.value.sha256, after: after.value.sha256, same: before.value.sha256 === after.value.sha256 });
        }
        const saved = yield* step.try(`save-${label}`, { returns: Validated }, tm("validate", ...ids));
        const verdicts = saved.outcome === "done" ? saved.value : [];
        for (const l of logs) {
          const v = verdicts.find((x) => x.talk_id === l.id);
          talks.push({ ...l, status: v ? v.status : null });
        }
        const saveFailed = saved.outcome === "failed" ? `save-${label}: ${saved.reason}` : null;
        if (saveFailed) reasons.push(saveFailed);
        // A talk with no raw/ file (its agent failed outright, or writing raw/ failed) left its claim behind; drop
        // it so the next attempt (a new run) can start the talk at once instead of waiting 30 minutes for the claim
        // to go stale. An outright failure that isn't a usage limit also counts against the talk: at 2 it's parked,
        // so one talk that always times out can't hold up the run.
        const lost = logs.filter((l) => l.ended_at === null);
        const counted = logs.filter((l) => l.agent === "failed" && !looksLikeUsage(l.reason));
        if (lost.length || counted.length) {
          const rel = yield* step.try(
            `release-${label}`,
            { returns: Schema.Struct({ released: Schema.Array(Schema.Number), parked: Schema.Array(Schema.Number) }) },
            tm(
              "release", "--run", run.id, ...lost.map((l) => String(l.id)),
              "--count-failure", ...counted.map((l) => String(l.id)),
              "--reason", counted.map((l) => `${l.id}: ${l.reason}`).join(" | ").slice(0, 400),
            ).pipe(Effect.map((r: any) => ({ released: r.released, parked: r.parked }))),
          );
          if (rel.outcome === "failed") reasons.push(`release-${label}: ${rel.reason}`);
          else if (rel.value.parked.length) reasons.push(`parked after 2 outright agent failures: ${rel.value.parked.join(", ")}`);
        }
        // The run's log on disk, for `talk_metadata.py report` (agent failures, wall time). Written outside the
        // hash window of any group.
        yield* step.try(
          `log-${label}`,
          { returns: Schema.Void },
          Effect.tryPromise(() =>
            writeAtomic(`${work}/runs/${run.id}.json`, JSON.stringify({ run_id: run.id, ids: payload.ids, attempt: payload.attempt, talks, hashes, reasons, skipped, updated_at: new Date().toISOString() }, null, 1)),
          ),
        );
        return { logs, verdicts, saveFailed };
      });

    const groups: number[][] = [];
    for (let i = 0; i < payload.ids.length; i += GROUP) groups.push(payload.ids.slice(i, i + GROUP));

    // After a failed save the group's answers wait in raw/ under this run's claims. Drop the claims so the next
    // attempt's claim validates those answers at once (a fresh claim from another run would make it skip them).
    const releaseAfterSaveFailed = (label: string, ids: number[]) =>
      step.try(`release-raw-${label}`, { returns: Schema.Unknown }, tm("release", "--run", run.id, "--with-raw", ...ids.map(String))).pipe(
        Effect.tap((r: any) => Effect.sync(() => { if (r.outcome === "failed") reasons.push(`release-raw-${label}: ${r.reason}`); })),
      );

    // Usage ran out: a failed agent whose reason looks like a usage or rate limit, or every agent of a round
    // failed and there were at least 2. One talk that times out on its own (a group of one, e.g. 1267) is not
    // evidence; it's counted against the talk instead and parked at 2.
    const usageBlocked = (logs: ReadonlyArray<{ agent: string; reason: string | null }>) =>
      logs.some((l) => l.agent === "failed" && looksLikeUsage(l.reason)) ||
      (logs.length >= 2 && logs.every((l) => l.agent === "failed"));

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

    for (let g = 0; g < groups.length; g++) {
      const claim = yield* step.try(
        `claim-${g}`,
        { returns: Claim },
        tm("claim", "--run", run.id, ...groups[g].map(String)).pipe(Effect.map((c: any) => ({ jobs: c.jobs, skipped: c.skipped, validated: c.validated ?? [], at: new Date().toISOString() }))),
      );
      if (claim.outcome === "failed") {
        reasons.push(`claim-${g}: ${claim.reason}`);
        continue;
      }
      Object.assign(skipped, claim.value.skipped);
      // A failed one that this claim gives a retry job is counted when its retry is validated, not twice.
      count(claim.value.validated.filter((v) => !claim.value.jobs.some((j) => j.id === v.talk_id)));
      if (claim.value.jobs.length === 0) continue;

      const first = yield* runGroup(`${g}`, claim.value.jobs);
      // validate failed: its talks are still in raw/ with no verdict, so this child can't count them. (If it died
      // partway, talks it already moved to final/ go uncounted in this run's totals; `report` stays right.) Stop and let
      // the parent ask a person (the pilot's save-9 crash ended "done" and left 3 talks uncounted). The next
      // attempt's claim validates the waiting raw/ files first.
      if (first.saveFailed) {
        yield* releaseAfterSaveFailed(`${g}`, claim.value.jobs.map((j) => j.id));
        return { outcome: "save_failed" as const, done, failed, reasons, skipped, talks, hashes };
      }
      if (usageBlocked(first.logs)) {
        return { outcome: "usage_blocked" as const, done, failed, reasons: [...reasons, ...first.logs.filter((l) => l.agent === "failed").map((l) => `${l.id}: ${l.reason}`)], skipped, talks, hashes };
      }

      // One retry for a talk that failed our checks in this round, with the errors in the brief (§3). A verdict
      // marked `already` is an old record (this round's agent wrote nothing), so it isn't retried here: retrying
      // it would repeat its step name. Validate drops claims, so the retry round claims its talks again.
      const retryIds = first.verdicts.filter((v) => v.status === "failed" && v.retry && !v.already).map((v) => v.talk_id);
      let roundVerdicts = first.verdicts.filter((v) => !retryIds.includes(v.talk_id));
      if (retryIds.length) {
        const reclaim = yield* step.try(
          `claim-${g}-retry`,
          { returns: Claim },
          tm("claim", "--run", run.id, ...retryIds.map(String)).pipe(Effect.map((c: any) => ({ jobs: c.jobs, skipped: c.skipped, validated: c.validated ?? [], at: new Date().toISOString() }))),
        );
        if (reclaim.outcome === "failed") reasons.push(`claim-${g}-retry: ${reclaim.reason}`);
        else {
          Object.assign(skipped, reclaim.value.skipped);
          if (reclaim.value.jobs.length) {
            const second = yield* runGroup(`${g}-retry`, reclaim.value.jobs);
            roundVerdicts = [...roundVerdicts, ...second.verdicts];
            if (second.saveFailed) {
              yield* releaseAfterSaveFailed(`${g}-retry`, reclaim.value.jobs.map((j) => j.id));
              count(roundVerdicts);
              return { outcome: "save_failed" as const, done, failed, reasons, skipped, talks, hashes };
            }
            if (usageBlocked(second.logs)) {
              count(roundVerdicts);
              return { outcome: "usage_blocked" as const, done, failed, reasons: [...reasons, ...second.logs.filter((l) => l.agent === "failed").map((l) => `${l.id}: ${l.reason}`)], skipped, talks, hashes };
            }
          }
        }
      }
      count(roundVerdicts);
      // Quality stop (§7): more than 20% of the talks validated in this run failed their checks, from 10 on.
      if (validatedCount >= 10 && failed / validatedCount > 0.2) {
        return { outcome: "quality_stop" as const, done, failed, reasons, skipped, talks, hashes };
      }
    }
    return { outcome: "done" as const, done, failed, reasons, skipped, talks, hashes };
  });

const talkBatch = workflow("talk-batch", { version: 7, payload: BatchPayload, returns: BatchResult }, batchBody(false));
const talkBatchTest = workflow("talk-batch-test", { version: 6, payload: TestBatchPayload, returns: BatchResult }, batchBody(true));

// ---------------------------------------------------------------------------------------------------------
// Parent: pick pending talks, one child per 100
// ---------------------------------------------------------------------------------------------------------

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
    const pending = yield* step.try(
      "pick",
      { returns: Schema.Array(Schema.Number) },
      Effect.gen(function* () {
        const v: any = yield* tm("version");
        if (!(v.api >= SCRIPT_API)) return yield* Effect.fail(new Error(`${script} reports api ${v.api}; this workflow needs ${SCRIPT_API}. Pull the worktree.`));
        const next: any = yield* (payload.ids ? tm("next", "--ids", ...payload.ids.map(String)) : tm("next"));
        return next as number[];
      }),
    );
    if (pending.outcome === "failed") return { error: `pick: ${pending.reason}` };
    const batches: number[][] = [];
    for (let i = 0; i < pending.value.length; i += BATCH) batches.push(pending.value.slice(i, i + BATCH));

    const results: Array<{ batch: number; attempt: number; outcome: string; value?: unknown }> = [];
    let done = 0;
    let failed = 0;
    let waitsInRow = 0; // usage waits since the last child that wasn't usage_blocked
    for (let n = 0; n < batches.length; n++) {
      let attempt = 1;
      for (;;) {
        const childPayload = test
          ? { ids: batches[n], attempt, work, script, fake: payload.fake ?? {} }
          : { ids: batches[n], attempt, work };
        const ended = yield* invoke(`batch-${n}-a${attempt}`, child, childPayload, {
          key: `${run.id}/pv${PV}/batch-${n}/a${attempt}/`,
        });
        if (ended.outcome !== "completed") {
          results.push({ batch: n, attempt, outcome: ended.outcome, value: ended.reason });
          return { done, failed, stopped: `batch ${n}: ${ended.outcome}`, results };
        }
        const v = ended.value;
        done += v.done;
        failed += v.failed;
        results.push({ batch: n, attempt, outcome: v.outcome, value: v });
        if (v.outcome !== "usage_blocked") waitsInRow = 0;
        if (v.outcome === "usage_blocked") {
          if (++waitsInRow > MAX_USAGE_WAITS) return { done, failed, stopped: `batch ${n}: usage still blocked after ${MAX_USAGE_WAITS} waits in a row`, results };
          yield* sleep(`usage-wait-${n}-a${attempt}`, usageWait);
          attempt++;
          continue; // the same batch again; talks already in final/ are skipped by claim
        }
        if (v.outcome === "save_failed") {
          // validate failed inside the child: its talks wait in raw/. A person decides; continue runs the same
          // batch again, whose claim validates the waiting raw/ first.
          const answer = yield* ask(`save-${n}-a${attempt}`, {
            title: `Talk metadata batch ${n}: validate failed (${v.reasons.filter((r: string) => r.startsWith("save-")).length} save step). Continue?`,
            choices: ["continue", "stop"],
            kind: "save",
            data: { batch: n, attempt, reasons: v.reasons.slice(-10) },
          });
          if (Option.isNone(answer) || answer.value.choice === "stop") {
            return { done, failed, stopped: `save failed at batch ${n}`, results };
          }
          attempt++;
          continue;
        }
        if (v.outcome === "quality_stop") {
          const answer = yield* ask(`quality-${n}-a${attempt}`, {
            title: `Talk metadata batch ${n}: ${v.failed} of ${v.done + v.failed} talks failed their checks. Continue?`,
            choices: ["continue", "stop"],
            kind: "quality",
            data: { batch: n, attempt, reasons: v.reasons.slice(0, 30) },
          });
          if (Option.isNone(answer) || answer.value.choice === "stop") {
            return { done, failed, stopped: `quality stop at batch ${n}`, results };
          }
          attempt++;
          continue; // the rest of the same batch, counting afresh; finished and exhausted talks are skipped by claim
        }
        break;
      }
    }
    return { done, failed, results };
  });

const ParentPayload = Schema.Struct({
  ids: Schema.optional(Schema.Array(Schema.Number)),
  usage_wait: Schema.optional(Schema.String),
  work: Schema.optional(Schema.String), // WORK (default) or CONTROL_WORK (§6 topics control)
});
const TestParentPayload = Schema.Struct({
  ids: Schema.optional(Schema.Array(Schema.Number)),
  usage_wait: Schema.optional(Schema.String),
  work: Schema.String,
  script: Schema.optional(Schema.String),
  fake: Schema.optional(Fake),
});

workflow(
  "talk-meta",
  { version: 7, payload: ParentPayload, concurrency: 1, asks: { quality: "Talk metadata quality stop", save: "Talk metadata validate failed" } },
  parentBody(false, talkBatch),
);

// Plumbing tests only: the parent and child bodies above with a fake agent, in a throwaway work folder.
//   t3 workflow start talk-meta-test --key <fresh> --input '{"work":"<dir from testwork>","script":"<talk_metadata.py>",
//     "usage_wait":"1 minute","fake":{"agent_fail_below_batch_attempt":2}}'
workflow(
  "talk-meta-test",
  { version: 6, payload: TestParentPayload, concurrency: 1, asks: { quality: "Talk metadata quality stop (test)", save: "Talk metadata validate failed (test)" } },
  parentBody(true, talkBatchTest),
);
