# 2-minute demo

Before you start, run `python -m quotedesk.app --reset` and open the first email.

**0:00 The problem.** *Show the first email.*
"This freight company is invented, but the problem is common. A customer writes 'need 3 pallets to Cebu next week, maybe 4, fragile'.
Someone has to work out what that means, what is missing, and what it costs."

**0:20 Evidence.** *Press J a few times.*
"Every detail shows the exact words it came from. If the words don't support it, staff correct it. Missing details are in pink, and the reply already asks for them."

**0:40 A correction.** *On Quantity, press E. Enter 3 and 4, select "maybe 4" in the email, then save.*
"The reader took 3. The app noticed it never used 'maybe 4', and it won't let me approve until I deal with that. I fix it and link the words. The reply changes at once, and after approval this becomes a candidate test case."

**1:05 Price.** *Open "Quote request Manila to Cebu".*
"The AI never sets a price. Code works it out from a rate table. If I type my own price into the reply, it refuses." *Type "PHP 1" and approve. Show the error, remove the text, and press Esc, then A.*

**1:25 Results.** *Open Results.*
"I set the targets before building. The no-AI version gets 65% of fields right on 20 hidden emails. It does well on clear emails and badly on Tagalog and multiple shipments. Every failure is listed."

**1:45 Honesty.** *Point to "Not run".*
"The two Claude versions are built but not scored, because that needs paid API calls I haven't made. So it says 'Not run'. I'd rather show a gap than a made-up number."

**1:55 Close.**
"First thing next: run both prompts and see if Claude earns its place."
