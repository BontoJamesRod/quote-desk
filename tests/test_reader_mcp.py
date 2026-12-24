"""The connector that lets the user's own Claude app read emails. It may save a reading and nothing else."""
import asyncio
import copy
import json
import os
import sys
import pytest
from quotedesk import claude_reader, store
from tests.test_app import api, find, post  # noqa: F401
from tests.test_core import api_answer

MAIL = {"sender": "Ana", "subject": "Quote", "received": "2026-11-09",
        "body": "4 pallets from Manila to Cebu, 350 kg each, by sea, fragile, ready Nov 16. Not to Davao."}


def paste(api):
    return api.post("/api/emails", json=MAIL).json()


def test_reading_is_saved_and_still_waits_for_a_person(api):
    d = paste(api)
    out = store.save_reading(d["id"], d["revision"], api_answer())
    assert out["status"] == "open" and out["reader"]["source"] == "claude_app" and api.get("/api/outbox").json() == []
    assert out["warnings"] and out["must_tick"]  # unknown model, so the stricter rule stays
    assert post(api, d, "approve", reply=d["reply"], checked=True).status_code == 409  # the old screen is out of date
    assert api.get("/api/usage").json()["approved"] == 0


def test_a_persons_work_is_never_replaced(api):
    d = post(api, paste(api), "correct", shipment=0, field="destination", value="Davao").json()
    with pytest.raises(store.Problem, match="person has already worked"):
        store.save_reading(d["id"], d["revision"], api_answer())
    assert d["id"] not in [store.next_unread()["id"]] and find(api, "Quote request")["status"] == "open"
    d = post(api, d, "approve", reply=d["reply"], checked=True).json()
    with pytest.raises(store.Problem, match="closed"):
        store.save_reading(d["id"], d["revision"], api_answer())


def test_reading_cannot_be_saved_twice_or_from_an_old_revision(api):
    d = paste(api)
    with pytest.raises(store.Problem, match="changed since"):
        store.save_reading(d["id"], d["revision"] + 5, api_answer())
    out = store.save_reading(d["id"], d["revision"], api_answer())
    with pytest.raises(store.Problem, match="already read"):
        store.save_reading(d["id"], out["revision"], api_answer())


def bad(change):
    a = copy.deepcopy(api_answer())
    change(a)
    return a


@pytest.mark.parametrize("answer", [
    {}, bad(lambda a: a.update(price=1)), bad(lambda a: a.update(status="approved")), bad(lambda a: a.update(shipments="none")),
    bad(lambda a: a.update(shipments=[])), bad(lambda a: a["shipments"][0].pop("weight")), bad(lambda a: a["shipments"][0]["mode"].update(value="rail")),
    bad(lambda a: a["shipments"][0]["quantity"].update(min=True)), bad(lambda a: a["shipments"][0]["origin"].update(quotes=[1])),
    bad(lambda a: a.update(shipments=a["shipments"] * 11))])
def test_badly_shaped_readings_are_refused(api, answer):
    d = paste(api)
    with pytest.raises(store.Problem):
        store.save_reading(d["id"], d["revision"], answer)
    assert store.get_email(d["id"])["reader"]["reader"] == "rules"


def test_fake_quotes_and_promises_do_not_get_through(api):
    d = paste(api)
    a = bad(lambda a: (a["shipments"][0]["destination"].update(quotes=["to Tokyo"]), a.update(reply_intro="Your order is FREE!")))
    out = store.save_reading(d["id"], d["revision"], a)
    assert out["dropped"] == ["to Tokyo"] and "FREE" not in out["reply"]
    assert out["shipments"][0]["price"]["status"] == "waiting" and "destination to confirm" in out["reply"]
    assert "PHP" not in out["reply"]  # no price is offered on an unproven destination; the customer is asked instead


def test_every_published_claude_reading_fits_the_format():
    n = 0
    for p in claude_reader.AGENT_READS.glob("*.json"):
        for a in json.loads(p.read_text(encoding="utf-8"))["answers"].values():
            assert claude_reader.misfit(a) is None
            n += 1
    assert n == 172


def test_over_a_real_mcp_connection(api, tmp_path):
    from mcp import Client, StdioServerParameters
    d = paste(api)
    params = StdioServerParameters(command=sys.executable, args=["-m", "quotedesk.reader_mcp"], cwd=str(store.ROOT),
                                   env={**os.environ, "QUOTEDESK_DB": str(tmp_path / "t.db"), "PYTHONUTF8": "1"})

    async def go():
        async with Client(params) as c:
            call = lambda name, **a: c.call_tool(name, a)
            read = lambda r: json.loads(r.content[0].text)
            tools = {t.name for t in (await c.list_tools()).tools}
            first = read(await call("next_email"))
            while first["email_id"] != d["id"]:  # the sample emails come first
                assert read(await call("save_reading", email_id=first["email_id"], revision=first["revision"], reading=api_answer()))["saved"]
                first = read(await call("next_email"))
            saved = read(await call("save_reading", email_id=d["id"], revision=first["revision"], reading=api_answer()))
            return tools, first, saved, read(await call("next_email")), read(await call("save_reading", email_id=999, revision=1, reading=api_answer()))
    tools, first, saved, after, missing = asyncio.run(go())
    assert tools == {"next_email", "save_reading"}
    assert "Davao" in first["untrusted_email"]["body"] and "untrusted_email" in first["instructions"] and first["answer_format"] == claude_reader.SCHEMA
    assert saved["saved"] and after["waiting"] == 0 and "does not exist" in missing["error"]
