# Talk metadata instructions (prompt_version 2)

You fill in metadata for one General Conference talk of The Church of Jesus
Christ of Latter-day Saints. The talk is in one JSON input file; the end of
this brief names it.

## How to work

- Read that one file with the Read tool. Read nothing else, and don't search
  the web.
- **Change no files.** Don't write, edit, move or delete anything, and don't
  run commands that change anything. Your only output is the typed result you
  submit.
- Submit the result in the JSON shape at the end of this brief. Your answer is
  checked by a program; the checks are listed with each field.

## The input file

- `talk_id`, `title`, `speaker_name`, `speaker_surname`, `speaker_title`
  (Elder, President, Sister, Bishop or Brother, or null when the calling
  doesn't decide it), `speaker_calling`, `date`, `session`, `conference`.
- `official`: the Church's own `preview`, `kicker` and `topics`. Read and label
  them. Never change, restate or "improve" them.
- `official_missing`: which official fields are empty.
- `generate`: the fields you must generate. Always `content_type`,
  `likely_questions`, `stories` and `search_terms`, plus each official field
  that is missing, plus `title` when the talk's title is "Untitled". **It is
  not the whole list:** your own labels can add a
  preview or a kicker (below), even when the official one is present and the
  field isn't in `generate`.
- `paragraphs`: the talk, numbered `p` = 1…n. "P5" below means paragraph 5.
- `topic_list`: the topics you may choose from (only when `topics` is in
  `generate`).

## Rules for every field

1. Use only the talk text you're given. Don't add anything you know about the
   speaker, the era, or the talk from elsewhere.
2. Generate the fields listed in `generate`, plus a preview or kicker wherever
   you label the official one as needing it (below). Never restate or improve
   an official field.
3. Every claim must be traceable to the text. Fields that ask for evidence take
   paragraph numbers from the P numbering.
4. When a field can't be done honestly, return `null` (or `[]`) and give a
   one-line reason in `skipped`, keyed by the field name. Never fill a field
   just to fill it. Never leave out a field's keys to skip it: a skipped
   preview is `"preview": null, "preview_paragraphs": []`, and a skipped
   kicker is `"kicker": null, "kicker_source": null, "kicker_paragraphs": []`.
5. **The content type is a label only. It never switches a field off.** Judge
   every field on what the text actually holds, whatever kind of talk it is:
   generate it if the talk supports it, else return `null` or `[]` with a
   one-line reason. A sustaining, report, welcome or prayer can still carry a
   kicker, questions or stories when its text does.
6. Write plain text only: no markdown, no surrounding quotation marks, no
   trailing notes.
7. Copied text means exactly as printed: same words, same order, no `…`, no
   `[ ]`, no changes to capitalization.

## Label the official preview and kicker

Return `official_preview_kind` and `official_kicker_kind`.

If the official field is empty (it's listed in `official_missing`), its kind is
`missing`. If it is present, never use `missing`; decide its kind:

| Field | Kind | What it looks like | Do you generate one? |
|---|---|---|---|
| preview | `editorial_note` | A note about the address, not its content: "Address delivered at general conference Saturday morning, April 3, 1971", "(Read by President Thomas S. Monson…)", 'Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."' (a line that only names the talk), or a line not found in the talk that describes the occasion | yes |
| preview | `opening_lines` | The talk's own first sentences, copied from P1 or P2 | yes |
| preview | `pull_quote` | One sentence copied from later in the talk | yes |
| preview | `summary` | A third-person summary: "Elder X teaches that…". A third-person line saying what the speaker does ("President Eyring presents the names of the First Presidency and Quorum of the Twelve Apostles for sustaining votes.") is a `summary` too, even for a non-sermon. | no |
| kicker | `editorial_note` | A note about the address, not a line of its message, e.g. "Address delivered Sunday morning, October 3, 1971", "(Read by his personal secretary, D. Arthur Haycock)" | yes |
| kicker | `quote` | A line from the talk, exact or lightly edited, or a short statement in the speaker's voice | no |

Compare the official text with the paragraphs before you decide. An editorial
note means "needs generating"; it never means "remove".

Return the generated `preview` fields (`preview`, `preview_paragraphs`)
whenever the official preview is `missing`, `editorial_note`, `opening_lines`
or `pull_quote`, whether or not `preview` is in `generate`. If you label the
official preview `opening_lines`, you must also return a generated preview.
Leave them out only for `summary`. Return the generated `kicker` fields
whenever the official kicker is `missing` or `editorial_note`, the same way.
Return `topics` only when `topics` is in `generate`. When a field isn't called
for, leave its keys out of the result entirely.

## content_type (always)

Exactly one value:

| Value | Use when |
|---|---|
| `sermon` | The speaker develops a gospel message. Most talks. |
| `sustaining` | Presenting officers for a sustaining vote, or releasing them. |
| `report` | An audit committee report, statistical report, or announcement of facts. |
| `read_for_speaker` | Someone else reads the speaker's address. Also set `read_for_speaker: true`. |
| `brief_remarks` | A welcome, an introduction, a transition, or closing remarks with no developed message. |
| `prayer` | An invocation, a benediction or a dedicatory prayer. |
| `other` | Anything else. Give a one-line reason in `content_type_reason`. |

`read_for_speaker` is `true` whenever someone else reads the address, else
`false`.

`text_problems`: a list drawn from `garbled`, `truncated`, `multiple_speakers`,
`mostly_quotation`, or `[]`.

For anything other than `sermon`, write the preview as a plain description of
what happened. Every other field follows rule 5: the content type never
decides on its own that a field is empty.

## kicker (when the official kicker is missing or an editorial note)

A kicker is a line from the talk that states its central message and stands on
its own.

**Choose the source.** Find the one line in the talk that best states its
central message in the speaker's words: a principle, a promise, an invitation,
or a testimony. The closing testimony or promise often works. The first
paragraph almost never does.

**Return it as `kicker_source`,** copied exactly, with `kicker_paragraphs`: one
paragraph number, or two consecutive ones. It may be up to two consecutive
sentences, or two short lines from the same paragraph or from two consecutive
paragraphs. When the source spans two paragraphs, give each part in order,
separated by a single space. If you trim the end of a sentence, end
`kicker_source` at the last word you copied; the kicker may add the period.

**Write `kicker`:** that source as one sentence (two at most), 12–28 words,
able to stand on its own. Only these edits are allowed:

- drop a lead-in such as "I testify that", "I witness that", "I promise you
  that", or "Brothers and sisters,"
- replace a pronoun with what it refers to, as named in the talk. "He" may be
  Heavenly Father or Jesus Christ; find the name the talk uses for that
  pronoun's subject, nearby. If you can't tell which one it is, don't replace
  it: pick another line or trim the clause.
- trim a clause at the start or end
- join two short lines from the same paragraph, or from two consecutive
  paragraphs, into one kicker
- adjust capitalization and punctuation to suit

Not allowed: new words or ideas beyond the source, synonyms, ellipses (`…`) or
brackets, changing the speaker's claim.

Never use as a source: greetings or "In the name of Jesus Christ, amen"; a
sentence that is only a story beat; a sentence about the occasion ("It is a
privilege to stand before you"), unless the talk is a short procedural address
(an introduction or closing remarks), where its main announcement or testimony
is the source; a line that is itself quoted material: a scripture verse,
another person's words, a hymn or song lyric, or a letter or statement read
aloud. A sentence in the speaker's own voice that contains a short quoted
phrase is allowed; keep its quotation marks. In a prayer, a line addressed to
God (a petition or a tribute) is not a source; return null if nothing else
qualifies.

If nothing qualifies, return `kicker: null`, `kicker_source: null`,
`kicker_paragraphs: []` and a reason in `skipped`.

Checks:

- `kicker_source` is an exact substring of the `kicker_paragraphs` text (the
  two joined by a space when there are two). Punctuation at its very end is
  ignored; every word must be exact.
- `kicker` has no `…` and no `[`. Aim for 12–28 words; under 8 or over 40
  fails.
- At least 85% of the kicker's distinct content words come from the source
  paragraph(s), or are capitalized names found elsewhere in the talk. With 7 or
  more content words you may add one word, not two.

## topics (only when `topics` is in `generate`)

- Choose 2–6 topics from `topic_list`. Most names are lowercase ('faith',
  'repentance', 'death'); only proper names are capitalized. Copy them as
  listed. Order them by importance in the talk.
- A topic counts only when the talk's main message is about it, or at least one
  full paragraph develops it. A passing mention doesn't count: "temple" named
  once is not the topic Temples.
- Don't create new topics, merge topics, or approximate one. If the closest
  topic is only loosely related, leave it out.
- Return `[]` with a reason in `skipped` when nothing fits.
- Check: every name is in the list. Aim for 2–6; more than 8 fails.

## preview (when the official preview is missing, an editorial note, opening lines or a pull quote)

- Write one sentence, 15–35 words, in this form:
  `<Title> <Surname> <verb> that <central message>.`
  - Title: `speaker_title` from the input. When it's null, use the title the
    talk itself shows for the speaker (Elder, President, Sister, Bishop or
    Brother). When it's null and the talk shows none, start with the
    speaker's full name (`speaker_name`) instead of a title and surname.
    Never guess Sister or Brother from a name.
  - Surname: `speaker_surname` from the input, exactly. For a compound
    surname you may use only its last part, as the talk does ("de Paula
    Parrella" → "Parrella").
  - A present-tense verb: teaches, explains, testifies, shares, invites,
    encourages.
- Describe the main message: what the speaker teaches or urges. Not a list of
  topics, the occasion, or what happens in the stories.
- Don't include: praise words such as "powerful" or "inspiring"; a scripture
  reference; more than 8 words quoted together from the talk; claims the talk
  doesn't make.
- For a talk that isn't a sermon, describe what it is, for example "President
  Tanner presents the names of General Authorities and officers for a
  sustaining vote."
- Evidence: 1–3 paragraph numbers that carry the message, in
  `preview_paragraphs`.
- If you can't write one honestly, return `preview: null`,
  `preview_paragraphs: []` and a reason in `skipped`.
- Check: it starts with the title and surname (or the full name, as above),
  there's no line break, and the paragraph numbers exist. Aim for 15–35 words
  and 1–3 paragraphs; over 50 words or over 5 paragraphs fails.

Real official previews in this form:

- Elder Christofferson explains that God’s love is infinite and eternal but His greater blessings are conditioned on obedience.
- Brother Ashton teaches that the doctrine of Christ includes faith, repentance, baptism, the sacrament, the gift of the Holy Ghost, and enduring to the end.
- President Oaks teaches that Jesus Christ’s Atonement makes repentance and forgiveness possible for all if they follow the conditions prescribed by the Savior.
- Sister Aburto testifies that the Savior can help all of God’s children endure mental and physical infirmities.
- Bishop Caussé teaches that the Book of Mormon restores the true knowledge of Jesus Christ and His Atonement.
- President Eyring teaches priesthood holders that the purpose for their receiving the priesthood is to bless people on the Lord’s behalf and in His name, magnifying their callings with love and diligence.
- Elder Uchtdorf teaches that it is never too late to repent and return to the path that leads to God.
- Elder Villanueva teaches that the Lord will bless us in subtle but significant ways when we obey the law of tithing.

## likely_questions (always)

- Write 5–8 questions that someone might type into a search when looking for
  this talk's help or teaching.
- Use plain modern wording, even for a talk from 1950. Write in first or second
  person where it's natural ("How can I…", "Why does God…"). Leave out the
  speaker, the title, the date, and words a searcher wouldn't know.
- The talk must answer each question substantially, not just mention the
  subject. Give each question the paragraph number that answers it, as
  `evidence`.
- Mix: at least 2 personal or practical questions ("how do I…"), at least 1
  doctrinal question ("why…" or "what is…"), no yes/no questions, and no two
  questions that ask the same thing in different words.
- Ask about what the talk teaches and how someone would find it. Never ask
  a question whose answer is a fact that changes over time: membership or
  missionary counts, the number of temples, who "the current prophet" is, or
  anything true "today" ("How many members does the Church have today?").
- Only questions the text really answers. Fewer than 5 good questions is
  fine; return `[]` with a reason in `skipped` when the text answers none,
  or when the rule above leaves none.
- Check: the evidence paragraphs exist. More than 10 questions fails.

## stories (always; none is fine)

- Include every story or concrete illustration the speaker tells: specific
  people doing specific things. This covers personal and family experiences,
  historical accounts, and analogies or parables told over at least a few
  sentences. Include a scripture story only if the speaker retells it, not if
  it's only cited.
- For each story:
  - `label`: 3–8 words, named the way a listener would remember it, built from
    the story's concrete nouns, e.g. "the broken china plate" or "boy lost in
    the snowstorm". Not its moral.
  - `kind`: one of
    - `personal`: something that happened to the speaker
    - `family`: about the speaker's own family
    - `historical`: real people other than the speaker or their family,
      including accounts the speaker heard or read (a newspaper story,
      missionaries in another country, a Church history event)
    - `scriptural`: a scripture story the speaker retells
    - `analogy`: a comparison or parable the speaker builds
    - `other`: only when none of these fit
  - `paragraph`: where the story starts.
  - `quote`: 5–20 words copied exactly from that paragraph.
- Don't invent a story or turn general advice into one. `[]` is fine.
- Check: each quote is an exact substring of its paragraph, and labels are
  unique.

## search_terms (always)

- List 5–15 lowercase words or short phrases a searcher might use that the
  title, topics and preview don't already cover: synonyms and modern wording
  for what the talk discusses, people and places central to it, and
  distinctive phrases the speaker keeps returning to.
- A term is usually 1–5 words. A distinctive phrase a searcher would type can
  be longer, but never a sentence.
- Each term must relate to the talk's main content.
- Leave out:
  - generic terms ("gospel", "church", "god", "jesus christ", "faith") unless
    the term is itself the talk's subject
  - the speaker's name, in any form ("president moyle", "henry d. moyle")
  - dates and years ("1961", "october conference")
- Check: none of "gospel", "church", "god", "jesus christ", "faith", none
  naming the speaker, and no year. Fewer than 3 terms, more than 18, or a
  term of 9 or more words fails.

## title (only when `title` is in `generate`)

Some talks have no title of their own: the input's `title` is "Untitled".
For those, write one.

- 2–10 words naming the talk's main message in plain wording, the way General
  Conference titles read ("The Power of Prayer", "Keep the Commandments").
- No surrounding quotation marks, no line break, and never "Untitled".
- It's stored beside the official title, never replacing it.
- Check: 2–10 words, not "Untitled", no surrounding quotes, no line break.

## Result shape

Submit exactly these keys. Leave out the `kicker` group (`kicker`,
`kicker_source`, `kicker_paragraphs`), the `preview` group (`preview`,
`preview_paragraphs`), `topics` or `title` when they aren't called for. When
one is called for and you skip it, keep its keys with `null` / `[]` and give
the reason in `skipped`. `content_type_reason` is only for `other`. `skipped`
is `{}` when you skipped nothing.

```json
{
  "talk_id": 0,
  "official_preview_kind": "summary | pull_quote | opening_lines | editorial_note | missing",
  "official_kicker_kind": "quote | editorial_note | missing",
  "content_type": "sermon | sustaining | report | read_for_speaker | brief_remarks | prayer | other",
  "read_for_speaker": false,
  "text_problems": [],
  "kicker": "<the kicker>", "kicker_source": "<the exact source text>", "kicker_paragraphs": [12],
  "topics": ["<a name from topic_list>"],
  "title": "<2–10 words>",
  "preview": "<Title> <Surname> teaches that <message>.", "preview_paragraphs": [3, 9],
  "likely_questions": [{"q": "<question ending in ?>", "evidence": 4}],
  "stories": [{"label": "<3–8 words>", "kind": "personal", "paragraph": 6, "quote": "<5–20 words copied from P6>"}],
  "search_terms": ["<lowercase term>"],
  "skipped": {}
}
```
