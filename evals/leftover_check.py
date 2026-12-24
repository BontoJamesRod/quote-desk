"""Measures the unused-details warning. Run: python -m evals.leftover_check [rules|v1|v2] [--final | --hard]

A good warning fires on misread emails and stays quiet on correctly read ones."""
from __future__ import annotations
import argparse
import datetime as dt
import json
from quotedesk import claude_reader
from quotedesk.checks import verify
from quotedesk.leftovers import find
from evals.run import HERE, load, read_one
from evals.score import rate, score_case


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("reader", nargs="?", default="rules", choices=("rules", *claude_reader.VERSIONS))
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--final", action="store_true")
    group.add_argument("--hard", action="store_true")
    a = ap.parse_args(argv)
    which = "hidden" if a.final else "hard" if a.hard else "practice"
    cases, _ = load(which)
    rows = []
    for c in cases:
        r = verify(read_one(a.reader, c["email"], agents=True)[0], c["email"])
        gold = verify({**c["expected"], "reply_intro": ""}, c["email"])
        rows.append({"id": c["id"], "subject": c["email"]["subject"], "right": score_case(c, r)["all_right"],
                     "warnings": [w["words"] for w in find(r, c["email"])], "warnings_if_read_perfectly": [w["words"] for w in find(gold, c["email"])]})
    bad, good = [r for r in rows if not r["right"]], [r for r in rows if r["right"]]
    out = {"reader": a.reader, "set": which, "run_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
           "misread_warned": rate(sum(bool(r["warnings"]) for r in bad), len(bad)),
           "correct_warned": rate(sum(bool(r["warnings"]) for r in good), len(good)),
           "perfect_reader_warned": rate(sum(bool(r["warnings_if_read_perfectly"]) for r in rows), len(rows)), "rows": rows}
    (HERE / "results" / f"leftovers_{a.reader}_{out['set']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    if which != "practice":
        with open(HERE / f"{which}_runs.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"reader": f"leftover_check on {a.reader}", "run_at": out["run_at"], "misread_warned": out["misread_warned"]["rate"]}) + "\n")
    show = lambda r: f"{r['right']} of {r['of']}"
    print(f"{a.reader}, {out['set']}: misread emails warned {show(out['misread_warned'])}; correct ones warned {show(out['correct_warned'])}; "
          f"if every email were read perfectly {show(out['perfect_reader_warned'])}")
    if which == "practice":
        for r in rows:
            if not r["right"] and not r["warnings"] or r["right"] and r["warnings"] or r["warnings_if_read_perfectly"]:
                print("  ", r["id"], "right" if r["right"] else "MISREAD", r["subject"], r["warnings"], "| perfect:", r["warnings_if_read_perfectly"])


if __name__ == "__main__":
    main()
