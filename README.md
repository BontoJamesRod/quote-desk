# Quote Desk

A customer pilot for a freight company that turns messy emails into quotes.
Claude reads each email, points to the exact words behind every detail, and lists what is missing.
Code sets the price. A person approves every reply.

> **Everything here is invented**: the company (Balintang Freight), customers, emails, rates and baseline.
>
> **How Claude was scored:** by fresh Claude Code agents using this project's prompts, not through the paid API.
> The scores are real, but API cost and speed have not been measured.

![Review screen](docs/images/review-desktop.png)

## Try it

Needs Python 3.10 or newer. No API key needed. On Windows, use a short folder path such as `C:\quote-desk`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m quotedesk.app
```

Open http://127.0.0.1:8321 and use **Add email** to paste your own. Add `--reset` to the last command to start the demo inbox again.

## Results

Run on 25 December 2026. Real runs, invented emails. Share of fields right:

| | No AI | Claude, first prompt | Claude, improved prompt |
|---|---|---|---|
| 42 practice emails | 71.3% (251 of 352) | 99.1% (349 of 352) | 99.4% (350 of 352) |
| 20 hidden emails | **65.0%** (104 of 160) | **99.4%** (159 of 160) | **100%** (160 of 160) |
| 24 harder emails | **19.2%** (69 of 360) | **99.4%** (358 of 360) | **100%** (360 of 360) |
| API cost and speed | None | Not measured | Not measured |

**What I take from this**

- Claude earns its place. Fixed rules cope with tidy emails and collapse on long threads, tables and Tagalog.
- **The improved prompt is not proven better.** It won by one or two fields per set, which could be luck.
- Claude's mistakes were all one kind: filling in something the email left open. The first prompt read "11/12" as 12 November
  in two different emails. Code now stops any date that could mean two days until a person confirms it.
- **Do not read 100% as "never wrong".** Claude also wrote the emails and answers, so real customer emails will be harder.

Every failure is listed on the Results page.

## How it works

```
email -> reader (Claude or rules) -> checks in code -> price from rate table -> reply -> person approves -> simulated outbox
```

| Rule | How it is enforced |
|---|---|
| Source words are real | Code drops any quote that is not in the email. A value left without one blocks approval |
| Left-out details are noticed | Code marks cities, amounts and dates the reading did not use. For the no-AI reader, approval waits until a person has checked them |
| Unclear dates are not guessed | A date like 11/12, or one before the email arrived, blocks the price until a person confirms it |
| Prices come only from the table | `quotedesk/rates.py` is the only place a price is made. Replies with any other amount are refused |
| A person approves | Only the approve action writes to the outbox, and it refuses if the email changed since it was opened |
| Emails cannot give orders | Claude gets the email as data and has no tools. Whatever it returns is checked in code |
| Corrections improve the evals | Each corrected, approved email is saved for a second person, who accepts it with `python -m evals.candidates`. Then it can be scored |

The rate table stops invented prices. It does not stop a right price for a **wrong reading**, which is why the source words sit beside each field.

I first made the unused-words warning block every approval. Then I measured it: with the no-AI reader it caught all 18 misread emails that
got a price, but with Claude it fired on 63 of 165 correct readings and only 1 of 7 wrong ones. A box people tick every time is a box
nobody reads, so for Claude it is now shown without blocking. [docs/ISSUES.md](docs/ISSUES.md) has the numbers.

## Scoring Claude yourself

**Without an API key**, inside Claude Code: `evals/agent_reads.py` writes task files holding the prompt and about seven emails each, with no
answers. A new agent answers each file, then the script saves the readings in `recordings/claude_code/`.

```powershell
python -m evals.run v2 --agents
python -m evals.run v2 --agents --hard
```

This differs from the real app in four ways: several emails share one agent, the agent has its own system prompt, the output format is
requested but not enforced, and effort is not controlled. Each agent used exactly two tools: read its task, write its answers.

**With the paid API**, at `claude-opus-5-6` and medium effort. Prices and API details were checked against the Claude docs on 25 December 2026.
Set `ANTHROPIC_API_KEY` as an environment variable. Never put it in a file here.

```powershell
$env:QUOTEDESK_MODE = "live"
python -m evals.run v1
python -m evals.run v2
python -m evals.run v1 --final
python -m evals.run v2 --final
python -m evals.run v1 --hard
python -m evals.run v2 --hard
```

- My estimate is about US$5 for all 172 calls, at roughly 3 cents each. This is not a measurement.
- API scores replace the Claude Code ones on the Results page. The two are never mixed.
- The code stops before a call that could take total spending past US$15.
- Each response is saved in `recordings/`. After that, replay works without a key and costs nothing.

## Connect your own Claude app

No API key needed. Your Claude app does the reading, within your plan's normal limits. There are two connectors:

| Connector | What it can do |
|---|---|
| `quotedesk.mcp_server` | Look only: list open quotes, show one quote, count the desk's work |
| `quotedesk.reader_mcp` | Read waiting emails and save the reading. **It cannot approve, correct or send anything, and it never replaces a person's work** |

Start the app once first. In Claude Desktop, open Settings, Developer, Edit Config, and add this with your own full paths. Then restart Claude Desktop.

```json
{"mcpServers": {
  "quote-desk": {
    "command": "C:\\quote-desk\\.venv\\Scripts\\python.exe",
    "args": ["-m", "quotedesk.mcp_server"],
    "env": {"PYTHONPATH": "C:\\quote-desk"}},
  "quote-desk-reader": {
    "command": "C:\\quote-desk\\.venv\\Scripts\\python.exe",
    "args": ["-m", "quotedesk.reader_mcp"],
    "env": {"PYTHONPATH": "C:\\quote-desk"}}}}
```

1. Paste an email with **Add email**. The no-AI rules read it first.
2. In Claude, ask: "Read the waiting Quote Desk emails."
3. Back in Quote Desk, press **Check for a Claude reading**, then check and approve it as usual.

I tried this route once, with a fresh Claude Code agent and three new invented emails. It read all three correctly by my own check. On "520 kg for every
pallet", the no-AI rules had priced PHP 4,680; with Claude's reading the rate table gave the right PHP 18,720. Three emails is a trial, not a score.

The email text goes to Claude, so only use emails you are allowed to share. Quote Desk cannot tell which Claude model you used, and the
scores above do not cover this route.

## Tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
python tests/browser_check.py
```

85 tests, plus 81 checks in real Microsoft Edge at 1366 and 390 pixels wide. GitHub Actions runs them on each change to `main`. The paid API path
is tested with a stand-in, so those tests show the plumbing works, not that the API was called. Both connectors were tested with
a real MCP client, but not inside Claude Desktop.

## Known limits

- Claude wrote the emails, answers, rules and prompts, and then read the emails. **No person has checked the answers.** The scores probably flatter Claude.
- The hidden set was locked before any reader existed. The harder set was written by three agents that had not seen this project, and locked
  before any version read it. I reviewed those answers first and changed none. Neither set is fully independent.
- The improved prompt was written from the answer rules, before the first prompt was scored. It was not changed after any result.
- Each prompt has now read every set once. Anyone who tunes a prompt from here needs new hidden emails. Runs are logged in `evals/*_runs.jsonl`.
- An email you paste yourself is read by the no-AI rules until you connect your Claude app or turn on the paid API.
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
| `quotedesk/` | App, readers, checks, rates, two MCP connectors |
| `evals/` | Emails, scorer, results |
