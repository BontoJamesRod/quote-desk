"""SQLite storage. Every change is written to an audit log. Nothing here sends real email."""
from __future__ import annotations
import datetime as dt
import json
import os
import pathlib
import sqlite3
from . import claude_reader, rules
from .checks import assess, clean_fields, empty_shipment, verify
from .reply import build, price_problem, show
from .schema import FIELDS, LABELS, full_text, is_empty

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Practice emails shown in the demo inbox. The hidden emails are never shown in the app.
DEMO = ["D07", "D01", "D36", "D13", "D26", "D20", "D30", "D17", "D38", "D35", "D40", "D27"]


class Problem(Exception):
    """A rule stopped the action. The message is shown to the user."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def db_path():
    return pathlib.Path(os.environ.get("QUOTEDESK_DB", ROOT / "data" / "quotedesk.db"))


def candidates_path():
    return pathlib.Path(os.environ.get("QUOTEDESK_CANDIDATES", ROOT / "evals" / "candidates" / "corrections.jsonl"))


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def connect(read_only=False):
    p = db_path()
    if read_only:
        con = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(p, isolation_level=None)
    con.row_factory = sqlite3.Row
    return con


def read_email(email):
    """Claude's reading if there is one, otherwise the no-AI rules. The reader is always named on screen."""
    try:
        reading, meta = claude_reader.read(email, "v2")
        return verify(reading, email), {"reader": "claude", **meta}
    except claude_reader.NotRecorded as e:
        return verify(rules.read(email), email), {"reader": "rules", "note": str(e)}
    except (claude_reader.NeedsPerson, claude_reader.SpendLimit) as e:
        blank = {"is_quote_request": True, "has_embedded_instructions": False, "reply_intro": "", "shipments": [empty_shipment()]}
        return verify(blank, email), {"reader": "none", "note": str(e)}


def setup(reset=False):
    con = connect()
    if reset:
        con.executescript("DROP TABLE IF EXISTS emails; DROP TABLE IF EXISTS outbox; DROP TABLE IF EXISTS audit;")
    con.executescript("""
      CREATE TABLE IF NOT EXISTS emails(id INTEGER PRIMARY KEY, case_id TEXT, email TEXT NOT NULL, original TEXT NOT NULL,
        current TEXT NOT NULL, reader TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', revision INTEGER NOT NULL DEFAULT 1);
      CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, email_id INTEGER UNIQUE REFERENCES emails(id), recipient TEXT,
        subject TEXT, body TEXT, approved_by TEXT, approved_at TEXT);
      CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at TEXT, who TEXT, email_id INTEGER, action TEXT, detail TEXT);""")
    if not con.execute("SELECT 1 FROM emails LIMIT 1").fetchone():
        cases = {c["id"]: c for c in map(json.loads, (ROOT / "evals" / "cases_dev.jsonl").read_text(encoding="utf-8").splitlines())}
        for cid in DEMO:
            email = cases[cid]["email"]
            reading, meta = read_email(email)
            r = json.dumps(reading, ensure_ascii=False)
            con.execute("INSERT INTO emails(case_id,email,original,current,reader) VALUES(?,?,?,?,?)",
                        (cid, json.dumps(email, ensure_ascii=False), r, r, json.dumps(meta)))
    con.close()


def _row(con, eid):
    row = con.execute("SELECT * FROM emails WHERE id=?", (eid,)).fetchone()
    if not row:
        raise Problem("That email does not exist.", 404)
    return row


def attention(reading):
    n = 0
    for s in reading["shipments"]:
        n += len(assess(s)["questions"]) + len(s.get("unsupported", []))
    return n


def summary(row):
    email, cur = json.loads(row["email"]), json.loads(row["current"])
    first = cur["shipments"][0]["fields"] if cur["shipments"] else None
    n = len(cur["shipments"])
    route = f"{first['origin'] or '?'} to {first['destination'] or '?'}" if first else "Not a quote request"
    return {"id": row["id"], "from": email["from"], "subject": email["subject"], "received": email["received"], "status": row["status"],
            "route": route + (f" and {n - 1} more" if n > 1 else ""), "attention": attention(cur), "flagged": cur["has_embedded_instructions"]}


def detail(row, con=None):
    email, cur = json.loads(row["email"]), json.loads(row["current"])
    ships = []
    for s in cur["shipments"]:
        a = assess(s)
        ships.append({"price": a["price"], "fields": [
            {"key": k, "label": LABELS[k], "value": s["fields"][k], "shown": show(k, s["fields"]), "quotes": s["evidence"].get(k, []),
             "conflict": s["conflicts"].get(k), "question": a["questions"].get(k), "unsupported": k in s.get("unsupported", []),
             "corrected": k in s.get("corrected", [])} for k in FIELDS]})
    out = {**summary(row), "text": full_text(email), "subject_length": len(email["subject"]), "revision": row["revision"],
           "reader": json.loads(row["reader"]), "is_quote_request": cur["is_quote_request"], "shipments": ships,
           "reply": build(cur, email) if ships else ""}
    if con is not None and row["status"] == "approved":
        out["sent"] = dict(con.execute("SELECT body,approved_by,approved_at FROM outbox WHERE email_id=?", (row["id"],)).fetchone())
    return out


def _change(eid, revision, who, action, info, fn):
    """Run one change in a transaction. A stale revision is refused, so nobody approves a reply they have not seen."""
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = _row(con, eid)
        if row["status"] != "open":
            raise Problem("This email is already closed.", 409)
        if row["revision"] != revision:
            raise Problem("This email changed since you opened it. Reload it and check again.", 409)
        cur = json.loads(row["current"])
        status = fn(con, row, cur) or "open"
        con.execute("UPDATE emails SET current=?, status=?, revision=revision+1 WHERE id=?", (json.dumps(cur, ensure_ascii=False), status, eid))
        con.execute("INSERT INTO audit(at,who,email_id,action,detail) VALUES(?,?,?,?,?)", (now(), who, eid, action, json.dumps(info, ensure_ascii=False)))
        con.execute("COMMIT")
        return detail(_row(con, eid), con)
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _shipment(cur, i):
    if not 0 <= i < len(cur["shipments"]):
        raise Problem("That shipment does not exist.", 404)
    return cur["shipments"][i]


def correct(eid, revision, shipment, field, value, quote, who):
    if field not in FIELDS:
        raise Problem("Unknown field.")

    def fn(con, row, cur):
        s, text = _shipment(cur, shipment), full_text(json.loads(row["email"]))
        new = clean_fields({**s["fields"], field: value})[field]
        if not is_empty(field, value) and is_empty(field, new):
            raise Problem(f"That is not a valid value for {LABELS[field].lower()}.")
        if quote and quote not in text:
            raise Problem("Those source words are not in the email. Copy them exactly, or leave the box empty.")
        s["fields"][field] = new
        s["conflicts"].pop(field, None)
        s["evidence"].pop(field, None)
        if quote and not is_empty(field, new):
            s["evidence"][field] = [quote]
        s["unsupported"] = [k for k in s.get("unsupported", []) if k != field]  # a person has now vouched for it
        s["corrected"] = sorted({*s.get("corrected", []), field})
    return _change(eid, revision, who, "correct", {"shipment": shipment, "field": field, "value": value, "quote": quote}, fn)


def add_shipment(eid, revision, who):
    def fn(con, row, cur):
        if len(cur["shipments"]) >= 10:
            raise Problem("Ten shipments is the limit for one email.")
        cur["shipments"].append({**empty_shipment(), "unsupported": [], "corrected": ["added"]})
        cur["is_quote_request"] = True
    return _change(eid, revision, who, "add_shipment", {}, fn)


def remove_shipment(eid, revision, shipment, who):
    def fn(con, row, cur):
        _shipment(cur, shipment)
        if len(cur["shipments"]) == 1:
            raise Problem("This is the only shipment. Set the email aside instead.")
        cur["shipments"].pop(shipment)
        cur["removed_shipment"] = True
    return _change(eid, revision, who, "remove_shipment", {"shipment": shipment}, fn)


def _save_candidate(row, cur, who):
    """A corrected email becomes a candidate eval case. It joins the scored set only after a second person checks it."""
    p = candidates_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    case = {"id": f"C-{row['case_id']}-{dt.datetime.now():%Y%m%d%H%M%S}", "category": "staff_correction", "email": json.loads(row["email"]),
            "expected": {"is_quote_request": cur["is_quote_request"], "has_embedded_instructions": cur["has_embedded_instructions"],
                         "shipments": [{k: s[k] for k in ("fields", "evidence", "conflicts")} for s in cur["shipments"]]},
            "corrected_by": who, "corrected_fields": [s.get("corrected", []) for s in cur["shipments"]], "checked_by_second_person": False}
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(case, ensure_ascii=False) + "\n")


def approve(eid, revision, reply_text, who):
    text = reply_text.strip()

    def fn(con, row, cur):
        if not cur["shipments"]:
            raise Problem("There is no shipment to reply about. Set this email aside instead.")
        loose = [LABELS[k].lower() for s in cur["shipments"] for k in s.get("unsupported", [])]
        if loose:
            raise Problem(f"Check these first, they have no source words: {', '.join(loose)}.")
        if not text:
            raise Problem("The reply is empty.")
        bad = price_problem(text, cur)
        if bad:
            raise Problem(bad)
        email = json.loads(row["email"])
        con.execute("INSERT INTO outbox(email_id,recipient,subject,body,approved_by,approved_at) VALUES(?,?,?,?,?,?)",
                    (eid, email["from"], "Re: " + email["subject"], text, who, now()))
        if cur.get("removed_shipment") or any(s.get("corrected") for s in cur["shipments"]):
            _save_candidate(row, cur, who)
        return "approved"
    return _change(eid, revision, who, "approve", {}, fn)


def set_aside(eid, revision, who):
    def fn(con, row, cur):
        if cur["is_quote_request"]:  # the reader called it a request and a person disagreed
            cur["is_quote_request"], cur["shipments"] = False, []
            _save_candidate(row, cur, who)
        return "set_aside"
    return _change(eid, revision, who, "set_aside", {}, fn)


def list_emails(read_only=False):
    con = connect(read_only)
    try:
        return [summary(r) for r in con.execute("SELECT * FROM emails ORDER BY id")]
    finally:
        con.close()


def get_email(eid, read_only=False):
    con = connect(read_only)
    try:
        return detail(_row(con, eid), con)
    finally:
        con.close()


def outbox():
    con = connect()
    try:
        return [dict(r) for r in con.execute("SELECT * FROM outbox ORDER BY id DESC")]
    finally:
        con.close()
