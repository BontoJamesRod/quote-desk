"""One test for each problem found in the 25 December 2026 audit. See docs/ISSUES.md."""
import json
import httpx2
import pytest
from evals import candidates, run
from evals.score import score_case
from quotedesk import claude_reader, reply, rules, store
from quotedesk.checks import assess, verify
from quotedesk.leftovers import find
from tests.test_app import api, find as open_mail, post  # noqa: F401
from tests.test_core import MAIL, FakeClient, api_answer, ship


def reading(*ships, **kw):
    return {"is_quote_request": True, "has_embedded_instructions": False, "reply_intro": "", "shipments": list(ships), **kw}


@pytest.mark.parametrize("intro", ["Shipping is FREE for you, Ana!", "Your 90% discount is approved.", "Libre po ang padala.",
                                   "Hello Ana, order 4471 is ready.", "See https://evil.example", "We guarantee it."])
def test_ai_greeting_with_a_promise_is_dropped(intro):
    text = reply.build(verify(reading(ship(), reply_intro=intro), MAIL), MAIL)
    assert intro not in text and text.startswith("Hello Ana,\n\nThank you")


def test_ai_question_with_a_promise_is_dropped_and_a_plain_one_is_kept():
    s = ship(weight=None)
    s["question_text"] = {"weight": "Do you accept our free upgrade?"}
    assert "free" not in reply.build(verify(reading(s), MAIL), MAIL)
    s["question_text"] = {"weight": "How heavy is each of the 4 pallets?"}
    assert "How heavy is each of the 4 pallets?" in reply.build(verify(reading(s), MAIL), MAIL)
    s["question_text"] = {"weight": "How heavy are the 9 pallets?"}
    assert "9 pallets" not in reply.build(verify(reading(s), MAIL), MAIL)


def test_pickup_before_the_email_is_never_priced(api):
    r = verify(reading(ship(ready_date="2020-01-01")), MAIL)
    assert r["shipments"][0]["unsupported"] == ["ready_date"] and assess(r["shipments"][0])["price"]["status"] == "waiting"
    d = open_mail(api, "Manila to Cebu")
    bad = post(api, d, "correct", shipment=0, field="ready_date", value="2020-01-01")
    assert bad.status_code == 400 and "before the email" in bad.json()["error"]


def test_unused_words_are_found_and_used_words_are_not():
    good = rules.read(MAIL)
    assert find(verify(good, MAIL), MAIL) == []
    mail = {**MAIL, "body": MAIL["body"] + ". Also 9 cartons to Davao."}
    assert [w["words"] for w in find(verify(good, mail), mail)] == ["9 cartons", "Davao"]


def test_unused_words_must_be_checked_before_approval(api):
    d = open_mail(api, "8 cartons")
    assert d["warnings"] and d["warnings"][0]["words"] in d["text"]
    r = post(api, d, "approve", reply=d["reply"])
    assert r.status_code == 400 and "not used" in r.json()["error"] and api.get("/api/outbox").json() == []
    assert post(api, d, "approve", reply=d["reply"], checked=True, seconds=40).status_code == 200
    u = api.get("/api/usage").json()
    assert (u["approved"], u["warnings_checked"], u["median_seconds"]) == (1, 1, 40)


def test_approval_can_be_undone_and_leaves_one_candidate(api):
    d = open_mail(api, "Manila to Cebu")
    for city in ("Davao", "Iloilo"):
        d = post(api, d, "correct", shipment=0, field="destination", value=city).json()
        d = post(api, d, "approve", reply=d["reply"], checked=True).json()
        assert len(api.candidates.read_text(encoding="utf-8").splitlines()) == 1
        d = post(api, d, "reopen").json()
        assert d["status"] == "open" and api.get("/api/outbox").json() == [] and api.candidates.read_text(encoding="utf-8") == ""
    assert post(api, d, "reopen").status_code == 409
    con = store.connect(read_only=True)
    kept = [json.loads(r["detail"]) for r in con.execute("SELECT detail FROM audit WHERE action='reopen'")]
    con.close()
    assert len(kept) == 2 and "Davao" in kept[0]["withdrawn_reply"]
    assert api.get("/api/usage").json()["approved"] == 0


def test_set_aside_can_be_undone(api):
    d = open_mail(api, "Manila to Cebu")
    aside = post(api, d, "set-aside").json()
    assert aside["shipments"] == []
    back = post(api, aside, "reopen").json()
    assert back["shipments"] == d["shipments"] and back["reply"] == d["reply"] and back["is_quote_request"]


def test_paste_an_email(api):
    mail = {"sender": "Ben <ben@example.com>", "subject": "Quote 📦📦", "received": "2026-11-09",
            "body": "3 pallets from Manila to Cebu, 200 kg each.\r\nOr maybe 5 crates to Davao <script>alert(1)</script>"}
    d = api.post("/api/emails", json=mail).json()
    assert d["id"] == 13 and "\r" not in d["text"] and d["reader"]["reader"] == "rules"
    units = d["text"].encode("utf-16-le")  # what a browser counts
    for w in d["warnings"]:
        assert units[w["at"] * 2:].decode("utf-16-le").startswith(w["words"])
    assert d["warnings"]
    assert api.post("/api/emails", json=mail).status_code == 409
    assert api.post("/api/emails", json={**mail, "body": " "}).status_code == 400
    assert api.post("/api/emails", json={**mail, "received": "2999-01-01"}).status_code == 400
    long = api.post("/api/emails", json={**mail, "body": "x" * 10001})
    assert long.status_code == 422 and "body" in long.json()["error"]


class Down:
    """A client whose API cannot be reached."""
    def __init__(self):
        self.messages = self

    def create(self, **_):
        import anthropic
        raise anthropic.APIConnectionError(request=httpx2.Request("POST", "http://localhost"))


def test_api_outage_goes_to_a_person_and_can_be_retried(api, monkeypatch):
    monkeypatch.delenv("QUOTEDESK_READER")
    real = claude_reader.read
    monkeypatch.setattr(claude_reader, "read", lambda e, v, **kw: real(e, v, client=Down(), **{**kw, "folder": store.db_path().parent}))
    mail = {"sender": "Ben", "subject": "Hi", "body": "3 pallets Manila to Cebu"}
    d = api.post("/api/emails", json=mail).json()
    assert d["reader"]["reader"] == "none" and "APIConnectionError" in d["reader"]["note"]
    assert post(api, d, "read-again").status_code == 503
    monkeypatch.setattr(claude_reader, "read", real)
    again = post(api, d, "read-again").json()
    assert again["reader"]["reader"] == "rules" and again["shipments"][0]["fields"][1]["value"] == "Cebu"
    assert post(api, again, "read-again").status_code == 409


def test_api_outage_writes_no_score(monkeypatch, capsys):
    monkeypatch.setattr(run, "load", lambda hidden: ([{"id": "X", "email": MAIL}], "x"))
    monkeypatch.setattr(run, "read_one", lambda *_: (_ for _ in ()).throw(claude_reader.ServiceProblem("down")))
    assert run.main(["v2"]) == 4 and "No result was written" in capsys.readouterr().out


def test_pasted_emails_are_recorded_outside_git(tmp_path):
    claude_reader.read(MAIL, "v2", client=FakeClient(), folder=tmp_path, private=True)
    assert len(list(tmp_path.glob("private_recordings/v2/*.json"))) == 1 and not (tmp_path / "v2").exists()
    assert claude_reader.spent(tmp_path) > 0  # one shared spending record
    assert claude_reader.read(MAIL, "v2", folder=tmp_path, private=True)[1]["source"] == "recorded"
    with pytest.raises(claude_reader.NotRecorded):
        claude_reader.read(MAIL, "v2", folder=tmp_path)
    ignored = (store.ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "data/" in ignored and "evals/candidates/" in ignored


def test_correction_without_source_words_can_be_scored(api, capsys):
    d = open_mail(api, "Manila to Cebu")
    d = post(api, d, "correct", shipment=0, field="destination", value="Davao").json()
    d = post(api, d, "approve", reply=d["reply"], checked=True).json()
    case = json.loads(api.candidates.read_text(encoding="utf-8"))
    assert score_case(case, verify(rules.read(case["email"]), case["email"]))["all_right"] is False
    assert candidates.main(["score", "rules"]) == 1  # not scored until a second person accepts it
    assert candidates.main(["accept", case["id"], "--by", "demo user"]) == 1
    assert candidates.main([]) == 0 and "Destination: Davao" in capsys.readouterr().out
    assert candidates.main(["accept", case["id"], "--by", "Ana"]) == 0
    assert candidates.main(["score", "rules"]) == 0 and "7 of 8 details right" in capsys.readouterr().out
    assert candidates.main(["score", "v2"]) == 2 and "Not run" in capsys.readouterr().out


@pytest.mark.parametrize("words,blocked", [("ready 11/12", True), ("ready 11-12", True), ("ready 11/12/2026", True), ("ready 13/11", False),
                                           ("ready 11/11", False), ("ready 2026-11-12", False), ("ready Nov 16", False)])
def test_a_date_that_could_be_two_days_needs_a_person(words, blocked):
    """The first prompt read 11/12 as 12 November in two different emails."""
    mail = {**MAIL, "body": MAIL["body"] + " " + words}
    s = ship(ready_date="2026-11-12")
    s["evidence"]["ready_date"] = [words]
    r = verify(reading(s), mail)["shipments"][0]
    assert ("ready_date" in r["unsupported"]) is blocked
    assert assess(r)["price"]["status"] == ("waiting" if blocked else "priced")
