# Quote Desk

A customer pilot for a freight company that turns messy emails into quotes.
Claude reads each email, points to the exact words behind every detail, and lists what is missing.
Code sets the price. A person approves every reply.

> **Everything here is invented**: the company (Balintang Freight), customers, emails, rates and baseline.
>
> **Claude has not been scored yet.** That needs paid API calls, and none have been made. The two
> Claude versions are built and marked "Not run". The app currently uses the no-AI reader.

![Review screen](docs/images/review-desktop.png)

## Try it

Needs Python 3.10 or newer. No API key needed. On Windows, use a short folder path such as `C:\quote-desk`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m quotedesk.app
```

Open http://127.0.0.1:8321 and use **Add email** to paste your own. Add `--reset` to the last command to start the demo inbox again.

## Results so far

Run on 25 December 2026. Real runs, invented emails.

| | No AI | First prompt | Improved prompt |
|---|---|---|---|
| Fields right, 42 practice emails | 71.3% (251 of 352) | Not run | Not run |
| Fields right, 20 hidden emails | **65.0%** (104 of 160) | Not run | Not run |
| Emails fully right, hidden | 7 of 20 | Not run | Not run |
| API cost per email | None | Not run | Not run |

On the hidden emails, the no-AI version got 23 of 24 fields right in clear emails, but 5 of 24 in mixed
English and Tagalog and 12 of 32 when one email held several shipments. That gap is the case for trying Claude.
It is not evidence that Claude closes it. Every failure is listed on the Results page.

## How it works

```
email -> reader (Claude or rules) -> checks in code -> price from rate table -> reply -> person approves -> simulated outbox
```

| Rule | How it is enforced |
|---|---|
| Source words are real | Code drops any quote that is not in the email. A value left without one blocks approval |
| Left-out details are noticed | Code marks cities, amounts and dates the reading did not use. Approval waits until a person confirms they read them |
| Prices come only from the table | `quotedesk/rates.py` is the only place a price is made. Replies with any other amount are refused |
| A person approves | Only the approve action writes to the outbox, and it refuses if the email changed since it was opened |
| Emails cannot give orders | Claude gets the email as data and has no tools. Whatever it returns is checked in code |
| Corrections improve the evals | Each corrected, approved email is saved for a second person, who accepts it with `python -m evals.candidates`. Then it can be scored |

The rate table stops invented prices. It does not stop a right price for a **wrong reading**: in the solar panel
sample, the no-AI reader takes 520 kg per pallet as the total and prices it neatly. That is why the source words sit beside each field, and why
the app warns about words it did not use. Every misread email that got a price also got this warning: 9 of 9 practice, 5 of 5 hidden.
It misses some misread emails without a price. See [docs/ISSUES.md](docs/ISSUES.md) for the numbers and their limits.

## Scoring the Claude versions

Uses `claude-opus-5-6` at medium effort for both prompts, so the comparison shows the prompt and not the model.
Prices and API details were checked against the Claude docs on 25 December 2026. Set `ANTHROPIC_API_KEY` as an
environment variable. Never put it in a file here.

```powershell
$env:QUOTEDESK_MODE = "live"
python -m evals.run v1
python -m evals.run v2
python -m evals.run v1 --final
python -m evals.run v2 --final
```

- My estimate is about US$3 to US$4 for all 124 calls, at roughly 3 cents each. This is not a measurement.
- The code stops before a call that could take total spending past US$15.
- Each response is saved in `recordings/`. After that, replay works without a key and costs nothing.
- Run `python -m quotedesk.app --reset` afterwards to load the recorded readings into the demo inbox.

## Ask Claude about open quotes

The MCP server has three read-only tools: list open quotes, show one quote, and count the desk's work.
Start the app once first, then add this to Claude Desktop's config, using your own full paths:

```json
{"mcpServers": {"quote-desk": {
  "command": "C:\\quote-desk\\.venv\\Scripts\\python.exe",
  "args": ["-m", "quotedesk.mcp_server"],
  "env": {"PYTHONPATH": "C:\\quote-desk"}}}}
```

Try: "Which open quotes still need details from the customer?"

## Tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
python tests/browser_check.py
```

54 tests, plus 68 checks in real Microsoft Edge at 1366 and 390 pixels wide. GitHub Actions is set up to run them on each change to `main`. Claude's code path is tested with
a stand-in, so those tests show the plumbing works, not that Claude reads well. The MCP server was tested with
a real MCP client, but not inside Claude Desktop.

## Known limits

- One AI assistant wrote the emails, answers, rules and prompts. **No second person has checked the answers.** The hidden set
  was locked by fingerprint before any reader existed, but it is not an independent test.
- The improved prompt was written from the answer rules, not from the first prompt's failures, because the first prompt has not run.
- The hidden emails have now been used once, for the no-AI version. If anyone tunes a prompt after reading those failures,
  a new hidden set is needed. Each use is logged in `evals/hidden_runs.jsonl`.
- With 20 hidden emails, the likely range around 65.0% is about 57% to 72%, and somewhat wider in truth because fields in one email are related.
- If Claude declines an email, it goes to a person. I left out automatic fallback to another model, so one score always means one model.
- The unused-words warning was written after the hidden results were seen, so its hidden score is a weaker test.
- There is no sign-in, real email, volume pricing or attachment support.

## Files

| Where | What |
|---|---|
| [docs/PILOT_PLAN.md](docs/PILOT_PLAN.md) | Baseline, success measures, scope, first five users |
| [docs/ISSUES.md](docs/ISSUES.md) | What my audit found, what I fixed, what is still open |
| [docs/HANDOVER.md](docs/HANDOVER.md) | One page for the customer |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | 2-minute demo |
| [evals/ANSWER_RULES.md](evals/ANSWER_RULES.md) | How correct answers were decided |
| `quotedesk/` | App, readers, checks, rates, MCP server |
| `evals/` | Emails, scorer, results |
