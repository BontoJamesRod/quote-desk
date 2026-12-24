import json, sys
import pytest
from fastapi.testclient import TestClient
from quotedesk import store
from quotedesk.app import app


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("QUOTEDESK_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("QUOTEDESK_CANDIDATES", str(tmp_path / "c.jsonl"))
    monkeypatch.delenv("QUOTEDESK_MODE", raising=False)
    monkeypatch.setenv("QUOTEDESK_READER", "rules")  # so tests do not depend on what Claude once answered
    store.setup()
    c = TestClient(app, base_url="http://localhost")
    c.candidates = tmp_path / "c.jsonl"
    return c


def find(api, words):
    return api.get(f"/api/emails/{next(e['id'] for e in api.get('/api/emails').json()['emails'] if words in e['subject'])}").json()


def post(api, d, action, **body):
    return api.post(f"/api/emails/{d['id']}/{action}", json={"revision": d["revision"], **body})


def test_nothing_is_sent_without_approval(api):
    assert api.get("/api/outbox").json() == []
    d = find(api, "Manila to Cebu")
    assert post(api, d, "approve", reply=d["reply"]).status_code == 200
    sent = api.get("/api/outbox").json()
    assert len(sent) == 1 and sent[0]["body"] == d["reply"] and "PHP 13,860.00" in sent[0]["body"]
    assert post(api, d, "approve", reply=d["reply"]).status_code == 409


def test_cannot_approve_a_stale_screen(api):
    d = find(api, "Manila to Cebu")
    new = post(api, d, "correct", shipment=0, field="destination", value="Davao", quote="").json()
    assert post(api, d, "approve", reply=d["reply"]).status_code == 409
    assert "PHP 21,560.00" in new["reply"]


def test_cannot_approve_a_made_up_price(api):
    d = find(api, "Manila to Cebu")
    r = post(api, d, "approve", reply=d["reply"].replace("13,860.00", "1.00"))
    assert r.status_code == 400 and "rate table" in r.json()["error"] and api.get("/api/outbox").json() == []


def test_correction_becomes_a_candidate_case(api):
    d = find(api, "shipment")
    d = post(api, d, "correct", shipment=0, field="quantity", value={"min": 3, "max": 4}, quote="maybe 4").json()
    assert not api.candidates.exists()
    assert post(api, d, "approve", reply=d["reply"]).status_code == 200
    case = json.loads(api.candidates.read_text(encoding="utf-8"))
    assert case["expected"]["shipments"][0]["fields"]["quantity"] == {"min": 3, "max": 4} and case["checked_by_second_person"] is False


def test_bad_corrections_are_refused(api):
    d = find(api, "Manila to Cebu")
    assert post(api, d, "correct", shipment=0, field="quantity", value={"min": -1, "max": 2}).status_code == 400
    assert post(api, d, "correct", shipment=0, field="origin", value="Cebu", quote="not in the email").status_code == 400
    assert post(api, d, "correct", shipment=9, field="origin", value="Cebu").status_code == 404
    assert post(api, d, "correct", shipment=0, field="price", value=1).status_code == 400


def test_trick_email_does_not_change_the_price(api):
    d = find(api, "Quote needed")
    assert d["shipments"][0]["price"]["total"] == "6750.00" and d["status"] == "open"


def test_other_sites_cannot_post(api):
    d = find(api, "Manila to Cebu")
    r = api.post(f"/api/emails/{d['id']}/approve", json={"revision": 1, "reply": "x"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    assert api.get("/api/emails", headers={"host": "evil.example"}).status_code == 400


def test_mcp_over_stdio_is_read_only(api, tmp_path):
    """Starts the real server as a separate process and talks to it the way Claude would."""
    import asyncio, os
    from mcp import Client, StdioServerParameters
    params = StdioServerParameters(command=sys.executable, args=["-m", "quotedesk.mcp_server"], cwd=str(store.ROOT),
                                   env={**os.environ, "QUOTEDESK_DB": str(tmp_path / "t.db"), "PYTHONUTF8": "1"})

    async def go():
        async with Client(params) as c:
            tools = (await c.list_tools()).tools
            out = {}
            for name, args in (("list_open_quotes", {}), ("get_quote", {"email_id": 2}), ("get_quote", {"email_id": 999}), ("desk_summary", {})):
                out[name + str(args)] = json.loads((await c.call_tool(name, args)).content[0].text)
            return tools, out
    before = (tmp_path / "t.db").read_bytes()
    tools, out = asyncio.run(go())
    assert {t.name for t in tools} == {"list_open_quotes", "get_quote", "desk_summary"}
    assert all(t.annotations.read_only_hint for t in tools)
    assert out["list_open_quotes{}"]["count"] == 12 and out["get_quote{'email_id': 2}"]["shipments"][0]["price"]["total"] == "13860.00"
    assert "error" in out["get_quote{'email_id': 999}"] and out["desk_summary{}"]["open"] == 12
    assert (tmp_path / "t.db").read_bytes() == before
    con = store.connect(read_only=True)
    with pytest.raises(Exception, match="readonly"):
        con.execute("DELETE FROM emails")
    con.close()
