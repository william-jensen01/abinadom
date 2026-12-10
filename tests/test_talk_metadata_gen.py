import copy
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from talk_metadata import checks as ck  # noqa: E402
from talk_metadata import driver as tm  # noqa: E402
from tests.scripture_world import need_content_db, need_core_db  # noqa: E402

PACKAGE = ROOT / "scripts" / "talk_metadata"
REAL_WORK = tm.DEFAULT_WORK
WORKFLOW_TS = ROOT / "workflows" / "talk-meta.ts"


def test_overlap_name_credit_and_one_added_word():
    talk = "Jesus Christ is our Savior. As we reach out to Him in faith, He will lift us up."
    src = "As we reach out to Him in faith, He will lift us up."
    assert ck.kicker_overlap("As we reach out to Jesus Christ in faith, He will lift us up.", src, talk) == 1.0
    k = set(ck.content("As we reach out to Jesus Christ in faith, He will lift us up."))
    assert ck.score(k, set(ck.content(src))) < 0.85
    src2 = "Prayer brings peace, strength, light, comfort and courage to every weary soul."
    one = "Prayer brings peace, strength, light, comfort and courage to every weary soul daily."
    two = "Prayer brings peace, strength, light, comfort and courage to every weary soul daily anywhere."
    assert ck.kicker_overlap(one, src2, src2) >= 0.85
    assert ck.kicker_overlap(two, src2, src2) < 0.85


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
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.")
    assert ck.check_result(r, make_input()) == []


def errs_for(inp=None, **over):
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.")
    for k, v in over.items():
        if v is _DROP:
            r.pop(k, None)
        else:
            r[k] = v
    return " | ".join(ck.check_result(r, inp or make_input()))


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
    ({"kicker": "Prayer brings peace."}, "kicker words: 3; it must be 8–40"),
    ({"kicker": "Prayer brings calm serenity tranquility to tired hearts, and our Heavenly Father hears us in His own time."}, "overlap"),
    ({"kicker": None, "kicker_source": None, "kicker_paragraphs": []}, "skipped has no reason"),
    ({"kicker": _DROP, "kicker_source": _DROP, "kicker_paragraphs": _DROP}, "kicker must be returned"),
    ({"topics": ["Prayer", "Prayers"]}, "not on the list"),
    ({"topics": ["Prayer", "Faith", "Missionary Work", "Revelation", "Fathers", "A", "B", "C", "D"]}, "not on the list"),
    ({"topics": []}, "skipped has no reason"),
    ({"preview": "President Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way."}, "must start with Elder Doe"),
    ({"preview": "Elder Doe teaches " + "that prayer matters " * 16}, "preview words: 51; it must be 1–50"),
    ({"preview": "John A. Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time."}, "must start with Elder Doe"),
    ({"preview": None, "preview_paragraphs": []}, "preview is null but skipped has no reason"),
    ({"preview": None, "preview_paragraphs": [3]}, "preview_paragraphs must be []"),
    ({"preview": "Elder Doe teaches that Heavenly Father hears every sincere prayer\nand answers it in His own time and way."}, "line break"),
    ({"preview_paragraphs": [1, 2, 3, 4, 5, 6]}, "preview_paragraphs count: 6; it must be 1–5"),
    ({"preview_paragraphs": []}, "got none"),
    ({"preview_paragraphs": [42]}, "don't exist"),
    ({"likely_questions": [{"q": f"How do I pray {i}?", "evidence": 3} for i in range(11)]}, "likely_questions: 11; it must be 1–10"),
    ({"likely_questions": []}, "likely_questions is [] but skipped has no reason"),
    ({"likely_questions": [{"q": f"How do I pray {i}?", "evidence": 30} for i in range(5)]}, "evidence P30"),
    ({"stories": [{"label": "mill", "kind": "family", "paragraph": 2, "quote": "my father took me to the new mill"}]}, "not copied exactly"),
    ({"stories": [{"label": "a", "kind": "family", "paragraph": 9, "quote": "the old mill"}]}, "P9 doesn't exist"),
    ({"stories": [{"label": "a", "kind": "dream", "paragraph": 2, "quote": "the old mill"}]}, "stories must be"),
    ({"search_terms": ["prayer", "peace"]}, "search_terms: 2; it must be 3–18"),
    ({"search_terms": [f"t{i}" for i in range(19)]}, "search_terms: 19; it must be 3–18"),
    ({"search_terms": []}, "search_terms is [] but skipped has no reason"),
    ({"search_terms": ["a b c d e f g h i", "b", "c", "d", "e"]}, "search term has 9 words"),
    ({"search_terms": ["faith", "b", "c", "d", "e"]}, "generic stop list"),
    ({"search_terms": ["Faith", "b", "c", "d", "e"]}, "generic stop list"),
    ({"search_terms": ["john a. doe", "b", "c", "d", "e"]}, "names the speaker"),
    ({"search_terms": ["elder doe", "b", "c", "d", "e"]}, "names the speaker"),
    ({"search_terms": ["a. doe's mill", "b", "c", "d", "e"]}, "names the speaker"),
    ({"search_terms": ["october conference 1961", "b", "c", "d", "e"]}, "holds a date"),
    ({"extra": 1}, "unknown key"),
    ({"skipped": {"mood": "n/a"}}, "unknown field"),
    ({"content_type": "read_for_speaker"}, "needs read_for_speaker: true"),
])
def test_each_check_fails(over, needle):
    assert needle in errs_for(**over)


def _official_input():
    inp = make_input(official={"preview": "Elder Doe teaches that prayer matters a great deal.",
                               "kicker": "Prayer brings peace to the weary soul.", "topics": ["Prayer"]},
                     official_missing=[], generate=list(tm.ALWAYS))
    inp.pop("topic_list")
    return inp


def test_presence_follows_the_official_labels():
    inp = _official_input()
    r = make_result(official_preview_kind="summary", official_kicker_kind="quote")
    ev = tm.evaluate(r, inp)
    assert ev["errors"] == []
    assert not set(tm.KICKER_GROUP + tm.PREVIEW_GROUP + ["topics"]) & set(ev["result"])
    assert set(ev["discarded"]) == {"preview", "kicker", "topics"}
    assert ev["discarded"]["preview"]["value"] == {"preview": r["preview"], "preview_paragraphs": r["preview_paragraphs"]}
    assert "'summary'" in ev["discarded"]["preview"]["reason"] and "'quote'" in ev["discarded"]["kicker"]["reason"]
    assert ev["discarded"]["topics"]["value"] == {"topics": ["Prayer", "Faith"]}
    assert sum(f.startswith(("preview discarded", "kicker discarded", "topics discarded")) for f in ev["fixes"]) == 3
    bare = {k: v for k, v in r.items() if k not in tm.KICKER_GROUP + tm.PREVIEW_GROUP + ["topics"]}
    ev2 = tm.evaluate(bare, inp)
    assert ev2["errors"] == [] and ev2["discarded"] == {} and ev2["result"] == ev["result"]
    r2 = dict(bare, official_preview_kind="opening_lines")
    assert "preview must be returned" in " | ".join(ck.check_result(r2, inp))
    r2.update(preview="Elder Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way.",
              preview_paragraphs=[3])
    assert ck.check_result(r2, inp) == []
    assert "can't be 'missing'" in " | ".join(ck.check_result(dict(bare, official_kicker_kind="missing"), inp))


def test_a_discarded_group_is_never_content_checked():
    inp = _official_input()
    r = make_result(official_preview_kind="summary", official_kicker_kind="quote",
                    preview="Mr. Smith " + "rambles " * 60, preview_paragraphs=[99],
                    kicker="Zebra quantum marmalade … [sic]", kicker_source="not in the talk", kicker_paragraphs=[3, 9],
                    topics=["Not On The List"] * 12)
    ev = tm.evaluate(r, inp)
    assert ev["errors"] == [] and set(ev["discarded"]) == {"preview", "kicker", "topics"}
    assert ev["discarded"]["kicker"]["value"]["kicker_source"] == "not in the talk"
    kept = tm.evaluate(dict(r, official_preview_kind="opening_lines", official_kicker_kind="editorial_note"), inp)
    errs = " | ".join(kept["errors"])
    assert "preview must start with" in errs and "kicker_source is not an exact copy" not in errs
    assert "two consecutive" in errs and "kicker contains an ellipsis" in errs


def test_an_unasked_title_or_null_title_is_discarded():
    for title in (None, "Prayer Is Heard"):
        ev = _ev(title=title)
        assert ev["errors"] == [] and "title" not in ev["result"]
        assert ev["discarded"]["title"] == {"value": {"title": title},
                                            "reason": "title isn't in generate: the talk's title isn't 'Untitled'"}


@pytest.mark.parametrize("ct", ["sustaining", "prayer"])
def test_a_sustaining_or_prayer_kicker_is_discarded_and_the_kept_one_is_null(ct):
    good = good_raw()
    ev = _ev(content_type=ct)
    assert ev["errors"] == []
    assert (ev["result"]["kicker"], ev["result"]["kicker_source"], ev["result"]["kicker_paragraphs"]) == (None, None, [])
    assert ev["discarded"]["kicker"]["value"] == {k: good[k] for k in tm.KICKER_GROUP}
    assert ct in ev["discarded"]["kicker"]["reason"] and ct in ev["result"]["skipped"]["kicker"]
    ev = _ev(content_type=ct, kicker="Zebra … quantum", kicker_source="nowhere", kicker_paragraphs=[42])
    assert ev["errors"] == [] and ev["discarded"]["kicker"]["value"]["kicker_source"] == "nowhere"
    ev = _ev(content_type=ct, kicker=None, kicker_source=None, kicker_paragraphs=[], skipped={"kicker": "a sustaining"})
    assert ev["errors"] == [] and ev["discarded"] == {} and ev["result"]["skipped"] == {"kicker": "a sustaining"}
    assert ev["fixes"] == []
    ev = _ev(content_type=ct, kicker=None, kicker_source=None, kicker_paragraphs=[])
    assert ev["errors"] == [] and ev["discarded"] == {} and ct in ev["result"]["skipped"]["kicker"]
    assert "kicker must be returned" in " | ".join(
        _ev(content_type=ct, kicker=_DROP, kicker_source=_DROP, kicker_paragraphs=_DROP)["errors"])
    assert _ev()["result"]["kicker"] == good["kicker"] and _ev()["discarded"] == {}


def test_a_sustaining_kicker_where_the_official_is_a_quote_is_discarded_for_the_label():
    inp = _official_input()
    ev = tm.evaluate(make_result(official_preview_kind="summary", official_kicker_kind="quote", content_type="sustaining"), inp)
    assert ev["errors"] == [] and "kicker" not in ev["result"] and "'quote'" in ev["discarded"]["kicker"]["reason"]


def test_validate_stores_discards_in_final_and_answer_of_puts_them_back(work, tmp_path):
    put_raw(work, dict(good_raw(), content_type="sustaining", title=None))
    assert tm.cmd_validate(work, [1234])[0]["status"] == "final"
    rec = json.loads(work.final(1234).read_text())
    assert set(rec["discarded"]) == {"kicker", "title"} and "title" not in rec and rec["kicker"] is None
    assert any(f.startswith("kicker discarded") for f in rec["fixes"])
    back = tm.answer_of(rec)
    assert back["kicker"] == good_raw()["kicker"] and back["title"] is None and "discarded" not in back
    assert tm.cmd_report(work)["discards"]["kicker: content_type 'sustaining': a sustaining or a prayer has no kicker"] == \
        {"count": 1, "non_null": 1, "talks": [1234]}
    out = tm.cmd_testwork(work, tm.Work(tmp_path / "t"), copies=1)
    t = tm.Work(tmp_path / "t")
    fake = json.loads((t.root / "fake" / f"{out['ids'][0]}.json").read_text())
    assert fake["kicker"] == good_raw()["kicker"] and fake["title"] is None
    tm.write_atomic(t.raw(out["ids"][0]), tm.dump(fake))
    assert tm.cmd_validate(t, out["ids"])[0]["status"] == "final"
    rec2 = json.loads(t.final(out["ids"][0]).read_text())
    assert {k: v for k, v in rec2.items() if k not in ("provenance", "talk_id")} == \
        {k: v for k, v in rec.items() if k not in ("provenance", "talk_id")}


def test_testwork_fills_a_pre_v4_answers_missing_groups_with_null(work, tmp_path):
    inp = _official_input()
    tm.write_atomic(work.input(1234), tm.dump(inp))
    bare = {k: v for k, v in make_result(official_preview_kind="summary", official_kicker_kind="quote").items()
            if k not in tm.KICKER_GROUP + tm.PREVIEW_GROUP + ["topics"]}
    put_raw(work, bare)
    assert tm.cmd_validate(work, [1234])[0]["status"] == "final"
    out = tm.cmd_testwork(work, tm.Work(tmp_path / "t"), copies=1)
    fake = json.loads((tmp_path / "t" / "fake" / f"{out['ids'][0]}.json").read_text())
    assert all(fake[k] in (None, []) for k in tm.KICKER_GROUP + tm.PREVIEW_GROUP)
    assert set(fake["skipped"]) == {"preview", "kicker"}


def test_unknown_title_accepts_any_of_the_five():
    inp = make_input(speaker_title=None)
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.",
                    preview="Brother Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way.")
    assert ck.check_result(r, inp) == []
    r["preview"] = "Mr. Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way today."
    assert "must start with one of" in " | ".join(ck.check_result(r, inp))


def test_kicker_across_two_paragraphs():
    r = make_result(kicker="The Lord answers every sincere prayer, though not always in the way we expect, and He answers in His own time.",
                    kicker_source="He hears us and He answers in His own time. I have learned that the Lord answers every sincere prayer, though not always in the way we expect.",
                    kicker_paragraphs=[3, 4])
    assert ck.check_result(r, make_input()) == []


def test_curly_quotes_and_whitespace_are_normalized_in_substring_checks():
    paras = list(PARAS)
    paras[1] = "When I was a boy my father said, “Look at the wheel,”  and   showed me how it turned."
    inp = make_input(paragraphs=[{"p": i + 1, "text": t} for i, t in enumerate(paras)])
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He answers in His own time.",
                    stories=[{"label": "the turning wheel", "kind": "family", "paragraph": 2,
                              "quote": 'my father said, "Look at the wheel," and showed me'}])
    assert ck.check_result(r, inp) == []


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
    assert (again["run_id"], again["attempt"], again["thread_id"]) == (final["provenance"]["run_id"], 1, "t-1")
    assert work.final(1234).read_bytes() == before
    assert tm.cmd_next(work) == []
    assert tm.cmd_report(work)["counts"]["final"] == 1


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
    assert tm.cmd_next(work) == [1234]
    [again] = tm.cmd_validate(work, [1234])
    assert again["status"] == "failed" and again["already"]
    assert again["retry"] and again["attempt"] == 1
    assert (again["run_id"], again["thread_id"]) == (rec["provenance"]["run_id"], rec["provenance"]["thread_id"])
    put_raw(work, make_result(search_terms=["faith"]), attempt=2)
    [res2] = tm.cmd_validate(work, [1234])
    assert res2["status"] == "failed" and not res2["retry"]
    assert tm.cmd_next(work) == []
    assert tm.cmd_claim(work, "r-2", [1234])["skipped"] == {1234: "exhausted"}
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
    assert tm.cmd_claim(work, "r-1", [1234])["claimed"] == [1234]
    assert "claimed by r-1" in tm.cmd_claim(work, "r-2", [1234])["skipped"][1234]
    real = tm.time.time
    monkeypatch.setattr(tm.time, "time", lambda: real() + tm.CLAIM_STALE_SECONDS + 1)
    assert tm.cmd_claim(work, "r-2", [1234])["claimed"] == [1234]
    assert tm.cmd_claim(work, "r-2", [999])["skipped"] == {999: "no input"}


def test_hash_sees_any_new_file_except_the_skipped_ones(work):
    h0 = tm.cmd_hash(work)
    tm.cmd_claim(work, "r-1", [1234])
    put_raw(work, good_raw())
    assert tm.cmd_hash(work, [1234]) == h0
    (work.root / "inputs" / "stray.txt").write_text("x")
    assert tm.cmd_hash(work, [1234])["sha256"] != h0["sha256"]


def test_write_atomic_leaves_no_temp_files(tmp_path):
    p = tmp_path / "a" / "b.json"
    assert tm.write_atomic(p, b"1")
    assert not tm.write_atomic(p, b"1")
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
    ("Primary General President", "2021-10-03", "Sister"),
    ("Relief Society General President", "2022-04-02", "President"),
    ("Young Men General President", "2020-10-03", "Brother"),
    ("Young Men General President", "2022-10-02", "President"),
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
    assert (m["kind"], m["model"], m["effort"], m["topic_count"]) == ("real", "claude-haiku-5-5", "high", 335)
    again = tm.cmd_prepare(w, [1158, 8436])
    assert again["written"] == [] and again["unchanged"] == [1158, 8436]


def test_a_surname_that_is_an_ordinary_word_needs_a_name_or_title():
    paras = [{"p": 1, "text": "Every child is precious. Teach the child to pray."}]
    inp = make_input(speaker_name="John Child", speaker_surname="Child", paragraphs=paras)
    assert not ck.names_speaker("teaching a child to pray", inp, paras[0]["text"])
    assert ck.names_speaker("elder child", inp, paras[0]["text"])
    assert ck.names_speaker("john child talk", inp, paras[0]["text"])
    assert not ck.YEAR.search("ten virgins") and ck.YEAR.search("1830 restoration")


def test_a_namesake_named_in_the_talk_is_not_the_speaker():
    text = "my great-great-grandfather, John Tanner, joined the Church. John Tanner believed them."
    inp = make_input(speaker_name="N. Eldon Tanner", speaker_surname="Tanner", paragraphs=[{"p": 1, "text": text}])
    assert not ck.names_speaker("john tanner", inp, text)
    assert not ck.names_speaker("john tanner's conversion", inp, text)
    assert ck.names_speaker("eldon tanner", inp, text)
    assert ck.names_speaker("president tanner", inp, text)
    assert ck.names_speaker("eldon tanner on morality", inp, text)
    assert not ck.names_speaker("william tanner", inp, text)


def test_a_famous_namesake_sharing_the_speakers_first_name_is_not_the_speaker():
    text = ("the Father and the Son appeared to the Prophet Joseph Smith. "
            "I know that Joseph Smith was and is a prophet. Hyrum Smith, the Patriarch.")
    inp = make_input(speaker_name="Joseph Fielding Smith", speaker_surname="Smith", speaker_title="President",
                     paragraphs=[{"p": 1, "text": text}])
    assert not ck.names_speaker("joseph smith prophet", inp, text)
    assert not ck.names_speaker("prophet joseph smith", inp, text)
    assert not ck.names_speaker("hyrum smith patriarch", inp, text)
    assert ck.names_speaker("joseph fielding smith", inp, text)
    assert ck.names_speaker("fielding smith", inp, text)
    assert ck.names_speaker("president smith", inp, text)
    assert ck.names_speaker("joseph smith and fielding smith", inp, text)
    assert ck.names_speaker("joseph smith and president smith", inp, text)
    assert not ck.names_speaker("samuel smith", inp, text)
    text2 = "my grandfather Henry Eyring, and Heinrich Eyring before him"
    inp2 = make_input(speaker_name="Henry B. Eyring", speaker_surname="Eyring", speaker_title="President",
                      paragraphs=[{"p": 1, "text": text2}])
    assert ck.names_speaker("henry eyring", inp2, text2)
    assert not ck.names_speaker("heinrich eyring", inp2, text2)
    text3 = "Fraternally yours, Stephen L Richards"
    inp3 = make_input(speaker_name="Stephen L Richards", speaker_surname="Richards", paragraphs=[{"p": 1, "text": text3}])
    assert ck.names_speaker("stephen l richards testimony", inp3, text3)
    assert ck.names_speaker("stephen richards", inp3, text3)


def test_the_bare_surname_alone_never_names_the_speaker():
    text = "Brother Young, I find it much harder here to withstand temptation."
    inp = make_input(speaker_name="Clifford E. Young", speaker_surname="Young", paragraphs=[{"p": 1, "text": text}])
    assert not ck.names_speaker("temptation for young people", inp, text)
    assert ck.names_speaker("elder young", inp, text) and ck.names_speaker("clifford young", inp, text)
    assert ck.names_speaker("clifford e young", inp, text) and ck.names_speaker("e. young", inp, text)
    inp2 = make_input(speaker_name="Russell M. Nelson", speaker_surname="Nelson", speaker_title="President",
                      paragraphs=[{"p": 1, "text": "x"}])
    assert not ck.names_speaker("nelson on prophets", inp2, "x")
    assert ck.names_speaker("president nelson on prophets", inp2, "x")
    assert ck.names_speaker("russell nelson", inp2, "x") and ck.names_speaker("russell m nelson", inp2, "x")
    assert ck.names_speaker("m. nelson", inp2, "x")
    assert not ck.names_speaker("m and nelson", inp2, "x") and not ck.names_speaker("m nelson", inp2, "x")
    inp3 = make_input(speaker_name="Eran A. Call", speaker_surname="Call", paragraphs=[{"p": 1, "text": "x"}])
    assert not ck.names_speaker("a call to serve", inp3, "x") and ck.names_speaker("eran a. call", inp3, "x")


def test_next_with_an_empty_list_means_no_talks(work):
    assert tm.cmd_next(work, []) == []
    assert tm.cmd_next(work, None) == [1234]
    assert tm.main(["--work", str(work.root), "next", "--ids"]) == 0


def test_claim_gives_each_talk_its_attempt_and_errors(work):
    assert tm.cmd_claim(work, "r-1", [1234])["jobs"] == [
        {"id": 1234, "attempt": 1, "errors": [], "generate": tm.ALWAYS + ["preview", "kicker", "topics"]}]
    put_raw(work, make_result(search_terms=["faith"]))
    tm.cmd_validate(work, [1234])
    job = tm.cmd_claim(work, "r-2", [1234])["jobs"][0]
    assert job["attempt"] == 2 and any("generic stop list" in e for e in job["errors"])


def test_fresh_claim_from_another_run_is_skipped_and_stale_one_taken(work, monkeypatch):
    tm.cmd_claim(work, "other", [1234])
    out = tm.cmd_claim(work, "mine", [1234])
    assert out["claimed"] == [] and out["skipped"] == {1234: "claimed by other"} and out["jobs"] == []
    real = tm.time.time
    monkeypatch.setattr(tm.time, "time", lambda: real() + tm.CLAIM_STALE_SECONDS - 5)
    assert tm.cmd_claim(work, "mine", [1234])["claimed"] == []
    monkeypatch.setattr(tm.time, "time", lambda: real() + tm.CLAIM_STALE_SECONDS + 1)
    assert tm.cmd_claim(work, "mine", [1234])["claimed"] == [1234]
    assert json.loads(work.claim(1234).read_text())["run"] == "mine"
    assert tm.CLAIM_STALE_SECONDS == 30 * 60


def test_release_drops_only_this_runs_claims_on_talks_without_raw(work):
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    tm.cmd_claim(work, "r-1", [1234, 5678])
    put_raw(work, good_raw())
    out = tm.cmd_release(work, "r-2", [1234, 5678])
    assert out == {"released": [], "kept": {1234: "held by r-1", 5678: "held by r-1"}, "parked": []}
    out = tm.cmd_release(work, "r-1", [1234, 5678, 999])
    assert out["released"] == [5678] and out["kept"] == {1234: "raw waiting for validate"}
    assert work.claim(1234).exists() and not work.claim(5678).exists()
    assert tm.cmd_claim(work, "r-3", [5678])["claimed"] == [5678]


def test_reason_key_groups_failures_of_one_kind():
    assert tm.reason_key("kicker has 31 words; it must have 12–28") == "kicker has N words; it must have N–N"
    assert tm.reason_key("search term names the speaker: 'henry d. moyle'") == "search term names the speaker: …"
    assert tm.reason_key("kicker_source is not an exact copy of text in P3+P4") == \
        tm.reason_key("kicker_source is not an exact copy of text in P12")


def _provider_log(path, thread, sizes, duration_ms, util):
    lines = []
    for n in sizes:
        lines.append({"event": {"payload": {"event": {"type": "message_start", "message": {"usage": {
            "input_tokens": 2, "cache_creation_input_tokens": n - 1002, "cache_read_input_tokens": 1000}}}}}})
    lines.append({"event": {"payload": {"type": "rate_limit_event", "rate_limit_info": {
        "unifiedWindows": {"five_hour": {"utilization": util}}}}}})
    lines.append({"event": {"payload": {"type": "result", "duration_ms": duration_ms, "total_cost_usd": 0.015,
                                        "usage": {"output_tokens": 9000}}}})
    path.mkdir(parents=True, exist_ok=True)
    (path / f"events.{thread.replace(':', '-')}.log").write_text(
        "".join(f"[2026-11-30T09:16:40.002Z] NTIVE: {json.dumps(x)}\n" for x in lines))


def test_report_breaks_failures_down_and_reads_usage(work, tmp_path):
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    put_raw(work, make_result(search_terms=["faith"]))
    tm.cmd_validate(work, [1234])
    put_raw(work, good_raw(), attempt=2)
    tm.cmd_validate(work, [1234])
    tm.write_atomic(work.root / "runs" / "r-1.json", tm.dump({"talks": [
        {"id": 5678, "agent": "failed", "reason": "usage limit reached (resets 3pm)", "started_at": "2026-11-30T09:00:00Z", "ended_at": None},
        {"id": 1234, "agent": "done", "reason": None, "started_at": "2026-11-30T09:00:00Z", "ended_at": "2026-11-30T09:00:41Z"},
    ]}))
    logs = tmp_path / "logs"
    _provider_log(logs, "t-1", [49000, 61000, 72000], 41000, 0.04)
    rep = tm.cmd_report(work, provider_logs=logs)
    assert rep["counts"] == {"final": 1, "pending": 1, "raw_waiting": 0, "inputs": 2}
    assert rep["first_try"] == {"answers": 1, "passed": 0}
    [(key, entry)] = [(k, v) for k, v in rep["failures_by_reason"].items() if "generic stop list" in k]
    assert entry == {"count": 1, "talks": [1234]}
    assert list(rep["agent_failures"].values()) == [{"count": 1, "talks": [5678]}]
    assert rep["time"]["wall_s_start_to_raw"]["max"] == 41.0
    assert rep["usage"]["largest_request_tokens"] == 72000 and rep["usage"]["largest_request_talk"] == 1234
    assert rep["usage"]["five_hour_utilization_seen"] == [0.04, 0.04]
    assert rep["time"]["agent_s"]["max"] == 41.0
    assert tm.cmd_report(work, ids=[5678])["counts"] == {"pending": 1, "raw_waiting": 0, "inputs": 1}


def _labelled(preview=None, kicker=None, date="1975-04-05", **over):
    missing = [f for f, v in (("preview", preview), ("kicker", kicker)) if not v] + ["topics"]
    return tm.measure_labels(make_input(date=date, official={"preview": preview, "kicker": kicker, "topics": []},
                                        official_missing=missing, **over))


def test_preview_kinds():
    assert _labelled(PARAS[0])["preview_kind"] == "opening_lines"
    assert _labelled(PARAS[1])["preview_kind"] == "opening_lines"
    assert _labelled(PARAS[3])["preview_kind"] == "pull_quote"
    lab = _labelled("Some years ago a [faithful] young missionary in Chile knelt in a small chapel … and prayed for help to learn the language.")
    assert lab["preview_kind"] == "pull_quote" and lab["preview_basis"].startswith("partial")
    assert _labelled("Elder Doe teaches that our Heavenly Father hears every prayer.")["preview_kind"] == "summary"
    lab = _labelled("Elder Doe teaches that as we pray to our Heavenly Father, He hears us and He answers in His own time.")
    assert lab["preview_kind"] == "summary"
    assert _labelled("Elder Doh of the Seventy explains why prayer matters.")["preview_kind"] == "summary"
    lab = _labelled("Address delivered at general conference Saturday morning, April 3, 1971")
    assert (lab["preview_kind"], lab["preview_pattern"]) == ("editorial_note", "address_delivered")
    lab = _labelled('John A. Doe delivers a message titled "Ask in Faith."')
    assert (lab["preview_kind"], lab["preview_pattern"]) == ("editorial_note", "message_titled")
    assert _labelled("(Read by his son, George J. Romney)")["preview_kind"] == "editorial_note"
    lab = _labelled("Prayer is the key that opens heaven's door.")
    assert lab["preview_kind"] == "pull_quote" and lab["ambiguous"]


def test_kicker_kinds_and_citations():
    assert _labelled(kicker="Prayer brings peace to the weary soul.")["kicker_kind"] == "quote"
    lab = _labelled(kicker="Address delivered Sunday morning, October 3, 1971", date="1971-10-03")
    assert lab["kicker_kind"] == "editorial_note"
    assert _labelled(kicker="Sisters share what the work means to them.", date="1992-03-14")["kicker_kind"] == "editorial_note"
    lab = _labelled(kicker="Humility about who we are is essential.", date="2017-09-30")
    assert lab["kicker_kind"] == "quote" and "paraphrase" in lab["kicker_basis"]
    lab = _labelled(kicker="From a satellite broadcast given at the Salt Lake Tabernacle 21 February 1999", date="1999-02-21")
    assert lab["kicker_kind"] == "editorial_note"
    assert tm.found_in("Prayer brings peace to the weary soul.”Isaiah 7:15", tm.norm(PARAS[2]))["how"] == "exact"
    assert tm.found_in("Prayer brings peace to the weary soul (Isaiah 7:15).", tm.norm(PARAS[2]))["how"] == "exact"
    assert tm.found_in("Prayer brings peace (see 3 Nephi 27:21; Mosiah 26:22) to the weary soul.", tm.norm(PARAS[2]))["how"] == "exact"
    assert tm.found_in("Prayer brings peace (see 3 Nephi 27:21; Mosiah 26:22; 27:13) to the weary soul.", tm.norm(PARAS[2]))["how"] == "exact"


def test_testwork_makes_a_folder_whose_fake_answers_validate(work, tmp_path):
    put_raw(work, good_raw())
    tm.cmd_validate(work, [1234])
    out = tm.cmd_testwork(work, tm.Work(tmp_path / "t"), copies=2)
    assert out["ids"] == [901234, 911234]
    t = tm.Work(tmp_path / "t")
    assert tm.read_json(t.manifest) == dict(tm.read_json(work.manifest), kind="test")
    assert tm.cmd_next(t) == [901234, 911234]
    for tid in out["ids"]:
        tm.write_atomic(t.raw(tid), (t.root / "fake" / f"{tid}.json").read_bytes())
    assert [r["status"] for r in tm.cmd_validate(t, out["ids"])] == ["final", "final"]


def test_version_reports_the_api_the_workflow_needs():
    assert tm.cmd_version()["api"] == tm.SCRIPT_API
    ts = WORKFLOW_TS.read_text()
    assert f"const SCRIPT_API = {tm.SCRIPT_API};" in ts


def test_prompt_version_matches_the_workflow_and_prompt_file():
    v = tm.cmd_version()
    assert v["prompt_version"] == tm.PROMPT_VERSION == 1
    assert v["schema_version"] == tm.SCHEMA_VERSION == 1
    ts = WORKFLOW_TS.read_text()
    assert f"const PV = {tm.PROMPT_VERSION};" in ts
    assert tm.PROMPT_SRC.name == "prompt_v1.md" == tm.PROMPT_NAME
    assert sorted(p.name for p in (ROOT / "docs" / "talk-metadata").glob("prompt_v*.md")) == ["prompt_v1.md"]
    assert 'workflow("talk-batch", { version: 13,' in ts and 'workflow("talk-batch-test", { version: 13,' in ts
    assert re.search(r'"talk-meta",\s*\{ version: 13,', ts) and re.search(r'"talk-meta-test",\s*\{ version: 13,', ts)


def test_prompt_rules_for_every_field_are_numbered_in_order_and_cross_references_hold():
    text = tm.PROMPT_SRC.read_text()
    section = text.split("## Rules for every field", 1)[1].split("\n## ", 1)[0]
    nums = [int(m) for m in re.findall(r"^(\d+)\. ", section, re.M)]
    assert nums == list(range(1, 8))
    assert re.search(r"^4\. When the text can't honestly support a field", section, re.M)
    assert re.search(r"^5\. \*\*The content type is a label", section, re.M)
    refs = re.findall(r"rule (\d+)", text.split("## Rules for every field", 1)[1].split("\n## ", 1)[1])
    assert refs and set(refs) == {"4"}


def test_prompt_always_asks_for_the_preview_and_kicker():
    text = tm.PROMPT_SRC.read_text()
    for gone in ("Do you generate one?", "Generate a preview (`preview`, `preview_paragraphs`) whenever",
                 "a `summary` needs none", "Leave out the `kicker` group", "## preview (when", "## kicker (when"):
        assert gone not in text, gone
    assert "## preview (always)" in text and "## kicker (always)" in text
    assert "always return a generated preview\nand kicker" in text
    shape = _section(text, "Result shape")
    assert "Every talk returns the `kicker` group" in shape and "Include `topics`\nand `title` only when `generate` lists them" in shape
    assert "Most names are lowercase ('faith', 'repentance',\n  'death'); only proper names are capitalized." in _section(text, "topics")
    assert "**A sustaining or a prayer has no kicker:** skip it as in rule 4." in _section(text, "kicker")
    assert "plea" not in text.lower()


def _section(text, head):
    return text.split(f"\n## {head}", 1)[1].split("\n## ", 1)[0]


def test_prompt_kicker_rules():
    kicker = _section(tm.PROMPT_SRC.read_text(), "kicker")
    assert "Never use as a source" not in kicker
    assert "a sentence the speaker composed" in kicker
    assert "**A sustaining or a prayer has no kicker:**" in kicker
    assert "reworded" in kicker and "hymn or song" in kicker and "Hymns, no." in kicker
    assert "**An introduction or closing remarks:**" in kicker


KICKER_EXAMPLES = {
    8639: "True joy rests on our willingness to come closer to Christ and witness for\n  ourselves",
    8881: "I testify that the law of tithing is a law of faith. As we obey it, we\n  demonstrate our trust in the Lord",
    8744: "As we reach out to Him in faith, He will always be there",
    8789: "The invitation to repent is an expression of God’s love. Saying yes to that\n  invitation is an expression of ours",
    8752: "He was “blessed to open the last dispensation,” and we are blessed that he\n  did",
    8835: "the conference we convene today is different because it begins with what\n  we call a solemn assembly",
}


def test_prompt_kicker_examples_are_real_church_kickers_outside_the_pilot():
    need_core_db()
    need_content_db()
    kicker = _section(tm.PROMPT_SRC.read_text(), "kicker")
    examples = kicker.split("as `kicker_source` → `kicker`:", 1)[1].split("\nChecks:", 1)[0]
    items = [" ".join(x.split()) for x in re.split(r"\n- ", "\n" + examples.strip()) if x.strip()]
    assert len(items) == len(KICKER_EXAMPLES)
    church = {tid: (inp, err) for tid, inp, err in tm.build_inputs(sorted(KICKER_EXAMPLES), topic_list=[])}
    for item, (tid, src) in zip(items, KICKER_EXAMPLES.items()):
        src = " ".join(src.split())
        assert item.startswith(src + " → "), (tid, item)
        inp, err = church[tid]
        assert err is None, (tid, err)
        official = inp["official"]["kicker"]
        assert inp["date"] >= "2023" and official, tid
        shown = item.split(" → ", 1)[1]
        if shown.startswith("the same"):
            assert tm.norm(src) == tm.norm(official), tid
        else:
            assert shown.startswith(official), tid
        paras = [p["text"] for p in inp["paragraphs"]]
        at = [i for i in range(len(paras)) if tm.norm(src) in tm.norm(" ".join(paras[i:i + 2]))]
        assert at, tid
        source_text = " ".join(paras[at[0]:at[0] + 2])
        assert ck.kicker_overlap(official, source_text, " ".join(paras)) >= ck.KICKER_OVERLAP_MIN, tid
    pilot = tm.DEFAULT_MEASURED and tm.DEFAULT_MEASURED / "sample" / "pilot50.json"
    if pilot and pilot.exists():
        assert not set(KICKER_EXAMPLES) & set(json.loads(pilot.read_text())["ids"])


REAL_LABELS = {
    2000: ("editorial_note", "editorial_note"),
    2459: ("opening_lines", None),
    3650: ("editorial_note", "editorial_note"),
    5461: ("editorial_note", None),
    6236: ("editorial_note", "editorial_note"),
    8051: ("summary", "quote"),
    8738: ("summary", "quote"),
    8270: ("summary", "quote"),
    8844: ("summary", "quote"),
    3130: ("opening_lines", None),
    7025: ("pull_quote", "quote"),
}


def test_measured_labels_on_real_talks():
    need_core_db()
    need_content_db()
    got = {t["talk_id"]: t for t in tm.survey(sorted(REAL_LABELS))}
    for tid, (pk, kk) in REAL_LABELS.items():
        lab = got[tid]["labels"]
        assert (lab["preview_kind"], lab["kicker_kind"]) == (pk, kk), (tid, lab)
    assert got[8051]["labels"]["kicker_basis"] == "exact in talk"
    assert "paraphrase" in got[8738]["labels"]["kicker_basis"]
    assert got[2459]["input_sha256"] == tm.sha256_bytes(tm.dump(got[2459]["inp"]))


def test_outright_agent_failures_park_a_talk(work):
    tm.cmd_claim(work, "r-1", [1234])
    out = tm.cmd_release(work, "r-1", [1234], count_failure=[1234], reason="it was not done after 15 minutes")
    assert out == {"released": [1234], "kept": {}, "parked": []}
    assert work.status(1234) == "pending" and tm.cmd_next(work) == [1234]
    out = tm.cmd_release(work, "r-2", [], count_failure=[1234], reason="it was not done after 15 minutes")
    assert out["parked"] == [1234] and work.status(1234) == "parked"
    assert tm.cmd_next(work) == [] and tm.cmd_claim(work, "r-3", [1234])["skipped"] == {1234: "parked"}
    rep = tm.cmd_report(work)
    assert rep["counts"]["parked"] == 1 and len(rep["parked"][1234]) == 2
    tm.write_atomic(work.input(1234), tm.dump(make_input(title="Changed")))
    assert work.status(1234) == "pending"


def test_a_failed_once_talk_can_be_parked_but_an_exhausted_one_stays_exhausted(work):
    put_raw(work, make_result(search_terms=["faith"]))
    tm.cmd_validate(work, [1234])
    tm.cmd_release(work, "r", [], count_failure=[1234, 1234])
    assert work.status(1234) == "parked"


def test_report_raw_waiting_respects_ids(work):
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    put_raw(work, good_raw())
    assert tm.cmd_report(work)["counts"]["raw_waiting"] == 1
    assert tm.cmd_report(work, ids=[5678])["counts"]["raw_waiting"] == 0


def test_measured_files_must_stay_outside_the_work_folder(work, tmp_path):
    with pytest.raises(SystemExit):
        tm.outside_work(work, work.root / "measured" / "labels.json")
    with pytest.raises(SystemExit):
        tm.cmd_labels(work, measured=work.root)
    assert tm.outside_work(work, tmp_path / "measured" / "labels.json")
    with pytest.raises(SystemExit):
        tm.cmd_labels(work, measured=None)


def test_the_folders_come_from_the_flags_or_the_environment(monkeypatch, work, capsys):
    monkeypatch.setattr(tm, "DEFAULT_WORK", None)
    with pytest.raises(SystemExit):
        tm.main(["next"])
    assert "TALK_META_WORK" in capsys.readouterr().err
    assert tm.main(["version"]) == 0
    capsys.readouterr()
    monkeypatch.setattr(tm, "DEFAULT_WORK", work.root)
    assert tm.main(["next"]) == 0
    assert json.loads(capsys.readouterr().out) == [1234]


def _ev(inp=None, **over):
    r = good_raw()
    for k, v in over.items():
        if v is _DROP:
            r.pop(k, None)
        else:
            r[k] = v
    return tm.evaluate(r, inp or make_input())


def test_topic_case_is_fixed_to_the_lists_spelling_and_a_name_off_the_list_still_fails():
    ev = _ev(topics=["prayer", "FAITH", "Faith"])
    assert ev["errors"] == []
    assert ev["result"]["topics"] == ["Prayer", "Faith"]
    assert any("spelled as the list has it" in f for f in ev["fixes"])
    assert any("duplicate topic" in f for f in ev["fixes"])
    assert "not on the list" in " | ".join(_ev(topics=["prayers", "Faith"])["errors"])


def test_real_topic_names_never_differ_only_by_case():
    need_core_db()
    names = tm.topic_names()
    assert len(names) == 335
    assert len({n.lower() for n in names}) == len(names)


def test_kicker_source_trailing_punctuation_is_ignored_but_words_must_be_exact():
    for end in (",", ";", ":", "!", "?", "", ". "):
        assert _ev(kicker_source="He hears us and He answers in His own time" + end,
                   kicker="As we pray to our Heavenly Father, He hears us and He answers in His own time.")["errors"] == [], end
    errs = " | ".join(_ev(kicker_source="He hears us and He replies in His own time.")["errors"])
    assert "not an exact copy" in errs


def test_terms_questions_and_story_labels_are_normalized_not_failed():
    qs = [{"q": "How do I know God hears my prayers", "evidence": 3},
          {"q": "How do I know God hears my prayers?", "evidence": 3},
          {"q": "Why are some prayers not answered right away.", "evidence": 4},
          {"q": "How can I pray when I feel weary?", "evidence": 3},
          {"q": "What is a sincere prayer?", "evidence": 4},
          {"q": "How can prayer help me learn a language on a mission?", "evidence": 5}]
    story = {"label": "the old mill wheel", "kind": "family", "paragraph": 2,
             "quote": "my father took me to the old mill on the river"}
    ev = _ev(search_terms=["Answered Prayer", "answered prayer", " Mission Language", "peace", "sincere prayer"],
             likely_questions=qs, stories=[story, dict(story, quote="showed me how the great wheel turned")])
    assert ev["errors"] == []
    r = ev["result"]
    assert r["search_terms"] == ["answered prayer", "mission language", "peace", "sincere prayer"]
    assert [q["q"] for q in r["likely_questions"]][:2] == ["How do I know God hears my prayers?",
                                                          "Why are some prayers not answered right away?"]
    assert len(r["likely_questions"]) == 5 and len(r["stories"]) == 1
    assert len(ev["fixes"]) >= 5


@pytest.mark.parametrize("over,note", [
    ({"kicker": "Heavenly Father hears us and He answers in His own time."}, "kicker words: 11 (12–28 asked)"),
    ({"preview": "Elder Doe teaches that Heavenly Father hears prayer and answers."}, "preview words: 10 (15–35 asked)"),
    ({"preview_paragraphs": [1, 2, 3, 4]}, "preview_paragraphs count: 4 (1–3 asked)"),
    ({"likely_questions": [{"q": "How do I pray?", "evidence": 3}]}, "likely_questions: 1 (5–8 asked)"),
    ({"likely_questions": [{"q": f"How do I pray {i}?", "evidence": 3} for i in range(9)]}, "likely_questions: 9"),
    ({"search_terms": ["prayer", "peace", "mission"]}, "search_terms: 3 (5–15 asked)"),
    ({"search_terms": [f"t{i}" for i in range(18)]}, "search_terms: 18 (5–15 asked)"),
    ({"search_terms": ["blessed are they which do mourn", "b", "c", "d", "e"]}, "search term has 6 words (5 asked)"),
    ({"search_terms": ["a b c d e f g h", "b", "c", "d", "e"]}, "search term has 8 words"),
    ({"topics": ["Prayer"]}, "topics: 1 (2–6 asked)"),
    ({"topics": ["Prayer", "Faith", "Missionary Work", "Revelation", "Fathers", "Prayer"]}, None),
])
def test_ranges_are_advisories_inside_the_hard_limits(over, note):
    ev = _ev(**over)
    assert ev["errors"] == []
    if note:
        assert any(note in n for n in ev["advisories"]), ev["advisories"]


def test_seven_or_eight_topics_are_an_advisory():
    topics = [f"T{i}" for i in range(8)]
    ev = _ev(inp=make_input(topic_list=topics), topics=topics)
    assert ev["errors"] == [] and "topics: 8 (2–6 asked)" in ev["advisories"]


def test_zero_is_fine_with_a_reason():
    ev = _ev(likely_questions=[], search_terms=[], topics=[], stories=[],
             skipped={"likely_questions": "a prayer; it answers nothing", "search_terms": "nothing distinctive",
                      "topics": "nothing fits"})
    assert ev["errors"] == []


def test_a_half_returned_group_counts_as_skipped_and_never_crashes():
    ev = _ev(preview=None, preview_paragraphs=_DROP, skipped={"preview": "no title shown"})
    assert ev["errors"] == [] and ev["result"]["preview_paragraphs"] == []
    ev = _ev(kicker=None, kicker_source=_DROP, kicker_paragraphs=_DROP, skipped={"kicker": "a petition"})
    assert ev["errors"] == [] and ev["result"]["kicker_paragraphs"] == []
    assert "preview must be returned" in " | ".join(_ev(preview=_DROP, preview_paragraphs=_DROP)["errors"])
    errs = " | ".join(_ev(preview_paragraphs=_DROP)["errors"])
    assert "preview must be returned" in errs
    errs = " | ".join(_ev(kicker_paragraphs=_DROP)["errors"])
    assert "kicker must be returned" in errs


def test_null_title_may_start_the_preview_with_the_full_name():
    inp = make_input(speaker_title=None)
    pv = "John A. Doe shares that Heavenly Father hears every sincere prayer and answers it in His own time and way."
    assert _ev(inp=inp, preview=pv)["errors"] == []
    assert "must start with Elder Doe" in " | ".join(_ev(preview=pv)["errors"])


def test_prayer_is_a_content_type_and_other_still_needs_a_reason():
    assert _ev(content_type="prayer")["errors"] == []
    assert "content_type_reason" in " | ".join(_ev(content_type="other")["errors"])


def test_generated_title_only_for_untitled_talks():
    inp = make_input(title="Untitled", generate=tm.ALWAYS + ["preview", "kicker", "topics", "title"])
    assert "title must be returned" in " | ".join(_ev(inp=inp)["errors"])
    assert _ev(inp=inp, title="Answers to Sincere Prayer")["errors"] == []
    assert _ev(inp=inp, title=None, skipped={"title": "no message"})["errors"] == []
    assert "skipped has no reason" in " | ".join(_ev(inp=inp, title=None)["errors"])
    for bad, needle in (("Prayer", "1 words"), ("one two three four five six seven eight nine ten eleven", "11 words"),
                        ("Untitled", "can't be 'Untitled'"), ("“Answers to Prayer”", "quotation marks"),
                        ('"Answers to Prayer"', "quotation marks"), ("Answers to\nPrayer", "line break")):
        assert needle in " | ".join(_ev(inp=inp, title=bad)["errors"]), bad


def test_build_input_asks_for_a_title_only_when_untitled_and_drops_markup_paragraphs():
    row = {"title": "Untitled", "speaker_given_names": "David O.", "speaker_last_names": "McKay",
           "session_date": "1954-04-03", "talk_preview": None, "kicker": None, "topics_str": None}
    inp = tm.build_input(687, row, None, ["One.", "Two.", "end #primary", " end #secondary "], ["faith"])
    assert inp["generate"][-1] == "title" and [p["text"] for p in inp["paragraphs"]] == ["One.", "Two."]
    inp2 = tm.build_input(1, dict(row, title="Faith"), None, ["One."], ["faith"])
    assert "title" not in inp2["generate"]
    assert not tm.is_junk_paragraph("The end #primary goal of life")


def test_validate_records_fixes_and_advisories_and_testwork_strips_them(work, tmp_path):
    put_raw(work, dict(good_raw(), topics=["prayer", "faith"],
                       search_terms=["Answered Prayer", "waiting on the lord", "mission language", "peace",
                                     "blessed are they which do mourn"]))
    assert tm.cmd_validate(work, [1234])[0]["status"] == "final"
    rec = json.loads(work.final(1234).read_text())
    assert rec["topics"] == ["Prayer", "Faith"] and rec["search_terms"][0] == "answered prayer"
    assert rec["fixes"] and rec["advisories"]
    out = tm.cmd_testwork(work, tm.Work(tmp_path / "t"), copies=1)
    fake = json.loads((tmp_path / "t" / "fake" / f"{out['ids'][0]}.json").read_text())
    assert not set(tm.RECORD_EXTRAS) & set(fake)


def test_a_crashing_check_becomes_a_failed_verdict_with_its_retry(work, monkeypatch):
    put_raw(work, good_raw())
    monkeypatch.setattr(tm, "evaluate", lambda r, i: 1 / 0)
    v = tm.cmd_validate(work, [1234])[0]
    assert v["status"] == "failed" and v["retry"] and v["errors"][0].startswith("check crashed: ZeroDivisionError")
    assert work.failed(1234).exists() and not work.raw(1234).exists()




def test_5266s_raw_answer_validates_without_crashing():
    if REAL_WORK is None:
        pytest.skip("TALK_META_WORK is not set")
    raw_path, inp_path = REAL_WORK / "raw" / "5266.json", REAL_WORK / "inputs" / "5266.json"
    if not raw_path.exists() or not inp_path.exists():
        pytest.skip("the pilot's raw/5266.json is gone (the v1 re-pilot moved on)")
    raw, inp = json.loads(raw_path.read_text()), json.loads(inp_path.read_text())
    assert "preview_paragraphs" not in raw and raw["preview"] is None
    ev = tm.evaluate(raw, inp)
    assert ev["errors"] == [] and ev["result"]["preview_paragraphs"] == []


def test_claim_validates_a_waiting_raw_first_and_gives_a_retry_its_previous_answer(work):
    put_raw(work, make_result(search_terms=["faith", "b", "c", "d", "e"]))
    out = tm.cmd_claim(work, "r-2", [1234])
    assert [v["status"] for v in out["validated"]] == ["failed"]
    job = out["jobs"][0]
    assert job["attempt"] == 2 and job["previous"]["search_terms"][0] == "faith"
    assert any("generic stop list" in e for e in job["errors"])
    put_raw(work, good_raw(), attempt=2)
    out = tm.cmd_claim(work, "r-3", [1234])
    assert out["validated"] == [] and "claimed by r-2" in out["skipped"][1234]
    out = tm.cmd_claim(work, "r-2", [1234])
    assert [v["status"] for v in out["validated"]] == ["final"] and out["skipped"] == {1234: "final"}


def test_release_with_raw_drops_this_runs_claim_so_the_next_attempt_validates_it(work):
    tm.cmd_claim(work, "r-1", [1234])
    put_raw(work, good_raw())
    assert tm.cmd_release(work, "r-1", [1234])["kept"] == {1234: "raw waiting for validate"}
    assert "claimed by r-1" in tm.cmd_claim(work, "r-2", [1234])["skipped"][1234]
    assert tm.cmd_release(work, "r-1", [1234], with_raw=True)["released"] == [1234]
    out = tm.cmd_claim(work, "r-2", [1234])
    assert [v["status"] for v in out["validated"]] == ["final"] and out["skipped"] == {1234: "final"}


def test_an_empty_question_fails_and_a_damaged_meta_doesnt_crash_validate(work):
    qs = [{"q": "", "evidence": 3}] + make_result()["likely_questions"]
    assert "a question is empty" in " | ".join(_ev(likely_questions=qs)["errors"])
    put_raw(work, good_raw())
    work.raw_meta(1234).write_text("[1, 2]")
    assert tm.cmd_validate(work, [1234])[0]["status"] == "final"


STORIES_LINE = """- One story is one event told as a whole. When the speaker walks through
  several moments of one account (a life, a journey, a sequence of events),
  return it once, labelled for the whole. A passing mention of an event in a
  clause isn't a story.
"""


def test_prompt_stories_line():
    text = tm.PROMPT_SRC.read_text()
    assert text.count(STORIES_LINE) == 1
    stories = _section(text, "stories")
    assert stories.index("Include every story") < stories.index("One story is one event") < stories.index("For each story:")


def test_hash_without_outputs_ignores_only_the_folders_the_workflow_writes(work):
    h0 = tm.cmd_hash(work, without_outputs=True)
    for d in tm.WORKFLOW_OUTPUT_DIRS:
        (work.root / d).mkdir(exist_ok=True)
        (work.root / d / "x.json").write_text("{}")
    assert tm.cmd_hash(work, without_outputs=True) == h0
    assert tm.cmd_hash(work)["sha256"] != h0["sha256"]
    for stray in (work.root / "inputs" / "raw" / "x.json", work.root / "notes.txt", work.root / "new" / "x"):
        stray.parent.mkdir(parents=True, exist_ok=True)
        stray.write_text("x")
        assert tm.cmd_hash(work, without_outputs=True)["sha256"] != h0["sha256"], stray
        stray.unlink()
    assert tm.cmd_hash(work, without_outputs=True) == h0
    (work.root / "manifest.json").write_text("{}")
    assert tm.cmd_hash(work, without_outputs=True)["sha256"] != h0["sha256"]


def test_report_counts_stories_sharing_a_paragraph(work):
    s = good_raw()["stories"][0]
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    put_raw(work, dict(good_raw(), stories=[s, dict(s, label="the mill on the river"), dict(s, label="a third one")]))
    assert tm.cmd_validate(work, [1234])[0]["status"] == "final"
    rep = tm.cmd_report(work)
    assert rep["stories"] == {"total": 3, "talks": 1, "sharing_a_paragraph": 2, "by_talk": {1234: 2}}


def test_report_audits_each_sessions_tools_and_the_agents_in_flight(work, tmp_path):
    put_raw(work, good_raw())
    tm.cmd_validate(work, [1234])
    logs = tmp_path / "logs"
    _provider_log(logs, "t-1", [49000], 41000, 0.04)
    f = logs / "events.t-1.log"

    def tool(name, path=None):
        x = {"event": {"payload": {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": name, "input": {"file_path": path} if path else {}}]}}}}
        return f"[2026-11-30T09:16:40.002Z] NTIVE: {json.dumps(x)}\n"

    own = str(work.root / "inputs" / "1234.json")
    f.write_text(f.read_text() + tool("Read", own) + tool("ToolSearch") + tool("mcp__t3-code__t3_submit_output"))
    rep = tm.cmd_report(work, provider_logs=logs)
    assert rep["tools"] == {"patterns": {"Read + ToolSearch + mcp__t3-code__t3_submit_output": 1}, "unexpected": []}
    measured = tmp_path / "measured"
    f.write_text(f.read_text() + tool("Read", str(measured / "labels.json")) + tool("Write", own))
    [bad] = tm.cmd_report(work, provider_logs=logs, measured=measured)["tools"]["unexpected"]
    assert bad["talk_id"] == 1234 and "Write" in bad["tools"] and bad["mentions_measured"]
    tm.write_atomic(work.root / "runs" / "r-1.json", tm.dump({"talks": [
        {"id": 1234, "agent": "done", "started_at": "2026-11-30T09:00:00Z", "ended_at": "2026-11-30T09:01:00Z"},
        {"id": 1234, "agent": "done", "started_at": "2026-11-30T09:00:30Z", "ended_at": "2026-11-30T09:01:30Z"},
        {"id": 1234, "agent": "done", "started_at": "2026-11-30T09:02:00Z", "ended_at": "2026-11-30T09:03:00Z"},
    ]}))
    fl = tm.cmd_report(work, provider_logs=logs)["time"]["in_flight"]
    assert fl["max"] == 2 and fl["span_s"] == 180.0 and fl["mean"] == round(180 / 150, 2)


def test_workflow_v9_takes_its_own_already_verdict_as_its_own():
    ts = WORKFLOW_TS.read_text()
    assert "thread_id: Schema.optional(Schema.NullOr(Schema.String))" in ts
    assert "if (verdict?.already && verdict.run_id === run.id && verdict.attempt === attempt) {" in ts
    assert re.search(r'if \(saved\.outcome === "done"\) \{.*?\n          \}\n          else \{\n            saveFailed', ts, re.S)
    assert "verdict = { ...verdict, already: false };" in ts
    assert "!v.already && !first.saveFailed" in ts and "if (v.already) continue;" in ts
    assert "save_twice_ids" in ts


def test_workflow_v8_runs_a_rolling_pool_with_per_talk_steps():
    ts = WORKFLOW_TS.read_text()
    assert "const POOL = 10;" in ts and "GROUP" not in ts
    for name in ("`claim-${id}`", "`claim-${id}-retry`", "`talk-${id}-a${attempt}`", "`raw-${id}-a${attempt}`",
                 "`save-${id}-a${attempt}`", "`release-${id}-a${attempt}`", "`after-${id}-a${job.attempt}`",
                 "`after-${id}-a${job2.attempt}`",
                 "`release-raw-${id}-a${attempt}`", '"hash-before"', '"hash-after"'):
        assert name in ts, name
    assert '"hash", "--without-outputs"' in ts and "--skip-written" not in ts




def _rate_log(path, name, stamp, info):
    path.mkdir(parents=True, exist_ok=True)
    line = {"event": {"payload": {"type": "rate_limit_event", "rate_limit_info": info}}}
    with open(path / f"events.{name}.log", "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] NTIVE: {json.dumps(line)}\n")


def _stamp(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def test_usage_reset_gives_the_blocked_windows_reset_from_the_newest_rate_limit_info(tmp_path):
    now = tm.time.time()
    logs = tmp_path / "logs"
    assert tm.cmd_usage_reset(logs, now)["reset_at"] is None
    win = lambda u, r, st="allowed": {"utilization": u, "resetsAt": int(r), "status": st}
    _rate_log(logs, "a", _stamp(now - 600), {"status": "rejected", "unifiedWindows": {
        "five_hour": win(1.0, now + 3000, "rejected"), "seven_day": win(0.5, now + 90000)}})
    _rate_log(logs, "b", _stamp(now - 60), {"status": "allowed", "unifiedWindows": {
        "five_hour": win(0.2, now + 3000), "seven_day": win(0.5, now + 90000)}})
    assert tm.cmd_usage_reset(logs, now)["reset_at"] is None
    _rate_log(logs, "a", _stamp(now - 30), {"status": "rejected", "unifiedWindows": {
        "five_hour": win(1.0, now + 3000, "rejected"), "seven_day": win(0.9, now + 90000)}})
    out = tm.cmd_usage_reset(logs, now)
    assert out["reset_at"] == int(now + 3000) and out["blocked"] == ["five_hour"]
    _rate_log(logs, "b", _stamp(now - 10), {"status": "rejected", "unifiedWindows": {
        "five_hour": win(1.0, now + 3000, "rejected"), "seven_day": win(1.0, now + 500000)}})
    out = tm.cmd_usage_reset(logs, now)
    assert out["reset_at"] == int(now + 500000) and out["blocked"] == ["five_hour", "seven_day"]
    logs2 = tmp_path / "logs2"
    _rate_log(logs2, "c", _stamp(now - 5), {"status": "rejected", "resetsAt": int(now + 100), "rateLimitType": "five_hour"})
    assert tm.cmd_usage_reset(logs2, now)["reset_at"] == int(now + 100)
    assert tm.cmd_usage_reset(logs2, now + 200)["reset_at"] is None
    assert tm.cmd_usage_reset(logs, now + 4000)["blocked"] == ["seven_day"]
    assert tm.cmd_usage_reset(logs2, now + tm.USAGE_LOG_LOOKBACK_SECONDS + 60)["reset_at"] is None
    assert tm.main(["usage-reset", "--provider-logs", str(logs2)]) == 0


def test_usage_reset_finds_rate_limit_info_at_any_depth(tmp_path):
    now = tm.time.time()
    logs = tmp_path / "logs"
    logs.mkdir()

    def write(name, stamp, event, where=logs):
        with open(where / f"events.{name}.log", "a", encoding="utf-8") as f:
            f.write(f"[{stamp}] NTIVE: {json.dumps(event)}\n")

    nested = {"event": {"payload": {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "text", "text": "API Error: Request rejected (429)"}],
        "api_error_params": {"rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour",
                                                 "resetsAt": int(now + 1234)}}}}}}
    write("a", _stamp(now - 20), nested)
    out = tm.cmd_usage_reset(logs, now)
    assert out["reset_at"] == int(now + 1234)
    write("a", _stamp(now - 10), {"event": {"payload": {"message": {"api_error_params": {"rate_limit_info": {
        "status": "allowed", "unifiedWindows": {"seven_day": {"utilization": 1.0, "resetsAt": int(now + 9000)}}}}}}}})
    assert tm.cmd_usage_reset(logs, now)["reset_at"] == int(now + 9000)
    assert tm.cmd_usage_reset(logs, now)["blocked"] == ["seven_day"]
    write("a", _stamp(now - 5), {"event": {"payload": {"message": {"api_error_params": {"rate_limit_info": {
        "status": "allowed", "resetsAt": int(now + 50)}}}}}})
    assert tm.cmd_usage_reset(logs, now)["reset_at"] is None
    _rate_log(logs, "b", _stamp(now - 1), {"status": "rejected", "resetsAt": int(now + 777)})
    assert tm.cmd_usage_reset(logs, now)["reset_at"] == int(now + 777)
    logs2 = tmp_path / "logs2"
    logs2.mkdir()
    write("c", _stamp(now - 3), {"event": {"payload": {"rate_limit_info": {"status": "allowed"},
        "message": {"api_error_params": {"rate_limit_info": {"status": "rejected", "resetsAt": int(now + 42)}}}}}}, logs2)
    assert tm.cmd_usage_reset(logs2, now)["reset_at"] == int(now + 42)


def test_release_counts_one_failure_once_per_run_and_attempt(work):
    tm.cmd_claim(work, "r-1", [1234])
    a = tm.cmd_release(work, "r-1", [1234], count_failure=[1234], reason="timeout", attempt=1)
    b = tm.cmd_release(work, "r-1", [1234], count_failure=[1234], reason="timeout", attempt=1)
    assert a["parked"] == [] and b["parked"] == [] and b["duplicate"] == [1234]
    assert work.agent_failure_count(1234) == 1 and work.status(1234) == "pending"
    rec = json.loads(work.agent_failures(1234).read_text())
    assert [(f["run"], f["attempt"]) for f in rec["failures"]] == [("r-1", 1)]
    assert tm.cmd_release(work, "r-2", [], count_failure=[1234], reason="timeout", attempt=1)["parked"] == [1234]
    assert work.status(1234) == "parked"
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    args = ["--work", str(work.root), "release", "--run", "r-9", "--attempt", "2", "5678", "--count-failure", "5678", "--reason", "x"]
    assert tm.main(args) == 0 and tm.main(args) == 0
    assert work.agent_failure_count(5678) == 1


def test_release_takes_several_runs_for_the_final_pass(work):
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    tm.write_atomic(work.input(9012), tm.dump(make_input(talk_id=9012)))
    tm.cmd_claim(work, "child-1", [1234])
    tm.cmd_claim(work, "child-2", [5678])
    tm.cmd_claim(work, "someone-else", [9012])
    assert tm.main(["--work", str(work.root), "release", "--run", "child-1", "--run", "child-2", "--with-raw",
                    "1234", "5678", "9012"]) == 0
    assert not work.claim(1234).exists() and not work.claim(5678).exists() and work.claim(9012).exists()


def _1386():
    rec = json.loads((REAL_WORK / "failed" / "1386.json").read_text())
    inp = json.loads((REAL_WORK / "inputs" / "1386.json").read_text())
    return rec, inp


@pytest.mark.skipif(REAL_WORK is None or not (REAL_WORK / "failed" / "1386.json").exists(),
                    reason="the pilot's work folder isn't here (TALK_META_WORK)")
def test_revalidate_passes_1386s_stored_first_answer_and_keeps_its_provenance(tmp_path):
    rec, inp = _1386()
    w = tm.Work(tmp_path / "w")
    tm.write_atomic(w.input(1386), tm.dump(inp))
    tm.write_atomic(w.manifest, (REAL_WORK / "manifest.json").read_bytes())
    rec = dict(rec, provenance=dict(rec["provenance"], input_sha256=w.input_sha(1386)))
    tm.write_atomic(w.failed(1386), tm.dump(rec))
    assert w.status(1386) == "failed" and tm.cmd_next(w) == [1386]
    [out] = tm.cmd_revalidate(w, [1386])
    assert out["status"] == "final" and out["revalidated"] and out["earlier_reasons"] == rec["reasons"]
    final = json.loads(w.final(1386).read_text())
    prov, old = final["provenance"], rec["provenance"]
    for k in ("run_id", "thread_id", "attempt", "started_at", "generated_at", "model_actual", "prompt_sha256"):
        assert prov[k] == old[k], k
    assert prov["revalidated"]["earlier_reasons"] == rec["reasons"] and prov["validated_at_first"] == old["validated_at"]
    assert "earlier_attempts" not in prov
    assert not w.failed(1386).exists() and not w.raw(1386).exists() and not w.raw_meta(1386).exists()
    assert tm.cmd_next(w) == []


def test_revalidate_a_still_failing_answer_keeps_its_retry_and_leaves_other_talks_alone(work):
    put_raw(work, make_result(search_terms=["faith"]))
    tm.cmd_validate(work, [1234])
    before = json.loads(work.failed(1234).read_text())
    [out] = tm.cmd_revalidate(work, [1234])
    assert out["status"] == "failed" and out["retry"] and out["attempt"] == 1 and out["revalidated"]
    after = json.loads(work.failed(1234).read_text())
    assert after["raw"] == before["raw"] and after["attempt"] == 1
    assert after["provenance"]["thread_id"] == "t-1" and after["provenance"]["run_id"] == "r-1"
    assert "earlier_attempts" not in after["provenance"] and tm.cmd_next(work) == [1234]
    tm.cmd_claim(work, "r-2", [1234])
    assert tm.cmd_revalidate(work, [1234])[0]["revalidated"] is False
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    assert tm.cmd_revalidate(work, [5678])[0] == {"talk_id": 5678, "status": "pending", "errors": [], "revalidated": False,
                                                  "why": "only a current failed/ record is revalidated"}
    assert tm.main(["--work", str(work.root), "revalidate", "5678"]) == 0


def test_revalidate_a_fixed_answer_moves_it_to_final(work, monkeypatch):
    put_raw(work, good_raw())
    monkeypatch.setattr(ck, "GENERIC_TERMS", ck.GENERIC_TERMS | {"peace"})
    tm.cmd_validate(work, [1234])
    assert work.status(1234) == "failed"
    monkeypatch.undo()
    [out] = tm.cmd_revalidate(work, [1234])
    assert out["status"] == "final"
    prov = json.loads(work.final(1234).read_text())["provenance"]
    assert prov["attempt"] == 1 and prov["thread_id"] == "t-1" and prov["generated_at"] == "e"
    assert any("generic stop list" in r for r in prov["revalidated"]["earlier_reasons"])


def _first_failed_on_speaker_then_retried(work, monkeypatch, second):
    monkeypatch.setattr(ck, "names_speaker", lambda t, inp, text: t == "mission language")
    put_raw(work, good_raw())
    tm.cmd_validate(work, [1234])
    put_raw(work, second, attempt=2)
    tm.write_atomic(work.raw_meta(1234), tm.dump({"attempt": 2, "thread_id": "t-2", "run_id": "r-1",
                                                  "started_at": "s2", "ended_at": "e2"}))
    tm.cmd_validate(work, [1234])
    monkeypatch.undo()
    assert work.status(1234) == "final"
    tm.write_atomic(work.root / "runs" / "r-1.json", tm.dump({"run_id": "r-1", "talks": [
        {"id": 1234, "attempt": 1, "thread": "t-1", "model_actual": "claude-haiku-5-5",
         "started_at": "S1", "ended_at": "E1", "status": "failed"},
        {"id": 1234, "attempt": 2, "thread": "t-2", "model_actual": "claude-haiku-5-5",
         "started_at": "S2", "ended_at": "E2", "status": "final"}]}))
    return json.loads(work.final(1234).read_text())


def test_restore_earlier_puts_back_a_first_answer_the_speaker_check_wrongly_failed(work, monkeypatch):
    second = dict(good_raw(), search_terms=["answered prayer", "waiting on the lord", "language study",
                                            "peace", "sincere prayer"])
    replaced = _first_failed_on_speaker_then_retried(work, monkeypatch, second)
    [out] = tm.cmd_restore_earlier(work, [1234])
    assert out["restored"] and out["removed"] == ["language study"] and out["added"] == ["mission language"]
    final = json.loads(work.final(1234).read_text())
    assert final["search_terms"] == good_raw()["search_terms"]
    prov = final["provenance"]
    assert (prov["attempt"], prov["thread_id"], prov["run_id"]) == (1, "t-1", "r-1")
    assert (prov["started_at"], prov["generated_at"], prov["model_actual"]) == ("S1", "E1", "claude-haiku-5-5")
    assert prov["revalidated"]["earlier_reasons"] == ["search term names the speaker: 'mission language'"]
    assert prov["superseded"] == replaced and "earlier_attempts" not in prov
    assert prov["prompt_sha256"] == replaced["provenance"]["prompt_sha256"]
    assert work.status(1234) == "final" and not work.failed(1234).exists() and not work.raw(1234).exists()
    assert tm.cmd_restore_earlier(work, [1234]) == [{"talk_id": 1234, "restored": False, "why": "no earlier attempt"}]
    assert tm.main(["--work", str(work.root), "restore-earlier", "1234"]) == 0


def test_restore_earlier_leaves_a_retry_that_changed_more_than_search_terms(work, monkeypatch):
    second = dict(good_raw(), search_terms=["answered prayer", "waiting on the lord", "language study",
                                            "peace", "sincere prayer"], stories=[])
    second["skipped"] = dict(second.get("skipped") or {}, stories="no story")
    before = _first_failed_on_speaker_then_retried(work, monkeypatch, second)
    [out] = tm.cmd_restore_earlier(work, [1234])
    assert not out["restored"] and "more than search_terms" in out["why"]
    assert json.loads(work.final(1234).read_text()) == before
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    assert tm.cmd_restore_earlier(work, [5678])[0]["why"] == "only a current final/ record is restored"


def test_restore_earlier_leaves_an_answer_that_failed_another_check(work):
    put_raw(work, make_result(search_terms=["faith", "a", "b", "c", "d"]))
    tm.cmd_validate(work, [1234])
    put_raw(work, good_raw(), attempt=2)
    tm.cmd_validate(work, [1234])
    before = json.loads(work.final(1234).read_text())
    [out] = tm.cmd_restore_earlier(work, [1234])
    assert not out["restored"] and "more than the speaker check" in out["why"]
    assert json.loads(work.final(1234).read_text()) == before


P8452 = ("This sacred shout was first given in this dispensation at the dedication of the Kirtland Temple on March 27, "
         "1836. It is now given at the dedication of each temple. It is a sacred tribute to the Father and the Son, "
         "symbolizing the reaction of the multitude when the Savior made His triumphal entry into Jerusalem. It also "
         "reaffirms what young Joseph experienced that day in the Sacred Grove﻿﻿—namely, that the Father "
         "and the Son are two glorified Beings, whom we worship and praise.")


def test_invisible_format_characters_dont_break_exact_copy_checks():
    if REAL_WORK is not None and (REAL_WORK / "inputs" / "8452.json").exists():
        real = json.loads((REAL_WORK / "inputs" / "8452.json").read_text())
        assert {p["p"]: p["text"] for p in real["paragraphs"]}[2] == P8452
    quote = "young Joseph experienced that day in the Sacred Grove—namely, that the Father and the Son"
    assert quote not in P8452
    assert ck.loose(quote) in ck.loose(P8452)
    assert ck.drop_cf(P8452) == P8452.replace("﻿", "")
    assert ck.loose("a­b​c‎d﻿e") == "abcde"
    assert ck.loose("Grove — namely “x”") == 'Grove — namely "x"'
    assert ck.drop_cf("plain ascii") == "plain ascii"
    paras = list(PARAS)
    paras[1] = P8452
    inp = make_input(paragraphs=[{"p": i + 1, "text": t} for i, t in enumerate(paras)])
    r = dict(good_raw(), stories=[{"label": "the first vision grove", "kind": "historical", "paragraph": 2, "quote": quote}])
    assert ck.check_result(r, inp) == []
    paras[2] = "Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He an­swers in His own time."
    inp = make_input(paragraphs=[{"p": i + 1, "text": t} for i, t in enumerate(paras)])
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="He hears us and He answers in His own time.", kicker_paragraphs=[3],
                    stories=[{"label": "the first vision grove", "kind": "historical", "paragraph": 2, "quote": quote}])
    assert ck.check_result(r, inp) == []
    assert ck.kicker_overlap("He an­swers us", "He answers us", "") == 1.0


def test_the_layout_keeps_code_in_scripts_and_the_workflow_in_workflows():
    assert sorted(p.name for p in (ROOT / "docs" / "talk-metadata").iterdir()) == ["GENERATION_SPEC.md", "USE_SPEC.md", "prompt_v1.md"]
    assert tm.sha256_bytes(tm.PROMPT_SRC.read_bytes()) == "c9f068d2e8b9a52c311c272cc08963aca57765133f0aabdd7dad5b38940c3f8d"
    assert tm.REPO == ROOT and Path(tm.__file__).resolve() == PACKAGE / "driver.py"


def test_the_workflow_holds_no_machine_paths_and_checks_the_folder_kind():
    ts = WORKFLOW_TS.read_text()
    assert not re.search(r'"/(?:srv|home|Users)/', ts)
    for field in ("work", "python", "script", "t3_bin"):
        assert f"{field}: Schema.String" in ts, field
    assert ts.count("...PathFields,") == 4
    assert ts.count("yield* folderKind(work, test);") == 2
    assert "{ ids, attempt, ...paths }" in ts and "{ ids, attempt, ...paths, fake:" in ts


def test_version_and_the_workflow_no_longer_need_surname_words():
    assert "surname_words" not in tm.cmd_version()
    assert not hasattr(tm, "SURNAME_WORDS") and not (PACKAGE / "surname_words.json").exists()
    assert "surname_words" not in WORKFLOW_TS.read_text()


def test_workflow_v9_counts_only_talk_specific_failures():
    ts = WORKFLOW_TS.read_text()
    m = re.search(r"const TALK_FAILURE_RE = /(.+)/i;", ts)
    talk_re = re.compile(m[1], re.I)
    usage_re = re.compile(re.search(r"const USAGE_RE = /(.+)/i;", ts)[1], re.I)

    def counts(reason):
        return not usage_re.search(reason) and bool(talk_re.search(reason))

    for r in ("the agent's turn was stopped: it was not done after 15m",
              "the agent did not return a result: its turn ended with none accepted",
              "the agent's result did not fit: expected a number at talk_id",
              "the agent's turn was cut short: Claude stopped: the prompt exceeds the model's context window. Run /compact or start a new thread.",
              "the agent's turn was cut short: The prompt is too long for the selected model's context window."):
        assert counts(r), r
    for r in ("the agent's turn was cut short: API Error: Connection error.",
              "the agent's turn was cut short: Claude gave up after repeated API errors.",
              "the agent's turn was cut short: Claude gave up after repeated malformed tool calls.",
              "the agent could not be started: provider session failed",
              "the agent's turn was cut short: OAuth token has expired. Please run /login",
              "the agent's turn was cut short: Claude API rate limit reached. Try again later.",
              "the agent's turn was cut short: You've hit your limit · resets 3pm"):
        assert not counts(r), r
    assert 'const counted = log.agent === "failed" && talkSpecific(log.reason) && !slept && !probe;' in ts
    assert '"release", "--run", run.id, "--attempt", String(attempt), String(id),' in ts
    assert "const TIMEOUT_WALL_MAX_S = 20 * 60;" in ts


def test_workflow_v9_streak_waits_and_final_pass():
    ts = WORKFLOW_TS.read_text()
    assert 'const nextStreak = log.agent === "failed" ? streak + 1 : 0;' in ts
    assert "streak = log.agent" not in ts and "return { stop: s, streak: nextStreak, log_error: logError };" in ts
    assert "MAX_USAGE_WAITS" not in ts and "const MAX_BLOCKED_MS = 9 * 24 * 3600_000;" in ts
    assert "const USAGE_WAIT_MAX_S = 6 * 3600;" in ts and "Math.min(u.reset_at - u.now + USAGE_MARGIN_S, USAGE_WAIT_MAX_S)" in ts
    assert '`usage-reset-${label}-a${attempt}`' in ts and 'tm("usage-reset", ...logs)' in ts
    assert '`usage-wait-${label}-a${attempt}`' in ts and '`probe-${label}-a${attempt}`' in ts
    assert '"sweep-pick"' in ts and "`sweep-${n}`" in ts and 'run_id: Schema.String' in ts
    assert 'childRuns.flatMap((r) => ["--run", r])' in ts


def test_workflow_v9_probe_is_never_counted_and_only_an_answer_unblocks():
    ts = WORKFLOW_TS.read_text()
    assert "probe: Schema.optional(Schema.Boolean)," in ts
    assert "const probe = payload.probe === true;" in ts
    assert 'log.agent === "failed" && (probe || looksLikeUsage(log.reason) || nextStreak >= FAIL_STREAK)' in ts
    assert "childPayload(first, attempt, true)" in ts
    assert "const blocked = probeTalks.length > 0 && probeTalks.every((t) => t.ended_at === null);" in ts
    assert "took(`${label} probe`, attempt, pr.value, blocked);" in ts and "if (!blocked) blockedSince = null;" in ts
    assert "const fresh = left.filter((id) => !probed.includes(id));" in ts and "probed.push(...first);" in ts
    assert "`probe-pick-${label}-a${attempt}`" in ts and "key: `${run.id}/pv${PV}/${label}/a${attempt}/probe/`," in ts


def test_workflow_v9_probe_stops_when_every_pending_talk_was_probed_and_usage_is_clear():
    ts = WORKFLOW_TS.read_text()
    assert "lastReset = u;" in ts
    assert ("const usageClear = lastReset !== null && lastReset.reset_at === null && lastReset.blocked.length === 0"
            " && lastReset.error === null;") in ts
    assert "Effect.map((v: any) => probePick(v as number[], probed, usageClear))" in ts
    assert "if (first.length) {" in ts
    m = re.search(r"^const probePick = .*?^};$", ts, re.S | re.M)
    assert m, "probePick not found"
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    js = m.group(0) + """
const cases = [
  [[1, 2, 3], [], true], [[1, 2, 3], [1], false], [[1, 2, 3], [1, 2, 3], false], [[1, 2, 3], [1, 2, 3], true],
  [[2, 3], [1, 2, 3], true], [[], [1], true], [[], [1], false],
];
console.log(JSON.stringify(cases.map(([l, p, c]) => probePick(l, p, c))));
"""
    out = subprocess.run([node, "--experimental-strip-types", "--input-type=module-typescript", "-e", js],
                         capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [[1], [2], [1], [], [], [], []]


COMMIT = "0123456789abcdef0123456789abcdef01234567"
PROMPT_SHA = tm.sha256_bytes(tm.PROMPT_SRC.read_bytes())
REAL_SOURCE_COMMIT = tm.source_commit


@pytest.fixture
def commit(monkeypatch):
    monkeypatch.setattr(tm, "source_commit", lambda *a, **k: COMMIT)
    return COMMIT


def _export_work(tmp_path, ids=(1234, 5678)):
    w = tm.Work(tmp_path / "work")
    tm.write_atomic(w.manifest, tm.dump({"kind": "real", "prompt_sha256": PROMPT_SHA}))
    for i, tid in enumerate(ids):
        tm.write_atomic(w.input(tid), tm.dump(make_input(talk_id=tid)))
        tm.write_atomic(w.raw(tid), tm.dump(dict(good_raw(), talk_id=tid)))
        tm.write_atomic(w.raw_meta(tid), tm.dump({"attempt": 1, "thread_id": "t", "run_id": "r",
                                                  "started_at": "s", "ended_at": f"2026-12-0{2 + i}T23:30:00.000Z"}))
        assert tm.cmd_validate(w, [tid])[0]["status"] == "final"
    return w


def test_export_writes_the_release_folder_tarball_and_sums(commit, tmp_path):
    import tarfile
    w = _export_work(tmp_path)
    before = tm.cmd_hash(w)
    res = tm.cmd_export(w, tmp_path / "out", 55)
    name = "talk-metadata-generated-sci55-pv1"
    assert res["release"] == name
    rel = tmp_path / "out" / name
    assert sorted(p.name for p in (rel / "talks").iterdir()) == ["1234.json", "5678.json"]
    assert (rel / "talks" / "1234.json").read_bytes() == w.final(1234).read_bytes()
    m = json.loads((rel / "manifest.json").read_text())
    assert list(m) == ["name", "sci_release", "prompt_version", "schema_version", "prompt_sha256", "checks_sha256",
                       "model", "effort", "talks", "generated_from", "generated_to", "source_commit", "spec",
                       "layout"]
    assert m == {"name": "talk-metadata-generated", "sci_release": 55, "prompt_version": tm.PROMPT_VERSION,
                 "schema_version": tm.SCHEMA_VERSION, "prompt_sha256": PROMPT_SHA,
                 "checks_sha256": tm.CHECKS_SHA256, "model": "claude-haiku-5-5",
                 "effort": "high", "talks": 2, "generated_from": "2026-12-02", "generated_to": "2026-12-03",
                 "source_commit": COMMIT, "spec": "docs/talk-metadata/GENERATION_SPEC.md",
                 "layout": "talks/<talk_id>.json"}
    readme = (rel / "README.md").read_text()
    assert readme.startswith(f"# Generated talk metadata (SCI release 55, prompt version {tm.PROMPT_VERSION})\n")
    assert "metadata for 2 General Conference talks" in readme and "Claude Haiku 5.5 (effort high)" in readme
    tarball = tmp_path / "out" / f"{name}.tar.gz"
    assert (tmp_path / "out" / "SHA256SUMS").read_text() == f"{res['sha256']}  {name}.tar.gz\n"
    assert tm.sha256_bytes(tarball.read_bytes()) == res["sha256"]
    with tarfile.open(tarball) as t:
        members = t.getmembers()
    names = [x.name for x in members]
    assert names == sorted(names) and names[0] == name
    assert set(names) == {name, f"{name}/README.md", f"{name}/manifest.json", f"{name}/talks",
                          f"{name}/talks/1234.json", f"{name}/talks/5678.json"}
    newest = max(json.loads(w.final(t).read_text())["provenance"]["validated_at"] for t in (1234, 5678))
    assert {(x.uid, x.gid, x.uname, x.gname) for x in members} == {(0, 0, "", "")}
    assert {x.mtime for x in members} == {int(tm._iso_utc(newest).timestamp())}
    assert tarball.read_bytes()[4:8] == b"\0\0\0\0"
    assert tm.cmd_hash(w) == before
    assert [p.name for p in (tmp_path / "out").iterdir() if p.name.startswith(".")] == []


def test_export_twice_gives_the_same_tarball(commit, tmp_path):
    w = _export_work(tmp_path)
    a = tm.cmd_export(w, tmp_path / "a", 55)
    b = tm.cmd_export(w, tmp_path / "b", 55)
    again = tm.cmd_export(w, tmp_path / "a", 55)
    assert a["sha256"] == b["sha256"] == again["sha256"]
    assert (tmp_path / "a" / "SHA256SUMS").read_bytes() == (tmp_path / "b" / "SHA256SUMS").read_bytes()


@pytest.mark.parametrize("make_blocker,key", [
    (lambda w: tm.write_atomic(w.input(9999), tm.dump(make_input(talk_id=9999))), "pending"),
    (lambda w: tm.write_atomic(w.input(1234), tm.dump(make_input(title="Changed"))), "pending"),
    (lambda w: tm.write_atomic(w.raw(5678), b"{}"), "raw waiting"),
    (lambda w: tm.write_atomic(w.claim(5678), tm.dump({"run": "r"})), "claimed"),
    (lambda w: tm.write_atomic(w.final(4242), w.final(1234).read_bytes()), "final without input"),
])
def test_export_refuses_unless_every_input_has_a_final(commit, tmp_path, make_blocker, key):
    w = _export_work(tmp_path)
    make_blocker(w)
    with pytest.raises(SystemExit) as e:
        tm.cmd_export(w, tmp_path / "out", 55)
    assert key in str(e.value)
    assert not (tmp_path / "out").exists()


def test_export_names_failed_exhausted_and_parked_talks(commit, tmp_path):
    w = _export_work(tmp_path, ids=(1234,))
    for tid in (2001, 2002, 2003):
        tm.write_atomic(w.input(tid), tm.dump(make_input(talk_id=tid)))
    for tid, attempts in ((2001, [1]), (2002, [1, 2])):
        for n in attempts:
            tm.write_atomic(w.raw(tid), tm.dump(dict(make_result(search_terms=["faith"]), talk_id=tid)))
            tm.write_atomic(w.raw_meta(tid), tm.dump({"attempt": n}))
            tm.cmd_validate(w, [tid])
    tm.cmd_release(w, "r", [], count_failure=[2003, 2003])
    with pytest.raises(SystemExit) as e:
        tm.cmd_export(w, tmp_path / "out", 55)
    blocked = json.loads(str(e.value).split(": ", 1)[1])
    assert blocked == {"failed": [2001], "exhausted": [2002], "parked": [2003]}


def test_export_refuses_mixed_or_undated_provenance(commit, tmp_path):
    w = _export_work(tmp_path)
    rec = json.loads(w.final(5678).read_text())
    rec["provenance"]["model"] = "claude-sonnet-5-5"
    tm.write_atomic(w.final(5678), tm.dump(rec))
    with pytest.raises(SystemExit) as e:
        tm.cmd_export(w, tmp_path / "out", 55)
    assert "mixed" in str(e.value) and "claude-sonnet-5-5" in str(e.value)
    rec["provenance"]["model"] = "claude-haiku-5-5"
    rec["provenance"]["generated_at"] = "e"
    tm.write_atomic(w.final(5678), tm.dump(rec))
    with pytest.raises(SystemExit) as e:
        tm.cmd_export(w, tmp_path / "out", 55)
    assert "[5678]" in str(e.value)


def test_export_refuses_an_out_inside_the_work_folder_a_test_folder_or_a_bad_release(commit, tmp_path):
    w = _export_work(tmp_path)
    before = tm.cmd_hash(w)
    for out in (w.root, w.root / "release"):
        with pytest.raises(SystemExit, match="inside the work folder"):
            tm.cmd_export(w, out, 55)
    with pytest.raises(SystemExit, match="sci-release"):
        tm.cmd_export(w, tmp_path / "out", 0)
    tm.write_atomic(w.manifest, tm.dump({"kind": "test", "prompt_sha256": PROMPT_SHA}))
    with pytest.raises(SystemExit, match="real work folder"):
        tm.cmd_export(w, tmp_path / "out", 55)
    tm.write_atomic(w.manifest, tm.dump({"kind": "real", "prompt_sha256": PROMPT_SHA}))
    assert tm.cmd_hash(w) == before and not (tmp_path / "out").exists()


def test_export_from_the_command_line(commit, tmp_path, capsys):
    w = _export_work(tmp_path)
    assert tm.main(["--work", str(w.root), "export", "--out", str(tmp_path / "out"),
                    "--sci-release", "56"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["release"] == f"talk-metadata-generated-sci56-pv{tm.PROMPT_VERSION}"
    assert out["manifest"]["source_commit"] == COMMIT
    with pytest.raises(SystemExit):
        tm.main(["--work", str(w.root), "export", "--out", str(tmp_path / "out"),
                 "--sci-release", "56", "--source-commit", COMMIT])


def _restamp(w, tid, **prov):
    rec = json.loads(w.final(tid).read_text())
    rec["provenance"].update(prov)
    tm.write_atomic(w.final(tid), tm.dump(rec))


def test_validate_stamps_the_checks_hash(tmp_path):
    w = _export_work(tmp_path, ids=(1234,))
    assert tm.CHECKS_SHA256 == tm.sha256_bytes((PACKAGE / "checks.py").read_bytes())
    assert json.loads(w.final(1234).read_text())["provenance"]["checks_sha256"] == tm.CHECKS_SHA256


def test_export_refuses_finals_checked_under_other_checks_until_rechecked(commit, tmp_path):
    w = _export_work(tmp_path)
    _restamp(w, 1234, checks_sha256="old")
    rec = json.loads(w.final(5678).read_text())
    del rec["provenance"]["checks_sha256"]
    tm.write_atomic(w.final(5678), tm.dump(rec))
    with pytest.raises(SystemExit) as e:
        tm.cmd_export(w, tmp_path / "out", 55)
    assert json.loads(str(e.value).split(": ", 1)[1]) == {"checked under other checks (recheck them)": [1234, 5678]}
    before = {t: json.loads(w.final(t).read_text()) for t in (1234, 5678)}
    assert [r["rechecked"] for r in tm.cmd_recheck(w, [1234, 5678])] == [True, True]
    for t in (1234, 5678):
        after = json.loads(w.final(t).read_text())
        prov = after.pop("provenance")
        old = before[t].pop("provenance")
        assert after == before[t]
        assert prov["checks_sha256"] == tm.CHECKS_SHA256
        assert prov["rechecked"]["checks_sha256_before"] == old.get("checks_sha256")
        assert prov["validated_at"] == old["validated_at"]
    assert tm.cmd_recheck(w, [1234]) == [{"talk_id": 1234, "rechecked": True, "already": True}]
    assert tm.cmd_export(w, tmp_path / "out", 55)["manifest"]["checks_sha256"] == tm.CHECKS_SHA256


def test_recheck_leaves_a_final_todays_checks_fail_or_change(tmp_path, monkeypatch):
    w = _export_work(tmp_path)
    _restamp(w, 1234, checks_sha256="old")
    _restamp(w, 5678, checks_sha256="old")
    before = tm.cmd_hash(w)
    real = tm.evaluate

    def stricter(raw, inp):
        ev = real(raw, inp)
        if inp["talk_id"] == 1234:
            return dict(ev, errors=["a new check"])
        return dict(ev, result=dict(ev["result"], search_terms=ev["result"]["search_terms"][1:]))
    monkeypatch.setattr(tm, "evaluate", stricter)
    res = tm.cmd_recheck(w, [1234, 5678, 9999])
    assert [r["rechecked"] for r in res] == [False, False, False]
    assert "a new check" in res[0]["why"] and "search_terms" in res[1]["why"]
    assert "only a current final" in res[2]["why"]
    assert tm.cmd_hash(w) == before
    tm.write_atomic(w.claim(1234), tm.dump({"run": "r"}))
    assert "claim" in tm.cmd_recheck(w, [1234])[0]["why"]


def test_recheck_from_the_command_line(tmp_path, capsys):
    w = _export_work(tmp_path)
    _restamp(w, 5678, checks_sha256="old")
    assert tm.main(["--work", str(w.root), "recheck", "--all"]) == 0
    assert json.loads(capsys.readouterr().out) == [{"talk_id": 1234, "rechecked": True, "already": True},
                                                   {"talk_id": 5678, "rechecked": True}]


def test_export_refuses_finals_made_with_another_prompt(commit, tmp_path):
    w = _export_work(tmp_path)
    for t in (1234, 5678):
        _restamp(w, t, prompt_sha256="other")
    with pytest.raises(SystemExit, match="prompt other than"):
        tm.cmd_export(w, tmp_path / "out", 55)


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_source_commit_is_a_pushed_head_with_the_rule_files_unchanged(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git not installed")
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    for k, v in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        _git(repo, "config", k, v)
    files = ["scripts/talk_metadata/checks.py", "docs/talk-metadata/prompt_v1.md"]
    for f in files:
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text("rules\n")
    (repo / "other.txt").write_text("x\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "rules")
    head = _git(repo, "rev-parse", "HEAD")
    with pytest.raises(SystemExit, match="no remote branch"):
        REAL_SOURCE_COMMIT(repo, files)
    _git(repo, "remote", "add", "origin", str(origin))
    _git(repo, "push", "-q", "origin", "main")
    assert REAL_SOURCE_COMMIT(repo, files) == head
    (repo / "other.txt").write_text("changed\n")
    assert REAL_SOURCE_COMMIT(repo, files) == head
    (repo / files[0]).write_text("looser rules\n")
    with pytest.raises(SystemExit, match="differ from the commit"):
        REAL_SOURCE_COMMIT(repo, files)
    _git(repo, "commit", "-q", "-am", "looser")
    with pytest.raises(SystemExit, match="no remote branch"):
        REAL_SOURCE_COMMIT(repo, files)
    with pytest.raises(SystemExit, match="git"):
        REAL_SOURCE_COMMIT(tmp_path / "nowhere", files)


def test_rule_files_are_the_checks_and_the_prompt():
    assert tm.RULE_FILES == ("scripts/talk_metadata/checks.py", f"docs/talk-metadata/prompt_v{tm.PROMPT_VERSION}.md")
