"""Measures the unused-details warning. Run: python -m evals.leftover_check [--final]

A good warning fires on misread emails and stays quiet on correctly read ones."""
from __future__ import annotations
import argparse
import datetime as dt
import json
from quotedesk import rules
from quotedesk.checks import verify
from quotedesk.leftovers import find
from evals.run import HERE, load
from evals.score import rate, score_case


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args(argv)
    cases, _ = load(a.final)
    rows = []
    for c in cases:
        r = verify(rules.read(c["email"]), c["email"])
        gold = verify({**c["expected"], "reply_intro": ""}, c["email"])
        rows.append({"id": c["id"], "subject": c["email"]["subject"], "right": score_case(c, r)["all_right"],
                     "warnings": [w["words"] for w in find(r, c["email"])], "warnings_if_read_perfectly": [w["words"] for w in find(gold, c["email"])]})
    bad, good = [r for r in rows if not r["right"]], [r for r in rows if r["right"]]
    out = {"set": "hidden" if a.final else "practice", "run_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
           "misread_warned": rate(sum(bool(r["warnings"]) for r in bad), len(bad)),
           "correct_warned": rate(sum(bool(r["warnings"]) for r in good), len(good)),
           "perfect_reader_warned": rate(sum(bool(r["warnings_if_read_perfectly"]) for r in rows), len(rows)), "rows": rows}
    (HERE / "results" / f"leftovers_{out['set']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.final:
        with open(HERE / "hidden_runs.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"reader": "leftover_check", "run_at": out["run_at"], "misread_warned": out["misread_warned"]["rate"]}) + "\n")
    show = lambda r: f"{r['right']} of {r['of']}"
    print(f"{out['set']}: misread emails warned {show(out['misread_warned'])}; correct ones warned {show(out['correct_warned'])}; "
          f"if every email were read perfectly {show(out['perfect_reader_warned'])}")
    if not a.final:
        for r in rows:
            if not r["right"] and not r["warnings"] or r["right"] and r["warnings"] or r["warnings_if_read_perfectly"]:
                print("  ", r["id"], "right" if r["right"] else "MISREAD", r["subject"], r["warnings"], "| perfect:", r["warnings_if_read_perfectly"])


if __name__ == "__main__":
    main()
