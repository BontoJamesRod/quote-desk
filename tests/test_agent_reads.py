"""Readings made by Claude Code agents: always labelled, never mixed with API results, never reused for a changed prompt."""
import json
import pytest
from evals import agent_reads, lock_hard, run
from quotedesk import claude_reader, store
from tests.test_core import MAIL, api_answer


def save(folder, **kw):
    prompt = (claude_reader.ROOT / "quotedesk" / "prompts" / "v2.txt").read_bytes()
    body = {"model": "m", "prompt_sha256": claude_reader.hashlib.sha256(prompt).hexdigest(), "answers": {claude_reader.email_key(MAIL): api_answer()}, **kw}
    (folder / "v2_practice.json").write_text(json.dumps(body), encoding="utf-8")


def test_reading_is_labelled_and_has_no_cost_or_time(tmp_path):
    save(tmp_path)
    r, meta = claude_reader.read_agent(MAIL, "v2", tmp_path)
    assert r["shipments"] and meta == {"source": "claude_code", "seconds": None, "usd": None, "model": "m"}


def test_reading_from_another_prompt_or_email_is_not_used(tmp_path):
    save(tmp_path)
    with pytest.raises(claude_reader.NotRecorded):
        claude_reader.read_agent({**MAIL, "body": "other"}, "v2", tmp_path)
    save(tmp_path, prompt_sha256="0")
    with pytest.raises(claude_reader.NotRecorded):
        claude_reader.read_agent(MAIL, "v2", tmp_path)


def test_badly_shaped_reading_goes_to_a_person(tmp_path):
    save(tmp_path, answers={claude_reader.email_key(MAIL): {"shipments": "none"}})
    with pytest.raises(claude_reader.NeedsPerson):
        claude_reader.read_agent(MAIL, "v2", tmp_path)


def test_task_files_hold_every_email_once_and_no_answers(tmp_path, cases):
    agent_reads.make("v1", "practice", tmp_path)
    text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*/task.md"))
    assert all(text.count(f"## {claude_reader.email_key(c['email'])}\n") == 1 for c in cases)
    assert "expected" not in text and not any(c["id"] in text for c in cases)


def test_missing_answers_save_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(claude_reader, "AGENT_READS", tmp_path / "saved")
    assert agent_reads.collect("v1", "practice", tmp_path) == 1 and not (tmp_path / "saved").exists()


def test_saved_scores_match_the_saved_readings(cases):
    """The published practice score can be worked out again from the files in this repo."""
    from evals.score import score_case, summarise
    from quotedesk.checks import verify
    rows = [score_case(c, verify(claude_reader.read_agent(c["email"], "v2")[0], c["email"])) for c in cases]
    saved = json.loads((run.HERE / "results" / "v2_practice.json").read_text(encoding="utf-8"))
    assert summarise(rows)["overall"] == saved["summary"]["overall"] and saved["sources"] == ["claude_code"] and saved["usd_per_email"] is None


def test_demo_inbox_uses_claude_and_says_how(tmp_path, monkeypatch):
    monkeypatch.setenv("QUOTEDESK_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("QUOTEDESK_READER", raising=False)
    monkeypatch.delenv("QUOTEDESK_MODE", raising=False)
    store.setup()
    all_ = [store.get_email(e["id"]) for e in store.list_emails()]
    assert {d["reader"]["source"] for d in all_} == {"claude_code"}
    trick = all_[2]
    assert trick["warnings"] and not trick["must_tick"]  # shown, but Claude's readings are not blocked by it
    sent = store.approve(trick["id"], trick["revision"], trick["reply"], "Ana")
    assert sent["status"] == "approved"
    assert "3 or 4" in all_[0]["reply"] and len(all_[4]["shipments"]) == 3


def test_checker_finds_bad_answers():
    good = {"email": MAIL, "expected": {"is_quote_request": True, "shipments": [
        {"fields": {**dict.fromkeys(claude_reader.FIELDS), "origin": "Manila", "handling": []}, "evidence": {"origin": ["Manila"]}, "conflicts": {}}]}}
    assert lock_hard.problems(good) == []
    good["expected"]["shipments"][0]["evidence"] = {"origin": ["Davao"]}
    assert any("not in the email" in p for p in lock_hard.problems(good))
