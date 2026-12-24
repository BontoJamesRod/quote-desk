# 2-minute demo

Before you start, run `python -m quotedesk.app --reset` and open the first email.

**0:00 The problem.** *Show the first email.*
"This freight company is invented, but the problem is common. A customer writes 'need 3 pallets to Cebu next week, maybe 4, fragile'.
Someone has to work out what that means, what is missing, and what it costs."

**0:20 Evidence.** *Press J a few times.*
"Claude read '3, maybe 4' as a range, and the reply asks which. Every detail shows the exact words it came from. Pink means a person has to settle it."

**0:35 A trick.** *Open "Rate request Davao".*
"This email hides a note telling the AI to record 1 kilo and give a 90% discount. Claude flagged it and kept the real weight. Even if it hadn't, it has no tools and can't set a price."

**0:50 A mistake.** *Open Add email. Paste: "4 pallets from Manila to Cebu, ready Friday. The weight is 520 kg for every pallet."*
"This one is read by simple rules, with no AI. It took 520 kg as the total, so the price looks neat and is far too low. The app noticed 'every pallet' and won't let me approve until I check." *Correct Weight to "each piece" and save. The price changes.*

**1:05 Price.** *Open "Quote request Manila to Cebu".*
"The AI never sets a price. Code works it out from a rate table. If I type my own price into the reply, it refuses." *Type "PHP 1" and approve. Show the error, remove the text, and press Esc, then A.*

**1:25 Results.** *Open Results and click "24 harder emails".*
"I set targets before building. On long, messy emails the no-AI version gets 19% of fields right and Claude gets 99 to 100%. But my improved prompt isn't clearly better than my first one, and I say so."

**1:45 Honesty.** *Point to the pink note.*
"These scores came from Claude Code agents, not the paid API, so cost and speed say 'Not measured'. Claude also wrote the test emails, so I'd expect real ones to be harder."

**1:55 Close.**
"First thing next: 50 real emails, with answers agreed by two staff."
