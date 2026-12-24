"""Builds the reply. The reader may supply a greeting and question wording. Facts and prices are written by code."""
from __future__ import annotations
import datetime as dt
import re
from .checks import assess
from .schema import full_text, weight_kg

PKG = {"pallet": "pallet", "carton": "carton", "crate": "crate", "drum": "drum", "sack": "sack",
       "container_20ft": "20ft container", "container_40ft": "40ft container"}
ASK = {"origin": "Which city should we pick up from?", "destination": "Which city should we deliver to?",
       "quantity": "How many pieces are you sending?", "package_type": "How is the cargo packed (pallets, cartons, crates)?",
       "weight": "What is the weight, and is that per piece or in total?",
       "ready_date": "On what date will the cargo be ready for pickup?", "mode": "Would you like sea or air freight?",
       "handling": "Does the cargo need special handling, such as fragile or refrigerated?"}
MONEY = re.compile(r"(?:PHP|Php|php|₱|P(?=\d)|USD|US\$|\$)\s*([\d,]+(?:\.\d+)?)|([\d,]+(?:\.\d+)?)\s*(?:pesos?|piso|php|usd|dollars?)\b", re.I)


# Greetings and questions from the AI are used only if they promise nothing. Otherwise the standard wording is used.
PROMISE = re.compile(r"%|https?:|www\.|@|\b(?:free|libre|discount\w*|rebate|refund\w*|waive\w*|approved?|guarantee\w*|promis\w*|"
                     r"confirmed|percent|price|rate|cost|fee|charge\w*|credit\w*|insur\w*|liab\w*|deliver(?:ed)? by|arrives?)\b", re.I)


def harmless(text, email_text=""):
    """No amounts, no promises, and no number that the customer did not write."""
    return not amounts(text) and not PROMISE.search(text) and set(re.findall(r"\d+", text)) <= set(re.findall(r"\d+", email_text))


def amounts(text):
    out = set()
    for a, b in MONEY.findall(text):
        raw = (a or b).replace(",", "").strip(".")
        if raw:
            out.add(f"{float(raw):.2f}")
    return out


def day(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d:%a} {d.day} {d:%b %Y}"


def show(field, f):
    v = f[field]
    if v is None or v == []:
        return ""
    if field == "quantity":
        return str(v["min"]) if v["min"] == v["max"] else f"{v['min']} to {v['max']}"
    if field == "package_type":
        return PKG[v].capitalize() if not v.startswith("container") else PKG[v]
    if field == "weight":
        unit = {"tonne": "tonnes"}.get(v["unit"], v["unit"])
        base = f"{v['value']:,g} {unit} {'each' if v['basis'] == 'each' else 'in total'}"
        basis, kg = weight_kg(v, f["quantity"])
        same = v["unit"] == "kg" and basis == v["basis"]
        return base if same else f"{base} ({kg:,g} kg {'in total' if basis == 'total' else 'each'})"
    if field == "ready_date":
        return day(v)
    if field == "handling":
        return ", ".join(v).capitalize()
    return v.capitalize() if field == "mode" else v


def title(s, n, many):
    f = s["fields"]
    route = f"{f['origin'] or 'pickup city to confirm'} to {f['destination'] or 'destination to confirm'}"
    return f"Shipment {n}: {route}" if many else route[0].upper() + route[1:]


def build(reading, email):
    """Return the reply text for the current state of a reading."""
    name = re.sub(r"<.*?>", "", email["from"]).strip() or "there"
    intro = (reading.get("reply_intro") or "").strip()
    if not intro or not harmless(intro) or len(intro) > 400:
        intro = f"Hello {name},\n\nThank you for your request."
    parts, many = [intro], len(reading["shipments"]) > 1
    for n, s in enumerate(reading["shipments"], 1):
        a, f = assess(s), s["fields"]
        lines = [title(s, n, many)]
        facts = []
        if f["quantity"] and f["package_type"]:
            q = show("quantity", f)
            facts.append(f"{q} {PKG[f['package_type']]}{'' if q == '1' else 's'}")
        elif f["quantity"]:
            facts.append(show("quantity", f) + " pieces")
        for k in ("weight", "ready_date", "mode", "handling"):
            t = show(k, f)
            if t:
                facts.append({"ready_date": "ready " + t, "mode": "by " + t.lower()}.get(k, t if k != "handling" else t.lower()))
        if facts:
            lines.append("We noted: " + ", ".join(facts) + ".")
        if a["questions"]:
            lines.append("Before we can quote, please confirm:")
            wording = s.get("question_text", {})
            for k, why in a["questions"].items():
                custom = (wording.get(k) or "").strip()
                if custom and harmless(custom, full_text(email)) and len(custom) <= 200:
                    lines.append(f"- {custom}")
                elif why == "range":
                    lines.append(f"- Is the final quantity {f['quantity']['min']} or {f['quantity']['max']}?"
                                 if f["quantity"]["max"] - f["quantity"]["min"] == 1 else "- What is the final quantity?")
                elif why == "conflict":
                    said = " and ".join(f'"{q}"' for q in s["conflicts"][k])
                    lines.append(f"- Your email mentions {said}. {ASK[k]}" if said else f"- {ASK[k]}")
                else:
                    lines.append(f"- {ASK[k]}")
        elif a["price"]["status"] == "priced":
            p = a["price"]
            how = f"by {p['mode_used']}" + (", our default when no mode is given" if p["mode_assumed"] else "")
            lines.append(f"Price: PHP {float(p['total']):,.2f} {how}. Valid for {p['valid_days']} days.")
        else:
            lines.append("One of our team will price this shipment and write to you separately.")
        parts.append("\n".join(lines))
    parts.append("Kind regards,\nBalintang Freight quoting desk")
    return "\n\n".join(parts)


def allowed_amounts(reading):
    out = set()
    for s in reading["shipments"]:
        p = assess(s)["price"]
        if p["status"] == "priced":
            out.add(f"{float(p['total']):.2f}")
    return out


def price_problem(text, reading):
    """An edited reply may only contain amounts the rate table produced."""
    bad = sorted(amounts(text) - allowed_amounts(reading))
    return f"This reply contains an amount that is not from the rate table: {', '.join(bad)}." if bad else None
