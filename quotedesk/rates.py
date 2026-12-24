"""Invented rate table and price calculation. This is the only place in the project where a price is made."""
from __future__ import annotations
from decimal import Decimal, ROUND_HALF_UP
from .schema import weight_kg

RATE_TABLE_VERSION = "INVENTED-2026-11"
VALID_DAYS = 7
MINIMUM = {"sea": Decimal("1500"), "air": Decimal("2500")}
SURCHARGE = {"fragile": Decimal("0.10"), "refrigerated": Decimal("0.35")}

# PHP per kg by sea, PHP per kg by air, PHP per 20ft container, PHP per 40ft container. Same price both ways.
_LANES = {
    ("Manila", "Cebu"): (9, 62, 38000, 64000), ("Manila", "Davao"): (14, 78, 56000, 92000),
    ("Manila", "Cagayan de Oro"): (13, 74, 52000, 87000), ("Manila", "Iloilo"): (10, 64, 41000, 69000),
    ("Manila", "Bacolod"): (10, 65, 42000, 70000), ("Manila", "General Santos"): (15, 82, 59000, 97000),
    ("Manila", "Zamboanga"): (16, 84, 61000, 99000), ("Manila", "Singapore"): (24, 145, 78000, 124000),
    ("Manila", "Hong Kong"): (22, 138, 72000, 116000), ("Cebu", "Davao"): (11, 66, 46000, 77000),
    ("Cebu", "Iloilo"): (7, 55, 30000, 51000), ("Cebu", "Bacolod"): (7, 54, 29000, 49000),
    ("Cebu", "Zamboanga"): (12, 70, 48000, 80000), ("Cebu", "Singapore"): (26, 152, 82000, 131000),
    ("Cebu", "Hong Kong"): (25, 148, 80000, 128000), ("Davao", "Singapore"): (28, 160, 88000, 140000),
}


def lane(origin, destination):
    return _LANES.get((origin, destination)) or _LANES.get((destination, origin))


def _money(x):
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def price(fields):
    """Price one complete shipment. Returns {"status": "priced" | "manual", ...}. Call only when nothing is missing."""
    handling = fields.get("handling") or []
    if "hazardous" in handling:
        return {"status": "manual", "reason": "Hazardous cargo is always priced by a person."}
    row = lane(fields["origin"], fields["destination"])
    if not row:
        return {"status": "manual", "reason": f"No rate on file for {fields['origin']} to {fields['destination']}."}
    mode = fields.get("mode") or "sea"
    qty = fields["quantity"]["min"]
    lines = []
    if fields["package_type"].startswith("container"):
        if mode == "air":
            return {"status": "manual", "reason": "A sea container cannot go by air."}
        size = "20ft" if fields["package_type"].endswith("20ft") else "40ft"
        unit = Decimal(row[2] if size == "20ft" else row[3])
        base = unit * qty
        lines.append([f"{qty} x {size} container at PHP {unit:,.2f}", str(_money(base))])
    else:
        kg = Decimal(str(weight_kg(fields["weight"], fields["quantity"])[1]))
        rate = Decimal(row[1] if mode == "air" else row[0])
        base = kg * rate
        lines.append([f"{float(kg):,.10g} kg by {mode} at PHP {rate:,.2f} per kg", str(_money(base))])
        if base < MINIMUM[mode]:
            base = MINIMUM[mode]
            lines.append([f"Minimum charge by {mode} applies", str(_money(base))])
    total = base
    for flag in ("fragile", "refrigerated"):
        if flag in handling:
            extra = base * SURCHARGE[flag]
            total += extra
            lines.append([f"{flag.capitalize()} handling, {int(SURCHARGE[flag] * 100)}%", str(_money(extra))])
    return {"status": "priced", "currency": "PHP", "total": str(_money(total)), "lines": lines, "mode_used": mode,
            "mode_assumed": fields.get("mode") is None, "table": RATE_TABLE_VERSION, "valid_days": VALID_DAYS}
