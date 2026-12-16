"""Read the React Server Components flight stream a study page answers with (utils.church_api.get_page_data).

The stream is rows `<hex id>:<payload>\\n`. A text row is `<hex id>:T<hex byte length>,<text>`: the length counts
UTF-8 bytes and no newline follows the text. Other payloads are JSON (or React markers such as `I[…]`, `HL[…]`,
which are not read). In JSON, a string `$<hex id>` refers to another row, `$undefined` is no value and `$$…` is a
string that begins with `$`.

    page(text)        the page object: meta, body (the body HTML, resolved from its text row), previousUri, nextUri
                      (None at the end of a book), tableOfContentsUri, uri, associatedContent.footnotes, ...
    collection(text)  the entries of a collection page's sections: [{title, uri, position, ...}]
    rows(text)        {row id: ("T", text) | ("J", payload)}; locate() and references() find a row object and the rows
                      it refers to, stream() writes rows back (scripts/record_teachings_fixtures.py keeps only those)

Both raise RscError naming what is missing, so a malformed response is never taken for a page.
"""
import json
import re
from typing import Any, Dict, List

ROW_ID = re.compile(rb"([0-9a-f]*):")
REF = re.compile(r"\$([0-9a-f]+)")
PAGE_KEYS = ("meta", "body", "uri", "associatedContent")
MAX_DEPTH = 50


class RscError(ValueError):
    pass


def rows(text) -> Dict[str, tuple]:
    """{row id: ("T", text) | ("J", payload)} of a flight stream (str or UTF-8 bytes). Rows without an id are left
    out."""
    raw = text.encode("utf-8") if isinstance(text, str) else text
    out, i = {}, 0
    while i < len(raw):
        m = ROW_ID.match(raw, i)
        if not m:
            raise RscError(f"no row id at byte {i}: {raw[i:i + 40]!r}")
        rid, j = m.group(1).decode(), m.end()
        if raw[j:j + 1] == b"T":
            comma = raw.find(b",", j)
            if comma < 0:
                raise RscError(f"text row {rid}: no byte length")
            try:
                n = int(raw[j + 1:comma], 16)
            except ValueError:
                raise RscError(f"text row {rid}: no byte length")
            end = comma + 1 + n
            if end > len(raw):
                raise RscError(f"text row {rid}: {n} bytes announced, the stream ends first")
            try:
                out[rid] = ("T", raw[comma + 1:end].decode("utf-8"))
            except UnicodeDecodeError:
                raise RscError(f"text row {rid}: its {n} bytes are not UTF-8 text")
            i = end
        else:
            nl = raw.find(b"\n", j)
            nl = len(raw) if nl < 0 else nl
            if rid:
                out[rid] = ("J", raw[j:nl].decode("utf-8"))
            i = nl + 1
    return out


def stream(table: dict) -> str:
    """The flight stream of `table` ({row id: (kind, payload)}, as rows() gives it), rows in its order."""
    return "".join(f"{rid}:T{len(payload.encode('utf-8')):x},{payload}" if kind == "T" else f"{rid}:{payload}\n"
                   for rid, (kind, payload) in table.items())


def _json_rows(table: dict):
    for rid, (kind, payload) in table.items():
        if kind == "J" and payload[:1] in "[{":
            try:
                yield rid, json.loads(payload)
            except ValueError:
                continue


def _find(value, keys):
    """The first dict (depth first) holding every key of `keys`, else None."""
    if isinstance(value, dict):
        if all(k in value for k in keys):
            return value
        value = list(value.values())
    if isinstance(value, list):
        for v in value:
            found = _find(v, keys)
            if found is not None:
                return found
    return None


def locate(table: dict, keys) -> tuple:
    """(row id, object) of the first JSON row object holding every key of `keys`, unresolved; (None, None) if none."""
    for rid, data in _json_rows(table):
        found = _find(data, keys)
        if found is not None:
            return rid, found
    return None, None


def references(value, table: dict, seen: set = None) -> set:
    """The ids of every row `value` refers to, directly or through the rows it refers to."""
    seen = set() if seen is None else seen
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for v in value:
            references(v, table, seen)
    elif isinstance(value, str) and (m := REF.fullmatch(value)) and m.group(1) in table and m.group(1) not in seen:
        seen.add(m.group(1))
        kind, payload = table[m.group(1)]
        if kind == "J":
            try:
                references(json.loads(payload), table, seen)
            except ValueError:
                pass
    return seen


def resolve(value, table: dict, depth: int = 0):
    """`value` with every `$<id>` row reference replaced by its row (text rows as str), `$undefined` as None and
    `$$…` unescaped. Other `$` strings (React element markers, path references) are kept as they are."""
    if depth > MAX_DEPTH:
        raise RscError("row references nest too deep")
    if isinstance(value, dict):
        return {k: resolve(v, table, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, table, depth + 1) for v in value]
    if isinstance(value, str) and value.startswith("$"):
        if value == "$undefined":
            return None
        if value.startswith("$$"):
            return value[1:]
        m = REF.fullmatch(value)
        if m and m.group(1) in table:
            kind, payload = table[m.group(1)]
            if kind == "T":
                return payload
            try:
                return resolve(json.loads(payload), table, depth + 1)
            except ValueError:
                raise RscError(f"row {m.group(1)} is not JSON")
    return value


def page(text) -> Dict[str, Any]:
    table = rows(text)
    _, found = locate(table, PAGE_KEYS)
    if found is None:
        raise RscError(f"no page object (a row holding {', '.join(PAGE_KEYS)})")
    obj = resolve(found, table)
    if not isinstance(obj["body"], str) or REF.fullmatch(obj["body"]):
        raise RscError(f"body {found['body']!r} does not resolve to a text row")
    if not isinstance(obj["uri"], str) or not obj["uri"].startswith("/"):
        raise RscError(f"uri is {obj['uri']!r}")
    if not isinstance(obj["meta"], dict):
        raise RscError("meta is not an object")
    for key in ("previousUri", "nextUri", "tableOfContentsUri"):
        if obj.get(key) is not None and not isinstance(obj[key], str):
            raise RscError(f"{key} is {obj[key]!r}")
    notes = (obj["associatedContent"] or {}).get("footnotes") if isinstance(obj["associatedContent"], dict) else None
    if not isinstance(notes, dict):
        raise RscError("associatedContent.footnotes is not an object")
    for key, note in notes.items():
        if not isinstance(note, dict) or not isinstance(note.get("text"), str) or not isinstance(note.get("pid"), str):
            raise RscError(f"footnote {key} has no text or pid")
    return obj


def collection(text) -> List[Dict[str, Any]]:
    table = rows(text)
    _, found = locate(table, ("sections",))
    if found is None or not isinstance(found["sections"], list):
        raise RscError("no collection object (a row holding sections)")
    sections = resolve(found["sections"], table)
    entries = [e for s in sections if isinstance(s, dict) for e in (s.get("entries") or [])]
    if not entries:
        raise RscError("the collection's sections hold no entries")
    for i, e in enumerate(entries):
        if not isinstance(e, dict) or not isinstance(e.get("uri"), str):
            raise RscError(f"collection entry {i} has no uri")
    return entries
