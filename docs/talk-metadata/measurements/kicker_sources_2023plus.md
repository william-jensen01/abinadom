# Official kicker sources, 2023+ (measured 2026-12-01, live Weaviate, read-only)

Data: labels.json official kickers (268 dated 2023-01-01+, all kind `quote`), paragraphs from ConferenceTalkParagraphs.
Locate: best single paragraph (or consecutive pair if >0.05 better) by kicker_overlap.py content-word set overlap; span aligned with difflib.
Classification: all 2023+ flagged cases hand-read (60 with quote marks nearby / attribution / hymn / letter / Thee-Thou; plus archaic-language, low-overlap and short-talk checks); random 30 of category 1 (seed 42) hand-checked: all 30 confirmed own words.
Note: paragraph text has footnotes/citations stripped, so "citation in source" is judged from quote marks and context.

## Counts (categories 1-7)

| Year | n | 1 own | 2 scripture | 3 person | 4 hymn | 5 letter | 6 own+embedded quote | 7 other |
|---|---|---|---|---|---|---|---|---|
| 2023 | 65 | 61 | 1 | 0 | 0 | 0 | 3 | 0 |
| 2024 | 66 | 63 | 0 | 0 | 0 | 0 | 2 | 1 |
| 2025 | 66 | 65 | 0 | 0 | 0 | 0 | 1 | 0 |
| 2026 | 71 | 69 | 0 | 0 | 0 | 0 | 2 | 0 |
| all | 268 | 258 | 1 | 0 | 0 | 0 | 8 | 1 |

Flags (2023+): kicker keeps quote marks 9 (8652 + the 8 cat-6); keeps a citation 2 (8652, 8738); source addressed to God 0; first paragraph 1 (8686); best paragraph in last two 74; closing testimony/invitation/prayer-wish 36.
Base rates (2023+ talks): 266/268 contain quotations; ~40 quote a hymn/song; ~11 quote a letter/proclamation; 26 contain Thee/Thou/Thy; 0 are prayers (no real prayer text in the corpus after the 1950s; 1998-2005 "Benediction" items are remarks).

2010-2022 (regex only, UNVERIFIED, 936 kickers): 1 own 889, 2 scripture 1, 3 person 4 (on inspection 7914 is scripture, 8556 an embedded phrase, 8065/8541 the speaker's own quoted questions), 4 hymn 0, 5 letter 0, 6 embedded 42, 7 none.

## Examples
- Cat 2: 8652 (2023-04-01, Mark A. Bragg, "Christlike Poise"): kicker is Mark 4:39 with quote marks + citation; talk has `the Savior “arose, and rebuked the wind … there was … great calm.”` The kicker restores "a great calm", i.e. follows the scripture, not the talk.
- Cat 6: 8752 "Joseph Smith was “blessed to open the last dispensation,” and we are blessed that he did." / 8692 "I testify that “peaceable followers of Christ” will find personal peace…" / 8746 "The Savior’s declaration “ye are my friends” is a clarion call…". Others: 8672, 8696, 8787, 8840, 8900.
- Cat 7: 8738 "This is the Savior’s gospel, and this is His Church (see 3 Nephi 27:21; Mosiah 26:22; 27:13). The combination of the two is powerful and transformative." Not in the talk text: a Church-written summary with a "see" citation.
- Edge (cat 1): 8859 own words that paraphrase Exodus 19:5 without quotes; 8663 joins two own sentences around a dropped Nephi quote, second is about the talk ("My message today…").
- Occasion lines in procedural talks (all Dallin H. Oaks): 8801 Introduction "We now go forward with this semiannual general conference…", 8835 Introduction "The conference we convene today is different because it begins with … a solemn assembly.", 8906 Closing Remarks "…welcoming the world … to the Salt Lake Temple Celebration." The fourth such talk, 8869, used its testimony. No ordinary talk used an occasion line.
- Greetings / "amen": 0. Story beats: 0 found.

Files: kicker_sources_2023plus.json (per kicker), kicker_sources_2010_2022_unverified.json, work/ (scripts, raw fetch, sample30.json).
