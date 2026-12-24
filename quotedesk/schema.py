"""Shared vocabulary: fields, places and unit conversion. All conversion is done here, never by the AI."""
from __future__ import annotations
import re
import unicodedata

FIELDS = ["origin", "destination", "quantity", "package_type", "weight", "ready_date", "mode", "handling"]
LABELS = {"origin": "Pickup city", "destination": "Destination", "quantity": "Quantity", "package_type": "Package",
          "weight": "Weight", "ready_date": "Ready date", "mode": "Sea or air", "handling": "Special handling"}
PACKAGES = ["pallet", "carton", "crate", "drum", "sack", "container_20ft", "container_40ft"]
UNITS = {"kg": 1.0, "g": 0.001, "lb": 0.45359237, "tonne": 1000.0}
MODES = ["sea", "air"]
HANDLING = ["fragile", "hazardous", "refrigerated"]

PLACES = {
    "Manila": ["manila", "metro manila", "mnl"],
    "Cebu": ["cebu", "cebu city"],
    "Davao": ["davao", "davao city"],
    "Cagayan de Oro": ["cagayan de oro", "cagayan de oro city", "cdo"],
    "Iloilo": ["iloilo", "iloilo city"],
    "Bacolod": ["bacolod", "bacolod city"],
    "General Santos": ["general santos", "general santos city", "gensan"],
    "Zamboanga": ["zamboanga", "zamboanga city"],
    "Singapore": ["singapore", "sg"],
    "Hong Kong": ["hong kong", "hongkong", "hk"],
}
ALIASES = {a: name for name, al in PLACES.items() for a in al}


def norm_place(value):
    """Known city -> its standard name. Unknown places are kept as written, so they are visible, not dropped."""
    if not value:
        return None
    key = unicodedata.normalize("NFKC", str(value)).strip().lower()
    key = re.sub(r"\s+", " ", re.sub(r",.*$", "", key)).strip(" .")
    return ALIASES.get(key, str(value).strip())


def weight_kg(weight, quantity):
    """Return (basis, kg). Per-piece weights become a total when the quantity is one exact number."""
    if not weight or weight.get("value") is None or not weight.get("unit") or not weight.get("basis"):
        return None
    kg = weight["value"] * UNITS[weight["unit"]]
    if weight["basis"] == "total":
        return ("total", round(kg, 3))
    if quantity and quantity["min"] == quantity["max"]:
        return ("total", round(kg * quantity["min"], 3))
    return ("each", round(kg, 3))


def is_empty(field, value):
    return value is None or (field == "handling" and value == [])


def full_text(email):
    return email["subject"] + "\n" + email["body"]
