"""Run the scenario checks against a live MCP server: real tools, real data, expected values from the dbs.

    pipenv run python scripts/scenarios.py --target prod
    pipenv run python scripts/scenarios.py --target replica --env-file PATH/.env.agent   # or SCI_REPLICA_ENV=PATH
    pipenv run python scripts/scenarios.py --target prod --only 'search*' --json /tmp/run.json

Targets:
  prod     the running server over MCP HTTP (SCI_SCENARIOS_URL, default http://127.0.0.1:7363/mcp).
  replica  server.py in this process (fastmcp in-memory client), with the env file's variables
           (WEAVIATE_HOST/PORT/GRPC_PORT, EMBEDDING_URL, SCI_DB_DIR) set before it is imported.

Scenarios are read from scenarios/generated/*.toml, scenarios/handwritten.toml, scenarios/from_experience.toml and
scenarios/hymns.toml and scenarios/teachings.toml
(see docs/SCENARIOS.md). Each run is saved to scenarios/.runs/<target>-<UTC time>.json and compared with the
previous run of the same target: DRIFT (totals, output changed, status changes) is reported but never fails the run.
A scenario with `measure = "<set>"` is a measure, not a check: it is called once with limit 20 and its expected item's
rank is recorded; the report shows each set's hit@1/5/10/20, how many of its queries got a quote match, and the change
since the previous run. Sets named "<set>.holdout" run only with --holdout.
Exit status: 0 when every contract (non-measure scenario) passed or is known_fail; 1 on any other failure.
"""
from __future__ import annotations

import argparse
import asyncio
import fnmatch
import hashlib
import json
import os
import re
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
SCENARIO_DIR = ROOT / "scenarios"
RUNS_DIR = SCENARIO_DIR / ".runs"
DEFAULT_PROD_URL = "http://127.0.0.1:7363/mcp"
MEASURE_LIMIT = 20
MEASURE_HITS = (1, 5, 10, 20)
# Two reloads of identical data moved hit@20 by up to 2 of 40, so a drop warns only past that noise.
WARN_REL_DROP, WARN_MIN_DROP = 0.25, 3
HOLDOUT_SUFFIX = ".holdout"


# ---------------------------------------------------------------------------
# Tool results
# ---------------------------------------------------------------------------

@dataclass
class Result:
    """One tool call's outcome: the raw text, the parsed JSON (None when the text is not JSON) and is_error."""
    text: str
    data: Any = None
    is_json: bool = False
    is_error: bool = False

    @classmethod
    def from_text(cls, text: str, is_error: bool = False) -> "Result":
        try:
            return cls(text, json.loads(text), True, is_error)
        except (ValueError, TypeError):
            return cls(text, None, False, is_error)


def _tool_text(result) -> str:
    parts = [t for t in (getattr(c, "text", None) for c in (getattr(result, "content", None) or [])) if t is not None]
    if not parts and getattr(result, "data", None) is not None:
        d = result.data
        return d if isinstance(d, str) else json.dumps(d)
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Check registry
# ---------------------------------------------------------------------------

class CheckFailed(Exception):
    pass


CHECKS: dict[str, Callable[..., None]] = {}


def check(name: str):
    """Register a check type. A check takes (result, **params) and raises CheckFailed (or returns None on pass)."""
    def deco(fn):
        CHECKS[name] = fn
        return fn
    return deco


_TRACE_MARKERS = ("Traceback (most recent call last)", "TOOL ERROR", "Error calling tool", "Error executing tool")


def norm(s: Any) -> str:
    """Case-, punctuation- and whitespace-insensitive form of a text: lowercase words joined by single spaces."""
    return " ".join(re.findall(r"[a-z0-9]+", str(s).lower()))


def _num(v):
    """1976.0 -> 1976, so Weaviate's float group values compare equal to the db's ints."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def _canon(v):
    if isinstance(v, list):
        return tuple(_canon(x) for x in v)
    return _num(v)


def jpath(data: Any, path: str) -> Any:
    """A tiny path language: "results[].talk_id", "verses[0].text", "groups[]", "" (the whole value).

    `[]` maps the rest of the path over a list; `[n]` indexes; a missing key is None.
    """
    if not path:
        return data
    tokens = re.findall(r"\[\d*\]|[^.\[\]]+", path)

    def walk(v, toks):
        if not toks:
            return v
        t, rest = toks[0], toks[1:]
        if t == "[]":
            if not isinstance(v, list):
                raise CheckFailed(f"path {path!r}: expected a list, got {type(v).__name__}")
            return [walk(x, rest) for x in v]
        if t.startswith("["):
            i = int(t[1:-1])
            if not isinstance(v, list) or i >= len(v):
                raise CheckFailed(f"path {path!r}: no item {i}")
            return walk(v[i], rest)
        if not isinstance(v, dict):
            raise CheckFailed(f"path {path!r}: expected an object at {t!r}, got {type(v).__name__}")
        return walk(v.get(t), rest)

    return walk(data, tokens)


def _need_json(r: Result):
    if r.is_error or not r.is_json:
        raise CheckFailed(f"expected JSON, got: {r.text[:300]!r}")


def _pick(items: list, fields: list[str] | None):
    if fields is None:
        return [_canon(x) for x in items]
    return [tuple(_canon(x.get(f)) if isinstance(x, dict) else None for f in fields) for x in items]


def _short(v, n=300) -> str:
    s = json.dumps(v, ensure_ascii=False, default=str) if not isinstance(v, str) else v
    return s if len(s) <= n else s[:n] + "…"


@check("error_message")
def check_error_message(r: Result, contains: str | list[str] = ()):
    """A clean refusal: plain text (not JSON, not is_error), naming the problem, with no traceback."""
    if any(m in r.text for m in _TRACE_MARKERS):
        raise CheckFailed(f"traceback / tool error in output: {r.text[:300]!r}")
    if r.is_error:
        raise CheckFailed(f"tool raised (is_error): {r.text[:300]!r}")
    if r.is_json and isinstance(r.data, (dict, list)):
        raise CheckFailed(f"expected an error message, got JSON: {r.text[:200]!r}")
    for c in [contains] if isinstance(contains, str) else contains:
        if c.lower() not in r.text.lower():
            raise CheckFailed(f"message lacks {c!r}: {r.text[:300]!r}")


@check("eq")
def check_eq(r: Result, path: str, value: Any):
    _need_json(r)
    got = jpath(r.data, path)
    if _canon(got) != _canon(value):
        raise CheckFailed(f"{path}: expected {_short(value)}, got {_short(got)}")


@check("eq_null")
def check_eq_null(r: Result, path: str):
    """The value at `path` is JSON null (TOML has no null, so `eq` cannot say it)."""
    _need_json(r)
    got = jpath(r.data, path)
    if got is not None:
        raise CheckFailed(f"{path}: expected null, got {_short(got)}")


@check("set_eq")
def check_set_eq(r: Result, path: str, values: list, fields: list[str] | None = None):
    """The items at `path` (a list), or their `fields` tuples, equal `values` as a set."""
    _need_json(r)
    got = set(_pick(jpath(r.data, path) or [], fields))
    want = set(_pick(values, None) if fields is None else [_canon(v) for v in values])
    if got != want:
        raise CheckFailed(f"{path}: missing {_short(sorted(want - got, key=str))}; "
                          f"unexpected {_short(sorted(got - want, key=str))}")


@check("subset")
def check_subset(r: Result, path: str, values: list, fields: list[str] | None = None):
    """Every expected value is among the items at `path`."""
    _need_json(r)
    got = set(_pick(jpath(r.data, path) or [], fields))
    want = set(_canon(v) for v in values)
    if not want <= got:
        raise CheckFailed(f"{path}: missing {_short(sorted(want - got, key=str))}")


@check("within")
def check_within(r: Result, path: str, values: list, fields: list[str] | None = None):
    """Every item at `path` is one of `values` (the result never names anything the data does not)."""
    _need_json(r)
    got = set(_pick(jpath(r.data, path) or [], fields))
    allowed = set(_canon(v) for v in values)
    if not got <= allowed:
        raise CheckFailed(f"{path}: not in the data: {_short(sorted(got - allowed, key=str))}")


@check("len")
def check_len(r: Result, path: str, eq: int | None = None, le: int | None = None, ge: int | None = None):
    _need_json(r)
    v = jpath(r.data, path)
    n = len(v) if isinstance(v, (list, dict, str)) else None
    if n is None:
        raise CheckFailed(f"{path}: no length ({_short(v)})")
    if eq is not None and n != eq:
        raise CheckFailed(f"len({path}) = {n}, expected {eq}")
    if le is not None and n > le:
        raise CheckFailed(f"len({path}) = {n}, expected <= {le}")
    if ge is not None and n < ge:
        raise CheckFailed(f"len({path}) = {n}, expected >= {ge}")


@check("distinct")
def check_distinct(r: Result, path: str, eq: int):
    """The values at `path`, nulls left out, hold exactly `eq` distinct values (get_teachings_chapter's ¶ numbers:
    a poem's lines share one)."""
    _need_json(r)
    got = {_canon(x) for x in (jpath(r.data, path) or []) if x is not None}
    if len(got) != eq:
        raise CheckFailed(f"{path}: {len(got)} distinct values, expected {eq}")


@check("num")
def check_num(r: Result, path: str, eq=None, le=None, ge=None):
    _need_json(r)
    v = jpath(r.data, path)
    if not isinstance(v, (int, float)):
        raise CheckFailed(f"{path}: not a number ({_short(v)})")
    if eq is not None and v != eq:
        raise CheckFailed(f"{path} = {v}, expected {eq}")
    if le is not None and v > le:
        raise CheckFailed(f"{path} = {v}, expected <= {le}")
    if ge is not None and v < ge:
        raise CheckFailed(f"{path} = {v}, expected >= {ge}")


_OPS = {
    "eq": lambda a, b: _canon(a) == _canon(b),
    "contains": lambda a, b: isinstance(a, str) and b in a,
    "startswith": lambda a, b: isinstance(a, str) and a.startswith(b),
    "ge": lambda a, b: a is not None and a >= b,
    "le": lambda a, b: a is not None and a <= b,
    "in": lambda a, b: _canon(a) in {_canon(x) for x in b},
}


@check("all")
def check_all(r: Result, path: str, op: str, value: Any, min_items: int = 1):
    """Every item at `path` satisfies `op value` (eq, contains, startswith, ge, le, in); at least min_items items."""
    _need_json(r)
    items = jpath(r.data, path) or []
    if len(items) < min_items:
        raise CheckFailed(f"{path}: {len(items)} items, expected at least {min_items}")
    bad = [x for x in items if not _OPS[op](x, value)]
    if bad:
        raise CheckFailed(f"{path}: {len(bad)}/{len(items)} fail {op} {_short(value, 80)}: {_short(bad[:3])}")


def find_rank(items: list, key: str, value: Any, contains: dict | None = None,
              equals: dict | None = None) -> tuple[int | None, list]:
    """The 1-based position of the first item with item[key] == value whose `contains` fields ({field: text}) hold
    the text (case/punctuation-insensitive) and whose `equals` fields have the value; None when no item matches.
    Also the keys seen before it (marked when only the text or a field differed)."""
    seen = []
    for rank, item in enumerate(items, 1):
        if not isinstance(item, dict) or _canon(item.get(key)) != _canon(value):
            seen.append(item.get(key) if isinstance(item, dict) else item)
            continue
        if contains and not all(norm(t) in norm(item.get(f, "")) for f, t in contains.items()):
            seen.append(f"{item.get(key)} (text differs)")
            continue
        if equals and not all(_canon(item.get(f)) == _canon(v) for f, v in equals.items()):
            seen.append(f"{item.get(key)} ({', '.join(equals)} differs)")
            continue
        return rank, seen
    return None, seen


@check("in_top")
def check_in_top(r: Result, path: str, key: str, value: Any, k: int, contains: dict | None = None,
                 equals: dict | None = None):
    """An item of the list at `path` with item[key] == value is among the first k; with `contains`
    ({field: text}), that same item's field also contains the text (case/punctuation-insensitive); with `equals`
    ({field: value}), that item's field equals the value."""
    _need_json(r)
    rank, seen = find_rank((jpath(r.data, path) or [])[:k], key, value, contains, equals)
    if rank is None:
        raise CheckFailed(f"{key}={value!r} not in top {k}; top {k}: {_short(seen)}")


def measure_rank(r: Result, expect: dict) -> int | None:
    """Where a measure's expected item ({path, key, value, contains?, equals?}) is in the result; None: absent."""
    if r.is_error or not r.is_json:
        return None
    try:
        items = jpath(r.data, expect["path"]) or []
    except CheckFailed:
        return None
    return find_rank(items, expect["key"], expect["value"], expect.get("contains"), expect.get("equals"))[0]


def quote_matches(r: Result) -> int:
    """How many of a search's results are marked as holding the query's words (score_type quote_match)."""
    if not isinstance(r.data, dict):
        return 0
    results = [*(r.data.get("results") or []), *(p for g in r.data.get("groups") or [] for p in g["paragraphs"])]
    return sum(isinstance(x, dict) and x.get("score_type") == "quote_match" for x in results)


def _where(item, where: dict) -> bool:
    """item[f] == v for every (f, v) of `where` (numbers compared as numbers)."""
    return isinstance(item, dict) and all(_canon(item.get(f)) == _canon(v) for f, v in where.items())


@check("in_top_where")
def check_in_top_where(r: Result, path: str, where: dict, k: int, contains: dict | None = None):
    """Like in_top, but the item is the one whose fields equal all of `where` ({book = "hymns", number = "1"}), for
    results no single key identifies."""
    _need_json(r)
    items = jpath(r.data, path) or []
    for item in items[:k]:
        if _where(item, where) and (not contains or all(norm(t) in norm(item.get(f, "")) for f, t in contains.items())):
            return
    seen = [{f: x.get(f) for f in where} if isinstance(x, dict) else x for x in items[:k]]
    raise CheckFailed(f"{where} (with {contains}) not in top {k}; top {k}: {_short(seen)}")


@check("ranks_above")
def check_ranks_above(r: Result, path: str, above: dict, below: dict):
    """Both items are in the list at `path` and the one matching `above` comes first."""
    _need_json(r)
    items = jpath(r.data, path) or []
    ia = next((i for i, x in enumerate(items) if _where(x, above)), None)
    ib = next((i for i, x in enumerate(items) if _where(x, below)), None)
    if ia is None or ib is None:
        raise CheckFailed(f"{path}: {'above' if ia is None else 'below'} item "
                          f"{above if ia is None else below} not found among {len(items)}")
    if ia > ib:
        raise CheckFailed(f"{path}: {above} at rank {ia + 1}, below {below} at rank {ib + 1}")


@check("sorted")
def check_sorted(r: Result, path: str, order: str = "asc"):
    _need_json(r)
    v = [x for x in (jpath(r.data, path) or [])]
    want = sorted(v, reverse=order == "desc")
    if v != want:
        raise CheckFailed(f"{path} not sorted {order}: {_short(v)}")


@check("text_startswith")
def check_text_startswith(r: Result, value: str):
    if not r.text.startswith(value):
        raise CheckFailed(f"text starts {r.text[:len(value) + 40]!r}, expected {value!r}")


@check("text_contains")
def check_text_contains(r: Result, value: str | list[str]):
    for v in [value] if isinstance(value, str) else value:
        if v not in r.text:
            raise CheckFailed(f"text lacks {v!r}")


@check("talk_body")
def check_talk_body(r: Result, count: int | None = None, first: str | None = None, last: str | None = None,
                    header_lines: int = 4, stories: str | None = None, numbered: bool = False):
    """get_talk's text: a header block, a blank line, an optional "Stories: ..." line and a blank line, then the
    paragraphs separated by blank lines. `stories`: the expected Stories line, "" for none (unset: not checked).
    `numbered`: every paragraph starts "¶<n> " and the numbers increase."""
    if r.is_error or r.is_json:
        raise CheckFailed(f"expected talk text, got {r.text[:200]!r}")
    parts = r.text.split("\n\n")
    head, paras = parts[0], parts[1:]
    if len(head.split("\n")) != header_lines:
        raise CheckFailed(f"header has {len(head.splitlines())} lines, expected {header_lines}: {head!r}")
    story_line = paras[0] if paras and paras[0].startswith("Stories: ") else ""
    if story_line:
        paras = paras[1:]
    if stories is not None and story_line != stories:
        raise CheckFailed(f"stories line {_short(story_line, 160)!r}, expected {_short(stories, 160)!r}")
    if count is not None and len(paras) != count:
        raise CheckFailed(f"{len(paras)} paragraphs, expected {count}")
    if first is not None and (not paras or paras[0] != first):
        raise CheckFailed(f"first paragraph {_short(paras[:1], 160)}, expected {_short(first, 160)}")
    if last is not None and (not paras or paras[-1] != last):
        raise CheckFailed(f"last paragraph {_short(paras[-1:], 160)}, expected {_short(last, 160)}")
    if numbered:
        numbers = []
        for p in paras:
            m = re.match(r"¶(\d+) ", p)
            if not m:
                raise CheckFailed(f"paragraph without a '¶n ' number: {_short(p, 120)!r}")
            numbers.append(int(m.group(1)))
        if any(b <= a for a, b in zip(numbers, numbers[1:])):
            raise CheckFailed(f"paragraph numbers do not increase: {_short(numbers, 160)}")


@check("where")
def check_where(r: Result, path: str, key: str, field: str, values: list, value: Any = True):
    """The items at `path` whose `field` equals `value` (default true) are exactly those with item[key] in
    `values` (e.g. the talk_ids flagged preview_generated). A missing field never equals `value`."""
    _need_json(r)
    items = jpath(r.data, path) or []
    got = {_canon(x.get(key)) for x in items if isinstance(x, dict) and field in x and _canon(x[field]) == _canon(value)}
    want = {_canon(v) for v in values}
    if got != want:
        raise CheckFailed(f"{path} with {field}={value!r}: missing {_short(sorted(want - got, key=str))}; "
                          f"unexpected {_short(sorted(got - want, key=str))}")


def run_checks(scenario: dict, r: Result) -> list[str]:
    """The failure messages of a scenario's checks (empty: passed)."""
    failures = []
    for c in scenario.get("checks", []):
        params = {k: v for k, v in c.items() if k != "type"}
        fn = CHECKS.get(c.get("type"))
        if fn is None:
            failures.append(f"unknown check type {c.get('type')!r}")
            continue
        try:
            fn(r, **params)
        except CheckFailed as e:
            failures.append(f"{c['type']}: {e}")
        except Exception as e:  # noqa: BLE001 — a broken check is a failure, never a crash of the run
            failures.append(f"{c['type']}: check crashed: {type(e).__name__}: {e}")
    return failures


# ---------------------------------------------------------------------------
# Observations and drift
# ---------------------------------------------------------------------------

_VOLATILE = {"relevance", "distance"}


def _is_groups(v) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, dict) and {"value", "count"} <= x.keys() for x in v)


def _canon_groups(v: list) -> list:
    """corpus_stats groups in a stable order: Weaviate returns groups with equal counts in any order."""
    return sorted(v, key=lambda x: (-(x["count"] or 0), str(_num(x["value"]))))


def _strip_volatile(v):
    if isinstance(v, dict):
        return {k: _strip_volatile(x) for k, x in v.items() if k not in _VOLATILE}
    if isinstance(v, list):
        return [_strip_volatile(x) for x in (_canon_groups(v) if _is_groups(v) else v)]
    return _num(v)


def _item_id(x):
    if isinstance(x, dict):
        for k in ("talk_id", "reference", "value"):
            if k in x:
                return str(_num(x[k]))
    return None


def observe(r: Result) -> dict:
    """What a later run is compared with: an ordered id list (search hits, citing talks, groups), totals,
    lengths and a hash of the output without scores."""
    obs: dict = {"hash": hashlib.sha256(json.dumps(_strip_volatile(r.data), sort_keys=True).encode()
                                        if r.is_json else r.text.encode()).hexdigest()[:16]}
    d = r.data
    if isinstance(d, dict):
        for key in ("results", "groups", "citing_talks", "verses", "incoming", "outgoing"):
            if isinstance(d.get(key), list):
                items = _canon_groups(d[key]) if _is_groups(d[key]) else d[key]
                obs["ids"] = [_item_id(x) for x in items]
                obs["count"] = len(d[key])
                break
        for key in ("total", "citing_talks_count", "verse_count"):
            if isinstance(d.get(key), (int, float)):
                obs[key] = d[key]
    elif isinstance(d, list):
        obs["ids"] = [_item_id(x) for x in d]
        obs["count"] = len(d)
    elif not r.is_json:
        obs["length"] = len(r.text)
    return obs


def drift(prev: dict, cur: dict, tool: str = "") -> list[str]:
    """Totals, lengths and order changes, then "output changed". Search is ranked, so its order and output
    are not compared (measures report ranking at set level)."""
    out = []
    for key in ("total", "citing_talks_count", "verse_count", "count", "length"):
        if key in prev and key in cur and prev[key] != cur[key]:
            out.append(f"{key} {prev[key]} -> {cur[key]}")
    if tool == "search":
        return out
    p, c = prev.get("ids"), cur.get("ids")
    if p is not None and c is not None and p != c:
        moved = []
        for i, x in enumerate(c):
            if x in p and p.index(x) != i:
                moved.append(f"{x} rank {p.index(x) + 1}->{i + 1}")
            elif x not in p:
                moved.append(f"{x} new at {i + 1}")
        moved += [f"{x} gone (was {p.index(x) + 1})" for x in p if x not in c]
        out.append("order: " + ", ".join(moved[:6]) + (" …" if len(moved) > 6 else ""))
    if not out and prev.get("hash") != cur.get("hash"):
        out.append("output changed")
    return out


# ---------------------------------------------------------------------------
# Loading scenarios
# ---------------------------------------------------------------------------

def scenario_files(base: Path = SCENARIO_DIR) -> list[Path]:
    files = sorted((base / "generated").glob("*.toml"))
    files += [p for p in (base / "handwritten.toml", base / "from_experience.toml", base / "hymns.toml",
                          base / "teachings.toml") if p.exists()]
    return files


def load_scenarios(files: list[Path] | None = None) -> list[dict]:
    out, seen = [], set()
    for f in files if files is not None else scenario_files():
        with open(f, "rb") as fh:
            for s in tomllib.load(fh).get("scenario", []):
                for req in ("id", "tool", "expect" if "measure" in s else "checks"):
                    if req not in s:
                        raise ValueError(f"{f.name}: scenario {s.get('id', '?')!r} has no {req!r}")
                if "measure" in s and ("known_fail" in s or s.get("checks")):
                    raise ValueError(f"{f.name}: measure {s['id']!r} has known_fail or checks (a measure only "
                                     f"records a rank)")
                if s["id"] in seen:
                    raise ValueError(f"{f.name}: duplicate scenario id {s['id']!r}")
                seen.add(s["id"])
                s.setdefault("args", {})
                s["file"] = f.name
                out.append(s)
    return out


def is_holdout(scenario: dict) -> bool:
    return str(scenario.get("measure", "")).endswith(HOLDOUT_SUFFIX)


def select(scenarios: list[dict], only: str | None, holdout: bool = False) -> list[dict]:
    if not holdout:
        scenarios = [s for s in scenarios if not is_holdout(s)]
    if not only:
        return scenarios
    pats = [p.strip() for p in only.split(",") if p.strip()]
    return [s for s in scenarios if any(fnmatch.fnmatchcase(s["id"], p) or fnmatch.fnmatchcase(s["tool"], p)
                                        for p in pats)]


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------

def read_env_file(path: str | Path) -> dict:
    env = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip().removeprefix("export ").strip()] = v.strip().strip('"').strip("'")
    return env


def call_args(scenario: dict) -> dict:
    """A measure is always called with limit MEASURE_LIMIT, so its rank is out of the same depth everywhere."""
    if "measure" in scenario:
        return {**scenario["args"], "limit": MEASURE_LIMIT}
    return scenario["args"]


async def _call_all(client, scenarios: list[dict]) -> list[tuple[Result, float]]:
    out = []
    async with client as c:
        for s in scenarios:
            t0 = time.monotonic()
            try:
                res = await c.call_tool(s["tool"], call_args(s), raise_on_error=False)
                r = Result.from_text(_tool_text(res), bool(getattr(res, "is_error", False)))
            except Exception as e:  # noqa: BLE001 — a transport/tool exception is a result to check
                r = Result(f"TOOL ERROR: {type(e).__name__}: {e}", None, False, True)
            out.append((r, time.monotonic() - t0))
    return out


def call_prod(scenarios: list[dict], url: str) -> list[tuple[Result, float]]:
    from fastmcp import Client
    return asyncio.run(_call_all(Client(url, timeout=120), scenarios))


def call_replica(scenarios: list[dict], env_file: str | Path) -> list[tuple[Result, float]]:
    """server.py in this process, its env from `env_file` (set before `db`/`server` are imported: they read
    SCI_DB_DIR and the Weaviate/embedding settings at import time)."""
    env = read_env_file(env_file)
    missing = [k for k in ("WEAVIATE_HOST", "WEAVIATE_PORT", "EMBEDDING_URL", "SCI_DB_DIR") if not env.get(k)]
    if missing:
        raise SystemExit(f"{env_file}: missing {', '.join(missing)}")
    saved_env = dict(os.environ)
    def ours(m):
        return m == "db" or m.startswith("db.") or m == "server"
    saved_mods = {m: mod for m, mod in sys.modules.items() if ours(m)}
    for k in ("SCALEKIT_ENVIRONMENT_URL", "SCALEKIT_RESOURCE_ID", "MCP_BASE_URL"):
        os.environ.pop(k, None)     # in-process: never the hosted auth mode
    os.environ.update(env)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    for mod in saved_mods:
        del sys.modules[mod]        # re-read SCI_DB_DIR
    try:
        import server
        from fastmcp import Client
        return asyncio.run(_call_all(Client(server.mcp), scenarios))
    except (SystemExit, BaseExceptionGroup) as e:     # server startup exits when Weaviate is down or empty
        raise SystemExit(f"replica: server.py did not start with {env_file} "
                         f"(WEAVIATE {env['WEAVIATE_HOST']}:{env['WEAVIATE_PORT']}); see its log above ({e!r})")
    finally:                        # leave the process (e.g. a pytest session) as it was
        os.environ.clear()
        os.environ.update(saved_env)
        for m in [m for m in sys.modules if ours(m)]:
            del sys.modules[m]
        sys.modules.update(saved_mods)


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------

def known_fail(scenario: dict, target: str) -> str | None:
    """The scenario's known_fail reason on this target (known_fail_targets limits it to some targets)."""
    targets = scenario.get("known_fail_targets")
    return scenario.get("known_fail") if not targets or target in targets else None


def evaluate(scenarios: list[dict], results: list[tuple[Result, float]], target: str = "") -> list[dict]:
    rows = []
    for s, (r, secs) in zip(scenarios, results):
        if "measure" in s:
            rows.append({"id": s["id"], "tool": s["tool"], "status": "measure", "measure": s["measure"],
                         "rank": measure_rank(r, s["expect"]), "quote_matches": quote_matches(r),
                         "seconds": round(secs, 2), "output_head": r.text[:400]})
            continue
        failures = run_checks(s, r)
        known = known_fail(s, target)
        if not failures:
            status = "xpass" if known else "pass"
        else:
            status = "known_fail" if known else "fail"
        rows.append({"id": s["id"], "tool": s["tool"], "status": status, "failures": failures,
                     "known_fail": known, "seconds": round(secs, 2),
                     "observed": observe(r), "output_head": r.text[:400]})
    return rows


def previous_run(target: str, runs_dir: Path = RUNS_DIR) -> dict | None:
    runs = sorted(runs_dir.glob(f"{target}-*.json"))
    if not runs:
        return None
    try:
        return json.loads(runs[-1].read_text())
    except (OSError, ValueError):
        return None


def summarize(rows: list[dict]) -> dict:
    out: dict = {}
    for row in rows:
        out[row["status"]] = out.get(row["status"], 0) + 1
    return out


def measure_sets(rows: list[dict]) -> dict:
    """{set: {"n", "hit@1", "hit@5", "hit@10", "hit@20", "quote_match"}}: how many of the set's expected items ranked
    within each depth, and how many of its queries got any quote_match result."""
    out: dict = {}
    for row in rows:
        if row["status"] != "measure":
            continue
        agg = out.setdefault(row["measure"], {"n": 0, **{f"hit@{k}": 0 for k in MEASURE_HITS}, "quote_match": 0})
        agg["n"] += 1
        for k in MEASURE_HITS:
            agg[f"hit@{k}"] += row["rank"] is not None and row["rank"] <= k
        agg["quote_match"] += row["quote_matches"] > 0
    return dict(sorted(out.items()))


def measure_warnings(cur: dict, prev: dict | None) -> list[str]:
    """A WARNING line per set whose hit@20 dropped past the noise band since the previous run (same sample size)."""
    out = []
    for name, agg in cur.items():
        old = (prev or {}).get(name)
        if not old or old.get("n") != agg["n"]:
            continue
        before, after = old["hit@20"], agg["hit@20"]
        if before - after >= WARN_MIN_DROP and before - after >= WARN_REL_DROP * before:
            out.append(f"WARNING measure {name}: hit@20 dropped {before} -> {after} of {agg['n']} "
                       f"(hit@5 {old['hit@5']} -> {agg['hit@5']}, hit@10 {old['hit@10']} -> {agg['hit@10']})")
    return out


def _measure_line(name: str, agg: dict, old: dict | None) -> str:
    parts = []
    for key in (*(f"hit@{k}" for k in MEASURE_HITS), "quote_match"):
        v = agg[key]
        delta = ""
        if old and old.get("n") == agg["n"] and key in old:     # an older run did not record all of them
            dv = v - old[key]
            delta = f" ({dv:+d})" if dv else " (=)"
        parts.append(f"{key} {v}{delta}")
    note = "" if not old or old.get("n") == agg["n"] else f"  (n was {old.get('n')})"
    return f"  {name:30} n={agg['n']:<3} " + "  ".join(parts) + note


def report(rows: list[dict], prev: dict | None, out=sys.stdout) -> list[str]:
    measures = measure_sets(rows)
    prev_measures = (prev or {}).get("measures") or {}
    for w in measure_warnings(measures, prev_measures):
        print(w, file=out)
    contracts = [r for r in rows if r["status"] != "measure"]
    w = max((len(r["id"]) for r in contracts), default=10)
    for r in contracts:
        mark = {"pass": "ok", "fail": "FAIL", "known_fail": "known", "xpass": "XPASS"}[r["status"]]
        note = ""
        if r["status"] == "fail":
            note = r["failures"][0]
        elif r["status"] == "known_fail":
            note = r["known_fail"]
        elif r["status"] == "xpass":
            note = f"known_fail no longer fails ({r['known_fail']}); remove known_fail?"
        print(f"{mark:6} {r['id']:{w}}  {r['seconds']:6.2f}s  {note}"[:220], file=out)
        for extra in r["failures"][1:] if r["status"] == "fail" else []:
            print(f"{'':6} {'':{w}}           {extra}"[:220], file=out)
    drifts = []
    if prev:
        before = {r["id"]: r for r in prev.get("rows", [])}
        for r in contracts:
            p = before.get(r["id"])
            if p is None or p.get("status") == "measure":
                continue
            for d in drift(p.get("observed", {}), r["observed"], r["tool"]):
                drifts.append(f"{r['id']}: {d}")
            if p.get("status") != r["status"]:
                drifts.append(f"{r['id']}: status {p.get('status')} -> {r['status']}")
    print(f"\nDRIFT vs previous run ({prev.get('started') if prev else 'none'}): "
          f"{len(drifts) if prev else 'n/a'}", file=out)
    for d in drifts:
        print(f"  {d}"[:220], file=out)
    if measures:
        print("\nMEASURES (informational; change vs previous run in brackets)\n"
              "  quote_match: queries with at least one result marked as holding the query's words; on a question that "
              "can be right or wrong", file=out)
        for name, agg in measures.items():
            print(_measure_line(name, agg, prev_measures.get(name)), file=out)
    s = summarize(rows)
    print("\n" + "  ".join(f"{k}={s.get(k, 0)}" for k in ("pass", "known_fail", "fail", "xpass", "measure")),
          file=out)
    return drifts


def exit_code(doc: dict) -> int:
    """1 when a contract failed; measures never fail the run."""
    return 1 if doc["summary"].get("fail") else 0


def run(target: str, env_file: str | Path | None = None, only: str | None = None, url: str | None = None,
        scenarios: list[dict] | None = None, save: bool = True, json_out: str | Path | None = None,
        out=sys.stdout, holdout: bool = False) -> dict:
    scenarios = select(scenarios if scenarios is not None else load_scenarios(), only, holdout)
    if not scenarios:
        raise SystemExit(f"no scenarios match {only!r}")
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if target == "prod":
        results = call_prod(scenarios, url or os.environ.get("SCI_SCENARIOS_URL", DEFAULT_PROD_URL))
    elif target == "replica":
        env_file = env_file or os.environ.get("SCI_REPLICA_ENV")
        if not env_file:
            raise SystemExit("replica: pass --env-file or set SCI_REPLICA_ENV (the replica's env file)")
        results = call_replica(scenarios, env_file)
    else:
        raise SystemExit(f"unknown target {target!r} (prod or replica)")
    rows = evaluate(scenarios, results, target)
    prev = previous_run(target)
    drifts = report(rows, prev, out)
    doc = {"target": target, "started": started, "only": only, "holdout": holdout, "summary": summarize(rows),
           "measures": measure_sets(rows), "drift": drifts, "rows": rows}
    if save and not only:      # a filtered run is not a baseline for the next full one
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        (RUNS_DIR / f"{target}-{started.replace(':', '')}.json").write_text(json.dumps(doc, indent=1))
    if json_out:
        Path(json_out).write_text(json.dumps(doc, indent=1))
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", required=True, choices=("prod", "replica"))
    ap.add_argument("--env-file", default=None, help="replica only: its env file (default $SCI_REPLICA_ENV)")
    ap.add_argument("--url", default=None, help=f"prod MCP URL (default {DEFAULT_PROD_URL})")
    ap.add_argument("--only", default=None, help="comma-separated globs over scenario ids and tool names")
    ap.add_argument("--json", dest="json_out", default=None, help="also write the run to this file")
    ap.add_argument("--no-save", action="store_true", help="don't record the run in scenarios/.runs/")
    ap.add_argument("--holdout", action="store_true",
                    help="also run the holdout measure sets (read only when deciding on a search change)")
    a = ap.parse_args(argv)
    doc = run(a.target, a.env_file, a.only, a.url, save=not a.no_save, json_out=a.json_out, holdout=a.holdout)
    return exit_code(doc)


if __name__ == "__main__":
    sys.exit(main())
