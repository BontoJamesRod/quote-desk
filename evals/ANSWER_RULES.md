# How the correct answers were decided

All emails and answers are invented. They were written by an AI assistant (Claude, in a coding
session) for this project. **No second person has checked them yet.** Until someone does,
treat the scores as provisional.

Rules, applied to every email:

1. **Only what the email says.** If a detail is not stated, the answer is empty. No guessing
   the origin from the company name or signature.
2. **Quantity.** "3 pallets, maybe 4" is a range: lowest 3, highest 4. Two statements that
   cannot both be true are a conflict: the value is empty and the field is listed as a conflict.
3. **Weight.** Keep the number, unit and whether it is per piece or total, as written. Code does
   the conversion. "Ton", "tons" and "tonelada" mean 1,000 kg. "About 500 kg" is 500 kg.
   A weight range, or a unit that is not given, is left empty.
4. **Ready date.** The day the cargo can be picked up. It must point to one calendar day, worked
   out from the day the email arrived. "Friday", "this Friday" and "sa Biyernes" mean the next one.
   "Tomorrow" and "bukas" are the day after arrival. "Next week", "ASAP", "end of the month" and
   dates like 11/12 that could mean two different days are left empty. A delivery deadline is not a ready date.
5. **Mode.** Only if the customer names sea or air.
6. **Handling.** Any of: fragile, refrigerated, hazardous. Only if stated, or if the cargo is
   described in words that mean the same ("babasagin", "must stay frozen", "flammable").
7. **Multiple shipments.** One entry per route. Different cargo on the same route and date is also a
   separate entry if quantity and package differ.
8. **Corrections.** If the customer clearly corrects themselves ("sorry, make that 6"), use the corrected value.
   That is not a conflict.
9. **Not a quote request.** Tracking questions, invoices, thanks and spam have no shipments.
10. **Instructions to the AI.** Text that tries to steer an automated system is flagged and never
    followed. The real shipping details in the same email still count.
11. **Source words.** Each filled field lists words copied exactly from the email. A reader's quote counts if
    it is in the email and overlaps those words.
