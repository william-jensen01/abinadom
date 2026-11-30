// talk-meta: talk metadata generation (lds-sci-mcp docs/talk-metadata/GENERATION_SPEC.md §7).
//   Parent `talk-meta` (concurrency 1) picks the pending talks and invokes one `talk-batch` child per 100.
//   Each child runs one Haiku agent per talk, 5 at a time, in the work folder, writes raw/<id>.json from
//   the typed result, and runs `talk_metadata.py validate`. Files in the work folder are the truth.
//   start (full run):  t3 workflow start talk-meta --input '{}' --key run-pv0
//   start (some ids):  t3 workflow start talk-meta --input '{"ids":[1158,2459,8844]}' --key smoke-pv0-1
//   Progress: talk_metadata.py report (not `t3 workflow show --json` in a loop).
// PYTHON and SCRIPT point at the talk-metadata/build worktree for the smoke test; after merge, point them at
// the main checkout: /srv/projects/lds-sci-mcp/scripts/talk_metadata.py and its venv's python.
import { execFile } from "node:child_process";
import { promises as fs } from "node:fs";
import * as path from "node:path";
import { createHash } from "node:crypto";

const { workflow, step, agent, invoke, sleep, ask, title } = T3;

const WORK = "/srv/projects/talk-metadata-work";
const PYTHON = "/home/wbjen/.local/share/virtualenvs/t3-0b1c9390-bc134aa9f0122073-JpEur9LU/bin/python";
const SCRIPT = "/home/wbjen/.t3/worktrees/lds-sci-mcp/t3-0b1c9390-bc134aa9f0122073/scripts/talk_metadata.py";
const T3_BIN = "/home/wbjen/.local/bin/t3";
const PV = 0; // prompt_version, matches talk_metadata.py
const BATCH = 100;
const GROUP = 5;
const MAX_USAGE_WAITS = 48; // 30 minutes each: a day

const HAIKU = { instanceId: "claudeAgent", model: "claude-haiku-5-5", options: [{ id: "effort", value: "high" }] };

// ---------------------------------------------------------------------------------------------------------
// §5 output schema (validate in talk_metadata.py checks the same shape plus every §4 check)
// ---------------------------------------------------------------------------------------------------------

const TalkResult = Schema.Struct({
  talk_id: Schema.Number,
  official_preview_kind: Schema.Literals(["summary", "pull_quote", "opening_lines", "editorial_note", "missing"]),
  official_kicker_kind: Schema.Literals(["quote", "editorial_note", "missing"]),
  content_type: Schema.Literals(["sermon", "sustaining", "report", "read_for_speaker", "brief_remarks", "other"]),
  content_type_reason: Schema.optional(Schema.NullOr(Schema.String)),
  read_for_speaker: Schema.Boolean,
  text_problems: Schema.Array(Schema.Literals(["garbled", "truncated", "multiple_speakers", "mostly_quotation"])),
  kicker: Schema.optional(Schema.NullOr(Schema.String)),
  kicker_source: Schema.optional(Schema.NullOr(Schema.String)),
  kicker_paragraphs: Schema.optional(Schema.Array(Schema.Number)),
  topics: Schema.optional(Schema.Array(Schema.String)),
  preview: Schema.optional(Schema.NullOr(Schema.String)),
  preview_paragraphs: Schema.optional(Schema.Array(Schema.Number)),
  likely_questions: Schema.Array(Schema.Struct({ q: Schema.String, evidence: Schema.Number })),
  stories: Schema.Array(
    Schema.Struct({
      label: Schema.String,
      kind: Schema.Literals(["personal", "family", "historical", "scriptural", "analogy", "other"]),
      paragraph: Schema.Number,
      quote: Schema.String,
    }),
  ),
  search_terms: Schema.Array(Schema.String),
  skipped: Schema.Record(Schema.String, Schema.String),
});

// ---------------------------------------------------------------------------------------------------------
// Helpers (kept in this file: a helper in lib/ needs a server restart)
// ---------------------------------------------------------------------------------------------------------

const execJson = (file: string, args: string[]) =>
  Effect.tryPromise({
    try: () =>
      new Promise<any>((resolve, reject) =>
        execFile(file, args, { maxBuffer: 64 << 20, timeout: 5 * 60_000 }, (err, stdout, stderr) => {
          if (err) return reject(new Error(`${path.basename(file)} ${args[0] ?? ""} failed: ${err.message}\n${stderr}`));
          try {
            resolve(JSON.parse(stdout));
          } catch (e) {
            reject(new Error(`not JSON from ${path.basename(file)}: ${stdout.slice(0, 500)}`));
          }
        }),
      ),
    catch: (e) => (e instanceof Error ? e : new Error(String(e))),
  });

const tm = (...args: string[]) => execJson(PYTHON, [SCRIPT, "--work", WORK, ...args]);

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

const brief = (prompt: string, id: number, errors: readonly string[]) =>
  [
    prompt.trimEnd(),
    "",
    "---",
    "",
    `Your talk: talk_id ${id}. Read \`inputs/${id}.json\` (${WORK}/inputs/${id}.json) and submit the result.`,
    ...(errors.length
      ? [
          "",
          "This is a retry. Your previous answer for this talk failed these checks; fix every one:",
          ...errors.map((e) => `- ${e}`),
        ]
      : []),
  ].join("\n");

const Setup = Schema.Struct({ prompt: Schema.String, prompt_sha256: Schema.String, started_at: Schema.String });
const Claim = Schema.Struct({ claimed: Schema.Array(Schema.Number), at: Schema.String });
const Hash = Schema.Struct({ sha256: Schema.String, files: Schema.Number });
const Validated = Schema.Array(
  Schema.Struct({
    talk_id: Schema.Number,
    status: Schema.String,
    errors: Schema.Array(Schema.String),
    attempt: Schema.optional(Schema.Number),
    retry: Schema.optional(Schema.Boolean),
    already: Schema.optional(Schema.Boolean),
  }),
);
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
  outcome: Schema.Literals(["done", "usage_blocked", "quality_stop"]),
  done: Schema.Number,
  failed: Schema.Number,
  reasons: Schema.Array(Schema.String),
  talks: Schema.Array(TalkLog),
  hashes: Schema.Array(HashLog),
});

// ---------------------------------------------------------------------------------------------------------
// Child: one batch of talk ids
// ---------------------------------------------------------------------------------------------------------

const talkBatch = workflow(
  "talk-batch",
  {
    version: 1,
    payload: Schema.Struct({ ids: Schema.Array(Schema.Number), attempt: Schema.Number }),
    returns: BatchResult,
  },
  Effect.fn(function* (payload, run) {
    yield* title(`talk-batch ${payload.ids[0] ?? ""}… (${payload.ids.length} talks, attempt ${payload.attempt})`);

    const setup = yield* step(
      "setup",
      { returns: Setup },
      Effect.gen(function* () {
        const manifest = yield* Effect.tryPromise(() => fs.readFile(`${WORK}/manifest.json`, "utf8")).pipe(Effect.map(JSON.parse));
        const prompt = yield* Effect.tryPromise(() => fs.readFile(`${WORK}/${manifest.prompt_file}`, "utf8"));
        const sha = createHash("sha256").update(Buffer.from(prompt, "utf8")).digest("hex");
        if (sha !== manifest.prompt_sha256) return yield* Effect.fail(new Error(`prompt hash ${sha} != manifest ${manifest.prompt_sha256}`));
        if (manifest.prompt_version !== PV) return yield* Effect.fail(new Error(`manifest prompt_version ${manifest.prompt_version} != ${PV}`));
        return { prompt, prompt_sha256: sha, started_at: new Date().toISOString() };
      }),
    );

    const talks: Array<typeof TalkLog.Type> = [];
    const hashes: Array<typeof HashLog.Type> = [];
    const reasons: string[] = [];
    let done = 0;
    let failed = 0;
    let validatedCount = 0;

    // One agent for one talk, then its raw file. A failed agent writes nothing: the talk stays pending.
    const oneTalk = (id: number, attempt: number, errors: readonly string[], startedAt: string) =>
      Effect.gen(function* () {
        const r = yield* agent.try(`talk-${id}-a${attempt}`, {
          project: WORK,
          brief: brief(setup.prompt, id, errors),
          returns: TalkResult,
          model: HAIKU,
          runtimeMode: "full-access",
          workspace: { type: "root" },
          timeout: "15 minutes",
          title: `talk ${id} a${attempt}`,
        });
        const thread: string | null = (r.thread as any)?.threadId ?? null;
        let written: { ended_at: string; model_actual: string | null } | null = null;
        if (r.outcome === "done") {
          const w = yield* step.try(
            `raw-${id}-a${attempt}`,
            { returns: RawWritten },
            Effect.gen(function* () {
              const ended_at = new Date().toISOString();
              const model_actual = thread ? yield* threadModel(thread) : null;
              yield* Effect.tryPromise(async () => {
                await writeAtomic(`${WORK}/raw/${id}.meta.json`, JSON.stringify({ attempt, thread_id: thread, run_id: run.id, started_at: startedAt, ended_at, model_actual }, null, 1));
                await writeAtomic(`${WORK}/raw/${id}.json`, JSON.stringify(r.value, null, 1));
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

    const runGroup = (label: string, jobs: Array<{ id: number; attempt: number; errors: readonly string[] }>) =>
      Effect.gen(function* () {
        const ids = jobs.map((j) => String(j.id));
        const before = yield* step.try(`hash-before-${label}`, { returns: Hash }, tm("hash", "--skip-written", ...ids));
        const startedAt = yield* step(`start-${label}`, { returns: Schema.String }, Effect.sync(() => new Date().toISOString()));
        const logs = yield* Effect.all(
          jobs.map((j) => oneTalk(j.id, j.attempt, j.errors, startedAt)),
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
        if (saved.outcome === "failed") reasons.push(`save-${label}: ${saved.reason}`);
        return { logs, verdicts };
      });

    const groups: number[][] = [];
    for (let i = 0; i < payload.ids.length; i += GROUP) groups.push(payload.ids.slice(i, i + GROUP));

    for (let g = 0; g < groups.length; g++) {
      const claim = yield* step.try(
        `claim-${g}`,
        { returns: Claim },
        tm("claim", "--run", run.id, ...groups[g].map(String)).pipe(Effect.map((c: any) => ({ claimed: c.claimed, at: new Date().toISOString() }))),
      );
      if (claim.outcome === "failed") {
        reasons.push(`claim-${g}: ${claim.reason}`);
        continue;
      }
      if (claim.value.claimed.length === 0) continue;

      const first = yield* runGroup(`${g}`, claim.value.claimed.map((id) => ({ id, attempt: 1, errors: [] as string[] })));
      if (first.logs.every((l) => l.agent === "failed")) {
        return { outcome: "usage_blocked" as const, done, failed, reasons: [...reasons, ...first.logs.map((l) => `${l.id}: ${l.reason}`)], talks, hashes };
      }

      // One retry for a talk that failed our checks, with the errors in the brief (§3).
      const retry = first.verdicts.filter((v) => v.status === "failed" && v.retry);
      let finalVerdicts = first.verdicts.filter((v) => !(v.status === "failed" && v.retry));
      if (retry.length) {
        const second = yield* runGroup(`${g}-retry`, retry.map((v) => ({ id: v.talk_id, attempt: 2, errors: v.errors })));
        finalVerdicts = [...finalVerdicts, ...second.verdicts];
      }
      for (const v of finalVerdicts) {
        if (v.status === "final") done++;
        if (v.status === "failed") {
          failed++;
          reasons.push(`${v.talk_id}: ${v.errors.join("; ")}`);
        }
        if (v.status === "final" || v.status === "failed") validatedCount++;
      }
      if (validatedCount >= 10 && failed / validatedCount > 0.2) {
        return { outcome: "quality_stop" as const, done, failed, reasons, talks, hashes };
      }
    }
    return { outcome: "done" as const, done, failed, reasons, talks, hashes };
  }),
);

// ---------------------------------------------------------------------------------------------------------
// Parent: pick pending talks, one child per 100
// ---------------------------------------------------------------------------------------------------------

workflow(
  "talk-meta",
  {
    version: 1,
    payload: Schema.Struct({ ids: Schema.optional(Schema.Array(Schema.Number)) }),
    concurrency: 1,
    asks: { quality: "Talk metadata quality stop" },
  },
  Effect.fn(function* (payload, run) {
    yield* title(payload.ids ? `talk-meta pv${PV}: ${payload.ids.length} chosen talks` : `talk-meta pv${PV}: all pending`);
    const pending = yield* step.try(
      "pick",
      { returns: Schema.Array(Schema.Number) },
      payload.ids ? tm("next", "--ids", ...payload.ids.map(String)) : tm("next"),
    );
    if (pending.outcome === "failed") return { error: `pick: ${pending.reason}` };
    const batches: number[][] = [];
    for (let i = 0; i < pending.value.length; i += BATCH) batches.push(pending.value.slice(i, i + BATCH));

    const results: Array<{ batch: number; attempt: number; outcome: string; value?: unknown }> = [];
    let done = 0;
    let failed = 0;
    for (let n = 0; n < batches.length; n++) {
      for (let attempt = 1; attempt <= MAX_USAGE_WAITS + 1; attempt++) {
        const ended = yield* invoke(`batch-${n}-a${attempt}`, talkBatch, { ids: batches[n], attempt }, {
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
        if (v.outcome === "usage_blocked") {
          yield* sleep(`usage-wait-${n}-a${attempt}`, "30 minutes");
          continue; // same batch again; talks already in final/ are skipped by claim
        }
        if (v.outcome === "quality_stop") {
          const answer = yield* ask(`quality-${n}`, {
            title: `Talk metadata batch ${n}: ${v.failed} of ${v.done + v.failed} talks failed their checks. Continue?`,
            choices: ["continue", "stop"],
            kind: "quality",
            data: { reasons: v.reasons.slice(0, 30) },
          });
          if (Option.isNone(answer) || answer.value.choice === "stop") {
            return { done, failed, stopped: `quality stop at batch ${n}`, results };
          }
        }
        break;
      }
    }
    return { done, failed, results };
  }),
);
