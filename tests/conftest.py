import json, pathlib, sys
import pytest
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def cases():
    """Practice emails only. The hidden set is not used by any test."""
    return [json.loads(x) for x in (ROOT / "evals" / "cases_dev.jsonl").read_text(encoding="utf-8").splitlines()]
