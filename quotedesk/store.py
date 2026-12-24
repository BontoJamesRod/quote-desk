"""SQLite storage. Every change is written to an audit log. Nothing here sends real email."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import os
import pathlib
import sqlite3
import statistics
from . import claude_reader, rules
from .checks import assess, before_email, clean_fields, date_doubt, empty_shipment, verify
from .leftovers import find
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


def read_email(email, private=False):
    """Claude's reading if there is one, otherwise the no-AI rules. The reader is always named on screen."""
    try:
        if os.environ.get("QUOTEDESK_READER") == "rules":
            raise claude_reader.NotRecorded("The no-AI rules were chosen with QUOTEDESK_READER.")
        try:
            reading, meta = claude_reader.read(email, "v2", private=private)
        except claude_reader.NotRecorded:
            reading, meta = claude_reader.read_agent(email, "v2")
        return verify(reading, email), {"reader": "claude", **meta}
    except claude_reader.NotRecorded as e:
        return verify(rules.read(email), email), {"reader": "rules", "note": str(e)}
    except (claude_reader.NeedsPerson, claude_reader.SpendLimit, claude_reader.ServiceProblem) as e:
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


def must_tick(row):
    """Unused words block approval unless Claude did the reading.

    Measured on the saved readings: with the no-AI rules the warning finds most mistakes. With Claude it fired on 1 of 7 misread
    emails and 63 of 165 correct ones. A box people tick every time is a box nobody reads, so for Claude it is only shown."""
    r = json.loads(row["reader"])
    return r["reader"] != "claude" or r["source"] == "claude_app"  # there the model is unknown, so nothing has been measured


def summary(row):
    email, cur = json.loads(row["email"]), json.loads(row["current"])
    first = cur["shipments"][0]["fields"] if cur["shipments"] else None
    n = len(cur["shipments"])
    route = f"{first['origin'] or '?'} to {first['destination'] or '?'}" if first else "Not a quote request"
    return {"id": row["id"], "from": email["from"], "subject": email["subject"], "received": email["received"], "status": row["status"],
            "route": route + (f" and {n - 1} more" if n > 1 else ""), "attention": attention(cur), "flagged": cur["has_embedded_instructions"],
            "unused": len(find(cur, email)) if row["status"] == "open" and must_tick(row) else 0}


def detail(row, con=None):
    email, cur = json.loads(row["email"]), json.loads(row["current"])
    ships = []
    for s in cur["shipments"]:
        a = assess(s)
        ships.append({"price": a["price"], "fields": [
            {"key": k, "label": LABELS[k], "value": s["fields"][k], "shown": show(k, s["fields"]), "quotes": s["evidence"].get(k, []),
             "conflict": s["conflicts"].get(k), "question": a["questions"].get(k), "unsupported": k in s.get("unsupported", []),
             "doubt": date_doubt(s, email) if k == "ready_date" and k in s.get("unsupported", []) else None,
             "corrected": k in s.get("corrected", [])} for k in FIELDS]})
    text = full_text(email)
    # Browsers count some characters, such as emoji, as two. Positions are sent the way browsers count.
    unused = [{**w, "at": len(text[:w["at"]].encode("utf-16-le")) // 2} for w in find(cur, email)] if row["status"] == "open" else []
    out = {**summary(row), "text": text, "warnings": unused, "must_tick": bool(unused) and must_tick(row), "revision": row["revision"],
           "reader": json.loads(row["reader"]), "is_quote_request": cur["is_quote_request"], "shipments": ships,
           "reply": build(cur, email) if ships else ""}
    if con is not None and row["status"] == "approved":
        out["sent"] = dict(con.execute("SELECT body,approved_by,approved_at FROM outbox WHERE email_id=?", (row["id"],)).fetchone())
    return out


def _change(eid, revision, who, action, info, fn, closed=False):
    """Run one change in a transaction. A stale revision is refused, so nobody approves a reply they have not seen."""
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = _row(con, eid)
        if (row["status"] != "open") != closed:
            raise Problem("This email is still open." if closed else "This email is already closed.", 409)
        if row["revision"] != revision:
            raise Problem("This email changed since you opened it. Reload it and check again.", 409)
        cur = json.loads(row["current"])
        status = fn(con, row, cur) or "open"  # fn may add to info, so the audit log holds what was decided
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
        email = json.loads(row["email"])
        s, text = _shipment(cur, shipment), full_text(email)
        new = clean_fields({**s["fields"], field: value})[field]
        if not is_empty(field, value) and is_empty(field, new):
            raise Problem(f"That is not a valid value for {LABELS[field].lower()}.")
        if field == "ready_date" and before_email(new, email):
            raise Problem(f"That date is before the email arrived ({email['received']}).")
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


def candidate_id(email_json):
    return "C-" + hashlib.sha256(email_json.encode()).hexdigest()[:8]


def _drop_candidate(row):
    """One email gives at most one candidate, the latest decision."""
    p = candidates_path()
    if p.exists():
        lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
        p.write_text("".join(x for x in lines if json.loads(x)["id"] != candidate_id(row["email"])), encoding="utf-8")


def _save_candidate(row, cur, who):
    """A corrected email becomes a candidate eval case. It is scored only after a second person accepts it (evals/candidates.py)."""
    p = candidates_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    _drop_candidate(row)
    case = {"id": candidate_id(row["email"]), "category": "staff_correction", "email": json.loads(row["email"]),
            "expected": {"is_quote_request": cur["is_quote_request"], "has_embedded_instructions": cur["has_embedded_instructions"],
                         "shipments": [{k: s[k] for k in ("fields", "evidence", "conflicts")} for s in cur["shipments"]]},
            "corrected_by": who, "corrected_fields": [s.get("corrected", []) for s in cur["shipments"]], "checked_by_second_person": False}
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(case, ensure_ascii=False) + "\n")


def approve(eid, revision, reply_text, who, checked=False, seconds=None):
    text, info = reply_text.strip(), {"seconds": seconds}

    def fn(con, row, cur):
        if not cur["shipments"]:
            raise Problem("There is no shipment to reply about. Set this email aside instead.")
        loose = [LABELS[k].lower() for s in cur["shipments"] for k in s.get("unsupported", [])]
        if loose:
            raise Problem(f"Check these first, their source words are missing or do not fit: {', '.join(loose)}.")
        if not text:
            raise Problem("The reply is empty.")
        bad = price_problem(text, cur)
        if bad:
            raise Problem(bad)
        email = json.loads(row["email"])
        unused = find(cur, email)
        if unused and must_tick(row) and not checked:
            raise Problem("Some words in the email were not used. Read them, then tick the box to say the details are right.")
        info.update(reader=json.loads(row["reader"])["reader"], warnings_checked=[w["words"] for w in unused] if must_tick(row) else [],
                    reply_edited=text != build(cur, email).strip(),
                    corrected=sorted({k for s in cur["shipments"] for k in s.get("corrected", [])} | ({"removed"} if cur.get("removed_shipment") else set())))
        con.execute("INSERT INTO outbox(email_id,recipient,subject,body,approved_by,approved_at) VALUES(?,?,?,?,?,?)",
                    (eid, email["from"], "Re: " + email["subject"], text, who, now()))
        if cur.get("removed_shipment") or any(s.get("corrected") for s in cur["shipments"]):
            _save_candidate(row, cur, who)
        return "approved"
    return _change(eid, revision, who, "approve", info, fn)


def set_aside(eid, revision, who, seconds=None):
    def fn(con, row, cur):
        if cur["is_quote_request"]:  # the reader called it a request and a person disagreed
            cur["before_set_aside"] = cur["shipments"]
            cur["is_quote_request"], cur["shipments"] = False, []
            _save_candidate(row, cur, who)
        return "set_aside"
    return _change(eid, revision, who, "set_aside", {"seconds": seconds}, fn)


def reopen(eid, revision, who):
    """Undo an approval or a set-aside. The withdrawn reply stays in the audit log."""
    info = {}

    def fn(con, row, cur):
        info["was"] = row["status"]
        if row["status"] == "approved":
            info["withdrawn_reply"] = con.execute("SELECT body FROM outbox WHERE email_id=?", (eid,)).fetchone()["body"]
            con.execute("DELETE FROM outbox WHERE email_id=?", (eid,))
        if "before_set_aside" in cur:
            cur["is_quote_request"], cur["shipments"] = True, cur.pop("before_set_aside")
        _drop_candidate(row)
    return _change(eid, revision, who, "reopen", info, fn, closed=True)


def add_email(sender, subject, body, received, who):
    """Put a pasted email on the desk and read it the same way as the sample ones."""
    email = {"from": sender.strip(), "subject": " ".join(subject.split()), "body": body.replace("\r\n", "\n").strip(), "received": received or dt.date.today().isoformat()}
    if not (email["from"] and email["subject"] and email["body"]):
        raise Problem("Fill in the sender, the subject and the email text.")
    try:
        email["received"] = dt.date.fromisoformat(email["received"]).isoformat()
    except ValueError:
        raise Problem("That is not a valid received date.") from None
    if email["received"] > dt.date.today().isoformat():
        raise Problem("The received date is in the future.")
    raw = json.dumps(email, ensure_ascii=False)
    con = connect()
    try:
        if con.execute("SELECT 1 FROM emails WHERE email=?", (raw,)).fetchone():
            raise Problem("This email is already on the desk.", 409)
        reading, meta = read_email(email, private=True)
        r = json.dumps(reading, ensure_ascii=False)
        eid = con.execute("INSERT INTO emails(email,original,current,reader) VALUES(?,?,?,?)", (raw, r, r, json.dumps(meta))).lastrowid
        con.execute("INSERT INTO audit(at,who,email_id,action,detail) VALUES(?,?,?,?,?)", (now(), who, eid, "add_email", "{}"))
        return detail(_row(con, eid), con)
    finally:
        con.close()


def read_again(eid, revision, who):
    """For emails that could not be read, for example because the API was down."""
    con = connect()
    try:
        row = _row(con, eid)
    finally:
        con.close()
    if json.loads(row["reader"])["reader"] != "none":
        raise Problem("This email has already been read.", 409)
    reading, meta = read_email(json.loads(row["email"]), private=not row["case_id"])
    if meta["reader"] == "none":
        raise Problem(f"Still not readable. {meta['note']}", 503)

    def fn(con, row, cur):
        cur.clear()
        cur.update(reading)
        con.execute("UPDATE emails SET original=?, reader=? WHERE id=?", (json.dumps(reading, ensure_ascii=False), json.dumps(meta), eid))
    return _change(eid, revision, who, "read_again", {}, fn)


def _touched(con, row):
    """True once a person has done anything to the email."""
    return row["status"] != "open" or bool(con.execute(
        "SELECT 1 FROM audit WHERE email_id=? AND action NOT IN ('add_email','read_again','claude_reading')", (row["id"],)).fetchone())


def next_unread():
    """The oldest email Claude has not read and no person has touched."""
    con = connect(read_only=True)
    try:
        rows = [r for r in con.execute("SELECT * FROM emails WHERE status='open' ORDER BY id")
                if json.loads(r["reader"])["reader"] != "claude" and not _touched(con, r)]
        return {"id": rows[0]["id"], "revision": rows[0]["revision"], "email": json.loads(rows[0]["email"]), "waiting": len(rows)} if rows else None
    finally:
        con.close()


def save_reading(eid, revision, data):
    """Store a reading made by the user's own Claude app. A person's work is never replaced."""
    try:
        reading = claude_reader._checked(data)
    except claude_reader.NeedsPerson as e:
        raise Problem(str(e)) from e
    if len(reading["shipments"]) > 10:
        raise Problem("Ten shipments is the limit for one email.")
    if reading["is_quote_request"] and not reading["shipments"]:
        raise Problem("A quote request needs at least one shipment. Leave unknown details empty.")
    dropped = []

    def fn(con, row, cur):
        if _touched(con, row):
            raise Problem("A person has already worked on this email, so the reading was not saved.", 409)
        if json.loads(row["reader"])["reader"] == "claude":
            raise Problem("Claude has already read this email.", 409)
        checked = verify(reading, json.loads(row["email"]))
        dropped.extend(checked["dropped_quotes"])
        cur.clear()
        cur.update(checked)
        meta = {"reader": "claude", "source": "claude_app", "seconds": None, "usd": None, "model": None}
        con.execute("UPDATE emails SET original=?, reader=? WHERE id=?", (json.dumps(checked, ensure_ascii=False), json.dumps(meta), eid))
    return {**_change(eid, revision, "Claude app", "claude_reading", {}, fn), "dropped": [x["quote"] for x in dropped]}


def usage():
    """How the desk is being used, from the audit log. Counts the latest decision on each email."""
    con = connect()
    try:
        log = [{**dict(r), "detail": json.loads(r["detail"])} for r in con.execute("SELECT * FROM audit ORDER BY id")]
        waiting = con.execute("SELECT COUNT(*) n FROM emails WHERE status='open'").fetchone()["n"]
    finally:
        con.close()
    last = {}
    for a in log:
        if a["action"] in ("approve", "set_aside"):
            last[a["email_id"]] = a
        elif a["action"] == "reopen":
            last.pop(a["email_id"], None)
    done = [a["detail"] for a in last.values() if a["action"] == "approve"]
    secs = [d["seconds"] for d in done if d.get("seconds")]
    fields = {}
    for d in done:
        for k in d.get("corrected", []):
            fields[k] = fields.get(k, 0) + 1
    return {"waiting": waiting, "approved": len(done), "set_aside": len(last) - len(done), "reopened": sum(a["action"] == "reopen" for a in log),
            "added": sum(a["action"] == "add_email" for a in log), "approved_unchanged": sum(not d.get("corrected") for d in done),
            "replies_edited": sum(bool(d.get("reply_edited")) for d in done), "warnings_checked": sum(bool(d.get("warnings_checked")) for d in done),
            "timed": len(secs), "median_seconds": statistics.median(secs) if secs else None, "corrected": fields,
            "since": log[0]["at"] if log else None}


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
