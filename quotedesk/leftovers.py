"""Finds shipping details in an email that the reading did not use.

This does not decide what is right. It catches silent mistakes, whichever reader made them: a second
destination, a different quantity, a "maybe 4". A person must look at them before approving.
"""
from __future__ import annotations
import re
from .schema import ALIASES, HANDLING, full_text, is_empty

_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "isang": 1, "dalawang": 2, "tatlong": 3, "tatlo": 3, "apat": 4, "limang": 5, "anim": 6, "pitong": 7, "walong": 8,
        "siyam": 9, "sampung": 10}
_N = r"\d[\d,]*(?:\.\d+)?|" + "|".join(_NUM)
_PACK = r"pallets?|cartons?|box(?:es)?|crates?|drums?|sacks?|containers?|kahon|sako"
_MONTH = r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
_CITY = "|".join(sorted((re.escape(a) for a in ALIASES if len(a) > 2), key=len, reverse=True))
_R = lambda p: re.compile(p, re.I)
_COUNT = _R(rf"\b({_N})\s+(?:na\s+|separate\s+|styro\s+)?(?:{_PACK})\b")
_WEIGHT = _R(r"\b(\d[\d,]*(?:\.\d+)?)\s*(?:kgs?|kilos?|lbs?|pounds?|tons?|tonnes?|tonelada|grams?|g)\b")
_RANGE = _R(rf"\b(?:maybe|or|o|could be|siguro|baka)\s+({_N})\b")
_DATE = _R(rf"\b(?:(?:{_MONTH})\.?\s+\d{{1,2}}|\d{{1,2}}\s+(?:{_MONTH})|tomorrow|bukas|(?:mon|tues|wednes|thurs|fri|satur|sun)day|lunes|martes|miyerkules|huwebes|biyernes|sabado|linggo)\b")
_MODE = [("sea", _R(r"\b(?:sea|ocean|barko)\b")), ("air", _R(r"\b(?:air|airfreight|eroplano)\b"))]
_HANDLE = [("fragile", _R(r"\b(?:fragile|breakable|delicate|babasagin|mabasag|crack easily)\b")),
           ("refrigerated", _R(r"\b(?:frozen|refrigerat\w*|chilled|kept cool|malamig)\b|-\d+\s*C\b")),
           ("hazardous", _R(r"(?<!non-)\b(?:flammable|hazardous|corrosive|explosive)\b"))]
_EACH = _R(r"\b(?:each|every\s+\w+|per\s+\w+|bawat\s+\w+|kada\s+\w+|tig-?\s*\d+)\b")


def _value(s):
    s = s.lower().replace(",", "")
    return float(_NUM.get(s, 0) or s)


def find(reading, email):
    text, ships = full_text(email), reading["shipments"]
    spans = []
    for s in ships:
        for quotes in [*s["evidence"].values(), *s["conflicts"].values()]:
            for q in quotes:
                spans += [(m.start(), m.end()) for m in re.finditer(re.escape(q), text)] if q else []
    quoted = lambda m: any(a < m.end() and m.start() < b for a, b in spans)
    used = lambda k: [s["fields"][k] for s in ships if not is_empty(k, s["fields"][k])]
    settled = lambda k: any(k in s["conflicts"] for s in ships)
    cities = {*used("origin"), *used("destination")}
    counts = {n for q in used("quantity") for n in (q["min"], q["max"])}
    weights = {w["value"] for w in used("weight")}
    dates = " ".join(q.lower() for s in ships for q in s["evidence"].get("ready_date", []))
    flags = {h for v in used("handling") for h in v}
    out, seen = [], set()

    def add(m, why):
        key = (m.group(0).lower(), why)
        if key not in seen:
            seen.add(key)
            out.append({"words": m.group(0), "why": why, "at": m.start()})

    for m in re.finditer(rf"\b(?:{_CITY})\b", text, re.I):
        if not quoted(m) and ALIASES[re.sub(r"\s+", " ", m.group(0).lower())] not in cities:
            add(m, "another city")
    for m in _COUNT.finditer(text):
        if not quoted(m) and _value(m.group(1)) not in counts:
            add(m, "another quantity")
    for m in _WEIGHT.finditer(text):
        if not quoted(m) and _value(m.group(1)) not in weights:
            add(m, "another weight")
    if counts or settled("quantity"):
        for m in _RANGE.finditer(text):
            if not quoted(m) and _value(m.group(1)) not in counts:
                add(m, "the quantity may not be final")
    for m in _DATE.finditer(text):
        if not quoted(m) and m.group(0).lower() not in dates and used("ready_date"):
            add(m, "another date")
    if not settled("mode"):
        for mode, pat in _MODE:
            for m in pat.finditer(text):
                if ships and not quoted(m) and mode not in used("mode"):
                    add(m, f"mentions {mode}")
    if not settled("handling"):
        for flag, pat in _HANDLE:
            for m in pat.finditer(text):
                if ships and flag not in flags and not quoted(m):
                    add(m, f"may be {flag}")
    for s in ships:
        w, q = s["fields"]["weight"], s["fields"]["quantity"]
        if w and w["basis"] == "total" and q and q["max"] > 1 and "weight" not in s.get("corrected", []):
            for quote in s["evidence"].get("weight", []):
                i = text.find(quote)
                a = max(text.rfind(c, 0, i) for c in ".\n") + 1
                ends = [e for e in (text.find(c, i + len(quote)) for c in ".,\n") if e >= 0]
                m = _EACH.search(text[a:min(ends, default=len(text))])
                if m:
                    add(_At(m, a), "the weight may be per piece")
    if not reading["is_quote_request"]:  # one stray city in an invoice is normal, several kinds of detail are not
        kinds = {o["why"] for o in out}
        return sorted(out, key=lambda o: o["at"]) if len(kinds) >= 2 else []
    return sorted(out, key=lambda o: o["at"])


class _At:
    """A match found in a slice, with its position in the full text."""

    def __init__(self, m, offset):
        self._m, self._o = m, offset

    def group(self, n=0):
        return self._m.group(n)

    def start(self):
        return self._m.start() + self._o


assert {f for f, _ in _HANDLE} == set(HANDLING)
