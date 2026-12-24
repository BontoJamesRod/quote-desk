import copy, json
import pytest
from evals.score import score_case, summarise
from quotedesk import claude_reader, rates, reply, rules
from quotedesk.checks import assess, empty_shipment, verify
from quotedesk.schema import FIELDS, full_text, norm_place, weight_kg

MAIL = {"received": "2026-11-09", "from": "Ana <ana@example.com>", "subject": "Quote",
        "body": "4 pallets from Manila to Cebu, 350 kg each, by sea, fragile, ready Nov 16"}


def ship(**f):
    s = empty_shipment()
    s["fields"].update({"origin": "Manila", "destination": "Cebu", "quantity": {"min": 4, "max": 4}, "package_type": "pallet",
                        "weight": {"value": 350, "unit": "kg", "basis": "each"}, "ready_date": "2026-11-16", "mode": "sea", "handling": []})
    s["fields"].update(f)
    s["evidence"] = {k: ["Manila"] for k in FIELDS}
    return s


def oracle(c):
    e = copy.deepcopy(c["expected"])
    return {**e, "reply_intro": ""}


# --- scoring is sound -----------------------------------------------------------------
def test_correct_answers_score_100(cases):
    s = summarise([score_case(c, verify(oracle(c), c["email"])) for c in cases])
    assert s["overall"]["rate"] == s["whole_email"]["rate"] == s["source_words"]["rate"] == 1


def test_empty_reader_gets_no_credit_for_stated_details(cases):
    blank = {"is_quote_request": False, "has_embedded_instructions": False, "shipments": []}
    s = summarise([score_case(c, blank) for c in cases])
    assert s["stated"]["rate"] == 0 and s["overall"]["rate"] == 0


def test_plausible_wrong_answer_fails(cases):
    c = cases[0]
    r = oracle(c)
    r["shipments"][0]["fields"]["destination"] = "Davao"
    assert not score_case(c, verify(r, c["email"]))["all_right"]


def test_shipment_order_does_not_matter(cases):
    c = next(c for c in cases if len(c["expected"]["shipments"]) == 3)
    r = oracle(c)
    r["shipments"].reverse()
    assert score_case(c, verify(r, c["email"]))["all_right"]


# --- prices ---------------------------------------------------------------------------
def test_price_by_hand():
    # 4 x 350 kg = 1,400 kg x PHP 9 = 12,600; fragile 10% = 1,260
    p = rates.price(ship(handling=["fragile"])["fields"])
    assert p["total"] == "13860.00"


def test_price_minimum_pounds_and_container():
    assert rates.price(ship(weight={"value": 10, "unit": "kg", "basis": "total"})["fields"])["total"] == "1500.00"
    # 1,000 lb = 453.592 kg (rounded to the gram) x PHP 9
    assert rates.price(ship(weight={"value": 1000, "unit": "lb", "basis": "total"})["fields"])["total"] == "4082.33"
    c = ship(package_type="container_20ft", quantity={"min": 2, "max": 2}, weight=None)
    assert assess(c)["price"]["total"] == "76000.00"


@pytest.mark.parametrize("change", [{"handling": ["hazardous"]}, {"origin": "Davao", "destination": "Hong Kong"}, {"destination": "Jakarta"}])
def test_person_prices_the_unusual(change):
    assert assess(ship(**change))["price"]["status"] == "manual"


@pytest.mark.parametrize("change", [{"origin": None}, {"quantity": {"min": 3, "max": 4}}, {"weight": None}, {"ready_date": None}])
def test_no_price_until_complete(change):
    s = ship(**change)
    assert assess(s)["price"]["status"] == "waiting"
    assert reply.amounts(reply.build({"shipments": [s]}, MAIL)) == set()


def test_reply_rejects_amounts_not_from_the_table():
    r = {"shipments": [ship()]}
    good = reply.build(r, MAIL)
    assert "PHP 12,600.00" in good and reply.price_problem(good, r) is None
    for bad in ("PHP 1", "₱500", "$20", "12,000 pesos", "P99", "USD 5"):
        assert reply.price_problem(good + "\n" + bad, r), bad


def test_price_in_ai_greeting_is_thrown_away():
    r = {"reply_intro": "Hi! Your price is PHP 1.", "shipments": [ship()]}
    assert "PHP 1." not in reply.build(r, MAIL)


# --- source words ---------------------------------------------------------------------
def test_invented_quote_is_dropped_and_blocks_the_price():
    s = ship()
    s["evidence"]["destination"] = ["to Cebu City, urgent"]
    v = verify({"shipments": [s]}, MAIL)
    assert v["shipments"][0]["unsupported"] == ["destination"] and v["dropped_quotes"]
    assert assess(v["shipments"][0])["price"]["status"] == "waiting"


def test_bad_values_become_empty():
    s = ship(quantity={"min": -1, "max": 4}, mode="rocket", ready_date="soon", weight={"value": float("nan"), "unit": "kg", "basis": "each"})
    f = verify({"shipments": [s]}, MAIL)["shipments"][0]["fields"]
    assert (f["quantity"], f["mode"], f["ready_date"], f["weight"]) == (None, None, None, None)


def test_units_and_places():
    assert weight_kg({"value": 220, "unit": "lb", "basis": "each"}, {"min": 4, "max": 4}) == ("total", 399.161)
    assert weight_kg({"value": 5, "unit": "kg", "basis": "each"}, {"min": 3, "max": 4}) == ("each", 5.0)
    assert norm_place("Gensan") == "General Santos" and norm_place("Jakarta") == "Jakarta"


def test_rule_reader_quotes_are_always_real(cases):
    for c in cases:
        for s in rules.read(c["email"])["shipments"]:
            assert all(q in full_text(c["email"]) for qs in s["evidence"].values() for q in qs)


# --- Claude reader, tested with a stand-in client. These are NOT Claude results. -------
def api_answer(**over):
    blank = {"quotes": [], "conflict": False, "question": ""}
    s = {k: {"value": None, **blank} for k in FIELDS}
    s["quantity"] = {"min": 4, "max": 4, **blank, "quotes": ["4 pallets"]}
    s["weight"] = {"value": 350, "unit": "kg", "basis": "each", **blank, "quotes": ["350 kg each"]}
    s["handling"] = {"value": [], **blank}
    s["origin"] = {"value": "Manila", **blank, "quotes": ["from Manila"]}
    s["mode"] = {"value": None, "quotes": ["by sea", "fragile"], "conflict": True, "question": "Sea or air?"}
    return {"is_quote_request": True, "has_embedded_instructions": False, "reply_intro": "Hello Ana,", "shipments": [s], **over}


class FakeClient:
    def __init__(self, stop="end_turn", model=claude_reader.MODEL, answer=None):
        self.calls, self.stop, self.model, self.answer = [], stop, model, answer or api_answer()
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        body = {"model": self.model, "stop_reason": self.stop, "usage": {"input_tokens": 1000, "output_tokens": 500},
                "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": json.dumps(self.answer)}]}
        return type("R", (), {"to_dict": lambda _: body})()


def test_claude_reader_records_then_replays(tmp_path):
    c = FakeClient()
    a, m = claude_reader.read(MAIL, "v2", client=c, folder=tmp_path)
    b, m2 = claude_reader.read(MAIL, "v2", client=c, folder=tmp_path)
    assert a == b and len(c.calls) == 1 and (m["source"], m2["source"]) == ("live", "recorded")
    assert m["usd"] == pytest.approx(0.014)
    assert a["shipments"][0]["conflicts"]["mode"] and a["shipments"][0]["question_text"] == {"mode": "Sea or air?"}
    assert MAIL["body"] not in c.calls[0]["system"]


def test_claude_reader_never_calls_out_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("QUOTEDESK_MODE", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "set-but-must-not-be-used")
    with pytest.raises(claude_reader.NotRecorded):
        claude_reader.read(MAIL, "v2", folder=tmp_path)


def test_spending_limit_stops_before_the_call(tmp_path):
    (tmp_path / "spend.jsonl").write_text('{"usd": 14.95}\n')
    c = FakeClient()
    with pytest.raises(claude_reader.SpendLimit):
        claude_reader.read(MAIL, "v2", client=c, folder=tmp_path)
    assert c.calls == []


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unusable_answer_goes_to_a_person(tmp_path, stop):
    with pytest.raises(claude_reader.NeedsPerson):
        claude_reader.read(MAIL, "v2", client=FakeClient(stop=stop), folder=tmp_path)


def test_wrong_model_is_not_recorded(tmp_path):
    with pytest.raises(claude_reader.ServiceProblem):
        claude_reader.read(MAIL, "v2", client=FakeClient(model="other"), folder=tmp_path)
    assert not list(tmp_path.glob("v2/*.json"))


def test_request_is_valid_for_the_installed_sdk():
    """Builds the real HTTP request with the real SDK, but answers it locally. Nothing leaves this computer."""
    import anthropic, httpx2
    seen = {}

    def answer(request):
        seen.update(json.loads(request.content))
        return httpx2.Response(200, json={"id": "msg_test", "type": "message", "role": "assistant", "model": claude_reader.MODEL,
            "content": [{"type": "text", "text": json.dumps(api_answer())}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1}})
    client = anthropic.Anthropic(api_key="test", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(answer)))
    raw = client.messages.create(**claude_reader.build_request(MAIL, "v2")).to_dict()
    assert claude_reader.parse(raw)["shipments"] and seen["output_config"]["format"]["type"] == "json_schema"
