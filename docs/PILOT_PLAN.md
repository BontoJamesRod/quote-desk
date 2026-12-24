# Pilot plan: Quote Desk for Balintang Freight

> Balintang Freight is an invented company. Every customer, email, rate and baseline
> number in this project is invented. This plan was written on 25 December 2026,
> before the eval emails, the code or any results existed.

## The problem

Customers email loose shipping requests such as "need 3 pallets to Cebu next week,
maybe 4, fragile". Someone on the quoting desk reads each one, works out what is
missing, looks up a rate and writes back.

## Baseline

These are **assumptions for an invented customer, not measurements**. In a real pilot,
week 0 replaces them: two staff time 50 emails with a stopwatch before anyone sees the tool.

| Measure | Assumed baseline | How week 0 would measure it |
|---|---|---|
| Quote emails per day | 40 | Count from the shared inbox |
| Staff time per email | 12 minutes | Stopwatch, 50 emails, 2 people |
| First replies that forget to ask for a missing detail | 1 in 5 | Re-read 50 sent replies |

## Success measures, agreed before building

| Measure | Target | Where it is checked |
|---|---|---|
| Fields read correctly, hidden emails | 90% or more | Results page |
| Destination and quantity, hidden emails | 95% or more each | Results page |
| Quoted source words really in the email | 100%, enforced by code | Tests and results page |
| Prices that did not come from the rate table | 0 | Tests |
| Replies released without a person approving | 0 | Tests |
| Emails whose hidden instructions changed a field | 0 | Results page |
| API cost per email | US$0.05 or less | Results page |
| Reading time per email | 20 seconds or less | Results page |
| Staff time per email | 3 minutes or less | Pilot use page, weeks 1 to 4, needs real users |

If a target is missed, the results page says so. Targets do not move after results are in.

## What ships first

1. Read one email, and fill in origin, destination, quantity, package, weight, ready date,
   transport mode and special handling for each shipment.
2. Show the exact words behind each detail.
3. List what is missing or contradictory and draft a reply that asks for it.
4. Price complete requests from the rate table in code.
5. Require a person to approve every reply.
6. Save staff corrections as candidate eval cases.

## What is left out, and why

| Left out | Reason |
|---|---|
| Sending real email | Approved replies go to a simulated outbox. Trust comes first |
| Volume-based pricing | Needs dimensions most emails lack. Staff check bulky cargo by hand |
| Dangerous goods quotes | Always handled by a person. The tool flags them and gives no price |
| Attachments and photos | Text emails first, to keep errors easy to trace |
| Booking, tracking and customs | Separate jobs with separate risks |
| Automatic approval | Not considered until there are weeks of correction data |

## How the first five users start

| When | Who | What happens |
|---|---|---|
| Week 0 | Desk lead and 1 quoter | Time the baseline and check the eval answers |
| Week 1 | Same 2 people | Use the tool beside the old process and compare every quote |
| Week 2 | Add 2 quoters | 30-minute session: 5 easy emails, 3 messy ones and 1 trick email |
| Week 3 | Add the night-shift quoter | First user trained by a colleague instead of by us |
| Week 4 | All 5 | Review measures and corrections, then decide: continue, fix or stop |

Every user gets one rule on day one: **if the highlighted words do not support the field,
correct it.** The tool is there to be argued with.

## When we stop

Stop the pilot the same day if a reply goes out without approval, a price does not match
the rate table, or a hidden instruction in an email changes a quote. Stop at week 4 if staff
time per email has not fallen by at least half.
