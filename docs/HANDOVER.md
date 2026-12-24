# Handover: Quote Desk

For the quoting desk at Balintang Freight (an invented company).

## What it does
Reads a quote email, fills in the shipment details, shows the words each came from, and drafts a reply.
**It never sends anything.** You check it, correct it and approve it. In this pilot, approved replies stay in the app.

## Run it
1. In the project folder, run `.\.venv\Scripts\python.exe -m quotedesk.app`
2. Open http://127.0.0.1:8321
3. Check the highlighted words against each detail. Pink text needs your judgement.
4. Press **E** to correct, **A** to approve, **X** to set aside.

## What breaks

| What you see | Why | What to do |
|---|---|---|
| "Read by the simple no-AI rules" | No Claude reading for this email | Check everything, above all Tagalog and multi-shipment emails |
| "Could not be read automatically" | Claude declined, was cut off, or spending reached the limit | Fill in the details by hand |
| A neat price for the wrong weight or quantity | The email was misread. The table only does the sums | Compare weight and quantity with the email every time |
| "Amount is not from the rate table" | A price was typed into the reply | Remove it, or handle that quote outside the tool |
| "No automatic price" | Hazardous cargo, or no rate for that route | A person prices it |
| "Changed since you opened it" | Someone else edited the email | Reload and check again |

## Look after it
- **Rates** are in `quotedesk/rates.py`. Change them there, update the version name, then run the tests.
- **Corrections** are saved in `evals/candidates/`. A second person checks them each week before they join the eval set.
- **Costs** are logged in `recordings/spend.jsonl`. The app stops at US$15 in total.
- **Customer data**: in live mode, email text goes to the Claude API. The chosen model needs 30-day data retention. Agree to this before using real emails.

## Switch it off
Press **Ctrl+C** in its window. To stop only the paid AI, set `QUOTEDESK_MODE` to `replay`. Go back to quoting by hand.

**Switch it off the same day if:**
- a reply reaches a customer without approval
- a price does not match the rate table
- text in an email changes a quote it should not have

**Stop the pilot if** correcting the tool takes longer than quoting by hand, or time per email has not halved by week 4.

## Before real use
Add sign-in (every approval is now logged as "Demo user"), backups of `data/quotedesk.db`, real rates, and a named owner.
