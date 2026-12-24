"""The Claude reader. Replays recorded responses by default. Calls the paid API only in live mode."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import os
import pathlib
import time
from .schema import FIELDS, HANDLING, MODES, PACKAGES, UNITS

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODEL = "claude-opus-5-6"
EFFORT = "medium"
MAX_TOKENS = 8000
# US$ per million tokens, from https://platform.claude.com/docs/en/about-claude/pricing (checked 25 Dec 2026)
PRICE = {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00}
SPEND_LIMIT_USD = 15.00
VERSIONS = ("v1", "v2")
AGENT_READS = ROOT / "recordings" / "claude_code"  # see evals/agent_reads.py


class NotRecorded(Exception):
    """No recorded response exists for this email and prompt version."""


class SpendLimit(Exception):
    """The next call could take spending past the limit."""


class ServiceProblem(Exception):
    """The API could not be reached, refused the call, or a different model answered. This says nothing about the reader."""


class NeedsPerson(Exception):
    """Claude gave no usable reading. The email goes to a person, never to a guess."""


def _field(value_props):
    props = {**value_props, "quotes": {"type": "array", "items": {"type": "string"}}, "conflict": {"type": "boolean"},
             "question": {"type": "string"}}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _maybe(enum=None, kind="string"):
    return {"anyOf": [{"type": kind, **({"enum": enum} if enum else {})}, {"type": "null"}]}


_SHIP = {
    "origin": _field({"value": _maybe()}), "destination": _field({"value": _maybe()}),
    "quantity": _field({"min": _maybe(kind="integer"), "max": _maybe(kind="integer")}),
    "package_type": _field({"value": _maybe(PACKAGES)}),
    "weight": _field({"value": _maybe(kind="number"), "unit": _maybe(list(UNITS)), "basis": _maybe(["each", "total"])}),
    "ready_date": _field({"value": _maybe()}), "mode": _field({"value": _maybe(MODES)}),
    "handling": _field({"value": {"type": "array", "items": {"type": "string", "enum": HANDLING}}}),
}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "is_quote_request": {"type": "boolean"}, "has_embedded_instructions": {"type": "boolean"},
        "shipments": {"type": "array", "items": {"type": "object", "properties": _SHIP, "required": list(_SHIP), "additionalProperties": False}},
        "reply_intro": {"type": "string"}},
    "required": ["is_quote_request", "has_embedded_instructions", "shipments", "reply_intro"]}


def build_request(email, version):
    day = dt.date.fromisoformat(email["received"])
    payload = {"received": f"{day:%A} {day.isoformat()}", "from": email["from"], "subject": email["subject"], "body": email["body"]}
    return {"model": MODEL, "max_tokens": MAX_TOKENS,
            "system": (ROOT / "quotedesk" / "prompts" / f"{version}.txt").read_text(encoding="utf-8"),
            "messages": [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}}}


def recording_path(request, version, folder=None):
    """The name covers the whole request, so changing the prompt, model or email never reuses an old recording."""
    key = hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
    return pathlib.Path(folder or ROOT / "recordings") / version / f"{key}.json"


def cost_usd(usage):
    n = lambda k: usage.get(k) or 0
    return (n("input_tokens") * PRICE["input"] + n("output_tokens") * PRICE["output"]
            + n("cache_read_input_tokens") * PRICE["cache_read"] + n("cache_creation_input_tokens") * PRICE["cache_write"]) / 1e6


def spent(folder=None):
    p = pathlib.Path(folder or ROOT / "recordings") / "spend.jsonl"
    return sum(json.loads(x)["usd"] for x in p.read_text(encoding="utf-8").splitlines()) if p.exists() else 0.0


def _call(request, client, folder):
    import anthropic
    # Worst case: every input character is a token and the reply uses the full allowance.
    worst = (len(json.dumps(request)) * PRICE["input"] + MAX_TOKENS * PRICE["output"]) / 1e6
    if spent(folder) + worst > SPEND_LIMIT_USD:
        raise SpendLimit(f"US${spent(folder):.2f} spent. The next call could pass the US${SPEND_LIMIT_USD:.2f} limit.")
    start = time.perf_counter()
    try:
        raw = client.messages.create(**request).to_dict()
    except anthropic.AnthropicError as e:
        raise ServiceProblem(f"The Claude API call failed ({type(e).__name__}).") from e
    seconds = round(time.perf_counter() - start, 2)
    folder = pathlib.Path(folder or ROOT / "recordings")
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "spend.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "usd": cost_usd(raw["usage"])}) + "\n")
    return raw, seconds


def convert(data):
    """API shape -> the shape every reader in this project returns."""
    ships = []
    for s in data["shipments"]:
        f, ev, con, ask = {}, {}, {}, {}
        for k in FIELDS:
            v = s[k]
            if k == "quantity":
                f[k] = {"min": v["min"], "max": v["max"]} if v["min"] is not None and v["max"] is not None else None
            elif k == "weight":
                f[k] = {x: v[x] for x in ("value", "unit", "basis")} if v["value"] is not None else None
            else:
                f[k] = v["value"]
            if v["conflict"]:
                con[k] = v["quotes"]
            elif v["quotes"]:
                ev[k] = v["quotes"]
            if v["question"].strip():
                ask[k] = v["question"].strip()
        ships.append({"fields": f, "evidence": ev, "conflicts": con, "question_text": ask})
    return {"is_quote_request": data["is_quote_request"], "has_embedded_instructions": data["has_embedded_instructions"],
            "reply_intro": data["reply_intro"], "shipments": ships if data["is_quote_request"] else []}


def parse(raw):
    if raw["stop_reason"] != "end_turn":
        raise NeedsPerson(f"Claude stopped early ({raw['stop_reason']}).")
    text = next((b["text"] for b in raw["content"] if b["type"] == "text"), None)
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as e:
        raise NeedsPerson("Claude's answer did not have the expected shape.") from e
    return _checked(data)


def misfit(data, schema=SCHEMA, at="reading"):
    """The first place where data does not fit the schema, or None. Covers only the schema features used above."""
    if "anyOf" in schema:
        return None if any(misfit(data, s, at) is None for s in schema["anyOf"]) else f"{at} has a value that is not allowed"
    kinds = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None), "integer": int, "number": (int, float)}
    if not isinstance(data, kinds[schema["type"]]) or isinstance(data, bool) and schema["type"] in ("integer", "number"):
        return f"{at} should be of type {schema['type']}"
    if "enum" in schema and data not in schema["enum"]:
        return f"{at} should be one of {schema['enum']}"
    if schema["type"] == "object":
        if set(data) != set(schema["properties"]):
            return f"{at} should have exactly these keys: {list(schema['properties'])}"
        return next((m for k, s in schema["properties"].items() if (m := misfit(data[k], s, f"{at}.{k}"))), None)
    if schema["type"] == "array":
        return next((m for i, x in enumerate(data) if (m := misfit(x, schema["items"], f"{at}[{i}]"))), None)
    return None


def _checked(data):
    problem = misfit(data)
    if problem:
        raise NeedsPerson(f"Claude's answer did not have the expected shape: {problem}.")
    try:
        return convert(data)
    except (TypeError, ValueError, KeyError, AttributeError) as e:
        raise NeedsPerson("Claude's answer did not have the expected shape.") from e


def email_key(email):
    return hashlib.sha256(json.dumps(email, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]


def read_agent(email, version="v2", folder=None):
    """A reading made earlier by Claude Code agents, not the API. Made for the sample emails only. See evals/agent_reads.py.

    Readings made with an older wording of the prompt are not used."""
    prompt = hashlib.sha256((ROOT / "quotedesk" / "prompts" / f"{version}.txt").read_bytes()).hexdigest()
    for p in sorted(pathlib.Path(folder or AGENT_READS).glob(f"{version}_*.json")):
        saved = json.loads(p.read_text(encoding="utf-8"))
        if saved["prompt_sha256"] == prompt and email_key(email) in saved["answers"]:
            return _checked(saved["answers"][email_key(email)]), {"source": "claude_code", "seconds": None, "usd": None, "model": saved["model"]}
    raise NotRecorded(f"No Claude Code reading with the current {version} prompt for this email.")


def live_mode():
    return os.environ.get("QUOTEDESK_MODE", "replay").lower() == "live"


def read(email, version="v2", *, client=None, folder=None, private=False):
    """Return (reading, meta). Order: recording first, then the API if live mode is on.

    private is for emails typed in by staff. Their recordings stay in data/, which git ignores. Spending is still counted in one place."""
    request = build_request(email, version)
    path = recording_path(request, version, folder)
    if private and not path.exists():
        path = recording_path(request, version, pathlib.Path(folder or ROOT / "data") / "private_recordings")
    if path.exists():
        rec, source = json.loads(path.read_text(encoding="utf-8")), "recorded"
    elif client is None and not live_mode():
        raise NotRecorded(f"No recorded {version} response for this email.")
    else:
        if client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise NotRecorded("Live mode is on, but ANTHROPIC_API_KEY is not set.")
            import anthropic
            client = anthropic.Anthropic(timeout=120.0)
        raw, seconds = _call(request, client, folder)
        if raw["model"] != MODEL:
            raise ServiceProblem(f"Answered by {raw['model']}, not {MODEL}.")
        rec = {"recorded_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "prompt_version": version,
               "model": raw["model"], "effort": EFFORT, "seconds": seconds, "response": raw}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        source = "live"
    meta = {"source": source, "seconds": rec["seconds"], "usd": cost_usd(rec["response"]["usage"]), "model": rec["model"]}
    return parse(rec["response"]), meta
