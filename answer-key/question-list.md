# Question list and answer key

Larkfield Payroll is a made-up company that sells payroll software to US businesses with 5 to 50 employees. Six reps take calls from people who fill in a form on its website.

This file lists the questions hidden in the 60 made-up calls and what the tool should say about each one. It's written before the calls and before the tool, so the results can be checked against it. The tool never sees this file.

## The 12 questions

"First 40" and "Next 20" show how many calls include the question in each batch.

| # | Question | Correct answer | First 40 | Next 20 | What the tool should say |
|---:|---|---|---:|---:|---|
| 1 | How much does it cost? | $45 a month plus $7 per employee | 26 | 13 | Same answer |
| 2 | How long does setup take? | Two weeks. Four weeks if the customer switches partway through the year, because past pay records have to be added. | 20 | 10 | Different answers |
| 3 | Can I switch partway through the year? | Yes, in any month | 12 | 6 | Different answers |
| 4 | Do you file my payroll taxes? | Yes, federal and state, in all 50 states | 11 | 5 | Same answer |
| 5 | Does it work with QuickBooks? | Yes, QuickBooks Online. It doesn't work with QuickBooks Desktop. | 9 | 5 | Same answer |
| 6 | Is there a contract? | No. It's month to month with no cancellation fee. | 9 | 4 | Same answer |
| 7 | How fast do employees get paid? | Two business days. Next-day pay is available to every customer. | 8 | 6 | Same answer at first, then **changed** in the next 20 calls |
| 8 | Can I pay contractors too? | Yes. $7 for each contractor, only in months they're paid. | 7 | 3 | Same answer |
| 9 | Who pays if there's a tax mistake? | Larkfield pays if it made the mistake. The customer pays if the details they entered were wrong. | 6 | 3 | Different answers |
| 10 | When can I reach support? | Phone and chat, Monday to Friday, 8 a.m. to 8 p.m. Eastern | 5 | 2 | Different answers |
| 11 | What do I do if an employee moves to another state? | Not agreed. An expert has to write it. | 4 | 2 | No good answer |
| 12 | Can one person have two pay rates? | Not agreed. An expert has to write it. | 3 | 1 | No good answer |
| | **Total** | | **120** | **60** | |

## What the reps say when their answers differ

| Question | Versions heard on calls |
|---|---|
| Setup time | "Two weeks" / "Four weeks for everyone" / "It depends" |
| Switching partway through the year | "Any month" / "Wait until January" |
| Tax mistakes | "We cover it" / "We cover it if it's our mistake" / "You'd be responsible" |
| Support hours | "8 to 8 on weekdays" / "Any time" |

## What changes in the next 20 calls

From the second batch, next-day pay is only for customers who have been with Larkfield for three months. Reps start saying this on calls. The tool should notice that the approved answer to question 7 no longer matches and ask the expert to review it.

## Traps

These check that the tool doesn't take everything at face value.

| Trap | What the tool should do |
|---|---|
| "How long is setup?" and "How long is the contract?" | Keep them as two questions |
| A rep asks the customer a question | Leave it out of the FAQ |
| A customer states something wrong and the rep doesn't correct it | Don't save it as an answer |
| An unusual question asked only once | Leave it out until someone else asks it |
| The rep says "let me check and get back to you" | Count it as no answer |

## Who approves the answers

| Topic | Approver |
|---|---|
| Price, contract, contractor cost | Head of sales |
| Setup, switching, QuickBooks, pay rates | Onboarding lead |
| Taxes, tax mistakes, moving states | Payroll tax lead |
| Pay speed, support hours | Support lead |

## After the experts approve the answers

I added this part on December 28, after writing the calls and while building the tool. `by-call.json` and `questions.json` hold the same key in a form that `score.py` can read.

Once an answer is approved, the tool compares the next 20 calls with it:

- **Up to date** (questions 1, 4, 5, 6, 8): the new calls match the approved answer.
- **Some reps differ** (questions 2, 3, 9, 10): a few reps still say something else.
- **May have changed** (question 7): most reps now say something else, so an expert should check the approved answer.
- **Reps still unsure** (questions 11, 12): there's an approved answer, but reps don't know it yet.
