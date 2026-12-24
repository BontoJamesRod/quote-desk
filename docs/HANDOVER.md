# Handover: Quote Desk

For the quoting desk at Balintang Freight (an invented company).

## What it does
Reads a quote email, fills in the shipment details, shows the words each came from, and drafts a reply.
**It never sends anything.** You check it, correct it and approve it. In this pilot, approved replies stay in the app.

## Run it
1. In the project folder, run `.\.venv\Scripts\python.exe -m quotedesk.app`
2. Open http://127.0.0.1:8321
3. Check the highlighted words against each detail. Pink text needs your judgement.
4. Press **E** to correct, **A** to approve, **X** to set aside. Approved by mistake? Open it and press **Undo approval**.
5. Use **Add email** to paste a new one.

## What breaks

| What you see | Why | What to do |
|---|---|---|
| "Read by the simple no-AI rules" | No Claude reading for this email. For pasted emails, ask your connected Claude app to read them | Check everything, above all Tagalog and multi-shipment emails |
| "Could not be read automatically" | Claude declined, was cut off or was offline, or spending reached the limit | Press "Try reading again", or fill in the details by hand |
| "Could mean two different days" | A date like 11/12 | Ask the customer, or save the date again if you are sure |
| "Words in the email were not used" | The reading may have missed something | Read those words. Correct the detail, or tick the box |
| A neat price for the wrong weight or quantity | The email was misread. The table only does the sums | Compare weight and quantity with the email every time |
| "Amount is not from the rate table" | A price was typed into the reply | Remove it, or handle that quote outside the tool |
| "No automatic price" | Hazardous cargo, or no rate for that route | A person prices it |
| "Changed since you opened it" | Someone else edited the email | Reload and check again |

## Look after it
- **Rates** are in `quotedesk/rates.py`. Change them there, update the version name, then run the tests.
- **Corrections**: each week a second person runs `python -m evals.candidates` to check and accept them.
- **Pilot use** shows time per email and the details corrected most.
- **Costs** are logged in `recordings/spend.jsonl`. The app stops at US$15 in total.
- **Customer data**: pasted emails stay in `data/` and corrections in `evals/candidates/`. Git ignores both. In live mode, or when your Claude app reads an email, its text goes to Claude. The chosen model needs 30-day data retention. Agree to this before using real emails.

## Switch it off
Press **Ctrl+C** in its window. To stop only the paid AI, set `QUOTEDESK_MODE` to `replay`. Go back to quoting by hand.

**Switch it off the same day if:**
- a reply reaches a customer without approval
- a price does not match the rate table
- text in an email changes a quote it should not have

**Stop the pilot if** correcting the tool takes longer than quoting by hand, or time per email has not halved by week 4.

## Before real use
Add sign-in (every approval is now logged as "Demo user"), backups of `data/quotedesk.db`, real rates, and a named owner.
