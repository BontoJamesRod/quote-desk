"""Checks run in code on every reading, whichever reader produced it."""
from __future__ import annotations
import copy
import datetime as dt
import re
from .schema import (FIELDS, HANDLING, MODES, PACKAGES, UNITS, full_text, is_empty, norm_place)
from .rates import price

REQUIRED = ["origin", "destination", "quantity", "package_type", "weight", "ready_date"]


def empty_shipment():
    f = {k: None for k in FIELDS}
    f["handling"] = []
    return {"fields": f, "evidence": {}, "conflicts": {}}


def clean_fields(fields):
    """Force values into the allowed shapes. Anything else becomes empty instead of being trusted."""
    f = {k: fields.get(k) for k in FIELDS}
    out = {"origin": norm_place(f["origin"]), "destination": norm_place(f["destination"])}
    q = f["quantity"]
    ok = isinstance(q, dict) and all(type(q.get(k)) is int and 0 < q[k] < 100000 for k in ("min", "max"))
    out["quantity"] = {"min": min(q["min"], q["max"]), "max": max(q["min"], q["max"])} if ok else None
    out["package_type"] = f["package_type"] if f["package_type"] in PACKAGES else None
    w = f["weight"]
    ok = (isinstance(w, dict) and type(w.get("value")) in (int, float) and 0 < w["value"] < 1e8
          and w.get("unit") in UNITS and w.get("basis") in ("each", "total"))
    out["weight"] = {k: w[k] for k in ("value", "unit", "basis")} if ok else None
    try:
        out["ready_date"] = dt.date.fromisoformat(f["ready_date"]).isoformat() if f["ready_date"] else None
    except (ValueError, TypeError):
        out["ready_date"] = None
    out["mode"] = f["mode"] if f["mode"] in MODES else None
    out["handling"] = sorted({h for h in (f["handling"] or []) if h in HANDLING})
    return out


def before_email(ready, email):
    """A pickup date earlier than the email itself is a misreading or a typing slip."""
    return bool(ready) and ready < email["received"]


TWO_WAY = re.compile(r"(?<![\d/-])(\d{1,2})[/-](\d{1,2})(?:[/-]\d{2,4})?(?![\d/-])")


def date_doubt(shipment, email):
    """Why a ready date needs a person, or None. 11/12 is 12 November to some customers and 11 December to others."""
    if before_email(shipment["fields"]["ready_date"], email):
        return "This date is before the email arrived. Correct it."
    for q in shipment["evidence"].get("ready_date", []):
        for a, b in TWO_WAY.findall(q):
            if a != b and 1 <= int(a) <= 12 and 1 <= int(b) <= 12:
                return f"{a}/{b} could mean two different days. Correct it, or save it again if you are sure."
    return None


def verify(reading, email):
    """Clean values and keep only quotes that are really in the email. A value with no real quote is marked unsupported."""
    text = full_text(email)
    r = copy.deepcopy(reading)
    r["dropped_quotes"] = []
    for i, s in enumerate(r["shipments"]):
        s["fields"] = clean_fields(s["fields"])
        for group in ("evidence", "conflicts"):
            kept = {}
            for k, quotes in s.get(group, {}).items():
                good = [q for q in quotes if q and q.strip() and q in text]
                r["dropped_quotes"] += [{"shipment": i, "field": k, "quote": q} for q in quotes if q not in good]
                if good or group == "conflicts":
                    kept[k] = good
            s[group] = kept
        for k in s["conflicts"]:
            s["fields"][k] = [] if k == "handling" else None
            s["evidence"].pop(k, None)
        s["unsupported"] = [k for k in FIELDS if not is_empty(k, s["fields"][k]) and not s["evidence"].get(k)]
        if s["fields"]["ready_date"] and date_doubt(s, email) and "ready_date" not in s["unsupported"]:
            s["unsupported"].append("ready_date")
    return r


def open_questions(s):
    """Fields a person or the customer still has to settle, with the reason."""
    f, out = s["fields"], {}
    for k in REQUIRED:
        if k in s["conflicts"]:
            continue
        if k == "weight" and (f["package_type"] or "").startswith("container"):
            continue
        if f[k] is None:
            out[k] = "missing"
    if f["quantity"] and f["quantity"]["min"] != f["quantity"]["max"]:
        out["quantity"] = "range"
    for k in s["conflicts"]:
        out[k] = "conflict"
    return out


def assess(s):
    q = open_questions(s)
    if q:
        return {"questions": q, "price": {"status": "waiting", "reason": "Waiting for details from the customer."}}
    if s.get("unsupported"):
        return {"questions": q, "price": {"status": "waiting", "reason": "Some details have no source words. Check them first."}}
    return {"questions": q, "price": price(s["fields"])}
