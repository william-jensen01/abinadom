"""scripts/talk_metadata.py: the file side of talk metadata generation
(docs/talk-metadata/GENERATION_SPEC.md §3–§5)."""

import ast
import copy
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import talk_metadata as tm  # noqa: E402
from tests.scripture_world import need_content_db, need_core_db  # noqa: E402

MEASUREMENTS = ROOT / "docs" / "talk-metadata" / "measurements"


# ---------------------------------------------------------------------------
# The kicker overlap definition is a verbatim copy of the measurement scripts
# ---------------------------------------------------------------------------


def _defs(path: Path) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            out[node.name] = ast.dump(node)
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = ast.dump(node)
    return out


def test_overlap_copy_matches_measurement_scripts():
    mine = _defs(ROOT / "scripts" / "talk_metadata.py")
    overlap = _defs(MEASUREMENTS / "kicker_overlap.py")
    measured = _defs(MEASUREMENTS / "kicker_test.py")
    for name in ("STOPWORDS", "content", "named", "score"):
        assert mine[name] == overlap[name], f"{name} differs from kicker_overlap.py"
    assert mine["norm"] == measured["norm"], "norm differs from kicker_test.py"


def test_overlap_name_credit_and_one_added_word():
    talk = "Jesus Christ is our Savior. As we reach out to Him in faith, He will lift us up."
    src = "As we reach out to Him in faith, He will lift us up."
    assert tm.kicker_overlap("As we reach out to Jesus Christ in faith, He will lift us up.", src, talk) == 1.0
    # Without name credit the same kicker misses "jesus" and "christ".
    k = set(tm.content("As we reach out to Jesus Christ in faith, He will lift us up."))
    assert tm.score(k, set(tm.content(src))) < 0.85
    # 7+ content words: one new word passes, two do not.
    src2 = "Prayer brings peace, strength, light, comfort and courage to every weary soul."
    one = "Prayer brings peace, strength, light, comfort and courage to every weary soul daily."
    two = "Prayer brings peace, strength, light, comfort and courage to every weary soul daily anywhere."
    assert tm.kicker_overlap(one, src2, src2) >= 0.85
    assert tm.kicker_overlap(two, src2, src2) < 0.85


# ---------------------------------------------------------------------------
# A synthetic talk and a passing result
# ---------------------------------------------------------------------------

PARAS = [
    "Brothers and sisters, it is a privilege to stand before you this morning.",
    "When I was a boy my father took me to the old mill on the river and showed me how the great wheel turned.",
    "Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.",
    "I have learned that the Lord answers every sincere prayer, though not always in the way we expect.",
    "Some years ago a young missionary in Chile knelt in a small chapel and prayed for help to learn the language.",
    "I testify that our Heavenly Father hears and answers the prayers of His children. In the name of Jesus Christ, amen.",
]
TOPICS = ["Prayer", "Faith", "Missionary Work", "Revelation", "Fathers"]


def make_input(**over):
    inp = {
        "talk_id": 1234,
        "title": "Ask in Faith",
        "speaker_name": "John A. Doe",
        "speaker_surname": "Doe",
        "speaker_title": "Elder",
        "speaker_calling": "Of the Quorum of the Twelve Apostles",
        "date": "1961-09-30",
        "session": "Saturday Morning Session",
        "conference": "October 1961",
        "official": {"preview": None, "kicker": None, "topics": []},
        "official_missing": ["preview", "kicker", "topics"],
        "generate": tm.ALWAYS + ["preview", "kicker", "topics"],
        "paragraphs": [{"p": i + 1, "text": t} for i, t in enumerate(PARAS)],
        "topic_list": TOPICS,
    }
    inp.update(over)
    return inp


def make_result(**over):
    r = {
        "talk_id": 1234,
        "official_preview_kind": "missing",
        "official_kicker_kind": "missing",
        "content_type": "sermon",
        "read_for_speaker": False,
        "text_problems": [],
        "kicker": "Our Heavenly Father hears and answers the prayers of His children, and He answers in His own time.",
        "kicker_source": "He hears us and He answers in His own time.",
        "kicker_paragraphs": [3],
        "topics": ["Prayer", "Faith"],
        "preview": "Elder Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way.",
        "preview_paragraphs": [3, 4],
        "likely_questions": [
            {"q": "How do I know God hears my prayers?", "evidence": 3},
            {"q": "Why are some prayers not answered right away?", "evidence": 4},
            {"q": "How can I pray when I feel weary?", "evidence": 3},
            {"q": "What is a sincere prayer?", "evidence": 4},
            {"q": "How can prayer help me learn a language on a mission?", "evidence": 5},
        ],
        "stories": [
            {"label": "the old mill wheel", "kind": "family", "paragraph": 2,
             "quote": "my father took me to the old mill on the river"},
        ],
        "search_terms": ["answered prayer", "waiting on the lord", "mission language", "peace", "sincere prayer"],
        "skipped": {},
    }
    r.update(over)
    return r


def test_passing_result_has_no_errors():
    # The kicker's source in P3 is "He hears us and He answers in His own time."; adapted with names.
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.")
    assert tm.check_result(r, make_input()) == []


def errs_for(inp=None, **over):
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.")
    for k, v in over.items():
        if v is _DROP:
            r.pop(k, None)
        else:
            r[k] = v
    return " | ".join(tm.check_result(r, inp or make_input()))


_DROP = object()


@pytest.mark.parametrize("over,needle", [
    ({"talk_id": 99}, "talk_id 99"),
    ({"official_preview_kind": "summary"}, "must be 'missing'"),
    ({"content_type": "homily"}, "content_type"),
    ({"content_type": "other"}, "content_type_reason"),
    ({"kicker_paragraphs": [3, 5]}, "two consecutive"),
    ({"kicker_paragraphs": [9]}, "don't all exist"),
    ({"kicker_source": "He hears us and answers"}, "not an exact copy"),
    ({"kicker": "Prayer brings peace to the weary soul … our Heavenly Father hears us and answers in His own time."}, "ellipsis"),
    ({"kicker": "Prayer brings peace."}, "12–28"),
    ({"kicker": "Prayer brings calm serenity tranquility to tired hearts, and our Heavenly Father hears us in His own time."}, "overlap"),
    ({"kicker": None, "kicker_source": None, "kicker_paragraphs": []}, "skipped has no reason"),
    ({"kicker": _DROP, "kicker_source": _DROP, "kicker_paragraphs": _DROP}, "kicker must be returned"),
    ({"topics": ["Prayer", "Prayers"]}, "not on the list"),
    ({"topics": ["Prayer"]}, "0 or 2–6"),
    ({"topics": ["Prayer", "Prayer"]}, "duplicates"),
    ({"topics": []}, "skipped has no reason"),
    ({"preview": "President Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way."}, "must start with Elder Doe"),
    ({"preview": "Elder Doe teaches that God hears prayer."}, "15–35"),
    ({"preview": "Elder Doe teaches that Heavenly Father hears every sincere prayer\nand answers it in His own time and way."}, "line break"),
    ({"preview_paragraphs": [3, 4, 5, 6]}, "1–3"),
    ({"preview_paragraphs": [42]}, "don't exist"),
    ({"likely_questions": [{"q": "How do I pray?", "evidence": 3}]}, "0 or 5–8"),
    ({"likely_questions": [{"q": f"How do I pray {i}", "evidence": 3} for i in range(5)]}, "end with '?'"),
    ({"likely_questions": [{"q": "How do I pray?", "evidence": 3}] * 5}, "duplicate question"),
    ({"likely_questions": [{"q": f"How do I pray {i}?", "evidence": 30} for i in range(5)]}, "evidence P30"),
    ({"stories": [{"label": "mill", "kind": "family", "paragraph": 2, "quote": "my father took me to the new mill"}]}, "not copied exactly"),
    ({"stories": [{"label": "a", "kind": "family", "paragraph": 2, "quote": "the old mill"}] * 2}, "duplicate story label"),
    ({"stories": [{"label": "a", "kind": "dream", "paragraph": 2, "quote": "the old mill"}]}, "stories must be"),
    ({"search_terms": ["prayer"]}, "5–15"),
    ({"search_terms": ["Answered Prayer", "b", "c", "d", "e"]}, "lowercase"),
    ({"search_terms": ["a b c d e f", "b", "c", "d", "e"]}, "over 5 words"),
    ({"search_terms": ["faith", "b", "c", "d", "e"]}, "generic stop list"),
    ({"search_terms": ["a", "a", "c", "d", "e"]}, "duplicates"),
    ({"search_terms": ["john a. doe", "b", "c", "d", "e"]}, "names the speaker"),
    ({"search_terms": ["elder doe", "b", "c", "d", "e"]}, "names the speaker"),
    ({"search_terms": ["doe's mill", "b", "c", "d", "e"]}, "names the speaker"),
    ({"search_terms": ["october conference 1961", "b", "c", "d", "e"]}, "holds a date"),
    ({"extra": 1}, "unknown key"),
    ({"skipped": {"mood": "n/a"}}, "unknown field"),
])
def test_each_check_fails(over, needle):
    assert needle in errs_for(**over)


def test_presence_follows_the_official_labels():
    # Official preview is a summary, kicker a quote, topics present: those three must be absent.
    inp = make_input(official={"preview": "Elder Doe teaches that prayer matters a great deal.",
                               "kicker": "Prayer brings peace to the weary soul.", "topics": ["Prayer"]},
                     official_missing=[], generate=list(tm.ALWAYS))
    inp.pop("topic_list")
    r = make_result(official_preview_kind="summary", official_kicker_kind="quote")
    errs = " | ".join(tm.check_result(r, inp))
    assert "preview must be absent" in errs and "kicker must be absent" in errs and "topics must be absent" in errs
    for k in tm.KICKER_GROUP + tm.PREVIEW_GROUP + ["topics"]:
        r.pop(k)
    assert tm.check_result(r, inp) == []
    # Labelled opening_lines: a generated preview is now required, alongside the official one.
    r2 = dict(r, official_preview_kind="opening_lines")
    assert "preview must be returned" in " | ".join(tm.check_result(r2, inp))
    r2.update(preview="Elder Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way.",
              preview_paragraphs=[3])
    assert tm.check_result(r2, inp) == []
    # A present official field can't be labelled missing.
    assert "can't be 'missing'" in " | ".join(tm.check_result(dict(r, official_kicker_kind="missing"), inp))


def test_unknown_title_accepts_any_of_the_five():
    inp = make_input(speaker_title=None)
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.",
                    preview="Brother Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way.")
    assert tm.check_result(r, inp) == []
    r["preview"] = "Mr. Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way today."
    assert "must start with one of" in " | ".join(tm.check_result(r, inp))


def test_kicker_across_two_paragraphs():
    r = make_result(kicker="The Lord answers every sincere prayer, though not always in the way we expect, and He answers in His own time.",
                    kicker_source="He hears us and He answers in His own time. I have learned that the Lord answers every sincere prayer, though not always in the way we expect.",
                    kicker_paragraphs=[3, 4])
    assert tm.check_result(r, make_input()) == []


def test_curly_quotes_and_whitespace_are_normalized_in_substring_checks():
    paras = list(PARAS)
    paras[1] = "When I was a boy my father said, “Look at the wheel,”  and   showed me how it turned."
    inp = make_input(paragraphs=[{"p": i + 1, "text": t} for i, t in enumerate(paras)])
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.",
                    stories=[{"label": "the turning wheel", "kind": "family", "paragraph": 2,
                              "quote": 'my father said, "Look at the wheel," and showed me'}])
    assert tm.check_result(r, inp) == []


# ---------------------------------------------------------------------------
# Work folder commands
# ---------------------------------------------------------------------------


@pytest.fixture
def work(tmp_path):
    w = tm.Work(tmp_path / "work")
    tm.write_atomic(w.input(1234), tm.dump(make_input()))
    tm.write_atomic(w.manifest, tm.dump({"prompt_sha256": "abc"}))
    return w


def good_raw():
    return make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                       kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.")


def put_raw(w, raw, attempt=1):
    tm.write_atomic(w.raw(1234), tm.dump(raw))
    tm.write_atomic(w.raw_meta(1234), tm.dump({"attempt": attempt, "thread_id": "t-1", "run_id": "r-1",
                                               "started_at": "s", "ended_at": "e"}))


def test_validate_moves_raw_to_final_with_provenance_and_reruns_harmlessly(work):
    assert tm.cmd_next(work) == [1234]
    put_raw(work, good_raw())
    tm.cmd_claim(work, "r-1", [1234])
    [res] = tm.cmd_validate(work, [1234])
    assert res["status"] == "final"
    final = json.loads(work.final(1234).read_text())
    prov = final["provenance"]
    assert prov["input_sha256"] == work.input_sha(1234)
    assert (prov["prompt_version"], prov["schema_version"]) == (tm.PROMPT_VERSION, tm.SCHEMA_VERSION)
    assert (prov["model"], prov["effort"], prov["attempt"], prov["thread_id"]) == ("claude-haiku-5-5", "high", 1, "t-1")
    assert prov["generated_at"] == "e" and prov["prompt_sha256"] == "abc"
    assert not work.raw(1234).exists() and not work.raw_meta(1234).exists() and not work.claim(1234).exists()
    before = work.final(1234).read_bytes()
    [again] = tm.cmd_validate(work, [1234])
    assert again["status"] == "final" and again["already"]
    assert work.final(1234).read_bytes() == before
    assert tm.cmd_next(work) == []
    assert tm.cmd_report(work)["final"] == 1


def test_changed_input_makes_final_stale(work):
    put_raw(work, good_raw())
    tm.cmd_validate(work, [1234])
    tm.write_atomic(work.input(1234), tm.dump(make_input(title="Changed")))
    assert tm.cmd_next(work) == [1234]


def test_failure_then_retry_then_exhausted(work):
    put_raw(work, make_result(search_terms=["faith"]))
    [res] = tm.cmd_validate(work, [1234])
    assert res["status"] == "failed" and res["retry"] and res["attempt"] == 1
    rec = json.loads(work.failed(1234).read_text())
    assert rec["raw"]["search_terms"] == ["faith"] and rec["reasons"]
    assert tm.cmd_next(work) == [1234]  # one retry left
    [again] = tm.cmd_validate(work, [1234])  # no raw: reports the stored failure, changes nothing
    assert again["status"] == "failed" and again["already"]
    put_raw(work, make_result(search_terms=["faith"]), attempt=2)
    [res2] = tm.cmd_validate(work, [1234])
    assert res2["status"] == "failed" and not res2["retry"]
    assert tm.cmd_next(work) == []
    assert tm.cmd_claim(work, "r-2", [1234])["skipped"] == {1234: "exhausted"}
    # A later success on the retry clears failed/ and keeps the failed answer in the final provenance.
    put_raw(work, good_raw(), attempt=2)
    assert tm.cmd_validate(work, [1234])[0]["status"] == "final"
    assert not work.failed(1234).exists()
    first, second = json.loads(work.final(1234).read_text())["provenance"]["earlier_attempts"]
    assert (first["attempt"], second["attempt"]) == (1, 2)
    assert second["raw"]["search_terms"] == ["faith"] and second["reasons"]


def test_raw_that_is_not_json_fails(work):
    work.raw(1234).parent.mkdir(parents=True)
    work.raw(1234).write_text("{not json")
    [res] = tm.cmd_validate(work, [1234])
    assert res["status"] == "failed" and "not JSON" in res["errors"][0]


def test_claims(work, monkeypatch):
    assert tm.cmd_claim(work, "r-1", [1234])["claimed"] == [1234]
    assert tm.cmd_claim(work, "r-1", [1234])["claimed"] == [1234]  # same run: fine
    assert "claimed by r-1" in tm.cmd_claim(work, "r-2", [1234])["skipped"][1234]
    real = tm.time.time
    monkeypatch.setattr(tm.time, "time", lambda: real() + tm.CLAIM_STALE_SECONDS + 1)
    assert tm.cmd_claim(work, "r-2", [1234])["claimed"] == [1234]  # stale claim
    assert tm.cmd_claim(work, "r-2", [999])["skipped"] == {999: "no input"}


def test_hash_sees_any_new_file_except_the_skipped_ones(work):
    h0 = tm.cmd_hash(work)
    put_raw(work, good_raw())
    tm.cmd_claim(work, "r-1", [1234])
    assert tm.cmd_hash(work, [1234]) == h0
    (work.root / "inputs" / "stray.txt").write_text("x")
    assert tm.cmd_hash(work, [1234])["sha256"] != h0["sha256"]


def test_write_atomic_leaves_no_temp_files(tmp_path):
    p = tmp_path / "a" / "b.json"
    assert tm.write_atomic(p, b"1")
    assert not tm.write_atomic(p, b"1")  # unchanged: not rewritten
    assert tm.write_atomic(p, b"2") and p.read_bytes() == b"2"
    assert [x.name for x in p.parent.iterdir()] == ["b.json"]


@pytest.mark.parametrize("role,title", [
    ("Of the Quorum of the Twelve Apostles", "Elder"),
    ("Assistant to the Council of the Twelve", "Elder"),
    ("Of the Presidency of the Seventy", "Elder"),
    ("Patriarch to the Church", "Elder"),
    ("Second Counselor in the First Presidency", "President"),
    ("President of the Church", "President"),
    ("Acting President of the Quorum of the Twelve Apostles", "President"),
    ("First Counselor to President George Albert Smith", "President"),
    ("First Counselor in the Presiding Bishopric", "Bishop"),
    ("Presiding Bishop of the Church", "Bishop"),
    ("Relief Society General President", "Sister"),
    ("Second Counselor in the Primary General Presidency", "Sister"),
    ("Sunday School General President", "Brother"),
    ("Second Counselor in the Young Men General Presidency", "Brother"),
    ("President, Idaho Falls Idaho South Stake", None),
    (None, None),
])
def test_speaker_title(role, title):
    assert tm.speaker_title(role, "1961-09-30") == title


@pytest.mark.parametrize("role,date,title", [
    ("Primary General President", "2021-10-03", "Sister"),   # 8554 "Sister Johnson"
    ("Relief Society General President", "2022-04-02", "President"),  # 8586 "President Bingham"
    ("Young Men General President", "2020-10-03", "Brother"),  # 8468 "Brother Lund"
    ("Young Men General President", "2022-10-02", "President"),  # 8627 "President Lund"
    ("First Counselor in the Primary General Presidency", "2024-04-07", "Sister"),
])
def test_auxiliary_president_title_changed_in_2022(role, date, title):
    assert tm.speaker_title(role, date) == title


@pytest.mark.parametrize("last,surname,forms", [
    ("Pingree, Jr.", "Pingree", ["Pingree"]),
    ("McConkie III", "McConkie", ["McConkie"]),
    ("de Paula Parrella", "de Paula Parrella", ["de Paula Parrella", "Paula Parrella", "Parrella"]),
])
def test_surname_forms(last, surname, forms):
    assert tm.preview_surname(last) == surname
    assert tm.surname_forms(surname) == forms


def test_build_input_unescapes_names_and_official_fields():
    row = {"title": "Faith &amp; Works", "speaker_given_names": "G&eacute;rald", "speaker_last_names": "Causs&eacute;",
           "talk_preview": "He said &quot;come&quot;", "kicker": None, "topics_str": "faith|repentance",
           "session_date": "2020-04-04", "session_description": "Saturday", "conference_description": "April 2020"}
    inp = tm.build_input(1, row, "Presiding Bishop", ["One.", "Two."], TOPICS)
    assert inp["speaker_name"] == "Gérald Caussé" and inp["speaker_surname"] == "Caussé"
    assert inp["title"] == "Faith & Works" and inp["official"]["preview"] == 'He said "come"'
    assert inp["official_missing"] == ["kicker"] and inp["generate"] == tm.ALWAYS + ["kicker"]
    assert "topic_list" not in inp and inp["speaker_title"] == "Bishop"
    assert inp["paragraphs"] == [{"p": 1, "text": "One."}, {"p": 2, "text": "Two."}]


# ---------------------------------------------------------------------------
# prepare against the real dbs (read-only)
# ---------------------------------------------------------------------------


def test_prepare_real_talks(tmp_path):
    need_core_db()
    need_content_db()
    w = tm.Work(tmp_path / "work")
    out = tm.cmd_prepare(w, [1158, 8436, 999999])
    assert out["written"] == [1158, 8436] and 999999 in out["errors"]
    a = json.loads(w.input(1158).read_text())
    assert a["official_missing"] == ["preview", "kicker", "topics"]
    assert a["speaker_title"] == "President" and a["speaker_surname"] == "Moyle"
    assert len(a["topic_list"]) == 335 and len(a["paragraphs"]) > 10
    b = json.loads(w.input(8436).read_text())
    assert b["speaker_name"] == "Gérald Caussé" and b["speaker_title"] == "Bishop"
    assert b["official_missing"] == [] and "topic_list" not in b
    m = json.loads(w.manifest.read_text())
    assert m["prompt_sha256"] == tm.sha256_bytes((w.root / tm.PROMPT_NAME).read_bytes())
    assert m["prompt_sha256"] == tm.sha256_bytes(tm.PROMPT_SRC.read_bytes())
    assert (m["model"], m["effort"], m["topic_count"]) == ("claude-haiku-5-5", "high", 335)
    again = tm.cmd_prepare(w, [1158, 8436])
    assert again["written"] == [] and again["unchanged"] == [1158, 8436]


def test_a_surname_that_is_an_ordinary_word_needs_a_name_or_title():
    # Elder Child: "child" is an ordinary word in the talk, so only "elder child" or "john child" names him.
    paras = [{"p": 1, "text": "Every child is precious. Teach the child to pray."}]
    inp = make_input(speaker_name="John Child", speaker_surname="Child", paragraphs=paras)
    assert not tm.names_speaker("teaching a child to pray", inp, paras[0]["text"])
    assert tm.names_speaker("elder child", inp, paras[0]["text"])
    assert tm.names_speaker("john child talk", inp, paras[0]["text"])
    assert not tm.YEAR.search("ten virgins") and tm.YEAR.search("1830 restoration")
