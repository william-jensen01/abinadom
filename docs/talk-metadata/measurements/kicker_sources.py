"""Official kicker sources, 2023+ (measured 2026-12-01): the measurement's four scripts, in one file.

Summary: kicker_sources_2023plus.md; per-kicker rows: kicker_sources_2023plus.json.
The stage bodies are copied verbatim from the measurement's scratch work/ folder (fetch.py, locate.py,
classify.py, base.py). Only change: locate imports kicker_overlap from this folder instead of the stable
worktree's copy (the same file). Run the stages in order from an empty work/ folder beside the outputs:

    python kicker_sources.py fetch talks.json   # read-only: Weaviate ConferenceTalks + ConferenceTalkParagraphs
    python kicker_sources.py locate             # best paragraph (or consecutive pair if > 0.05 better), kicker_overlap
    python kicker_sources.py classify           # categories 1-7; 2023+ categories are the hand-read verdicts (CAT6, OVR)
    python kicker_sources.py base               # base rates: prayers, hymn/letter quotations, Thee/Thou

Official kickers come from /srv/projects/talk-metadata-measured/labels.json. Every 2023+ case that wasn't
the speaker's own unquoted words was hand-read; the category-6 and override sets in `classify` record that reading.
"""
import sys

STAGE = sys.argv.pop(1) if len(sys.argv) > 1 else ""

if STAGE == "fetch":
    import json, sys
    import weaviate
    from weaviate.classes.query import Filter
    L = json.load(open('/srv/projects/talk-metadata-measured/labels.json'))['labels']
    want = {tid: v for tid, v in L.items() if (v.get('date') or '') >= '2010' and v.get('official_kicker')}
    c = weaviate.connect_to_local(host='10.0.0.231', port=8765, grpc_port=50051)
    out = {}
    try:
        talks = c.collections.get('ConferenceTalks'); paras = c.collections.get('ConferenceTalkParagraphs')
        meta = {}
        for o in talks.iterator(return_properties=['talk_id','title','speaker_name','session_date','kicker']):
            p = o.properties
            if str(p['talk_id']) in want: meta[str(p['talk_id'])] = p
        for tid, v in want.items():
            ps = paras.query.fetch_objects(filters=Filter.by_property('talk_id').equal(int(tid)), limit=500,
                 return_properties=['text','paragraph_number','source_type','has_scripture_citation']).objects
            ps = sorted((x.properties for x in ps), key=lambda p: p.get('paragraph_number') or 0)
            m = meta.get(tid, {})
            out[tid] = dict(date=v['date'], kind=v.get('kicker_kind'), kicker=v['official_kicker'], title=m.get('title'),
                            speaker=m.get('speaker_name'), wv_kicker=m.get('kicker'),
                            paras=[dict(n=p.get('paragraph_number'), t=p.get('text') or '', st=p.get('source_type'), sc=p.get('has_scripture_citation')) for p in ps])
    finally:
        c.close()
    json.dump(out, open(sys.argv[1], 'w'))
    print(len(want), len(out), sum(1 for x in out.values() if not x['paras']))

if STAGE == "locate":
    import json, re, sys, unicodedata, difflib
    sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
    from kicker_overlap import content, score  # same normalization/overlap
    d = json.load(open('talks.json'))
    WORD = re.compile(r"[A-Za-z0-9]+")
    def toks(s):
        s2 = unicodedata.normalize('NFKC', s)
        return [(m.group().lower(), m.start(), m.end()) for m in WORD.finditer(s2)], s2
    CIT = re.compile(r"\((?:see )?[^()]{0,60}\d+:\d+[^()]{0,40}\)|\((?:[1-4] )?[A-Z][a-z]+\.? ?\d+[^()]{0,30}\)")
    HYMN = re.compile(r"Hymns?,? no\.|Children[’']s Songbook|hymn|sang|sing|song", re.I)
    ATTR = re.compile(r"\b(said|says|taught|teaches|wrote|writes|declared|declares|stated|testified|counseled|explained|reminds?|observed|promised|proclaimed|recorded|asked)\b", re.I)
    LETTER = re.compile(r"\b(letter|proclamation|First Presidency|statement|wrote to)\b", re.I)
    PRAYER = re.compile(r"\b(Thee|Thou|Thy|Thine)\b")
    TESTI = re.compile(r"\b(I testify|I bear (my )?(witness|testimony)|I witness|I know|I promise|I leave (you )?my|in the (sacred )?name of Jesus Christ)\b", re.I)
    res = []
    for tid, t in d.items():
        P = t['paras']; texts = [p['t'] for p in P]
        k = set(content(t['kicker']))
        sets = [set(content(x)) for x in texts]
        singles = [score(k, s) for s in sets]
        bi = max(range(len(singles)), key=singles.__getitem__)
        pairs = [score(k, sets[i] | sets[i+1]) for i in range(len(sets)-1)]
        use_pair = pairs and max(pairs) > singles[bi] + 0.05
        if use_pair:
            bi = max(range(len(pairs)), key=pairs.__getitem__); idx = [bi, bi+1]
        else:
            idx = [bi]
        src = ' '.join(texts[i] for i in idx)
        # locate span inside src via token alignment
        st, s2 = toks(src); kt = [w for w, _, _ in toks(t['kicker'])[0]]
        sm = difflib.SequenceMatcher(None, [w for w,_,_ in st], kt, autojunk=False)
        blocks = [b for b in sm.get_matching_blocks() if b.size >= 3]
        if blocks:
            a0 = blocks[0].a; a1 = blocks[-1].a + blocks[-1].size - 1
            cs, ce = st[a0][1], st[a1][2]
        else:
            cs, ce = 0, 0
        span = s2[cs:ce]
        before, after = s2[:cs], s2[ce:]
        open_q = before.count('“') - before.count('”')
        inside_quote = open_q > 0 or (before.rstrip().endswith('“'))
        cit_after = bool(CIT.match(after.lstrip('”’"., ;:!?')[:120])) or bool(CIT.search(after[:80]))
        ctx_before = before[-200:]
        pnums = [P[i]['n'] for i in idx]
        res.append(dict(talk_id=tid, date=t['date'], title=t['title'], speaker=t['speaker'], kicker=t['kicker'],
            score=round(pairs[bi] if use_pair else singles[bi], 3), paragraphs=pnums, n_paras=len(P),
            first_para=(0 in idx), last2=(max(idx) >= len(P)-2), span=span, ctx_before=ctx_before, ctx_after=after[:160],
            inside_quote=inside_quote, cit_after=cit_after,
            kicker_has_quote=bool(re.search(r'[“”"]', t['kicker'])), kicker_has_cit=bool(CIT.search(t['kicker'])),
            hymn_ctx=bool(HYMN.search(src)), attr_before=bool(ATTR.search(ctx_before[-120:])), letter_ctx=bool(LETTER.search(src)),
            prayer_ctx=bool(PRAYER.search(span)), testimony=bool(TESTI.search(src)) and (max(idx) >= len(P)-2),
            src=src))
    res.sort(key=lambda r: (r['date'], int(r['talk_id'])))
    json.dump(res, open('located.json','w'), indent=1)
    new = [r for r in res if r['date'] >= '2023']
    print(len(res), len(new))
    import collections
    print('lowscore', [(r['talk_id'], r['score']) for r in new if r['score'] < .8])
    for f in ['inside_quote','cit_after','kicker_has_quote','kicker_has_cit','hymn_ctx','attr_before','letter_ctx','prayer_ctx','first_para','last2','testimony']:
        print(f, sum(r[f] for r in new))

if STAGE == "classify":
    import json, re, random
    r = json.load(open('located.json')); d = json.load(open('talks.json'))
    CAT6 = {'8672','8692','8696','8746','8752','8787','8840','8900'}
    OVR = {'8652': (2, 'verbatim Mark 4:39 inside quotation marks in the talk; kicker keeps quote marks + citation and restores the "a" the talk elided with "…"'),
           '8738': (7, 'not in the talk text: Church-written summary in the speaker\'s voice, keeps a "(see 3 Nephi 27:21; …)" citation; closest talk line is p4/p5 "the combination … powerful and transformative"')}
    NOTES = {'8859': 'own words, but an indirect (unquoted) paraphrase of Exodus 19:5 ("declared that His people would be a peculiar treasure")',
             '8663': 'joins two own sentences around a Nephi quotation it drops; second sentence is about the talk itself ("My message today consists of…")',
             '8841': 'joined across two paragraphs (19 and its predecessor)', '8686': 'paragraph 1 (the only first-paragraph source)'}
    TESTI = re.compile(r"\b(testify|witness|I know|promise|I bear|I invite|my invitation|I plead|I pray|my prayer|may we|let us)\b", re.I)
    SCRIPT_CIT = re.compile(r"\((?:see )?(?:[1-4] )?(?:Genesis|Exodus|Leviticus|Numbers|Deuteronomy|Joshua|Judges|Ruth|Samuel|Kings|Chronicles|Ezra|Nehemiah|Esther|Job|Psalms?|Proverbs|Ecclesiastes|Isaiah|Jeremiah|Lamentations|Ezekiel|Daniel|Hosea|Joel|Amos|Obadiah|Jonah|Micah|Nahum|Habakkuk|Zephaniah|Haggai|Zechariah|Malachi|Matthew|Mark|Luke|John|Acts|Romans|Corinthians|Galatians|Ephesians|Philippians|Colossians|Thessalonians|Timothy|Titus|Philemon|Hebrews|James|Peter|Jude|Revelation|Nephi|Jacob|Enos|Jarom|Omni|Words of Mormon|Mosiah|Alma|Helaman|Mormon|Ether|Moroni|Doctrine and Covenants|D&C|Moses|Abraham|Joseph Smith)[^()]*\d[^()]*\)")
    HYMN_CIT = re.compile(r"Hymns|Songbook|hymn", re.I)
    out = []
    for x in r:
        if d[x['talk_id']]['kind'] != 'quote': continue
        k = x['kicker']; new = x['date'] >= '2023'
        wrapped = k.strip().startswith(('“', '"'))
        has_q = bool(re.search(r'[“”"]', k)); has_cit = bool(re.search(r'\([^()]*\d[^()]*\)', k))
        prayer = bool(re.search(r"\b(Thee|Thou|Thy|Thine)\b", x['span']))
        if x['talk_id'] in OVR: cat, note = OVR[x['talk_id']]
        elif new: cat, note = (6 if x['talk_id'] in CAT6 else 1), NOTES.get(x['talk_id'], '')
        else:  # unverified regex pass
            note = 'regex-only (unverified)'
            if x['score'] < .5: cat = 7
            elif HYMN_CIT.search(k): cat = 4
            elif re.search(r'letter|proclamation|First Presidency', k) and wrapped: cat = 5
            elif wrapped or x['inside_quote']:
                cat = 2 if (SCRIPT_CIT.search(k) or re.search(r'\b(unto|ye|thee|thou|hath|saith|shalt)\b', x['span'], re.I)) else 3
            elif has_q: cat = 6
            else: cat = 1
        pre = x['ctx_before'][-60:]
        out.append(dict(talk_id=x['talk_id'], date=x['date'], year=x['date'][:4], title=x['title'], speaker=x['speaker'],
            category=cat, verified=new, kicker=k, source_paragraphs=x['paragraphs'], n_paragraphs=x['n_paras'], overlap=x['score'],
            source_span=x['span'], kicker_keeps_quote_marks=has_q, kicker_keeps_citation=has_cit,
            source_inside_quote_marks=x['inside_quote'], source_addressed_to_god=prayer,
            first_paragraph=x['first_para'], last_two_paragraphs=x['last2'],
            closing_testimony_or_invitation=x['last2'] and bool(TESTI.search(pre + x['span'])), note=note))
    json.dump([o for o in out if o['verified']], open('../kicker_sources_2023plus.json', 'w'), indent=1, ensure_ascii=False)
    json.dump([o for o in out if not o['verified']], open('../kicker_sources_2010_2022_unverified.json', 'w'), indent=1, ensure_ascii=False)
    from collections import Counter
    for lab, rows, yrs in [('2023+', [o for o in out if o['verified']], ['2023','2024','2025','2026']),
                           ('2010-2022', [o for o in out if not o['verified']], None)]:
        print(lab, len(rows))
        yrs = yrs or sorted({o['year'] for o in rows})
        for y in yrs:
            c = Counter(o['category'] for o in rows if o['year'] == y)
            print(y, sum(c.values()), [c.get(i, 0) for i in range(1, 8)])
        c = Counter(o['category'] for o in rows); print('all', [c.get(i, 0) for i in range(1, 8)])
        for f in ['kicker_keeps_quote_marks','kicker_keeps_citation','source_addressed_to_god','first_paragraph','last_two_paragraphs','closing_testimony_or_invitation']:
            print(' ', f, sum(o[f] for o in rows))
    random.seed(42)
    s = random.sample([o for o in out if o['verified'] and o['category'] == 1], 30)
    json.dump(s, open('sample30.json', 'w'), indent=1, ensure_ascii=False)

if STAGE == "base":
    import json, re, collections
    import weaviate
    c = weaviate.connect_to_local(host='10.0.0.231', port=8765, grpc_port=50051)
    try:
        rows = [o.properties for o in c.collections.get('ConferenceTalks').iterator(return_properties=['talk_id','title','session_date','kicker'])]
    finally:
        c.close()
    pr = [r for r in rows if re.search(r'invocation|benediction|prayer', r['title'] or '', re.I)]
    by = collections.Counter((r['session_date'] or '')[:3] + '0s' for r in pr if re.search(r'invocation|benediction|^prayer$|dedicatory prayer', r['title'] or '', re.I))
    print('prayer-titled talks by decade', sorted(by.items()))
    print('latest prayer-titled', sorted([(r['session_date'], r['title']) for r in pr if re.search(r'invocation|benediction|dedicatory prayer|^prayer$', r['title'] or '', re.I)])[-5:])
    d = json.load(open('talks.json'))
    new = {k: t for k, t in d.items() if t['date'] >= '2023'}
    q = sum(any('“' in p['t'] for p in t['paras']) for t in new.values())
    hy = sum(any(re.search(r'hymn|Primary song|we sing|we sang|song', p['t'], re.I) and '“' in p['t'] for p in t['paras']) for t in new.values())
    let = sum(any(re.search(r'\bletter\b|First Presidency (statement|announced|wrote)|proclamation', p['t'], re.I) and '“' in p['t'] for p in t['paras']) for t in new.values())
    thee = sum(any(re.search(r'\b(Thee|Thou|Thy)\b', p['t']) for p in t['paras']) for t in new.values())
    fp = sum(1 for t in new.values() for p in t['paras'] if re.search(r'\b(I testify|I bear (my )?witness)', p['t']))
    print('2023+ talks:', len(new), 'with any quotation:', q, 'quoting hymn/song (approx):', hy, 'quoting letter/proclamation (approx):', let, 'with Thee/Thou/Thy anywhere:', thee)

if STAGE not in ("fetch", "locate", "classify", "base"):
    sys.exit("usage: kicker_sources.py fetch <talks.json> | locate | classify | base")
