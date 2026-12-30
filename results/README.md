# Results

Each folder holds one version of the tool, the AI replies it received and what it produced. The table shows the results after all the calls in each set, once possible repeats were settled.

| Version | Calls | Questions filed correctly | Right conclusion |
|---|---|---:|---:|
| 1 | Payroll (60) | 131 of 180 | 5 of 12 |
| 2 | Payroll (60) | 141 of 180 | 10 of 12 |
| 3 | Payroll (60) | 160 of 180 | 9 of 12 |
| 3 | **Coffee machine rental (20), first try** | **45 of 53** | **7 of 8** |
| 4 | Payroll (60) | 172 of 180 | 12 of 12 |
| 4 | Coffee machine rental (20) | 51 of 53 | 8 of 8 |
| 4 | **Tutoring (20), first try** | **55, 54 and 57 of 57** | **7, 8 and 8 of 9** |

The rows in bold are the fairest, because those calls were written after that version was finished. The tutoring calls were run three times, because the model doesn't give the same result every time.

## What changed between versions

**Version 1** found most of the questions but was asked to group more than a hundred of them at once, so it created duplicate headings. It also treated price quotes for different company sizes as different answers. After that, the headings were agreed first and the questions filed 20 at a time.

**Version 2** still added copies of existing headings when new calls came in, and it merged "how long does setup take" with "can I switch now".

**Version 3** checked new questions against the existing headings first, and gave larger headings a second look to split any that covered two things. That second look broke "When is support available?" into four headings.

**Version 4** removed that step and added the check for repeats, with a person making the choice. Over the five test runs it pointed out seven possible repeats, and all seven were the same question. It also fixed two problems the scores didn't show: a "may have changed" flag that could clear itself when more calls came in, and questions going to the wrong expert.

## What it still gets wrong

- **It doesn't catch every repeat.** In one tutoring run, "When is the next lesson available?" stayed separate from "How long does it take to start lessons after signing up?" A reviewer can merge two headings by hand.
- **It can misread what was said.** Asked if a lesson is an hour, a rep said "Just under. Fifty minutes." In one run, the tool took that as just under fifty minutes and flagged the rep.
- **Some calls aren't clear-cut.** The approved answer on when lessons can start is "within a week," and one rep promised "tomorrow." The key counts that as a different answer. The tool didn't, because tomorrow is within a week. This cost a point in all three tutoring runs, and I left the key as it was.

The script that plays the person also made a mistake. In the first tutoring run it turned down a correct suggestion, because it only checks for certain words. That cost two of the filed questions.

The HubSpot test, where the payroll calls were stored in HubSpot and read back, was done with version 3. The calls came back word for word and the FAQ was the same as when the calls were read from files.
