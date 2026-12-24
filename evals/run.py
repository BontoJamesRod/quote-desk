"""Score one reader on one email set.

  python -m evals.run rules            practice emails, no AI, free
  python -m evals.run v2               practice emails, from recordings (or the paid API in live mode)
  python -m evals.run rules --final    the 20 hidden emails. Every use is logged in evals/hidden_runs.jsonl
"""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
import pathlib
import statistics
import sys
import time
from quotedesk import claude_reader, rules
from quotedesk.checks import verify
from evals.score import score_case, summarise

HERE = pathlib.Path(__file__).resolve().parent
READERS = ("rules", *claude_reader.VERSIONS)


def load(hidden):
    raw = (HERE / ("cases_hidden.jsonl" if hidden else "cases_dev.jsonl")).read_bytes()
    if hidden and hashlib.sha256(raw).hexdigest() != json.loads((HERE / "hidden_lock.json").read_text(encoding="utf-8"))["sha256"]:
        raise SystemExit("The hidden emails changed after they were locked. Refusing to score them.")
    return [json.loads(x) for x in raw.decode("utf-8").splitlines()], hashlib.sha256(raw).hexdigest()


def reader_hash(reader):
    """Shows whether a reader changed between uses of the hidden set."""
    q = HERE.parent / "quotedesk"
    files = [q / "rules.py"] if reader == "rules" else [q / "claude_reader.py", q / "prompts" / f"{reader}.txt"]
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()


def read_one(reader, email):
    if reader == "rules":
        start = time.perf_counter()
        out = rules.read(email)
        return out, {"source": "computed", "seconds": time.perf_counter() - start, "usd": 0.0}
    return claude_reader.read(email, reader)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reader", choices=READERS)
    ap.add_argument("--final", action="store_true", help="score the hidden emails")
    a = ap.parse_args(argv)
    cases, digest = load(a.final)
    rows, meta, unread = [], [], []
    for c in cases:
        try:
            reading, m = read_one(a.reader, c["email"])
        except claude_reader.NotRecorded as e:
            print(f"Not run: {e}\nNo result was written. See README, 'Scoring the Claude versions'.")
            return 2
        except claude_reader.SpendLimit as e:
            print(f"Stopped: {e}\nNo result was written.")
            return 3
        except claude_reader.ServiceProblem as e:
            print(f"Stopped: {e}\nNo result was written. Responses recorded so far are kept, so running this again continues from here.")
            return 4
        except claude_reader.NeedsPerson as e:
            # An unusable answer is a real failure for staff. It counts as an empty reading and is listed.
            unread.append({"id": c["id"], "reason": str(e)})
            reading, m = {"is_quote_request": False, "has_embedded_instructions": False, "shipments": []}, None
        rows.append({**score_case(c, verify(reading, c["email"])), "email": c["email"]})
        if m:
            meta.append(m)
    secs = [m["seconds"] for m in meta]
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    result = {"reader": a.reader, "set": "hidden" if a.final else "practice", "run_at": now, "cases_sha256": digest,
              "summary": summarise(rows), "unreadable": unread,
              "seconds_per_email": {"median": statistics.median(secs), "slowest": max(secs)} if secs else None,
              "usd_per_email": sum(m["usd"] for m in meta) / len(cases),
              "sources": sorted({m["source"] for m in meta}), "rows": rows}
    out = HERE / "results" / f"{a.reader}_{result['set']}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.final:
        with open(HERE / "hidden_runs.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"reader": a.reader, "run_at": now, "reader_sha256": reader_hash(a.reader), "overall": result["summary"]["overall"]["rate"]}) + "\n")
    s = result["summary"]
    print(f"{a.reader} on {len(cases)} {result['set']} emails: {s['overall']['rate']:.1%} of fields, "
          f"{s['stated']['rate']:.1%} of stated details, {s['whole_email']['right']}/{len(cases)} emails fully right")
    return 0


if __name__ == "__main__":
    sys.exit(main())
