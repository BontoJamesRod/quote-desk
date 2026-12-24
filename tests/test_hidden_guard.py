import json
import pytest
from evals import run


def test_changed_hidden_file_is_refused(tmp_path, monkeypatch):
    """Uses stand-in files, so the real hidden emails are not opened."""
    (tmp_path / "cases_hidden.jsonl").write_text("{}\n")
    (tmp_path / "hidden_lock.json").write_text(json.dumps({"sha256": "0" * 64}))
    monkeypatch.setattr(run, "HERE", tmp_path)
    with pytest.raises(SystemExit, match="changed after they were locked"):
        run.load("hidden")


def test_unrecorded_claude_version_writes_no_result(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("QUOTEDESK_MODE", raising=False)
    (tmp_path / "cases_dev.jsonl").write_bytes((run.HERE / "cases_dev.jsonl").read_bytes())
    (tmp_path / "results").mkdir()
    monkeypatch.setattr(run, "HERE", tmp_path)
    monkeypatch.setattr(run.claude_reader, "ROOT", tmp_path)
    monkeypatch.setattr(run.claude_reader, "build_request", lambda e, v: {"e": e["subject"], "v": v})
    assert run.main(["v2"]) == 2
    assert not list((tmp_path / "results").iterdir()) and "Not run" in capsys.readouterr().out
