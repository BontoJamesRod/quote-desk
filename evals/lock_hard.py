"""Check the harder emails and lock them, before any reader sees them. Run once: python -m evals.lock_hard FILE..."""
import datetime as dt
import hashlib
import json
import pathlib
import sys
from quotedesk.checks import clean_fields, verify
from quotedesk.schema import FIELDS, PLACES, full_text, is_empty

HERE = pathlib.Path(__file__).resolve().parent


def problems(c):
    """Form only. Whether an answer is right is judged by the person who wrote the email."""
    out, mail, exp = [], c["email"], c["expected"]
    dt.date.fromisoformat(mail["received"])
    if bool(exp["shipments"]) != exp["is_quote_request"]:
        out.append("request flag does not match the shipments")
    for n, s in enumerate(exp["shipments"], 1):
        f = s["fields"]
        if set(f) != set(FIELDS):
            out.append(f"{n}: wrong fields")
            continue
        if clean_fields(f) != {**f, "handling": sorted(f["handling"])}:
            out.append(f"{n}: a value is not allowed: {[k for k in FIELDS if clean_fields(f)[k] != f[k]]}")
        out += [f"{n}: unknown city {f[k]}" for k in ("origin", "destination") if f[k] and f[k] not in PLACES]
        for k in FIELDS:
            filled = not is_empty(k, f[k])
            if filled and not s["evidence"].get(k):
                out.append(f"{n}: {k} has no source words")
            if k in s["conflicts"] and filled:
                out.append(f"{n}: {k} is a conflict but has a value")
        out += [f"{n}: not in the email: {q!r}" for g in ("evidence", "conflicts") for qs in s[g].values() for q in qs if q not in full_text(mail)]
    if verify({**exp, "reply_intro": ""}, mail)["dropped_quotes"]:
        out.append("a quote was dropped")
    return out


if __name__ == "__main__":
    cases, bad = [], 0
    for name in sys.argv[1:]:
        for c in json.loads(pathlib.Path(name).read_text(encoding="utf-8")):
            c = {"id": f"X{len(cases) + 1:02}", **c}
            c["category"] = {"instructions": "embedded_instructions"}.get(c["category"], c["category"])
            for p in problems(c):
                bad += 1
                print(name, c["id"], p)
            cases.append(c)
    if bad:
        sys.exit("Nothing was locked.")
    if (HERE / "hard_lock.json").exists():
        sys.exit("The hard emails are already locked.")
    raw = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases).encode()
    (HERE / "cases_hard.jsonl").write_bytes(raw)
    (HERE / "hard_lock.json").write_text(json.dumps({
        "file": "cases_hard.jsonl", "sha256": hashlib.sha256(raw).hexdigest(), "locked_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": "Written by three separate Claude Code agents that did not see this project. Locked before any reader saw them."}, indent=2) + "\n", encoding="utf-8")
    print(f"Locked {len(cases)} emails.")
