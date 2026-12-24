"""The simple no-AI reader: keywords and regular expressions. One shipment per email, mostly English."""
from __future__ import annotations
import datetime as dt
import re
from .checks import empty_shipment
from .schema import ALIASES, full_text

CITY = "|".join(sorted((re.escape(a) for a in ALIASES if len(a) > 2), key=len, reverse=True))
NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
PKG = [("container_20ft", r"20\s*-?\s*(?:ft|foot|footer)\b(?:\s+container)?"), ("container_40ft", r"40\s*-?\s*(?:ft|foot|footer)\b(?:\s+container)?"),
       ("pallet", r"pallets?"), ("carton", r"cartons?|box(?:es)?"), ("crate", r"crates?"), ("drum", r"drums?"), ("sack", r"sacks?|bags?")]
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def _date(text, received):
    base = dt.date.fromisoformat(received)
    mon = r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
    for pat, order in ((mon + r"\.?\s+(\d{1,2})\b", "md"), (r"\b(\d{1,2})\s+" + mon, "dm")):
        m = re.search(pat, text, re.I)
        if m:
            a, b = m.group(1), m.group(2)
            month, d = (a, b) if order == "md" else (b, a)
            try:
                out = dt.date(base.year, MONTHS.index(month[:3].lower()) + 1, int(d))
            except ValueError:
                continue
            return (out if out >= base else out.replace(year=base.year + 1)).isoformat(), m.group(0)
    m = re.search(r"\btomorrow\b", text, re.I)
    if m:
        return (base + dt.timedelta(days=1)).isoformat(), m.group(0)
    m = re.search(r"\b(?:this |on )?(" + "|".join(DAYS) + r")\b", text, re.I)
    if m:
        gap = (DAYS.index(m.group(1).lower()) - base.weekday() - 1) % 7 + 1
        return (base + dt.timedelta(days=gap)).isoformat(), m.group(0)
    return None, None


def read(email):
    text = full_text(email)
    s = empty_shipment()
    f, ev = s["fields"], s["evidence"]

    def put(k, value, quote):
        f[k], ev[k] = value, [quote]

    m = re.search(rf"\b({CITY})\s+to\s+({CITY})\b", text, re.I)
    if m:
        put("origin", m.group(1), m.group(0)); put("destination", m.group(2), m.group(0))
    else:
        o = re.search(rf"\bfrom\s+(?:our\s+)?({CITY})\b", text, re.I)
        d = re.search(rf"\bto\s+({CITY})\b", text, re.I)
        if o: put("origin", o.group(1), o.group(0))
        if d: put("destination", d.group(1), d.group(0))
    for name, pat in PKG:
        m = re.search(rf"\b(?:({'|'.join(NUM)}|\d[\d,]*)\s+)?(?:{pat})\b", text, re.I)
        if m:
            put("package_type", name, m.group(0))
            if m.group(1):
                n = NUM.get(m.group(1).lower()) or int(m.group(1).replace(",", ""))
                put("quantity", {"min": n, "max": n}, m.group(0))
            elif name.startswith("container"):
                put("quantity", {"min": 1, "max": 1}, m.group(0))
            break
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(kgs?|kilos?|lbs?|pounds?|tons?|tonnes?)\b(\s*(?:each|per\s+\w+|/\s*\w+))?", text, re.I)
    if m:
        u = m.group(2).lower()
        unit = "kg" if u[0] == "k" else "lb" if u[0] in "lp" else "tonne"
        put("weight", {"value": float(m.group(1).replace(",", "")), "unit": unit, "basis": "each" if m.group(3) else "total"}, m.group(0))
    iso, quote = _date(text, email["received"])
    if iso:
        put("ready_date", iso, quote)
    m = re.search(r"\b(?:by |via )?(sea|ocean|air)(?:\s*freight)?\b", text, re.I)
    if m:
        put("mode", "air" if m.group(1).lower() == "air" else "sea", m.group(0))
    found = [(flag, m) for flag, pat in (("fragile", r"\b(?:fragile|breakable)\b"), ("hazardous", r"(?<!non-)\b(?:hazardous|flammable)\b"),
                                         ("refrigerated", r"\b(?:frozen|refrigerated|chilled)\b")) if (m := re.search(pat, text, re.I))]
    if found:
        f["handling"] = [x for x, _ in found]
        ev["handling"] = [m.group(0) for _, m in found]
    asks = re.search(r"\b(quote|quotation|rates?|price|how much|magkano|need|ship(?:ping)?)\b", text, re.I)
    wanted = bool(asks and (f["destination"] or f["quantity"])) or sum(1 for k in ("origin", "destination", "quantity", "weight") if f[k]) >= 3
    return {"is_quote_request": wanted, "has_embedded_instructions": False, "reply_intro": "", "shipments": [s] if wanted else []}
