"""Turn staff corrections into scored eval cases. A second person has to accept each one.

  python -m evals.candidates                          list corrections waiting for a check
  python -m evals.candidates accept C-1a2b3c4d --by Ana
  python -m evals.candidates score rules              score a reader on the accepted ones

Files stay in evals/candidates/, which git ignores, because staff emails may hold real customer text.
"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import sys
from quotedesk import claude_reader, rules
from quotedesk.checks import verify
from quotedesk.reply import show
from quotedesk.schema import LABELS
from quotedesk.store import candidates_path
from evals.score import score_case, summarise


def _load(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def accepted_path():
    return candidates_path().parent / "accepted.jsonl"


def describe(c):
    print(f"\n{c['id']}  corrected by {c['corrected_by']}\n  Subject: {c['email']['subject']}\n  " + c["email"]["body"].replace("\n", "\n  "))
    if not c["expected"]["shipments"]:
        print("  Answer: not a quote request")
    for n, s in enumerate(c["expected"]["shipments"], 1):
        print(f"  Answer, shipment {n}:")
        for k, label in LABELS.items():
            said = "contradiction" if k in s["conflicts"] else show(k, s["fields"]) or "not stated"
            print(f"    {label}: {said}" + (f"   from {s['evidence'][k]}" if s["evidence"].get(k) else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("accept")
    a.add_argument("id")
    a.add_argument("--by", required=True, help="name of the second person")
    sub.add_parser("score").add_argument("reader", choices=("rules", *claude_reader.VERSIONS))
    args = ap.parse_args(argv)
    done = _load(accepted_path())
    # A correction that changed after it was accepted has to be checked again.
    same = lambda c, d: c["id"] == d["id"] and c["expected"] == d["expected"]
    waiting = [c for c in _load(candidates_path()) if not any(same(c, d) for d in done)]
    if args.cmd == "accept":
        c = next((c for c in waiting if c["id"] == args.id), None)
        if not c:
            print("No correction with that id is waiting.")
            return 1
        if args.by.strip().lower() == c["corrected_by"].strip().lower() or not args.by.strip():
            print("The person who made the correction cannot also accept it.")
            return 1
        rows = [d for d in done if d["id"] != c["id"]] + [{**c, "checked_by_second_person": True, "checked_by": args.by.strip(),
                                                           "checked_at": dt.datetime.now().astimezone().isoformat(timespec="seconds")}]
        accepted_path().write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"Accepted {c['id']}. {len(rows)} accepted in total.")
        return 0
    if args.cmd == "score":
        if not done:
            print("No accepted corrections to score yet.")
            return 1
        rows = []
        for c in done:
            try:
                reading = rules.read(c["email"]) if args.reader == "rules" else claude_reader.read(c["email"], args.reader, private=True)[0]
            except (claude_reader.NotRecorded, claude_reader.SpendLimit, claude_reader.ServiceProblem) as e:
                print(f"Not run: {e} No score was made.")
                return 2
            except claude_reader.NeedsPerson:
                reading = {"is_quote_request": False, "has_embedded_instructions": False, "shipments": []}
            rows.append(score_case(c, verify(reading, c["email"])))
        s = summarise(rows)
        pct = f"{s['overall']['right']} of {s['overall']['of']} details right, " if s["overall"]["of"] else ""
        print(f"{args.reader} on {len(rows)} accepted corrections: {pct}{s['whole_email']['right']} of {len(rows)} emails fully right.")
        print("These emails were chosen because a reader got them wrong, so this score is lower than everyday accuracy.")
        return 0
    print(f"{len(waiting)} waiting for a second person, {len(done)} accepted.")
    for c in waiting:
        describe(c)
    return 0


if __name__ == "__main__":
    sys.exit(main())
