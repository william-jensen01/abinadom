# Talk metadata instructions (prompt_version 3)

You fill in metadata for one General Conference talk of The Church of Jesus
Christ of Latter-day Saints. The talk is in one JSON input file; the end of
this brief names it.

## How to work

- Read that one file with the Read tool; it is your only source.
- **Change no files.** Run only commands that read. Your only output is the
  typed result you submit.
- Submit the result in the JSON shape at the end of this brief. A program runs
  the checks listed with each field.

## The input file

- `talk_id`, `title`, `speaker_name`, `speaker_surname`, `speaker_title`
  (Elder, President, Sister, Bishop or Brother, or null when the calling
  doesn't decide it), `speaker_calling`, `date`, `session`, `conference`.
- `official`: the Church's own `preview`, `kicker` and `topics`. Read and label
  them, and leave them exactly as they are.
- `official_missing`: which official fields are empty.
- `generate`: the fields you must generate. Always `content_type`,
  `likely_questions`, `stories` and `search_terms`, plus each official field
  that is missing, plus `title` when the talk's title is "Untitled". Your labels
  of the official fields can add a preview or a kicker (below).
- `paragraphs`: the talk, numbered `p` = 1…n. "P5" below means paragraph 5.
- `topic_list`: the topics you may choose from (only when `topics` is in
  `generate`).

## Rules for every field

1. Use only the talk text you're given, and nothing you know about the
   speaker, the era, or the talk from elsewhere.
2. Generate the fields listed in `generate`, plus a preview or kicker wherever
   you label the official one as needing it (below).
3. Every claim must be traceable to the text. Fields that ask for evidence take
   paragraph numbers from the P numbering.
4. When the text can't honestly support a field, return `null` (or `[]`) with
   a one-line reason in `skipped`, keyed by the field name, rather than fill
   it just to fill it. A skipped field keeps its keys: a skipped preview is
   `"preview": null, "preview_paragraphs": []`, and a skipped kicker is
   `"kicker": null, "kicker_source": null, "kicker_paragraphs": []`.
5. **The content type is a label. Judge every field on what the text
   holds,** whatever kind of talk it is: a sustaining, report, welcome or
   prayer can carry questions or stories when its text does. The one
   exception: a sustaining or a prayer has no kicker.
6. Write plain text: no markdown, surrounding quotation marks or trailing
   notes.
7. Copied text means exactly as printed: same words, same order, same
   capitalization, with no `…` and no `[ ]`.

## Label the official preview and kicker

Return `official_preview_kind` and `official_kicker_kind`.

An official field that is empty (listed in `official_missing`) is `missing`.
A present one gets one of the other kinds:

| Field | Kind | What it looks like | Do you generate one? |
|---|---|---|---|
| preview | `editorial_note` | A note about the address, not its content: "Address delivered at general conference Saturday morning, April 3, 1971", "(Read by President Thomas S. Monson…)", 'Elder Joseph B. Wirthlin delivers a message titled "Spiritually Strong Homes and Families."' (a line that only names the talk), or a line not found in the talk that describes the occasion | yes |
| preview | `opening_lines` | The talk's own first sentences, copied from P1 or P2 | yes |
| preview | `pull_quote` | One sentence copied from later in the talk | yes |
| preview | `summary` | A third-person summary: "Elder X teaches that…". A third-person line saying what the speaker does ("President Eyring presents the names of the First Presidency and Quorum of the Twelve Apostles for sustaining votes.") is a `summary` too, even for a non-sermon. | no |
| kicker | `editorial_note` | A note about the address, not a line of its message, e.g. "Address delivered Sunday morning, October 3, 1971", "(Read by his personal secretary, D. Arthur Haycock)" | yes |
| kicker | `quote` | A line from the talk, exact or lightly edited, or a short statement in the speaker's voice | no |

Compare the official text with the paragraphs before you decide. An editorial
note means "generate one beside it"; the official text stays.

Generate a preview (`preview`, `preview_paragraphs`) whenever the official
preview is `missing`, `editorial_note`, `opening_lines` or `pull_quote`, even
when `preview` isn't in `generate`; a `summary` needs none. Generate a kicker
whenever the official kicker is `missing` or `editorial_note`, the same way.
Return `topics` only when `topics` is in `generate`.

## content_type (always)

Exactly one value:

| Value | Use when |
|---|---|
| `sermon` | The speaker develops a gospel message. Most talks. |
| `sustaining` | Presenting officers for a sustaining vote, or releasing them. |
| `report` | An audit committee report, statistical report, or announcement of facts. |
| `read_for_speaker` | Someone else reads the speaker's address. |
| `brief_remarks` | A welcome, an introduction, a transition, or closing remarks with no developed message. |
| `prayer` | An invocation, a benediction or a dedicatory prayer. |
| `other` | Anything else. Give a one-line reason in `content_type_reason`. |

`read_for_speaker` is `true` whenever someone else reads the address, else
`false`.

`text_problems`: a list drawn from `garbled`, `truncated`, `multiple_speakers`,
`mostly_quotation`, or `[]`.

## kicker (when the official kicker is missing or an editorial note)

A kicker is one line from the talk, in the speaker's own words, that states
its central message and stands on its own: a principle, a promise, an
invitation or a testimony. The closing testimony or promise often works; P1
very rarely does.

**Choose the source:** a sentence the speaker composed.

- It is in the speaker's own wording, outside quotation marks. Words quoted
  or read aloud (scripture, a poem, a letter or statement, another person)
  belong to their authors. So does a hymn or song lyric, even reworded into
  "you" or "we".
- A citation such as `(Moses 1:39)`, `(See …)` or `Hymns, no. …` marks the
  words it closes as borrowed. When a paragraph cites a hymn or song, its
  lines that echo the song are borrowed too.
- A short quoted phrase inside the speaker's own sentence is fine; keep its
  quotation marks. When a sentence ends in a quoted, cited phrase, end the
  source before that phrase.
- It states the message itself, beyond a greeting or "amen", a story beat,
  or a remark about the occasion.

Two kinds of talk decide it:

- **A sustaining or a prayer has no kicker:** skip it as in rule 4.
- **An introduction or closing remarks:** its main announcement or testimony
  is the source, even when it speaks of the occasion.

**Return it as `kicker_source`,** copied exactly, with `kicker_paragraphs`: one
paragraph number, or two consecutive ones. It may be up to two consecutive
sentences, or two short lines from one paragraph or two consecutive ones,
given in order and separated by a single space. If you trim the end of a
sentence, end `kicker_source` at the last word you copied; the
kicker may add the period.

**Write `kicker`:** that source as one sentence (two at most), 12–28 words,
able to stand on its own, with only these edits:

- drop a lead-in such as "I testify that", "I promise you that", or
  "Brothers and sisters,"
- replace a pronoun with the name the talk uses for it nearby. "He" may be
  Heavenly Father or Jesus Christ; when you can't tell which, keep the
  pronoun: pick another line or trim the clause.
- trim a clause at the start or end
- join the two lines of a two-part source into one kicker
- adjust capitalization and punctuation

Every other word stays the speaker's, and so does the claim: no new words or
ideas, synonyms, ellipses (`…`) or brackets. If no line qualifies, skip the
kicker as in rule 4.

Real Church kickers (2023–2026), as `kicker_source` → `kicker`:

- True joy rests on our willingness to come closer to Christ and witness for
  ourselves → the same, copied whole.
- I testify that the law of tithing is a law of faith. As we obey it, we
  demonstrate our trust in the Lord → The law of tithing is a law of faith.
  As we obey it, we demonstrate our trust in the Lord. (Lead-in dropped, end
  trimmed.)
- As we reach out to Him in faith, He will always be there → As we reach out
  to Jesus Christ in faith, He will always be there. (The paragraph before
  names "our Savior, Jesus Christ".)
- The invitation to repent is an expression of God’s love. Saying yes to that
  invitation is an expression of ours → the same (two consecutive
  paragraphs).
- He was “blessed to open the last dispensation,” and we are blessed that he
  did → Joseph Smith was “blessed to open the last dispensation,” and we are
  blessed that he did. (Quoted phrase kept; the sentence before names Joseph
  Smith.)
- the conference we convene today is different because it begins with what
  we call a solemn assembly → The conference we convene today is different
  because it begins with what we call a solemn assembly. (An introduction.)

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

- Choose 2–6 topics from `topic_list`, copied as listed, in order of
  importance in the talk.
- A topic counts when the talk's main message is about it, or at least one
  full paragraph develops it. A passing mention is not enough: "temple" named
  once is not the topic Temples.
- Use the list's own topics: no new, merged or approximate ones. Leave out a
  topic that is only loosely related.
- Return `[]` with a reason in `skipped` when nothing fits.
- Check: every name is in the list. Aim for 2–6; more than 8 fails.

## preview (when the official preview is missing, an editorial note, opening lines or a pull quote)

- Write one sentence, 15–35 words, in this form:
  `<Title> <Surname> <verb> that <central message>.`
  - Title: `speaker_title` from the input. When it's null, use the title the
    talk itself shows for the speaker (Elder, President, Sister, Bishop or
    Brother). When it's null and the talk shows none, start with the
    speaker's full name (`speaker_name`) instead of a title and surname. A
    name alone never makes someone Sister or Brother.
  - Surname: `speaker_surname` from the input, exactly. For a compound
    surname you may use only its last part, as the talk does ("de Paula
    Parrella" → "Parrella").
  - A present-tense verb: teaches, explains, testifies, shares, invites,
    encourages.
- Describe the main message: what the speaker teaches or urges, rather than a
  list of topics, the occasion, or what happens in the stories.
- Use your own plain words and only claims the talk makes: at most 8 words
  quoted together from the talk, and no praise words ("powerful",
  "inspiring") or scripture references.
- For a talk that isn't a sermon, describe what it is, for example "President
  Tanner presents the names of General Authorities and officers for a
  sustaining vote."
- Evidence: 1–3 paragraph numbers that carry the message, in
  `preview_paragraphs`.
- If you can't write one honestly, skip it as in rule 4.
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
- The talk must answer each question substantially, beyond mentioning the
  subject. Give each question the paragraph number that answers it, as
  `evidence`.
- Mix: at least 2 personal or practical questions ("how do I…"), at least 1
  doctrinal question ("why…" or "what is…"), each needing more than a yes or
  no, and each asking something different.
- Ask about what the talk teaches and how someone would find it. Leave out
  questions whose answer is a fact that changes over time: membership or
  missionary counts, the number of temples, who "the current prophet" is, or
  anything true "today".
- Fewer than 5 good questions is fine; return `[]` with a reason in
  `skipped` when the text answers none, or the rule above leaves none.
- Check: the evidence paragraphs exist. More than 10 questions fails.

## stories (always; none is fine)

- Include every story or concrete illustration the speaker tells: specific
  people doing specific things. This covers personal and family experiences,
  historical accounts, and analogies or parables told over at least a few
  sentences. Include a scripture story when the speaker retells it, rather
  than only citing it.
- For each story:
  - `label`: 3–8 words, named the way a listener would remember it, built from
    the story's concrete nouns, e.g. "the broken china plate" or "boy lost in
    the snowstorm", rather than its moral.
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
- General advice is not a story; `[]` is fine.
- Check: each quote is an exact substring of its paragraph.

## search_terms (always)

- List 5–15 lowercase words or short phrases a searcher might use that the
  title, topics and preview don't already cover: synonyms and modern wording
  for what the talk discusses, people and places central to it, and
  distinctive phrases the speaker keeps returning to.
- A term is usually 1–5 words. A distinctive phrase a searcher would type can
  be longer, but never a sentence.
- Leave out:
  - generic terms ("gospel", "church", "god", "jesus christ", "faith") unless
    the term is itself the talk's subject
  - the speaker's name, in any form ("president moyle", "henry d. moyle")
  - dates and years ("1961", "october conference")
- Check: none of the five generic terms above, none naming the speaker, and
  no year. Fewer than 3 terms, more than 18, or a
  term of 9 or more words fails.

## title (only when `title` is in `generate`)

When the input's `title` is "Untitled", write one:

- 2–10 words naming the talk's main message in plain wording, the way General
  Conference titles read ("The Power of Prayer", "Keep the Commandments").
- Check: 2–10 words, not "Untitled", no surrounding quotes, no line break.

## Result shape

Submit exactly these keys. Leave out the `kicker` group (`kicker`,
`kicker_source`, `kicker_paragraphs`), the `preview` group (`preview`,
`preview_paragraphs`), `topics` or `title` entirely when they aren't called
for; one called for and skipped keeps its keys (rule 4).
`content_type_reason` is only for `other`. `skipped` is `{}` when you skipped
nothing.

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
