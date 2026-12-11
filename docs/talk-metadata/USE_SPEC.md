# Using the generated talk metadata

The generated talk metadata (`GENERATION_SPEC.md`) is published as release
`talk-metadata-generated-sci55-pv1`, but nothing reads it yet. This spec
covers getting it into the database, Weaviate and the MCP tools. It has two
aims: help search find the right talk and the right paragraph, and give the
agent better talk descriptions.

Out of scope:

- Church-first updates (new talks from the Church before SCI has them), which
  is a later goal.
- A separate vector for the likely questions (`questions_vec`, named vectors).
- Measuring search quality with a question set. The changes are accepted on
  technical grounds.

## 1. The data

The release has one record per General Conference talk: 5,911 talks, keyed
by SCI `talk_id`. SCI talk IDs held stable from release 53 to 55. The fields
used here:

| Field | Present | Use |
|---|---|---|
| `preview` | 5,005 | the talk's summary, where the Church has no summary |
| `kicker` | 3,739 | the talk's key line, where the Church has none |
| `topics` | 1,842 | topics for talks with none (about the talks before 1971) |
| `title` | 188 | a descriptive title for talks titled "Untitled" |
| `content_type` | all | sermon, brief_remarks, report, read_for_speaker, prayer, sustaining, other |
| `likely_questions` | all, ~6 per talk | `{q, evidence}`, where evidence is a paragraph number |
| `stories` | 5,472 talks, ~4 per talk | `{label, kind, paragraph, quote}` |
| `search_terms` | all, ~12 per talk | other words people might search with |
| `official_preview_kind`, `official_kicker_kind` | all | what kind of text the Church's preview and kicker are |

Haiku's paragraph numbers (`P1…Pn`) come from the same paragraph extractor,
in the same order, as the loader's `paragraph_number`, which also starts at
1. Story pointers were checked when the data was generated: each story's
quote appears in its paragraph. Question pointers were only checked to name a
paragraph that exists.

## 2. Download

A new step, `scripts/fetch_talk_metadata.py --version N`, works like
`fetch_sci.py`:

- **Release name:** `talk-metadata-generated-sci<N>-pv<V>`. `V` is pinned in
  config, starting at `TALK_METADATA_PROMPT_VERSION = 1`.
- **Source:** the release's public download URL on GitHub
  (`…/releases/download/<name>/<name>.tar.gz` and `SHA256SUMS`). No token is
  used; the repo is treated as public.
- **Check:** the tarball's sha256 must match `SHA256SUMS`, and the manifest's
  `sci_release` must equal N.
- **Unpacking:** the tarball unpacks under `$SCI_DB_DIR/talk-metadata/<name>/`
  through a temporary folder, rejecting unsafe paths, as `fetch_sci`
  does. A failed download or a bad archive leaves the existing folder as it
  was.
- **No re-download:** a published release is never replaced, so a folder that
  is already installed and verified is never downloaded again. `--force`
  downloads it anyway.
- **When to run it:** `setup_data.py talks` runs it after `fetch_sci`.
  `HOW_UPDATES_WORK.md` describes it.

**No release for N yet.** This is the normal case right after every new SCI
release, because generation needs SCI's text before it can run. The step
looks up the newest release below N with the same prompt version, using
GitHub's public release list (no token). It installs that release and says so.
If no release exists at all, the build runs without generated metadata (§3).

## 3. Build

`build.py` gains one step after the Church data and SCI fill-ins. It reads
the downloaded folder and writes the table `talk_generated` into the finished
`core.N.db`. The build stays offline. Neither the raw release nor the Church's
columns change.

- **One row per talk:** `talk_id`, the best-value columns and flags (§4),
  `content_type`, both versions of each best value (§4), and JSON columns for
  `likely_questions`, `stories` and `search_terms`.
- **Report:** the build report gains a `talk_metadata` section with the
  release name, the talks covered, generated values used per field, and
  talks in the db with no record (expected: 0).
- **Release for an earlier SCI version** (the normal case between a new SCI
  release and its metadata run):
  - Records are reused by `talk_id`. SCI talk IDs and text are stable from
    release to release.
  - Talks in N with no record (the newest conference's talks) keep their
    Church values and have no questions, stories or search terms. Their
    flags are false.
  - The report names the release used and counts reused talks and talks
    without a record, e.g. `sci55-pv1 used for SCI 56: 5,911 reused, 37
    without`.
  - The story-quote check at load (§5) is the tripwire for changed text. A
    nonzero miss count is worth looking at.
- **No release at all:** the table is created empty and the report says so.
  Everything else builds as before.
- **After a new SCI release:** generate metadata for the talks without a
  record, publish `talk-metadata-generated-sci<N>-pv<V>` with every talk, then
  rebuild and reload. That run is separate work, covered by the generation
  spec, not by this one.

## 4. Best value plus a generated flag

Each of `title`, `talk_preview`, `kicker` and `topics` holds the best
available value. A `<field>_generated` flag (`title_generated`,
`preview_generated`, `kicker_generated`, `topics_generated`) is true when
that value came from Haiku.

| Field | Church value used when | Otherwise |
|---|---|---|
| preview | its kind is `summary` (906 talks) | the generated summary. This covers previews that are `opening_lines`, `pull_quote`, `editorial_note` or `missing` (5,005 talks) |
| kicker | its kind is `quote` (2,155) | the generated kicker (3,739). Prayers and sustainings keep a null kicker |
| topics | the Church has any (4,069) | the generated topics (1,842) |
| title | it isn't "Untitled" | the generated title (188) |

Both versions are always kept, because generated metadata is there to
enhance search, and what is generated must stay marked as generated:

- the Church's originals as `church_title`, `church_preview`,
  `church_kicker` and `church_topics` (the topics as built);
- the record's generated values as `generated_title`, `generated_preview`,
  `generated_kicker` and `generated_topics`, whether or not they won (null or
  `[]` when Haiku wrote none). On SCI 55 + sci55-pv1 the release has 188
  titles, 5,005 previews, 3,739 kickers and 1,842 topic lists, and each one
  is also the value used.

They aren't searched, filtered, embedded or returned by any tool.

## 5. Weaviate

### Talk records

- `title`, `talk_preview`, `kicker` and `topics` hold the best values (§4).
  The four `*_generated` flags are new boolean properties.
- `content_type` is new, as text that can be filtered on.
- `likely_questions` (the question text only), `stories` (the labels) and
  `search_terms` are new text arrays, matched by keyword (BM25).
- `story_paragraphs` is new: an int array parallel to `stories`, not indexed.
  `get_talk` uses it.
- `story_paragraphs` holds a story's paragraph number only when its quote
  was found in that paragraph (see the story check below); otherwise 0, and
  `get_talk` shows that story's label without a number.
- `church_title`, `church_preview`, `church_kicker`, `church_topics` and the
  four `generated_*` values (§4) are stored but not indexed
  (`index_searchable` and `index_filterable` false).

### The talk vector

The talk vector is built from the best title, preview, kicker and topics:

```
<title>

<preview>
<kicker>
Topics: <topics>
```

Today it is title + preview + topics, whatever kind of text the preview is
(`loaders/shared_transforms.py:71`). One helper builds this text, and both
the loader and the search snippet (`server.py:109`) use it.

Every one of the 5,911 talks gets a real summary in its vector: the Church's
or Haiku's. Paragraph vectors don't change.

### Paragraph records

- `title_generated` is new: the talk's flag, so paragraph results can mark a
  generated title.
- `stories` and `likely_questions` are new text arrays, matched by keyword.
  They hold the story labels and questions that point to this paragraph.
  Paragraph search can then land on the exact passage, for example "trusting
  a leader's promise" reaching talk 1 ¶76.
  *Measured on SCI 55 (replica, 2026-12-10):* the pointers reach the
  paragraph only when search is limited to the generated field. Four story
  labels that share no word with their paragraph (so plain text search can't
  find it; prod, without `stories`, fails all four) each rank their paragraph
  1st with `query_properties=["stories"]` (`search.story_property.*`). In
  default paragraph search they rank it 6th, 15th, 34th and 50th by keyword,
  and 16th, 56th, 97th and outside the top 100 in hybrid search: paragraphs
  whose long text shares the label's words outscore the one-line field, and
  paragraph vectors don't include stories. The exact likely question for talk
  1 ¶76 behaves the same: rank 1 on `likely_questions` alone, 8th by keyword
  in default search, outside the top 20 in hybrid and vector search (keyword
  search also doesn't stem: "trusting" ≠ "trust"). The default-search cases
  are known_fail scenarios; making stories and questions count in default
  search (field weights, or them in the paragraph's embedded text) is a
  follow-up decision.
- **Story checks:** a story is attached only when its quote appears in that
  paragraph's loaded text. Otherwise it stays on the talk only, and the load
  summary counts it.
- **Questions:** a question is attached to its evidence paragraph when a
  record with that number exists.
- **Annotation paragraphs:** these are folded into the talk record and have
  no paragraph record. A pointer to one stays on the talk only.

The schema changes, so this needs a full reload (`run_pipeline.py --force`).

## 6. MCP tools

- **`search`, talk results:** add the `*_generated` flags (only when true) and
  `content_type`. No questions, story labels or search terms. Those exist to
  help search find things, not to be read. The snippet shows the best
  preview.
- **`search`, filtering:** a new `content_type` filter on talk search. Nothing
  is excluded by default. It describes a whole talk, so paragraph search
  doesn't get it.
- **`search`, paragraph results:** they gain `title_generated: true` when the
  talk's title is the generated one (absent otherwise). Decided by William
  after review (2026-12-10): a paragraph result shows the talk's title, so a
  generated one must be marked there too. `find_by_scripture` results carry
  the same flag.
- **`get_talk`:**
  - The header gains the preview, a "(descriptive title)" mark when
    `title_generated` is true, and `content_type`. A generated preview is
    labelled `Preview (generated summary):`.
  - It gains one line listing the talk's stories with paragraph numbers, such
    as `Stories: three men who walked 300 miles to conference (¶17); …`. A
    story whose quote wasn't found in its paragraph at load has no number.
  - Each paragraph is numbered `¶n`, using `paragraph_number`.
  - The output is for the agent to read and then present to the user.
- **Docstrings:** they say which values may be generated and that the agent
  should present them as summaries, not as the Church's words.

## 7. Checks

Each check is proven against the real release and the real db before it is
relied on:

- **Download:** a checksum mismatch, a wrong `sci_release`, unsafe paths and
  a missing release each leave the folder untouched. An installed release
  isn't downloaded again. With no release for N, the newest earlier one is
  installed (tested with a fake N = 56 against the real sci55 release).
- **Build:** `talk_generated` has 5,911 rows for SCI 55. The best-value counts
  match §4 (906 / 5,005 preview, 2,155 / 3,739 kicker, 4,069 / 1,842 topics,
  188 titles). Church columns are byte-identical before and after.
- **Best-value rules:** unit tests cover each kind, including prayers and
  sustainings with a null kicker.
- **Load:** talk and paragraph properties are present. Nearly all of the
  21,789 stories attach to their paragraph, with the actual count reported
  and the misses looked at, not assumed.
- **Server:** talk results carry the flags and `content_type`, and the
  `content_type` filter works. `get_talk` numbers its paragraphs, and its ¶
  numbers match the story pointers for talk 1 (sugar factory, ¶16).

## 8. Docs

- `ARCHITECTURE.md`: drop "Nothing in the build or the server reads it yet".
  Add the download step, the `talk_generated` table and the best-value rule.
- `HOW_UPDATES_WORK.md`: add the new step to the commands table and the build
  steps.
- `README.md`: describe what the tools now return.
