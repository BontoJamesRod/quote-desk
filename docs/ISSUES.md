# Issues found and fixed

I audited my own project on 25 December 2026, after the first version was published. This is what I found.
Each fix has a test in `tests/test_safety.py` or `tests/browser_check.py`, unless noted.

## Fixed

| Severity | Problem | Fix |
|---|---|---|
| High | The no-AI reader misread 22 of 42 practice emails, and 9 of those got a neat price with **no warning** | Code now looks for shipping details the reading left out, marks them in the email, and blocks approval until a person says they were read |
| High | A greeting written by the AI could promise things, such as "shipping is FREE", because only amounts were blocked | Greetings and questions with promises, links or numbers the customer never wrote are replaced by standard wording |
| High | A pickup date years before the email was accepted and priced | Refused when typed by a person. Blocks the price when it comes from a reader |
| High | Recordings and corrections of real customer emails could have been committed to a public repo | Pasted emails are recorded in `data/`, and corrections in `evals/candidates/`. Git ignores both |
| Medium | If the Claude API was down, the app crashed on that email. An answer from the wrong model counted as a reading mistake | The email goes to a person with a "Try reading again" button. A scoring run stops and writes no result |
| Medium | Saved corrections could not be scored, and crashed the scorer if a person gave no source words | `python -m evals.candidates` lists, accepts and scores them. The person who corrected cannot accept |
| Medium | You could only try the 12 sample emails | "Add email" page |
| Medium | An approval or set-aside could not be undone | Undo button. The withdrawn reply stays in the log |
| Medium | Correcting a detail or leaving the email threw away edits to the reply | Edits are kept, and can be brought back after a rewrite |
| Medium | The pilot plan promised a time per email that nothing measured | "Pilot use" page, from the app's own log |
| Low | Likely ranges on the results page showed only on hover | Shown under every score |
| Low | Nothing ran the tests automatically | GitHub Actions runs them on each change |
| Low | Emoji in an email could shift the highlighted words. Shipment titles were announced as page banners | Fixed. The banner change has no test |

## How well the new warning works

`python -m evals.leftover_check`. No-AI reader, real runs.

| | 42 practice emails | 20 hidden emails |
|---|---|---|
| Misread emails that got the warning | 21 of 22 | 10 of 13 |
| Misread **and priced** emails that got it | 9 of 9 | 5 of 5 |
| Correctly read emails that got it anyway | 4 of 20 | 1 of 7 |
| Emails that would get it if every reading were perfect | 5 of 42 | 4 of 20 |

The practice column is a best case, because I tuned the warning on those emails. For the hidden column, I had already
seen the no-AI reader's hidden results when I wrote it, so it is a weaker test than the reading scores.
I ran it once and changed nothing afterwards. A warning also only helps if the person really reads it.

## Second round: Claude's scores changed the design

Claude was then scored through Claude Code agents, on 86 emails with two prompts (172 readings). 7 readings had a mistake.

| Finding | What I changed |
|---|---|
| The warning above is noise with Claude. It fired on 63 of 165 correct readings and 1 of 7 wrong ones. On long emails it fires on nearly everything | It no longer blocks approval of Claude's readings. The words are still shown |
| Claude never misread a stated detail. All 7 emails had a detail filled in that the email left open | Nothing in the prompt. The mistakes left with the improved prompt are arguable, such as whether "a container" means one |
| The first prompt read "11/12" as 12 November in two emails | Code blocks the price for any date that could mean two days. It catches both, with no false alarms in the 172 readings, but I wrote it after seeing them |
| 99% on the first two sets could not show where Claude fails | Added 24 harder emails by separate writers. The no-AI reader fell to 19.2%. Claude still scored 99.4% and 100% |

## Still open

| Problem | What it needs |
|---|---|
| The paid API has never been called, so its cost and speed are unknown | About US$5 by my estimate |
| Claude wrote the emails it is scored on, so the scores probably flatter it | Real customer emails with answers agreed by two staff |
| Nobody but the author has checked the answers | A second person, ideally one who speaks Tagalog |
| The Claude app connector has not been tried inside Claude Desktop | Someone adding it to their own Claude Desktop settings |
| The block on promises is a word list, so a new wording could pass | A person still reads every reply |
| No sign-in, so every action is logged as "Demo user" | The customer's own sign-in system |
| No licence file, so others may look but not reuse | The owner's choice |
