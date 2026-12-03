"""scripts/talk_metadata.py: the file side of talk metadata generation
(docs/talk-metadata/GENERATION_SPEC.md §3–§5)."""

import ast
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
    ({"search_terms": ["Faith", "b", "c", "d", "e"]}, "generic stop list"),  # lowercased first, then checked
    ({"search_terms": ["john a. doe", "b", "c", "d", "e"]}, "names the speaker"),
    ({"search_terms": ["elder doe", "b", "c", "d", "e"]}, "names the speaker"),
    ({"search_terms": ["doe's mill", "b", "c", "d", "e"]}, "names the speaker"),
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
    # prompt_version 4: official preview a summary, kicker a quote, topics present. Groups returned for them are
    # discarded (stored with the reason, listed in fixes), not failed; v1–v3 failed them as "must be absent".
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
    # Left out, they pass the same way, with nothing discarded: the kept answer is the same either way.
    bare = {k: v for k, v in r.items() if k not in tm.KICKER_GROUP + tm.PREVIEW_GROUP + ["topics"]}
    ev2 = tm.evaluate(bare, inp)
    assert ev2["errors"] == [] and ev2["discarded"] == {} and ev2["result"] == ev["result"]
    # Labelled opening_lines: the generated preview is kept, alongside the official one, so it must be returned.
    r2 = dict(bare, official_preview_kind="opening_lines")
    assert "preview must be returned" in " | ".join(tm.check_result(r2, inp))
    r2.update(preview="Elder Doe teaches that Heavenly Father hears every sincere prayer and answers it in His own time and way.",
              preview_paragraphs=[3])
    assert tm.check_result(r2, inp) == []
    # A present official field can't be labelled missing.
    assert "can't be 'missing'" in " | ".join(tm.check_result(dict(bare, official_kicker_kind="missing"), inp))


def test_a_discarded_group_is_never_content_checked():
    # A bad preview, kicker or topics the labels don't keep can't fail the talk (William, 2026-12-02).
    inp = _official_input()
    r = make_result(official_preview_kind="summary", official_kicker_kind="quote",
                    preview="Mr. Smith " + "rambles " * 60, preview_paragraphs=[99],
                    kicker="Zebra quantum marmalade … [sic]", kicker_source="not in the talk", kicker_paragraphs=[3, 9],
                    topics=["Not On The List"] * 12)
    ev = tm.evaluate(r, inp)
    assert ev["errors"] == [] and set(ev["discarded"]) == {"preview", "kicker", "topics"}
    assert ev["discarded"]["kicker"]["value"]["kicker_source"] == "not in the talk"
    # The same defects in a kept group still fail.
    kept = tm.evaluate(dict(r, official_preview_kind="opening_lines", official_kicker_kind="editorial_note"), inp)
    errs = " | ".join(kept["errors"])
    assert "preview must start with" in errs and "kicker_source is not an exact copy" not in errs  # [3, 9] fails first
    assert "two consecutive" in errs and "kicker contains an ellipsis" in errs


def test_an_unasked_title_or_null_title_is_discarded():
    # 3130 (v3 run 1) and 2009 (v3 run 2, which exhausted it) returned "title": null where title wasn't asked for.
    for title in (None, "Prayer Is Heard"):
        ev = _ev(title=title)
        assert ev["errors"] == [] and "title" not in ev["result"]
        assert ev["discarded"]["title"] == {"value": {"title": title},
                                            "reason": "title isn't in generate: the talk's title isn't 'Untitled'"}


@pytest.mark.parametrize("ct", ["sustaining", "prayer"])
def test_a_sustaining_or_prayer_kicker_is_discarded_and_the_kept_one_is_null(ct):
    # §4.2 (v3 rule, enforced in code from v4): a sustaining or a prayer has no kicker.
    good = good_raw()
    ev = _ev(content_type=ct)
    assert ev["errors"] == []
    assert (ev["result"]["kicker"], ev["result"]["kicker_source"], ev["result"]["kicker_paragraphs"]) == (None, None, [])
    assert ev["discarded"]["kicker"]["value"] == {k: good[k] for k in tm.KICKER_GROUP}
    assert ct in ev["discarded"]["kicker"]["reason"] and ct in ev["result"]["skipped"]["kicker"]
    # A bad kicker on such a talk is discarded too, never failed.
    ev = _ev(content_type=ct, kicker="Zebra … quantum", kicker_source="nowhere", kicker_paragraphs=[42])
    assert ev["errors"] == [] and ev["discarded"]["kicker"]["value"]["kicker_source"] == "nowhere"
    # Null with Haiku's own reason: kept as returned, nothing discarded, skipped untouched.
    ev = _ev(content_type=ct, kicker=None, kicker_source=None, kicker_paragraphs=[], skipped={"kicker": "a sustaining"})
    assert ev["errors"] == [] and ev["discarded"] == {} and ev["result"]["skipped"] == {"kicker": "a sustaining"}
    assert ev["fixes"] == []
    # Null with no reason: validate gives the rule as the reason.
    ev = _ev(content_type=ct, kicker=None, kicker_source=None, kicker_paragraphs=[])
    assert ev["errors"] == [] and ev["discarded"] == {} and ct in ev["result"]["skipped"]["kicker"]
    # Left out entirely while the label keeps a kicker: still "must be returned" (the schema bounces it first).
    assert "kicker must be returned" in " | ".join(
        _ev(content_type=ct, kicker=_DROP, kicker_source=_DROP, kicker_paragraphs=_DROP)["errors"])
    # A sermon keeps its kicker.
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
    # testwork's fake answer is the agent's whole answer, so it validates to the same record.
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
    # A record from before v4 has no preview group where the official preview is a summary; the fake answer
    # must still carry it, because the workflow's schema requires it of every talk.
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
    # api 7: the re-run names the thread that wrote the record, so the workflow can tell its own verdict (1386).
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
    assert tm.cmd_next(work) == [1234]  # one retry left
    [again] = tm.cmd_validate(work, [1234])  # no raw: reports the stored failure, changes nothing
    assert again["status"] == "failed" and again["already"]
    # api 7 (PILOT_V5, 1386): a save step the engine ran twice gets this, and must still see its retry.
    assert again["retry"] and again["attempt"] == 1
    assert (again["run_id"], again["thread_id"]) == (rec["provenance"]["run_id"], rec["provenance"]["thread_id"])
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
    tm.cmd_claim(work, "r-1", [1234])
    put_raw(work, good_raw())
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


def test_a_namesake_named_in_the_talk_is_not_the_speaker():
    # PILOT_V5 1386 / 8006: the speaker's ancestor, named with his own given name in the talk.
    text = "my great-great-grandfather, John Tanner, joined the Church. John Tanner believed them."
    inp = make_input(speaker_name="N. Eldon Tanner", speaker_surname="Tanner", paragraphs=[{"p": 1, "text": text}])
    assert not tm.names_speaker("john tanner", inp, text)
    assert not tm.names_speaker("john tanner's conversion", inp, text)
    assert tm.names_speaker("eldon tanner", inp, text)
    assert tm.names_speaker("president tanner", inp, text)
    assert tm.names_speaker("tanner", inp, text)  # "tanner" is in 1 GC talk in lowercase, below the minimum
    assert tm.names_speaker("tanner on morality", inp, text)
    # A given name the talk never puts before the surname is no namesake.
    assert tm.names_speaker("william tanner", inp, text)


def test_a_surname_used_as_an_ordinary_word_in_other_talks_needs_a_name_or_title():
    # PILOT_V5 325: Elder Young's talk never writes "young" in lowercase, but 3,469 GC talks do.
    text = "Brother Young, I find it much harder here to withstand temptation."
    inp = make_input(speaker_name="Clifford E. Young", speaker_surname="Young", paragraphs=[{"p": 1, "text": text}])
    assert tm.surname_words()["young"] >= tm.ORDINARY_WORD_MIN_TALKS
    assert not tm.names_speaker("temptation for young people", inp, text)
    assert tm.names_speaker("elder young", inp, text) and tm.names_speaker("clifford young", inp, text)
    # Below the minimum (typos, URLs, one-offs) the bare surname still names the speaker.
    assert tm.surname_words().get("nelson", 0) < tm.ORDINARY_WORD_MIN_TALKS
    inp2 = make_input(speaker_name="Russell M. Nelson", speaker_surname="Nelson", paragraphs=[{"p": 1, "text": "x"}])
    assert tm.names_speaker("nelson on prophets", inp2, "x")
    # Accented surnames are one word, not split ("González" -> "gonzález").
    assert tm.surname_key("González") == "gonzález" and "lez" not in tm.surname_words()


def test_surname_words_file_covers_the_corpus():
    d = json.loads(tm.SURNAME_WORDS.read_text())
    assert d["talks"] == 5911 and not d["errors"] and d["min_talks"] == tm.ORDINARY_WORD_MIN_TALKS
    assert {"young", "child", "strong", "oaks"} <= {k for k, n in d["talks_lowercase"].items() if n >= d["min_talks"]}


# ---------------------------------------------------------------------------
# Pilot plumbing: next, claim jobs, release, report (§7, §8 step 4)
# ---------------------------------------------------------------------------


def test_next_with_an_empty_list_means_no_talks(work):
    assert tm.cmd_next(work, []) == []  # not "every input": an empty pick must never start the whole run
    assert tm.cmd_next(work, None) == [1234]
    assert tm.main(["--work", str(work.root), "next", "--ids"]) == 0


def test_claim_gives_each_talk_its_attempt_and_errors(work):
    assert tm.cmd_claim(work, "r-1", [1234])["jobs"] == [
        {"id": 1234, "attempt": 1, "errors": [], "generate": tm.ALWAYS + ["preview", "kicker", "topics"]}]
    put_raw(work, make_result(search_terms=["faith"]))
    tm.cmd_validate(work, [1234])
    job = tm.cmd_claim(work, "r-2", [1234])["jobs"][0]  # validate dropped r-1's claim
    assert job["attempt"] == 2 and any("generic stop list" in e for e in job["errors"])


def test_fresh_claim_from_another_run_is_skipped_and_stale_one_taken(work, monkeypatch):
    tm.cmd_claim(work, "other", [1234])
    out = tm.cmd_claim(work, "mine", [1234])
    assert out["claimed"] == [] and out["skipped"] == {1234: "claimed by other"} and out["jobs"] == []
    real = tm.time.time
    monkeypatch.setattr(tm.time, "time", lambda: real() + tm.CLAIM_STALE_SECONDS - 5)
    assert tm.cmd_claim(work, "mine", [1234])["claimed"] == []  # 29m55s: still fresh
    monkeypatch.setattr(tm.time, "time", lambda: real() + tm.CLAIM_STALE_SECONDS + 1)
    assert tm.cmd_claim(work, "mine", [1234])["claimed"] == [1234]
    assert json.loads(work.claim(1234).read_text())["run"] == "mine"
    assert tm.CLAIM_STALE_SECONDS == 30 * 60


def test_release_drops_only_this_runs_claims_on_talks_without_raw(work):
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    tm.cmd_claim(work, "r-1", [1234, 5678])
    put_raw(work, good_raw())  # 1234 has an answer waiting for validate
    out = tm.cmd_release(work, "r-2", [1234, 5678])
    assert out == {"released": [], "kept": {1234: "held by r-1", 5678: "held by r-1"}, "parked": []}
    out = tm.cmd_release(work, "r-1", [1234, 5678, 999])
    assert out["released"] == [5678] and out["kept"] == {1234: "raw waiting for validate"}
    assert work.claim(1234).exists() and not work.claim(5678).exists()
    assert tm.cmd_claim(work, "r-3", [5678])["claimed"] == [5678]  # the next attempt starts it at once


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
    tm.cmd_validate(work, [1234])  # final, with the failed first answer in earlier_attempts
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


# ---------------------------------------------------------------------------
# Measured labels (§1) on synthetic talks
# ---------------------------------------------------------------------------


def _labelled(preview=None, kicker=None, date="1975-04-05", **over):
    missing = [f for f, v in (("preview", preview), ("kicker", kicker)) if not v] + ["topics"]
    return tm.measure_labels(make_input(date=date, official={"preview": preview, "kicker": kicker, "topics": []},
                                        official_missing=missing, **over))


def test_preview_kinds():
    assert _labelled(PARAS[0])["preview_kind"] == "opening_lines"
    assert _labelled(PARAS[1])["preview_kind"] == "opening_lines"  # P2 still counts (method notes)
    assert _labelled(PARAS[3])["preview_kind"] == "pull_quote"
    # An edited pull quote (… and [ ]) is found by its 6-word runs.
    lab = _labelled("Some years ago a [faithful] young missionary in Chile knelt in a small chapel … and prayed for help to learn the language.")
    assert lab["preview_kind"] == "pull_quote" and lab["preview_basis"].startswith("partial")
    assert _labelled("Elder Doe teaches that our Heavenly Father hears every prayer.")["preview_kind"] == "summary"
    # A third-person summary that borrows the talk's words is still a summary.
    lab = _labelled("Elder Doe teaches that as we pray to our Heavenly Father, He hears us and He answers in His own time.")
    assert lab["preview_kind"] == "summary"
    # The Church misspells some surnames; any title and name works.
    assert _labelled("Elder Doh of the Seventy explains why prayer matters.")["preview_kind"] == "summary"
    lab = _labelled("Address delivered at general conference Saturday morning, April 3, 1971")
    assert (lab["preview_kind"], lab["preview_pattern"]) == ("editorial_note", "address_delivered")
    lab = _labelled('John A. Doe delivers a message titled "Ask in Faith."')
    assert (lab["preview_kind"], lab["preview_pattern"]) == ("editorial_note", "message_titled")
    assert _labelled("(Read by his son, George J. Romney)")["preview_kind"] == "editorial_note"
    lab = _labelled("Prayer is the key that opens heaven's door.")  # not found, not third person
    assert lab["preview_kind"] == "pull_quote" and lab["ambiguous"]


def test_kicker_kinds_and_citations():
    assert _labelled(kicker="Prayer brings peace to the weary soul.")["kicker_kind"] == "quote"
    lab = _labelled(kicker="Address delivered Sunday morning, October 3, 1971", date="1971-10-03")
    assert lab["kicker_kind"] == "editorial_note"
    # Not found in 1971–1993 with no pattern: still an editorial note (the 39 of §2).
    assert _labelled(kicker="Sisters share what the work means to them.", date="1992-03-14")["kicker_kind"] == "editorial_note"
    # Not found after 1993: a paraphrase in the speaker's voice, i.e. a quote.
    lab = _labelled(kicker="Humility about who we are is essential.", date="2017-09-30")
    assert lab["kicker_kind"] == "quote" and "paraphrase" in lab["kicker_basis"]
    # A pattern after 1993 still marks an editorial note (6236, 7518).
    lab = _labelled(kicker="From a satellite broadcast given at the Salt Lake Tabernacle 21 February 1999", date="1999-02-21")
    assert lab["kicker_kind"] == "editorial_note"
    # A printed or glued citation is ignored when matching: 8051 "…good”Isaiah 7:15".
    assert tm.found_in("Prayer brings peace to the weary soul.”Isaiah 7:15", tm.norm(PARAS[2]))["how"] == "exact"
    assert tm.found_in("Prayer brings peace to the weary soul (Isaiah 7:15).", tm.norm(PARAS[2]))["how"] == "exact"
    assert tm.found_in("Prayer brings peace (see 3 Nephi 27:21; Mosiah 26:22) to the weary soul.", tm.norm(PARAS[2]))["how"] == "exact"
    # A bare chapter:verse after the first ref (8738's "(see 3 Nephi 27:21; Mosiah 26:22; 27:13)").
    assert tm.found_in("Prayer brings peace (see 3 Nephi 27:21; Mosiah 26:22; 27:13) to the weary soul.", tm.norm(PARAS[2]))["how"] == "exact"


def test_nonsermon_kinds():
    def kind(**over):
        inp = make_input(**over)
        return tm.nonsermon_kind(inp, tm.measure_labels(inp))
    vote = [{"p": 1, "text": "It is proposed that John Doe be sustained as President. All in favor, please manifest it. "
                             "Those opposed, if any, may manifest it."}]
    assert kind(paragraphs=vote) == "sustaining"  # 3130's "All in favor, please manifest it": the comma is allowed
    one = [{"p": 1, "text": "Those in favor may manifest it by the uplifted hand. " + "Then we taught the gospel. " * 400}]
    assert kind(paragraphs=one) is None  # one embedded vote in a sermon (7025), at any length
    assert kind(title="Hosanna Shout") == "sustaining"
    assert kind(title="Report from the Correlation Committee") == "report"
    assert kind(official={"preview": "(Read by President Thomas S. Monson)", "kicker": None, "topics": []}) == "read_for_speaker"
    assert kind(title="Closing Remarks") == "brief_remarks"
    for title in ("Remarks", "Invocation", "Till We Meet Again"):  # 24/3385, 525, 7995
        assert kind(title=title) == "brief_remarks"
    long = [{"p": i, "text": "word " * 100} for i in range(1, 12)]
    assert kind(title="Closing Address", paragraphs=long) is None  # 1,100 words: a sermon
    assert kind() is None


def _pool():
    talks = {}
    for i in range(1, 401):
        g = ["pre1971", "opening_lines", "1990s", "2010plus", None][i % 5]
        talks[i] = {"group": g, "subkind": None, "words": 1000 + i, "editorial": False}
    for i, sub in enumerate(["sustaining", "report", "read_for_speaker", "brief_remarks", "editorial_note"] * 4):
        talks[500 + i] = {"group": "nonsermon", "subkind": sub, "words": 500, "editorial": sub == "editorial_note"}
    for i in range(9990, 10000):  # the 10 longest talks, all in no group
        talks[i] = {"group": None, "subkind": None, "words": i, "editorial": False}
    return talks


def test_draw_sample_is_reproducible_disjoint_and_records_what_it_forced():
    talks = _pool()
    a, b = tm.draw_sample(talks, seed=7, exclude=[5]), tm.draw_sample(talks, seed=7, exclude=[5])
    assert a == b and tm.draw_sample(talks, seed=8) != a
    ids = [t for ts in a["chosen"].values() for t in ts]
    assert len(ids) == 50 == len(set(ids)) and 5 not in ids
    for g, ts in a["chosen"].items():
        assert len(ts) == 10 and all(talks[t]["group"] == g for t in ts)
    subs = [talks[t]["subkind"] for t in a["chosen"]["nonsermon"]]
    assert sorted(set(subs)) == sorted(tm.NONSERMON_SUBKINDS) and all(subs.count(s) == 2 for s in set(subs))
    # The 10 longest are in no group, so the longest grouped talk (400) is forced in, and that's recorded.
    assert 400 in ids and [f["talk_id"] for f in a["forced"]] == [400]
    assert a["forced"][0]["group"] == "pre1971" and "longest talk in any group" in a["forced"][0]["why"]


def test_draw_sample_forces_an_editorial_note_only_when_missed():
    talks = _pool()
    for t in talks.values():
        if t["subkind"] == "editorial_note":
            t["subkind"] = "report"
    talks[777] = {"group": "1990s", "subkind": None, "words": 900, "editorial": True}  # e.g. "delivers a message titled"
    out = tm.draw_sample(talks, seed=3)
    ids = [t for ts in out["chosen"].values() for t in ts]
    assert any(talks[t]["editorial"] for t in ids)
    if 777 in [f["talk_id"] for f in out["forced"]]:
        assert out["forced"][-1]["why"] == "an editorial-note preview or kicker"


def test_score_labels_lists_every_disagreement_including_earlier_attempts(work, tmp_path):
    put_raw(work, make_result(official_preview_kind="missing", search_terms=["faith"]))
    tm.cmd_validate(work, [1234])
    put_raw(work, good_raw(), attempt=2)
    tm.cmd_validate(work, [1234])
    # Pretend the official preview and kicker exist, and the measurement says otherwise.
    labels = {"heuristic_version": 1, "labels": {"1234": {
        "preview_kind": "opening_lines", "preview_basis": "exact in P1–P2", "kicker_kind": None,
        "official_preview": "Brothers and sisters…", "input_sha256": work.input_sha(1234), "date": "1961-09-30"}}}
    path = tmp_path / "labels.json"
    path.write_text(json.dumps(labels))
    out = tm.cmd_score_labels(work, labels_path=path)
    assert out["tally"]["preview"]["final"] == {"agree": 0, "disagree": 1}
    assert out["tally"]["preview"]["all_attempts"] == {"agree": 0, "disagree": 2}
    assert [(d["attempt"], d["haiku"], d["measured"]) for d in out["disagreements"]] == \
        [(1, "missing", "opening_lines"), (2, "missing", "opening_lines")]
    assert out["confusion_final"]["preview"] == {"measured opening_lines / haiku missing": 1}
    assert [d["same_generate"] for d in out["disagreements"]] == [True, True]  # both generate a preview
    assert out["input_changed_since_measured"] == []
    tm.write_atomic(work.input(1234), tm.dump(make_input(title="Changed")))
    assert tm.cmd_score_labels(work, labels_path=path)["disagreements"] == []  # the final record is stale now: not compared


def test_testwork_makes_a_folder_whose_fake_answers_validate(work, tmp_path):
    put_raw(work, good_raw())
    tm.cmd_validate(work, [1234])
    out = tm.cmd_testwork(work, tm.Work(tmp_path / "t"), copies=2)
    assert out["ids"] == [901234, 911234]
    t = tm.Work(tmp_path / "t")
    assert tm.cmd_next(t) == [901234, 911234]
    for tid in out["ids"]:
        tm.write_atomic(t.raw(tid), (t.root / "fake" / f"{tid}.json").read_bytes())
    assert [r["status"] for r in tm.cmd_validate(t, out["ids"])] == ["final", "final"]


def test_version_reports_the_api_the_workflow_needs():
    assert tm.cmd_version()["api"] == tm.SCRIPT_API
    ts = (ROOT / "docs" / "talk-metadata" / "workflow" / "talk-meta.ts").read_text()
    assert f"const SCRIPT_API = {tm.SCRIPT_API};" in ts


def test_prompt_version_matches_the_workflow_and_prompt_file():
    v = tm.cmd_version()
    assert v["prompt_version"] == tm.PROMPT_VERSION == 5
    assert v["schema_version"] == tm.SCHEMA_VERSION == 3  # v4 changed the output contract (§5); v5 doesn't
    ts = (ROOT / "docs" / "talk-metadata" / "workflow" / "talk-meta.ts").read_text()
    assert f"const PV = {tm.PROMPT_VERSION};" in ts
    assert tm.PROMPT_SRC.name == "prompt_v5.md" == tm.PROMPT_NAME
    assert tm.PROMPT_SRC.read_text().startswith("# Talk metadata instructions (prompt_version 5)\n")
    # older prompts stay as history
    for old in (0, 1, 2, 3, 4):
        assert (ROOT / "docs" / "talk-metadata" / f"prompt_v{old}.md").exists()
    # a prompt bump raises every workflow version (PR #39 pattern); v9 (PILOT_V5's save re-run fix) raised them
    # again with the prompt unchanged, and v10 (the minimal agent step) again: all four at 10
    assert 'workflow("talk-batch", { version: 10,' in ts and 'workflow("talk-batch-test", { version: 10,' in ts
    assert re.search(r'"talk-meta",\s*\{ version: 10,', ts) and re.search(r'"talk-meta-test",\s*\{ version: 10,', ts)


def test_prompt_rules_for_every_field_are_numbered_in_order_and_cross_references_hold():
    text = tm.PROMPT_SRC.read_text()
    section = text.split("## Rules for every field", 1)[1].split("\n## ", 1)[0]
    nums = [int(m) for m in re.findall(r"^(\d+)\. ", section, re.M)]
    assert nums == list(range(1, 8))
    # rule 4 is the skip rule the kicker, preview and result shape point to; rule 5 the content-type rule
    assert re.search(r"^4\. When the text can't honestly support a field", section, re.M)
    assert re.search(r"^5\. \*\*The content type is a label", section, re.M)
    refs = re.findall(r"rule (\d+)", text.split("## Rules for every field", 1)[1].split("\n## ", 1)[1])
    assert refs and set(refs) == {"4"}


def test_prompt_v3_is_no_longer_than_v2_and_v4_no_longer_than_v3():
    d = ROOT / "docs" / "talk-metadata"
    assert len((d / "prompt_v3.md").read_text().split()) <= len((d / "prompt_v2.md").read_text().split())
    assert len((d / "prompt_v4.md").read_text().split()) <= len((d / "prompt_v3.md").read_text().split())


def test_prompt_v4_always_asks_for_the_preview_and_kicker():
    """William, 2026-12-02: one fixed shape, code decides what to keep. No line may make the preview or kicker
    depend on a label or on `generate`; topics and title still follow `generate`. (v5 is v4 plus one stories
    line: test_prompt_v5_is_v4_plus_the_stories_line_and_nothing_else.)"""
    text = (ROOT / "docs" / "talk-metadata" / "prompt_v4.md").read_text()
    v3 = (ROOT / "docs" / "talk-metadata" / "prompt_v3.md").read_text()
    for gone in ("Do you generate one?", "Generate a preview (`preview`, `preview_paragraphs`) whenever",
                 "a `summary` needs none", "Your labels\n  of the official fields can add", "Leave out the `kicker` group",
                 "## preview (when", "## kicker (when", "wherever\n   you label"):
        assert gone in v3 and gone not in text, gone
    assert "## preview (always)" in text and "## kicker (always)" in text
    assert "always return a generated preview\nand kicker" in text
    shape = _section(text, "Result shape")
    assert "Every talk returns the `kicker` group" in shape and "Include `topics`\nand `title` only when `generate` lists them" in shape
    # restored from v2 (v3 dropped it; 119's topic case fixes in v3 run 2)
    assert "Most names are lowercase ('faith', 'repentance',\n  'death'); only proper names are capitalized." in _section(text, "topics")
    # the v3 content rules stay
    assert "**A sustaining or a prayer has no kicker:** skip it as in rule 4." in _section(text, "kicker")
    assert _section(text, "kicker").split("\nChecks:")[0].split("Real Church kickers")[1] == \
        _section(v3, "kicker").split("\nChecks:")[0].split("Real Church kickers")[1]
    assert _section(text, "preview").split("Real official previews in this form:")[1] == \
        _section(v3, "preview").split("Real official previews in this form:")[1]
    for head in ("likely_questions", "stories", "search_terms", "title", "content_type"):
        assert _section(text, head) == _section(v3, head), head
    # Not decided (5628): no plea or invitation line.
    assert "plea" not in text.lower()


def _section(text, head):
    return text.split(f"\n## {head}", 1)[1].split("\n## ", 1)[0]


def test_prompt_v3_kicker_rules():
    kicker = _section(tm.PROMPT_SRC.read_text(), "kicker")
    # the v2 ban list is replaced by the positive source test (William, 2026-12-01)
    assert "Never use as a source" not in kicker
    assert "a sentence the speaker composed" in kicker
    assert "**A sustaining or a prayer has no kicker:**" in kicker
    assert "reworded" in kicker and "hymn or song" in kicker and "Hymns, no." in kicker
    assert "**An introduction or closing remarks:**" in kicker


# The prompt's kicker examples: real 2023+ Church kickers (measurements/kicker_sources_2023plus.json),
# none from the pilot 50. talk id -> (kicker_source as the prompt shows it, kicker or "the same").
V3_KICKER_EXAMPLES = {
    8639: "True joy rests on our willingness to come closer to Christ and witness for\n  ourselves",
    8881: "I testify that the law of tithing is a law of faith. As we obey it, we\n  demonstrate our trust in the Lord",
    8744: "As we reach out to Him in faith, He will always be there",
    8789: "The invitation to repent is an expression of God’s love. Saying yes to that\n  invitation is an expression of ours",
    8752: "He was “blessed to open the last dispensation,” and we are blessed that he\n  did",
    8835: "the conference we convene today is different because it begins with what\n  we call a solemn assembly",
}


def test_prompt_v3_kicker_examples_are_real_church_kickers_outside_the_pilot():
    kicker = _section(tm.PROMPT_SRC.read_text(), "kicker")
    examples = kicker.split("as `kicker_source` → `kicker`:", 1)[1].split("\nChecks:", 1)[0]
    items = [" ".join(x.split()) for x in re.split(r"\n- ", "\n" + examples.strip()) if x.strip()]
    assert len(items) == len(V3_KICKER_EXAMPLES)
    church = {int(k["talk_id"]): k for k in json.loads(
        (ROOT / "docs" / "talk-metadata" / "measurements" / "kicker_sources_2023plus.json").read_text())}
    for item, (tid, src) in zip(items, V3_KICKER_EXAMPLES.items()):
        src = " ".join(src.split())
        assert item.startswith(src + " → "), (tid, item)
        k = church[tid]
        assert k["date"] >= "2023" and k["category"] in (1, 6)
        shown = item.split(" → ", 1)[1]
        official = k["kicker"]
        if shown.startswith("the same"):
            assert tm.norm(src) == tm.norm(official), tid
        else:
            assert shown.startswith(official), tid
        # the shown source holds the Church's located span (case and punctuation aside)
        assert tm.norm(k["source_span"]) in tm.norm(src), tid
    pilot = Path("/srv/projects/talk-metadata-measured/sample/pilot50.json")
    if pilot.exists():
        assert not set(V3_KICKER_EXAMPLES) & set(json.loads(pilot.read_text())["ids"])


def _run2_reset_block():
    spec = (ROOT / "docs" / "talk-metadata" / "GENERATION_SPEC.md").read_text()
    blocks = re.findall(r"```bash\n(.*?)```", spec, re.S)
    [block] = [b for b in blocks if b.startswith("# run-2 reset")]
    return block


def _run_reset(w, hist, ids):
    import subprocess
    env = dict(os.environ, W=str(w.root), H=str(hist), IDS=" ".join(map(str, ids)))
    return subprocess.run(["bash", "-c", _run2_reset_block()], env=env, capture_output=True, text=True)


def test_run2_reset_in_the_spec_makes_run1s_talks_pending_again(work, tmp_path):
    """§6 "Gates under prompt_version 3": after run 1, the reset block moves what marks a talk done
    (or counts against it) to the history folder, so `next` lists every talk again with attempt 1."""
    w = work
    good = good_raw()
    ids = [1, 2, 3, 4]
    for tid in ids + [5]:
        tm.write_atomic(w.input(tid), tm.dump(make_input(talk_id=tid)))

    def answer(tid, raw, attempt):
        tm.write_atomic(w.raw(tid), tm.dump(dict(raw, talk_id=tid)))
        tm.write_atomic(w.raw_meta(tid), tm.dump({"attempt": attempt, "thread_id": f"t-{tid}-{attempt}"}))
        tm.cmd_validate(w, [tid])

    hist = tmp_path / "history" / "pv3-run1"
    (w.root / "runs").mkdir(parents=True)
    tm.write_atomic(w.root / "runs" / "older.json", tm.dump({"talks": []}))
    hist.mkdir(parents=True)
    (hist / "runs-before.txt").write_text("older.json\n")  # `ls runs` before run 1
    # run 1: 1 final, 2 failed once, 3 exhausted, 4 parked, 5 (not in the list) final
    answer(1, good, 1)
    answer(2, make_result(search_terms=["faith"]), 1)
    answer(3, make_result(search_terms=["faith"]), 1)
    answer(3, make_result(search_terms=["faith"]), 2)
    tm.cmd_release(w, "r-1", [], count_failure=[4, 4], reason="timeout")
    answer(5, good, 1)
    tm.write_atomic(w.root / "runs" / "run1-child.json", tm.dump({"talks": []}))
    assert [w.status(t) for t in ids] == ["final", "failed", "exhausted", "parked"]
    assert tm.cmd_next(w, ids) == [2]  # without the reset run 2 would only retry talk 2

    # a raw answer waiting: the block stops and moves nothing
    tm.write_atomic(w.raw(2), tm.dump(good))
    res = _run_reset(w, hist, ids)
    assert res.returncode != 0 and "in flight" in res.stderr
    assert w.final(1).exists() and not (hist / "final").exists()
    w.raw(2).unlink()

    res = _run_reset(w, hist, ids)
    assert res.returncode == 0, res.stderr
    assert tm.cmd_next(w, ids) == ids
    assert tm.cmd_report(w, ids)["counts"]["pending"] == 4
    assert all(j["attempt"] == 1 and "previous" not in j for j in tm.cmd_claim(w, "run-2", ids)["jobs"])
    # moved, not deleted; talk 5 and the older run log stay
    assert sorted(p.name for p in (hist / "final").iterdir()) == ["1.json"]
    assert sorted(p.name for p in (hist / "failed").iterdir()) == ["2.json", "3.json"]
    assert sorted(p.name for p in (hist / "agent_failures").iterdir()) == ["4.json"]
    assert sorted(p.name for p in (hist / "runs").iterdir()) == ["run1-child.json"]
    assert w.status(5) == "final" and (w.root / "runs" / "older.json").exists()
    # a second reset into the same history folder refuses instead of mixing runs
    res = _run_reset(w, hist, ids)
    assert res.returncode != 0 and "exists already" in res.stderr


# ---------------------------------------------------------------------------
# Measured labels and non-sermons on real talks (read-only)
# ---------------------------------------------------------------------------

REAL_LABELS = {
    2000: ("editorial_note", "editorial_note"),  # "Address delivered at general conference Saturday morning, April 3, 1971"
    2459: ("opening_lines", None),
    3650: ("editorial_note", "editorial_note"),  # "(Read by his personal secretary, D. Arthur Haycock)"
    5461: ("editorial_note", None),  # "Dallin H. Oaks delivers a message titled "Tithing.""
    6236: ("editorial_note", "editorial_note"),  # both "From a satellite broadcast given at the Salt Lake Tabernacle 21 February 1999"
    8051: ("summary", "quote"),  # kicker "…choose the good” (Isaiah 7:15).": the citation is ignored
    8738: ("summary", "quote"),  # kicker "…His Church (see 3 Nephi 27:21; Mosiah 26:22; 27:13). The combination…"
    8270: ("summary", "quote"),  # kicker not found: a paraphrase in the speaker's voice (2017)
    8844: ("summary", "quote"),
    3130: ("opening_lines", None),  # 1978 sustaining, "All in favor, please manifest it"
    7025: ("pull_quote", "quote"),  # one embedded vote: not a sustaining
}


def test_measured_labels_on_real_talks():
    need_core_db()
    need_content_db()
    got = {t["talk_id"]: t for t in tm.survey(sorted(REAL_LABELS))}
    for tid, (pk, kk) in REAL_LABELS.items():
        lab = got[tid]["labels"]
        assert (lab["preview_kind"], lab["kicker_kind"]) == (pk, kk), (tid, lab)
    assert got[8051]["labels"]["kicker_basis"] == "exact in talk"
    # 8738's kicker is a paraphrase ("This is the Savior's gospel, and this is His Church"): with the citation
    # dropped it's still not in the talk, so it's a quote in the speaker's voice, not an editorial note.
    assert "paraphrase" in got[8738]["labels"]["kicker_basis"]
    assert got[3130]["nonsermon"] == "sustaining" and got[7025]["nonsermon"] is None
    assert got[3650]["nonsermon"] == "read_for_speaker" and got[3650]["group"] == "nonsermon"
    assert got[5461]["group"] == "1990s"  # "delivers a message titled" stays in its year group
    assert got[2459]["group"] == "opening_lines" and got[8844]["group"] == "2010plus"
    # The label's input hash is the hash of exactly what prepare would write.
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
    # A changed input starts the count again; removing the file un-parks the talk too.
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
        tm.cmd_sample(work, measured=work.root)
    assert tm.outside_work(work, tmp_path / "measured" / "labels.json")
    assert work.root.resolve() not in tm.DEFAULT_MEASURED.resolve().parents
    assert tm.DEFAULT_MEASURED.resolve() != tm.DEFAULT_WORK.resolve()


def test_force_keeps_the_nonsermon_spread_and_never_undoes_an_earlier_force():
    import random
    talks = _pool()
    chosen = {"nonsermon": sorted(t for t, v in talks.items() if v["group"] == "nonsermon")[:10]}
    pick = next(t for t, v in talks.items() if v["subkind"] == "report" and t not in chosen["nonsermon"])
    f = tm._force(chosen, talks, pick, random.Random(1), "test", [])
    assert talks[f["replaced"]]["subkind"] == "report"
    subs = sorted(talks[t]["subkind"] for t in chosen["nonsermon"])
    assert all(subs.count(k) == 2 for k in tm.NONSERMON_SUBKINDS)
    # Every other talk is protected: the one left to replace is chosen.
    others = [t for t in chosen["nonsermon"] if t != pick]
    pick2 = next(t for t, v in talks.items() if v["subkind"] == "sustaining" and t not in chosen["nonsermon"])
    for _ in range(20):
        c = {"nonsermon": list(chosen["nonsermon"])}
        g = tm._force(c, talks, pick2, random.Random(_), "test", [f] + [{"talk_id": t} for t in others[1:]])
        assert g["replaced"] == others[0] and pick in c["nonsermon"]


# ---------------------------------------------------------------------------
# prompt_version 1: what validate fixes itself, advisories, hard limits
# ---------------------------------------------------------------------------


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
    # P3 has "…He answers in His own time." The source may end on "," "!" etc. (4806, 2301).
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
    # 5266: preview null with a reason and no preview_paragraphs.
    ev = _ev(preview=None, preview_paragraphs=_DROP, skipped={"preview": "no title shown"})
    assert ev["errors"] == [] and ev["result"]["preview_paragraphs"] == []
    ev = _ev(kicker=None, kicker_source=_DROP, kicker_paragraphs=_DROP, skipped={"kicker": "a petition"})
    assert ev["errors"] == [] and ev["result"]["kicker_paragraphs"] == []
    # A whole group left out still fails (6160's retry dropped its preview with no reason).
    assert "preview must be returned" in " | ".join(_ev(preview=_DROP, preview_paragraphs=_DROP)["errors"])
    # A non-null value with its second key missing fails cleanly instead of crashing.
    errs = " | ".join(_ev(preview_paragraphs=_DROP)["errors"])
    assert "preview must be returned" in errs
    errs = " | ".join(_ev(kicker_paragraphs=_DROP)["errors"])
    assert "kicker must be returned" in errs


def test_null_title_may_start_the_preview_with_the_full_name():
    inp = make_input(speaker_title=None)
    pv = "John A. Doe shares that Heavenly Father hears every sincere prayer and answers it in His own time and way."
    assert _ev(inp=inp, preview=pv)["errors"] == []
    # With a known title the full name isn't enough.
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


def test_build_input_for_the_topics_control_hides_the_official_topics():
    row = {"title": "Faith", "speaker_given_names": "A", "speaker_last_names": "B", "session_date": "2015-04-04",
           "talk_preview": "x", "kicker": "y", "topics_str": "faith|prayer"}
    inp = tm.build_input(1, row, None, ["One."], ["faith", "prayer"], topics_control=True)
    assert inp["official"]["topics"] == [] and inp["official_missing"] == ["topics"]
    assert "topics" in inp["generate"] and inp["topic_list"] == ["faith", "prayer"]
    assert "prayer" not in json.dumps(inp["official"])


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


PILOT_WORK = Path("/srv/projects/talk-metadata-work")


def test_5266s_raw_answer_validates_without_crashing():
    """The pilot's save-9 crash: 5266 returned "preview": null with no preview_paragraphs."""
    raw_path, inp_path = PILOT_WORK / "raw" / "5266.json", PILOT_WORK / "inputs" / "5266.json"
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
    # A raw under another run's fresh claim is that run's to validate.
    put_raw(work, good_raw(), attempt=2)
    out = tm.cmd_claim(work, "r-3", [1234])
    assert out["validated"] == [] and "claimed by r-2" in out["skipped"][1234]
    out = tm.cmd_claim(work, "r-2", [1234])
    assert [v["status"] for v in out["validated"]] == ["final"] and out["skipped"] == {1234: "final"}


def test_prepare_refuses_topics_control_in_the_real_folder_and_mixing(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="refuses the real work folder"):
        tm.cmd_prepare(tm.Work(tm.DEFAULT_WORK), [1], topics_control=True)
    w = tm.Work(tmp_path / "c")
    tm.write_atomic(w.manifest, tm.dump({"topics_control": True}))
    with pytest.raises(SystemExit, match="is a topics-control folder"):
        tm.cmd_prepare(w, [1])


def test_draw_topics_control_is_reproducible_and_keeps_to_its_pool():
    talks = {i: {"year": 2005 + i % 20, "topics": ["faith"] if i % 3 else []} for i in range(400)}
    a = tm.draw_topics_control(talks, seed=20261201, n=20, exclude={11, 13})
    assert a == tm.draw_topics_control(talks, seed=20261201, n=20, exclude={11, 13})
    assert len(a["ids"]) == 20 and a["ids"] == sorted(a["ids"])
    assert all(talks[t]["year"] >= 2010 and talks[t]["topics"] and t not in (11, 13) for t in a["ids"])


def test_score_topics(tmp_path):
    w = tm.Work(tmp_path / "c")
    control = {"talks": [{"talk_id": 1234, "official_topics": ["Prayer", "Faith", "Revelation", "Fathers"]},
                         {"talk_id": 5, "official_topics": ["Prayer"]}]}
    path = tmp_path / "topics_control.json"
    path.write_text(json.dumps(control))
    tm.write_atomic(w.input(1234), tm.dump(make_input()))
    tm.write_atomic(w.manifest, tm.dump({}))
    with pytest.raises(SystemExit, match="not a topics-control folder"):
        tm.cmd_score_topics(w, control_path=path)
    tm.write_atomic(w.manifest, tm.dump({"topics_control": True}))
    tm.write_atomic(w.raw(1234), tm.dump(dict(good_raw(), topics=["Prayer", "Faith", "Missionary Work"])))
    tm.cmd_validate(w, [1234])
    out = tm.cmd_score_topics(w, control_path=path)
    t = out["talks"][0]
    assert (t["matched"], t["in_official"], t["recovered"]) == (["Prayer", "Faith"], 0.667, 0.5)
    assert out["overall"]["in_official"] == 0.667 and out["overall"]["recovered"] == 0.5 and out["overall"]["pass"]
    assert out["not_scored"] == {5: "no input"}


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


# ---------------------------------------------------------------------------
# prompt_version 5 (William, 2026-12-02): the stories line, the rolling pool (workflow v8), the 200-talk pilot
# ---------------------------------------------------------------------------

V5_STORIES_LINE = """- One story is one event told as a whole. When the speaker walks through
  several moments of one account (a life, a journey, a sequence of events),
  return it once, labelled for the whole. A passing mention of an event in a
  clause isn't a story.
"""


def test_prompt_v5_is_v4_plus_the_stories_line_and_nothing_else():
    d = ROOT / "docs" / "talk-metadata"
    v4, v5 = (d / "prompt_v4.md").read_text(), (d / "prompt_v5.md").read_text()
    assert v5.count(V5_STORIES_LINE) == 1
    assert v5.replace(V5_STORIES_LINE, "", 1) == v4.replace("(prompt_version 4)", "(prompt_version 5)", 1)
    # It goes in the stories section, right after "Include every story…"; the plea and 8752 lines are not added.
    stories = _section(v5, "stories")
    assert stories.index("Include every story") < stories.index("One story is one event") < stories.index("For each story:")
    assert "plea" not in v5.lower()
    assert _section(v5, "kicker") == _section(v4, "kicker")


def test_hash_without_outputs_ignores_only_the_folders_the_workflow_writes(work):
    h0 = tm.cmd_hash(work, without_outputs=True)
    for d in tm.WORKFLOW_OUTPUT_DIRS:
        (work.root / d).mkdir(exist_ok=True)
        (work.root / d / "x.json").write_text("{}")
    assert tm.cmd_hash(work, without_outputs=True) == h0
    assert tm.cmd_hash(work)["sha256"] != h0["sha256"]  # the full hash still sees them
    for stray in (work.root / "inputs" / "raw" / "x.json", work.root / "notes.txt", work.root / "new" / "x"):
        stray.parent.mkdir(parents=True, exist_ok=True)
        stray.write_text("x")
        assert tm.cmd_hash(work, without_outputs=True)["sha256"] != h0["sha256"], stray
        stray.unlink()
    assert tm.cmd_hash(work, without_outputs=True) == h0  # only files are hashed; every stray one is gone
    (work.root / "manifest.json").write_text("{}")
    assert tm.cmd_hash(work, without_outputs=True)["sha256"] != h0["sha256"]


def test_report_counts_stories_sharing_a_paragraph(work):
    s = good_raw()["stories"][0]  # P2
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
    f.write_text(f.read_text() + tool("Read", "/srv/projects/talk-metadata-measured/labels.json") + tool("Write", own))
    [bad] = tm.cmd_report(work, provider_logs=logs)["tools"]["unexpected"]
    assert bad["talk_id"] == 1234 and "Write" in bad["tools"] and bad["mentions_measured"]
    # Three agents: two overlap (09:00:00–09:01:00 and 09:00:30–09:01:30), the third alone.
    tm.write_atomic(work.root / "runs" / "r-1.json", tm.dump({"talks": [
        {"id": 1234, "agent": "done", "started_at": "2026-11-30T09:00:00Z", "ended_at": "2026-11-30T09:01:00Z"},
        {"id": 1234, "agent": "done", "started_at": "2026-11-30T09:00:30Z", "ended_at": "2026-11-30T09:01:30Z"},
        {"id": 1234, "agent": "done", "started_at": "2026-11-30T09:02:00Z", "ended_at": "2026-11-30T09:03:00Z"},
    ]}))
    fl = tm.cmd_report(work, provider_logs=logs)["time"]["in_flight"]
    assert fl["max"] == 2 and fl["span_s"] == 180.0 and fl["mean"] == round(180 / 150, 2)


def test_sample_with_a_base_draws_new_talks_the_same_way_and_marks_both_sets(tmp_path, monkeypatch):
    talks = _pool()

    def fake_survey(ids=None):
        for tid, t in sorted(talks.items()):
            inp = {"date": "1960-04-06", "title": "Untitled" if tid in (1, 2) else f"T{tid}", "speaker_name": "S",
                   "official_missing": ["preview", "kicker", "topics"]}
            yield {"talk_id": tid, "inp": inp, "labels": {"preview_kind": None, "kicker_kind": None},
                   "words": t["words"], "nonsermon": None, **t}

    monkeypatch.setattr(tm, "survey", fake_survey)
    work, m = tm.Work(tmp_path / "work"), tmp_path / "measured"
    base = tm.cmd_sample(work, measured=m, seed=7)
    control = m / "sample" / "control.json"
    tm.write_atomic(control, tm.dump({"ids": [3, 4, 6]}))
    ns_before = (m / "sample" / "nonsermons.json").read_bytes()
    with pytest.raises(SystemExit):
        tm.cmd_sample(work, measured=m, seed=8, base=m / "sample" / "pilot50.json")  # never overwrites the base
    out = m / "sample" / "pilot200.json"
    got = tm.cmd_sample(work, measured=m, seed=8, out_path=out, per_group=3,
                        base=m / "sample" / "pilot50.json", exclude_from=[control])
    doc = json.loads(out.read_text())
    assert doc["sets"]["pilot50"] == base["ids"] and doc["sets"]["new"] == got["ids"]
    assert doc["ids"] == base["ids"] + got["ids"] and len(got["ids"]) == 15 == len(set(got["ids"]))
    assert not set(got["ids"]) & (set(base["ids"]) | {3, 4, 6, *tm.SMOKE_TEST_IDS})
    assert [r["set"] for r in doc["talks"]] == ["pilot50"] * 50 + ["new"] * 15
    # The same draw as draw_sample with those exclusions: reproducible from the seed.
    excluded = set(tm.SMOKE_TEST_IDS) | set(base["ids"]) | {3, 4, 6}
    again = tm.draw_sample(talks, 8, 3, exclude=sorted(excluded))
    assert got["groups"] == again["chosen"]
    assert (m / "sample" / "nonsermons.json").read_bytes() == ns_before
    assert set(doc["untitled"]["pilot50"]) | set(doc["untitled"]["new"]) <= {1, 2}


def test_draw_sample_forces_untitled_talks_up_to_the_minimum_and_keeps_pilot50s_draw():
    talks = _pool()
    plain = tm.draw_sample(talks, seed=7)
    for t in (11, 12, 13, 16, 17):  # Untitled, all pre1971 (i % 5 == 1)
        talks[t]["untitled"] = True
    assert tm.draw_sample(talks, seed=7) == plain  # min_untitled 0: the same random sequence as before
    out = tm.draw_sample(talks, seed=7, min_untitled=4)
    ids = [t for ts in out["chosen"].values() for t in ts]
    assert len(ids) == 50 == len(set(ids)) and sum(1 for t in ids if talks[t].get("untitled")) == 4
    assert all(len(ts) == 10 for ts in out["chosen"].values())
    assert all(f["why"] == "at least 4 Untitled talks" for f in out["forced"][1:])
    assert out == tm.draw_sample(talks, seed=7, min_untitled=4)
    # never more forcing than there are Untitled talks to find
    assert sum(1 for t in [x for ts in tm.draw_sample(talks, seed=7, min_untitled=9)["chosen"].values() for x in ts]
               if talks[t].get("untitled")) == 5


def test_workflow_v9_takes_its_own_already_verdict_as_its_own():
    # PILOT_V5 1386: the engine ran save- again, the second validate returned `already`, the retry was skipped.
    ts = (ROOT / "docs" / "talk-metadata" / "workflow" / "talk-meta.ts").read_text()
    assert "thread_id: Schema.optional(Schema.NullOr(Schema.String))" in ts
    assert "if (verdict?.already && verdict.run_id === run.id && verdict.attempt === attempt) {" in ts
    # the fix sits inside the "done" branch: the `else` (a failed save) still belongs to `saved.outcome`
    assert re.search(r'if \(saved\.outcome === "done"\) \{.*?\n          \}\n          else \{\n            saveFailed', ts, re.S)
    assert "verdict = { ...verdict, already: false };" in ts
    # The retry and the counts still read `already` only after that: an old record stays old.
    assert "!v.already && !first.saveFailed" in ts and "if (v.already) continue;" in ts
    assert "save_twice_ids" in ts


def test_workflow_v8_runs_a_rolling_pool_with_per_talk_steps():
    ts = (ROOT / "docs" / "talk-metadata" / "workflow" / "talk-meta.ts").read_text()
    assert 'workflow("talk-batch", { version: 10,' in ts and 'workflow("talk-batch-test", { version: 10,' in ts
    assert re.search(r'"talk-meta",\s*\{ version: 10,', ts) and re.search(r'"talk-meta-test",\s*\{ version: 10,', ts)
    assert "const POOL = 10;" in ts and "GROUP" not in ts
    # One step name per talk and attempt (§7): the agent keeps v7's name, so a resume finds it.
    for name in ("`claim-${id}`", "`claim-${id}-retry`", "`talk-${id}-a${attempt}`", "`raw-${id}-a${attempt}`",
                 "`save-${id}-a${attempt}`", "`release-${id}-a${attempt}`", "`after-${id}-a${job.attempt}`",
                 "`after-${id}-a${job2.attempt}`",
                 "`release-raw-${id}-a${attempt}`", '"hash-before"', '"hash-after"'):
        assert name in ts, name
    assert '"hash", "--without-outputs"' in ts and "--skip-written" not in ts


# ---------------------------------------------------------------------------
# v9 hardening before the full run (GENERATION_SPEC §8 step 11)
# ---------------------------------------------------------------------------

WORKFLOW_TS = ROOT / "docs" / "talk-metadata" / "workflow" / "talk-meta.ts"
REAL_WORK = Path("/srv/projects/talk-metadata-work")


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
    assert tm.cmd_usage_reset(logs, now)["reset_at"] is None  # no logs: the workflow waits its fixed time
    win = lambda u, r, st="allowed": {"utilization": u, "resetsAt": int(r), "status": st}
    # An older line says rejected, a newer one in another file says allowed: the newer one wins.
    _rate_log(logs, "a", _stamp(now - 600), {"status": "rejected", "unifiedWindows": {
        "five_hour": win(1.0, now + 3000, "rejected"), "seven_day": win(0.5, now + 90000)}})
    _rate_log(logs, "b", _stamp(now - 60), {"status": "allowed", "unifiedWindows": {
        "five_hour": win(0.2, now + 3000), "seven_day": win(0.5, now + 90000)}})
    assert tm.cmd_usage_reset(logs, now)["reset_at"] is None
    # The newest shows the five-hour window full: its reset.
    _rate_log(logs, "a", _stamp(now - 30), {"status": "rejected", "unifiedWindows": {
        "five_hour": win(1.0, now + 3000, "rejected"), "seven_day": win(0.9, now + 90000)}})
    out = tm.cmd_usage_reset(logs, now)
    assert out["reset_at"] == int(now + 3000) and out["blocked"] == ["five_hour"]
    # Both windows blocked: the later reset (a seven-day block outlasts the five-hour one).
    _rate_log(logs, "b", _stamp(now - 10), {"status": "rejected", "unifiedWindows": {
        "five_hour": win(1.0, now + 3000, "rejected"), "seven_day": win(1.0, now + 500000)}})
    out = tm.cmd_usage_reset(logs, now)
    assert out["reset_at"] == int(now + 500000) and out["blocked"] == ["five_hour", "seven_day"]
    # Top-level only (no unifiedWindows), and a reset already past is no reset.
    logs2 = tmp_path / "logs2"
    _rate_log(logs2, "c", _stamp(now - 5), {"status": "rejected", "resetsAt": int(now + 100), "rateLimitType": "five_hour"})
    assert tm.cmd_usage_reset(logs2, now)["reset_at"] == int(now + 100)
    assert tm.cmd_usage_reset(logs2, now + 200)["reset_at"] is None
    assert tm.cmd_usage_reset(logs, now + 4000)["blocked"] == ["seven_day"]  # the five-hour reset has passed
    # A newest line older than the lookback doesn't count.
    assert tm.cmd_usage_reset(logs2, now + tm.USAGE_LOG_LOOKBACK_SECONDS + 60)["reset_at"] is None
    assert tm.main(["usage-reset", "--provider-logs", str(logs2)]) == 0


def test_usage_reset_finds_rate_limit_info_at_any_depth(tmp_path):
    # T3 also reads a rejection from inside an assistant message (isClaudeBlockedAssistantRateLimit:
    # api_error_params.rate_limit_info); usage-reset must find it there as well as at the top level.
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
    # Nested at/over-limit windows count the same way as top-level ones; an allowed nested info doesn't block.
    write("a", _stamp(now - 10), {"event": {"payload": {"message": {"api_error_params": {"rate_limit_info": {
        "status": "allowed", "unifiedWindows": {"seven_day": {"utilization": 1.0, "resetsAt": int(now + 9000)}}}}}}}})
    assert tm.cmd_usage_reset(logs, now)["reset_at"] == int(now + 9000)
    assert tm.cmd_usage_reset(logs, now)["blocked"] == ["seven_day"]
    write("a", _stamp(now - 5), {"event": {"payload": {"message": {"api_error_params": {"rate_limit_info": {
        "status": "allowed", "resetsAt": int(now + 50)}}}}}})
    assert tm.cmd_usage_reset(logs, now)["reset_at"] is None
    # A newer top-level rejected info (the old shape) still wins.
    _rate_log(logs, "b", _stamp(now - 1), {"status": "rejected", "resetsAt": int(now + 777)})
    assert tm.cmd_usage_reset(logs, now)["reset_at"] == int(now + 777)
    # Several infos in one event: the blocked one is used.
    logs2 = tmp_path / "logs2"
    logs2.mkdir()
    write("c", _stamp(now - 3), {"event": {"payload": {"rate_limit_info": {"status": "allowed"},
        "message": {"api_error_params": {"rate_limit_info": {"status": "rejected", "resetsAt": int(now + 42)}}}}}}, logs2)
    assert tm.cmd_usage_reset(logs2, now)["reset_at"] == int(now + 42)


def test_release_counts_one_failure_once_per_run_and_attempt(work):
    # PILOT_V5: the engine re-ran 48 raw-, 8 save-, 1 claim- steps; a re-run release- must not park a talk.
    tm.cmd_claim(work, "r-1", [1234])
    a = tm.cmd_release(work, "r-1", [1234], count_failure=[1234], reason="timeout", attempt=1)
    b = tm.cmd_release(work, "r-1", [1234], count_failure=[1234], reason="timeout", attempt=1)
    assert a["parked"] == [] and b["parked"] == [] and b["duplicate"] == [1234]
    assert work.agent_failure_count(1234) == 1 and work.status(1234) == "pending"
    rec = json.loads(work.agent_failures(1234).read_text())
    assert [(f["run"], f["attempt"]) for f in rec["failures"]] == [("r-1", 1)]
    # A second real failure (another run, or the same run's other attempt) parks it.
    assert tm.cmd_release(work, "r-2", [], count_failure=[1234], reason="timeout", attempt=1)["parked"] == [1234]
    assert work.status(1234) == "parked"
    # The CLI takes --attempt.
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


@pytest.mark.skipif(not (REAL_WORK / "failed" / "1386.json").exists(), reason="the pilot's work folder isn't here")
def test_revalidate_passes_1386s_stored_first_answer_and_keeps_its_provenance(tmp_path):
    # PILOT_V5 1386: the first answer failed the v8 speaker check that v9 fixed ("the tanner's vat" namesake
    # rule); `next` would send it to Haiku for a retry told to drop a correct term.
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
    assert "earlier_attempts" not in prov  # the same answer, not an earlier attempt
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
    # A talk a run holds, a pending talk and a final talk are not touched.
    tm.cmd_claim(work, "r-2", [1234])
    assert tm.cmd_revalidate(work, [1234])[0]["revalidated"] is False
    tm.write_atomic(work.input(5678), tm.dump(make_input(talk_id=5678)))
    assert tm.cmd_revalidate(work, [5678])[0] == {"talk_id": 5678, "status": "pending", "errors": [], "revalidated": False,
                                                  "why": "only a current failed/ record is revalidated"}
    assert tm.main(["--work", str(work.root), "revalidate", "5678"]) == 0


def test_revalidate_a_fixed_answer_moves_it_to_final(work, monkeypatch):
    put_raw(work, good_raw())
    monkeypatch.setattr(tm, "GENERIC_TERMS", tm.GENERIC_TERMS | {"peace"})  # yesterday's stricter check
    tm.cmd_validate(work, [1234])
    assert work.status(1234) == "failed"
    monkeypatch.undo()
    [out] = tm.cmd_revalidate(work, [1234])
    assert out["status"] == "final"
    prov = json.loads(work.final(1234).read_text())["provenance"]
    assert prov["attempt"] == 1 and prov["thread_id"] == "t-1" and prov["generated_at"] == "e"
    assert any("generic stop list" in r for r in prov["revalidated"]["earlier_reasons"])


# The real 8452 P2 (v9 review S3): "Sacred Grove" then two U+FEFF before the em dash.
P8452 = ("This sacred shout was first given in this dispensation at the dedication of the Kirtland Temple on March 27, "
         "1836. It is now given at the dedication of each temple. It is a sacred tribute to the Father and the Son, "
         "symbolizing the reaction of the multitude when the Savior made His triumphal entry into Jerusalem. It also "
         "reaffirms what young Joseph experienced that day in the Sacred Grove﻿﻿—namely, that the Father "
         "and the Son are two glorified Beings, whom we worship and praise.")


def test_invisible_format_characters_dont_break_exact_copy_checks():
    if (REAL_WORK / "inputs" / "8452.json").exists():
        real = json.loads((REAL_WORK / "inputs" / "8452.json").read_text())
        assert {p["p"]: p["text"] for p in real["paragraphs"]}[2] == P8452
    quote = "young Joseph experienced that day in the Sacred Grove—namely, that the Father and the Son"
    assert quote not in P8452  # what v8 compared: a visibly exact quote fails
    assert tm.loose(quote) in tm.loose(P8452)
    assert tm.drop_cf(P8452) == P8452.replace("﻿", "")
    # Every Cf character goes, on either side; nothing visible does.
    assert tm.loose("a­b​c‎d﻿e") == "abcde"
    assert tm.loose("Grove — namely “x”") == 'Grove — namely "x"'
    assert tm.drop_cf("plain ascii") == "plain ascii"
    paras = list(PARAS)
    paras[1] = P8452
    inp = make_input(paragraphs=[{"p": i + 1, "text": t} for i, t in enumerate(paras)])
    r = dict(good_raw(), stories=[{"label": "the first vision grove", "kind": "historical", "paragraph": 2, "quote": quote}])
    assert tm.check_result(r, inp) == []
    # The kicker's word overlap and its exact-copy check: a soft hyphen inside a word doesn't split it.
    paras[2] = "Prayer brings peace to the weary soul. As we pray to our Heavenly Father, He hears us and He an­swers in His own time."
    inp = make_input(paragraphs=[{"p": i + 1, "text": t} for i, t in enumerate(paras)])
    r = make_result(kicker="Prayer brings peace to the weary soul, and our Heavenly Father hears us and answers in His own time.",
                    kicker_source="He hears us and He answers in His own time.", kicker_paragraphs=[3],
                    stories=[{"label": "the first vision grove", "kind": "historical", "paragraph": 2, "quote": quote}])
    assert tm.check_result(r, inp) == []
    assert tm.kicker_overlap("He an­swers us", "He answers us", "") == 1.0


def test_cf_scan_counts_format_characters_in_the_inputs(work):
    tm.write_atomic(work.input(8452), tm.dump(make_input(talk_id=8452, paragraphs=[{"p": 1, "text": P8452}],
                                                         speaker_name="Soft­Hyphen")))
    out = tm.cmd_cf_scan(work)
    assert out["inputs"] == 2 and out["talks_with_cf"] == 1
    assert out["by_char"] == {"U+FEFF ZERO WIDTH NO-BREAK SPACE": 2, "U+00AD SOFT HYPHEN": 1}
    assert out["talks"] == {8452: {"U+FEFF ZERO WIDTH NO-BREAK SPACE": 2, "U+00AD SOFT HYPHEN": 1}}
    assert tm.cmd_cf_scan(work, [1234])["talks_with_cf"] == 0
    assert tm.main(["--work", str(work.root), "cf-scan"]) == 0


def test_a_missing_surname_words_file_is_loud(work, monkeypatch, tmp_path):
    assert tm.cmd_version()["surname_words"] > 0
    monkeypatch.setattr(tm, "SURNAME_WORDS", tmp_path / "nope.json")
    monkeypatch.setattr(tm, "_surname_words", None)
    assert tm.cmd_version()["surname_words"] is None  # the workflow's pick step refuses to start
    put_raw(work, good_raw())
    with pytest.raises(tm.SurnameWordsMissing):
        tm.cmd_validate(work, [1234])
    # Nothing moved: the answer waits in raw/ and keeps its attempt, never failed for a missing file.
    assert work.raw(1234).exists() and not work.failed(1234).exists() and not work.final(1234).exists()
    ts = WORKFLOW_TS.read_text()
    assert "if (!v.surname_words) return yield* Effect.fail(" in ts


def test_workflow_v9_counts_only_talk_specific_failures():
    ts = WORKFLOW_TS.read_text()
    m = re.search(r"const TALK_FAILURE_RE = /(.+)/i;", ts)
    talk_re = re.compile(m[1], re.I)
    usage_re = re.compile(re.search(r"const USAGE_RE = /(.+)/i;", ts)[1], re.I)

    def counts(reason):
        return not usage_re.search(reason) and bool(talk_re.search(reason))

    # Strings from the T3 0.1.14 server.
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
    # Decided inside the journaled release step, with the wall-time guard on timeouts, and recorded per attempt.
    assert 'const counted = log.agent === "failed" && talkSpecific(log.reason) && !slept && !probe;' in ts
    assert '"release", "--run", run.id, "--attempt", String(attempt), String(id),' in ts
    assert "const TIMEOUT_WALL_MAX_S = 20 * 60;" in ts


def test_workflow_v9_streak_waits_and_final_pass():
    ts = WORKFLOW_TS.read_text()
    # after-: the streak comes from the journaled one before the step, never changed inside it.
    assert 'const nextStreak = log.agent === "failed" ? streak + 1 : 0;' in ts
    assert "streak = log.agent" not in ts and "return { stop: s, streak: nextStreak, log_error: logError };" in ts
    # Usage waits: until the reset, from a journaled step; a time cap, not a count.
    assert "MAX_USAGE_WAITS" not in ts and "const MAX_BLOCKED_MS = 9 * 24 * 3600_000;" in ts
    assert "const USAGE_WAIT_MAX_S = 6 * 3600;" in ts and "Math.min(u.reset_at - u.now + USAGE_MARGIN_S, USAGE_WAIT_MAX_S)" in ts
    assert '`usage-reset-${label}-a${attempt}`' in ts and 'tm("usage-reset", ...logs)' in ts
    assert '`usage-wait-${label}-a${attempt}`' in ts and '`probe-${label}-a${attempt}`' in ts
    # The final pass and the children's run ids it releases.
    assert '"sweep-pick"' in ts and "`sweep-${n}`" in ts and 'run_id: Schema.String' in ts
    assert 'childRuns.flatMap((r) => ["--run", r])' in ts


def test_workflow_v9_probe_is_never_counted_and_only_an_answer_unblocks():
    # Review fix 1: in a hanging outage the probe's timeout must not count a second strike against its talk, and a
    # probe that failed outright for any reason is still blocked (the pool of 10 doesn't start).
    ts = WORKFLOW_TS.read_text()
    assert "probe: Schema.optional(Schema.Boolean)," in ts
    assert "const probe = payload.probe === true;" in ts
    assert 'log.agent === "failed" && (probe || looksLikeUsage(log.reason) || nextStreak >= FAIL_STREAK)' in ts
    assert "childPayload(first, attempt, true)" in ts
    assert "const blocked = probeTalks.length > 0 && probeTalks.every((t) => t.ended_at === null);" in ts
    assert "took(`${label} probe`, attempt, pr.value, blocked);" in ts and "if (!blocked) blockedSince = null;" in ts
    # Each probe takes a talk not yet probed in this batch, so one talk that always times out can't block every probe.
    assert "const fresh = left.filter((id) => !probed.includes(id));" in ts and "probed.push(...first);" in ts
    # Unique, stable step and child names.
    assert "`probe-pick-${label}-a${attempt}`" in ts and "key: `${run.id}/pv${PV}/${label}/a${attempt}/probe/`," in ts


def test_workflow_v9_probe_stops_when_every_pending_talk_was_probed_and_usage_is_clear():
    # A batch whose pending talks all fail on their own (e.g. all time out): no probe answers and a probe's failure
    # isn't counted, so cycling probes would run to the 9-day cap. Once every pending talk was probed and the latest
    # usage-reset showed no block, probe-pick returns [] and the pool runs (counted failures park them at 2).
    ts = WORKFLOW_TS.read_text()
    assert "lastReset = u;" in ts
    assert ("const usageClear = lastReset !== null && lastReset.reset_at === null && lastReset.blocked.length === 0"
            " && lastReset.error === null;") in ts
    # Decided inside the journaled probe-pick step, so a replay gets the same answer.
    assert "Effect.map((v: any) => probePick(v as number[], probed, usageClear))" in ts
    assert "if (first.length) {" in ts  # [] skips the probe child and runs the pool
    # The pick itself, run by node on the function's own source.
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


# ---------------------------------------------------------------------------
# v10: the minimal agent step (one `claude -p` call per talk; GENERATION_SPEC §7 "Each agent call", §8 step 12)
# ---------------------------------------------------------------------------

FAKE_CLAUDE = ROOT / "tests" / "fixtures" / "fake_claude.py"


def _ts_regex(name):
    return re.compile(re.search(rf"const {name} = /(.+)/i;", WORKFLOW_TS.read_text())[1], re.I)


def _counts_against_talk(reason):
    return not _ts_regex("USAGE_RE").search(reason) and bool(_ts_regex("TALK_FAILURE_RE").search(reason))


def _ts_struct_fields():
    """The keys talkResultFor lists (with/without topics and title), from the workflow source."""
    ts = WORKFLOW_TS.read_text()
    body = re.search(r"const talkResultFor = .*?\n  \}\);", ts, re.S)[0]
    return re.findall(r"^\s+(?:\.\.\.\(with\w+ \? \{ )?(\w+): Schema\.(optional\()?", body, re.M)


def test_minimal_agent_json_schema_is_the_workflows_returns_schema():
    fields = _ts_struct_fields()
    ts_keys = [k for k, _ in fields]
    ts_optional = {k for k, opt in fields if opt}
    assert ts_optional == {"content_type_reason"}
    for gen, extra in ((tm.ALWAYS, set()), (tm.ALWAYS + ["topics"], {"topics"}), (tm.ALWAYS + ["title"], {"title"}),
                       (tm.ALWAYS + ["topics", "title", "preview", "kicker"], {"topics", "title"})):
        js = tm.talk_json_schema(gen)
        want = [k for k in ts_keys if k not in ("topics", "title") or k in extra]
        assert list(js["properties"]) == want
        assert set(js["required"]) == set(want) - {"content_type_reason"}
        assert js["additionalProperties"] is False  # closed, as T3's submit tool checked it (§5, v4)
        for k in ("likely_questions", "stories"):
            assert js["properties"][k]["items"]["additionalProperties"] is False
    js = tm.talk_json_schema(tm.ALWAYS)
    assert js["properties"]["content_type"]["enum"] == tm.CONTENT_TYPES
    assert js["properties"]["stories"]["items"]["properties"]["kind"]["enum"] == tm.STORY_KINDS
    assert js["properties"]["skipped"] == {"type": "object", "additionalProperties": {"type": "string"}}
    # a passing answer fits it, a missing group or an unasked key doesn't (the fake claude checks the same way)
    sys.path.insert(0, str(FAKE_CLAUDE.parent))
    import fake_claude
    js = tm.talk_json_schema(make_input()["generate"])
    assert fake_claude.fits(good_raw(), js)[0]
    assert not fake_claude.fits({k: v for k, v in good_raw().items() if k != "preview"}, js)[0]
    assert not fake_claude.fits(dict(good_raw(), title=None), js)[0]


def test_minimal_agent_message_is_the_input_file_and_v9s_retry_lines():
    text = json.dumps(make_input(), indent=1, ensure_ascii=False) + "\n"
    m = tm.agent_message(text, 1234)
    assert m.startswith("Your talk: talk_id 1234. Its input file, inputs/1234.json, is below in full;")
    assert "```json\n" + text.rstrip("\n") + "\n```" in m and "retry" not in m
    prev = good_raw()
    r = tm.agent_message(text, 1234, ["kicker_source is not an exact copy", "speaker named"], prev)
    tail = r.split("```", 2)[2]
    # v9's brief, line for line (talk-meta.ts v9 `brief`, after the "Your talk" line)
    assert tail == "\n".join([
        "", "", "This is a retry. Your previous answer for this talk failed these checks:",
        "- kicker_source is not an exact copy", "- speaker named", "", "Your previous answer:", "```json",
        json.dumps(prev, indent=1, ensure_ascii=False), "```", "",
        "Keep every field that passed; change only what these errors name. Submit the whole answer again."])
    assert tm.agent_message(text, 1234, ["x"]).endswith("- x\n\nFix every one.")


def test_minimal_agent_user_framing_is_v9s_brief_with_the_input_inline():
    text = json.dumps(make_input(), indent=1, ensure_ascii=False) + "\n"
    prompt = "# The prompt\n\nRules.\n\n"
    m = tm.agent_message(text, 1234, framing="user", prompt=prompt)
    # v9's brief: the prompt, "---", the talk line ("Read <work>/inputs/<id>.json … and submit the result" turned
    # into "here it is in full"), then the input file
    assert m == "\n".join(["# The prompt\n\nRules.", "", "---", "",
                           "Your talk: talk_id 1234. Here is inputs/1234.json in full; submit the result with StructuredOutput.",
                           "", "```json", text.rstrip("\n"), "```"])
    assert "no file to read" not in m and "only source" not in m
    # the retry lines are the same in both framings
    prev = good_raw()
    r_user = tm.agent_message(text, 1234, ["speaker named"], prev, framing="user", prompt=prompt)
    r_sys = tm.agent_message(text, 1234, ["speaker named"], prev)
    assert r_user.split(text.rstrip("\n"), 1)[1] == r_sys.split(text.rstrip("\n"), 1)[1]
    with pytest.raises(ValueError):
        tm.agent_message(text, 1234, framing="user")
    with pytest.raises(ValueError):
        tm.agent_message(text, 1234, framing="other", prompt=prompt)
    args = tm.claude_args(Path("/x/claude"), Path("/w/prompt_v5.md"), {"type": "object"}, "user")
    assert args[args.index("--system-prompt") + 1] == tm.USER_FRAMING_SYSTEM_PROMPT
    assert "--system-prompt-file" not in args and "/w/prompt_v5.md" not in args
    assert tm.claude_args(Path("/x/claude"), Path("/w/p.md"), {})[4:6] == tm.claude_args(Path("/x/claude"), Path("/w/p.md"), {}, "system")[4:6]


def test_minimal_agent_framing_cli_reaches_claude(tmp_path, capsys):
    w = _fake_work(tmp_path)
    assert tm.main(["--work", str(w.root), "agent", "--run", "r", "--attempt", "1", "--framing", "user",
                    "--claude", str(FAKE_CLAUDE), "1234"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["outcome"] == "done"
    start = json.loads((w.root / "sessions" / f"events.{out['session']}.log").read_text().splitlines()[0]
                       .split(" MINIMAL: ", 1)[1])["event"]["payload"]
    assert start["framing"] == "user" and "--system-prompt" in start["args"] and "--system-prompt-file" not in start["args"]
    assert tm.main(["--work", str(w.root), "agent", "--run", "r", "--attempt", "1", "--claude", str(FAKE_CLAUDE), "1234"]) == 0
    out = json.loads(capsys.readouterr().out)
    start = json.loads((w.root / "sessions" / f"events.{out['session']}.log").read_text().splitlines()[0]
                       .split(" MINIMAL: ", 1)[1])["event"]["payload"]
    assert start["framing"] == "system" and "--system-prompt-file" in start["args"]


def test_minimal_agent_effort_reaches_claude_and_provenance(tmp_path, capsys):
    args = tm.claude_args(Path("/x/claude"), Path("/w/p.md"), {}, "system", "max")
    assert args[args.index("--effort") + 1] == "max"
    # the default is PR #48's: high, and nothing else in the call changes with the level
    assert tm.claude_args(Path("/x/claude"), Path("/w/p.md"), {}) == [
        "high" if x == "max" else x for x in args]
    w = _fake_work(tmp_path)
    assert tm.main(["--work", str(w.root), "agent", "--run", "r", "--attempt", "1", "--effort", "max",
                    "--claude", str(FAKE_CLAUDE), "1234"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["outcome"] == "done"
    start = json.loads((w.root / "sessions" / f"events.{out['session']}.log").read_text().splitlines()[0]
                       .split(" MINIMAL: ", 1)[1])["event"]["payload"]
    assert start["effort"] == "max" and start["args"][start["args"].index("--effort") + 1] == "max"
    assert tm.session_effort(w, out["session"]) == "max"
    # a harness thread, an unknown session and no thread fall back to EFFORT in validate
    assert tm.session_effort(w, "abc-thread") is None and tm.session_effort(w, "minimal-none") is None
    assert tm.session_effort(w, None) is None
    with pytest.raises(SystemExit):
        tm.main(["--work", str(w.root), "agent", "--run", "r", "--attempt", "1", "--effort", "low",
                 "--claude", str(FAKE_CLAUDE), "1234"])
    capsys.readouterr()
    # validate records the call's own effort
    tm.write_atomic(w.raw(1234), tm.dump(out["value"]))
    tm.write_atomic(w.raw_meta(1234), tm.dump({"attempt": 1, "thread_id": out["session"], "run_id": "r"}))
    tm.cmd_validate(w, [1234])
    rec = json.loads((w.final(1234) if w.final(1234).exists() else w.failed(1234)).read_text())
    assert rec["provenance"]["effort"] == "max"


def test_minimal_agent_flags_and_clean_environment():
    args = tm.claude_args(Path("/x/claude"), Path("/w/prompt_v5.md"), {"type": "object"})
    assert args[:2] == ["/x/claude", "-p"]
    joined = " ".join(args)
    for flag in ("--model claude-haiku-5-5", "--effort high", "--system-prompt-file /w/prompt_v5.md",
                 "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
                 "--output-format stream-json --verbose", "--json-schema {\"type\":\"object\"}"):
        assert flag in joined, flag
    assert args[args.index("--tools") + 1] == "" and args[args.index("--setting-sources") + 1] == ""
    assert "--bare" not in args and "--append-system-prompt" not in joined  # the prompt replaces Claude Code's
    env = tm.claude_env({"HOME": "/h", "USER": "u", "ANTHROPIC_API_KEY": "sk", "CLAUDE_CODE_ENTRYPOINT": "t3-code",
                         "CLAUDECODE": "1", "T3CODE_HOME": "/t", "CLAUDE_CODE_SESSION_ID": "s", "PATH": "/odd"})
    assert env["HOME"] == "/h" and env["USER"] == "u" and env["PATH"] == "/usr/local/bin:/usr/bin:/bin"
    assert not any(k.startswith(("ANTHROPIC", "CLAUDECODE", "T3")) for k in env)  # Pro login only, never an API key
    assert {k for k in env if k.startswith("CLAUDE")} == {"CLAUDE_CODE_DISABLE_CLAUDE_MDS", "CLAUDE_CODE_DISABLE_AUTO_MEMORY"}


def _init():
    return {"type": "system", "subtype": "init", "model": "claude-haiku-5-5", "apiKeySource": "none", "tools": ["StructuredOutput"]}


def _err(text, error, api=None, params=None):
    m = {"type": "assistant", "message": {"model": "claude-haiku-5-5", "id": "m1", "content": [{"type": "text", "text": text}]},
         "error": error, "is_api_error_message": True}
    if api:
        m["api_error"] = api
    if params:
        m["api_error_params"] = params
    return m


def test_minimal_agent_failures_read_like_t3s_and_the_v9_rules_classify_them():
    now = tm.time.time()
    rej = {"status": "rejected", "resetsAt": int(now + 900), "rateLimitType": "five_hour",
           "unifiedWindows": {"five_hour": {"utilization": 1.0, "resetsAt": int(now + 900), "status": "rejected"}}}
    usage_re, timeout_re = _ts_regex("USAGE_RE"), _ts_regex("TIMEOUT_RE")
    ok = tm.classify_call([_init(), {"type": "result", "subtype": "success", "is_error": False,
                                     "structured_output": {"talk_id": 1}}], 0, "", False, 900)
    assert ok == {"outcome": "done", "value": {"talk_id": 1}}
    # usage: the CLI's refusal (api_error_params.rate_limit_info), or a rejected rate_limit_event alone
    text = "You've hit your session limit · resets 4:30pm (America/Denver)"
    for msgs in ([_init(), _err(text, "rate_limit", "usage_limit_reached", {"rate_limit_info": rej}),
                  {"type": "result", "subtype": "success", "is_error": True, "result": text}],
                 [_init(), {"type": "rate_limit_event", "rate_limit_info": rej}],
                 [_init(), _err("API Error: Request rejected (429)", "rate_limit")]):
        out = tm.classify_call(msgs, 1, "", False, 900)
        assert out["kind"] == "usage" and usage_re.search(out["reason"]) and not _counts_against_talk(out["reason"])
    assert "resets at" in tm.classify_call([_init(), {"type": "rate_limit_event", "rate_limit_info": rej}], 1, "", False, 900)["reason"]
    # the talk's own failures count against it (v9 B4): the timeout, no fit, no result, context overflow
    for msgs, rc, to, kind in (
            ([_init()], -15, True, "timeout"),
            ([_init(), {"type": "result", "subtype": "error_max_structured_output_retries", "is_error": True,
                        "errors": ["Failed to provide valid structured output after maximum retries"]}], 1, False, "talk"),
            ([_init(), {"type": "result", "subtype": "success", "is_error": False, "result": "done"}], 0, False, "talk"),
            ([_init(), _err("Prompt is too long", "invalid_request", "message_over_context_limit")], 1, False, "talk")):
        out = tm.classify_call(msgs, rc, "", to, 900)
        assert out["kind"] == kind and _counts_against_talk(out["reason"]), out
    assert timeout_re.search(tm.classify_call([_init()], -15, "", True, 900)["reason"])
    assert tm.classify_call([_init()], -15, "", True, 900)["reason"].endswith("it was not done after 15m")
    # outages are never counted; an overloaded API is waited out like usage (v9)
    for msgs, rc, err in (([_init(), _err("API Error: Connection error.", "unknown")], 1, ""),
                          ([], 1, "Error: not logged in"),
                          ([_init(), _err("OAuth token has expired. Please run /login", "authentication_failed")], 1, "")):
        out = tm.classify_call(msgs, rc, err, False, 900)
        assert out["kind"] == "outage" and not _counts_against_talk(out["reason"]) and not usage_re.search(out["reason"]), out
    assert tm.classify_call([], 1, "boom", False, 900)["reason"].startswith("the agent could not be started: boom")
    over = tm.classify_call([_init(), _err("API Error: 529 Overloaded", "overloaded")], 1, "", False, 900)
    assert usage_re.search(over["reason"]) and not _counts_against_talk(over["reason"])


def _fake_work(tmp_path, plan=None, ids=(1234,)):
    w = tm.Work(tmp_path / "w")
    (w.root / "prompt_v5.md").parent.mkdir(parents=True, exist_ok=True)
    (w.root / "prompt_v5.md").write_text("# prompt\n")
    tm.write_atomic(w.manifest, tm.dump({"prompt_file": "prompt_v5.md", "prompt_sha256": tm.sha256_bytes(b"# prompt\n")}))
    for tid in ids:
        tm.write_atomic(w.input(tid), tm.dump(make_input(talk_id=tid)))
        tm.write_atomic(w.root / "fake" / f"{tid}.json", tm.dump(dict(good_raw(), talk_id=tid)))
    if plan is not None:
        tm.write_atomic(w.root / "fake_claude.json", tm.dump(plan))
    return w


def test_minimal_agent_runs_claude_and_logs_its_stream(tmp_path):
    w = _fake_work(tmp_path)
    out = tm.cmd_agent(w, "run1", 1, 1234, claude=FAKE_CLAUDE)
    assert out["outcome"] == "done" and out["value"] == dict(good_raw(), talk_id=1234)
    assert out["model_actual"] == "claude-haiku-5-5" and out["api_key_source"] == "none" and out["returncode"] == 0
    log = w.root / "sessions" / f"events.{out['session']}.log"
    lines = log.read_text().splitlines()
    assert all(re.match(r"^\[\d{4}-\d\d-\d\dT[\d:.]+Z\] MINIMAL: \{", l) for l in lines)
    kinds = [json.loads(l.split(" MINIMAL: ", 1)[1])["event"]["payload"]["type"] for l in lines]
    assert kinds == ["minimal.start", "system", "rate_limit_event", "assistant", "user", "result", "minimal.end"]
    # report reads the session's usage and tools from it (thread_id = the session, as raw/ meta records it)
    u = tm.thread_usage(out["session"], tmp_path / "no-logs", w.root / "sessions")
    assert u["requests"] == 1 and u["largest_request_tokens"] == 13502 and u["output_tokens"] == 40
    assert u["cache_creation_input_tokens"] == 9000 and u["thinking_tokens"] == 20
    assert [t["name"] for t in u["tools"]] == ["StructuredOutput"]
    # the prompt must be the manifest's
    (w.root / "prompt_v5.md").write_text("# changed\n")
    with pytest.raises(SystemExit, match="prompt hash"):
        tm.cmd_agent(w, "run1", 1, 1234, claude=FAKE_CLAUDE)


def test_minimal_agent_usage_limit_gives_usage_reset_its_reset_time(tmp_path):
    now = tm.time.time()
    w = _fake_work(tmp_path, {"usage_until": int(now + 600)})
    out = tm.cmd_agent(w, "run1", 1, 1234, claude=FAKE_CLAUDE)
    assert out["kind"] == "usage" and out["rate_limit_info"]["resetsAt"] == int(now + 600)
    # usage-reset finds the block in the work folder's sessions/ (no T3 provider log has it)
    got = tm.cmd_usage_reset(tmp_path / "no-logs", sessions=w.root / "sessions")
    assert got["reset_at"] == int(now + 600) and got["blocked"] == ["five_hour"]
    assert tm.cmd_usage_reset(tmp_path / "no-logs")["reset_at"] is None
    assert tm.main(["--work", str(w.root), "usage-reset", "--provider-logs", str(tmp_path / "no-logs")]) == 0


def test_minimal_agent_timeout_stops_claude_and_nothing_is_left_running(tmp_path):
    w = _fake_work(tmp_path, {"timeout_ids": [1234]})
    t0 = tm.time.time()
    out = tm.cmd_agent(w, "run1", 1, 1234, claude=FAKE_CLAUDE, timeout=3)
    assert out["kind"] == "timeout" and out["reason"].endswith("it was not done after 3s")
    assert tm.time.time() - t0 < 30
    left = subprocess.run(["pgrep", "-f", f"{FAKE_CLAUDE}"], capture_output=True, text=True).stdout.split()
    assert not [p for p in left if Path(f"/proc/{p}/cwd").exists() and str(w.root) in os.readlink(f"/proc/{p}/cwd")]


def test_minimal_agent_stopped_by_the_workflow_stops_claude(tmp_path):
    # execFile's timeout sends SIGTERM to the script: claude (its own process group) must go too.
    w = _fake_work(tmp_path, {"timeout_ids": [1234]})
    p = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "talk_metadata.py"), "--work", str(w.root), "agent",
                          "--run", "r", "--attempt", "1", "--claude", str(FAKE_CLAUDE), "1234"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(100):
        if (w.root / "fake_calls.jsonl").exists():
            break
        tm.time.sleep(0.1)
    p.terminate()
    p.wait(30)
    tm.time.sleep(0.5)
    left = subprocess.run(["pgrep", "-f", f"{FAKE_CLAUDE}"], capture_output=True, text=True).stdout.split()
    assert not [x for x in left if Path(f"/proc/{x}/cwd").exists() and str(w.root) in os.readlink(f"/proc/{x}/cwd")]


def test_minimal_agent_retry_message_and_cli(tmp_path, capsys):
    w = _fake_work(tmp_path, {"bad_ids": [1234]})
    assert tm.main(["--work", str(w.root), "agent", "--run", "r", "--attempt", "1", "--claude", str(FAKE_CLAUDE), "1234"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["value"]["search_terms"] == ["faith"]  # the fake's bad first try
    job = json.dumps({"errors": ["search term 'faith' is generic"], "previous": first["value"]})
    assert tm.main(["--work", str(w.root), "agent", "--run", "r", "--attempt", "2", "--job", job,
                    "--claude", str(FAKE_CLAUDE), "1234"]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["outcome"] == "done" and second["value"]["search_terms"] == good_raw()["search_terms"]
    calls = [json.loads(l) for l in (w.root / "fake_calls.jsonl").read_text().splitlines()]
    assert [(c["retry"], c["behaviour"]) for c in calls] == [(False, "bad"), (True, "answer")]


def test_hash_and_report_know_the_sessions_folder(work):
    assert "sessions" in tm.WORKFLOW_OUTPUT_DIRS


def test_workflow_v10_runs_the_minimal_agent_step():
    ts = WORKFLOW_TS.read_text()
    assert "agent.try(" not in ts and "threadModel" not in ts and "const brief" not in ts
    assert "runtimeMode" not in ts and "HAIKU" not in ts
    # the step keeps v7's name, so a resume finds it; the script's long command has its own limit
    assert "`talk-${job.id}-a${job.attempt}`" in ts and "const AGENT_STEP_TIMEOUT_MS = 18 * 60_000;" in ts
    assert '"agent", "--run", run.id, "--attempt", String(job.attempt),' in ts
    assert '"--job", JSON.stringify({ errors: job.errors, previous: job.previous ?? null }),' in ts
    # a failure becomes the step's reason (read by the v9 rules); the value is checked closed against `returns`
    assert 'if (r.outcome !== "done") return yield* Effect.fail(new Error(`${r.reason} [session ${r.session}]`));' in ts
    assert 'Schema.decodeUnknownEffect(returns)(r.value, { onExcessProperty: "error", errors: "all" })' in ts
    assert "const model_actual: string | null = r.model_actual ?? null;" in ts
    assert "if (!test) return minimalAgent(job, returns);" in ts
    assert "if (payload.claude) return minimalAgent(job, returns, payload.claude, payload.agent_timeout_s);" in ts
    assert 'const MINIMAL_PILOT_WORK = "/srv/projects/talk-metadata-minimal-pilot";' in ts
    assert "const WORKS = [WORK, CONTROL_WORK, MINIMAL_PILOT_WORK];" in ts
    # the agent's timeout (15 minutes) is the script's, and the slept-machine guard is unchanged
    assert tm.AGENT_TIMEOUT_SECONDS == 15 * 60 and "const TIMEOUT_WALL_MAX_S = 20 * 60;" in ts
    # the framing (default system: the flag isn't passed) goes from the parent's payload to every child and call
    assert 'const Framing = Schema.Literals(["system", "user"]);' in ts
    assert ts.count("framing: Schema.optional(Framing)") == 4
    assert '...(payload.framing ? { framing: payload.framing } : {}),' in ts
    assert '...(framing ? ["--framing", framing] : []),' in ts
    # the effort likewise (absent: the flag isn't passed, the script's EFFORT applies)
    assert 'const Effort = Schema.Literals(["high", "max"]);' in ts
    assert ts.count("effort: Schema.optional(Effort)") == 4
    assert '...(payload.effort ? { effort: payload.effort } : {}),' in ts
    assert '...(effort ? ["--effort", effort] : []),' in ts


def test_minimal_agent_reads_a_real_usage_limit(tmp_path):
    # Recorded 2026-12-02 (claude 2.1.332, the smoke test's third talk): the five-hour window ran out mid-smoke.
    log = (FAKE_CLAUDE.parent / "real_usage_limit.log").read_text()
    msgs = [json.loads(l.split(" MINIMAL: ", 1)[1])["event"]["payload"] for l in log.splitlines()]
    msgs = [m for m in msgs if not m["type"].startswith("minimal.")]
    out = tm.classify_call(msgs, 1, "", False, 900)
    assert out["kind"] == "usage" and out["rate_limit_info"]["resetsAt"] == 1796254200
    assert _ts_regex("USAGE_RE").search(out["reason"]) and not _counts_against_talk(out["reason"])
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "events.x.log").write_text(log)
    got = tm.cmd_usage_reset(tmp_path / "none", now=1796249710, sessions=tmp_path / "s")
    assert got["reset_at"] == 1796254200 and got["blocked"] == ["five_hour"]
