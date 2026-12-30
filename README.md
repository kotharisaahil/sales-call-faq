# Turning sales calls into an FAQ

This project builds an FAQ for sales reps from calls the company already has. It reads the transcripts from HubSpot, finds the questions customers ask, compares what different reps told them, and sends each question to the person who knows the answer. Reps then get one page of approved answers.

I started from what goes wrong when many reps answer the same questions, and worked out which parts a model could do and which needed a person. I tested it on 100 made-up calls that included reps who disagreed, questions nobody could answer, and a policy that changed partway through. The problems this turned up are described where they occurred.

## The problem

A company with a lot of inbound leads has several reps answering the same questions every day. Without an FAQ, each rep learns the answers a little differently, so customers start hearing different things. The company could write one from memory, but the calls show what customers really ask and where reps disagree.

The main test company, Larkfield Payroll, sells payroll software to small businesses. Its customers often ask how long setup takes. The correct answer is two weeks, or four if they are switching from another provider partway through the year. On the calls, some reps say two weeks, some say four weeks for everyone, and one says it depends. A manager who listens to a few calls a week is unlikely to notice, because each answer sounds reasonable by itself.

## How the tools work together

![Call transcripts from HubSpot go to the FAQ tool, which finds each question, groups similar ones, compares the answers and drafts one. Experts check and approve the answers. Approved answers are saved as a HubSpot article for every rep.](docs/how-it-connects.png)

- **HubSpot** holds the calls and their transcripts, and the finished FAQ.
- **The FAQ tool** is a Python program that uses an AI model (OpenAI's `gpt-5.4-mini`) to read and compare the calls.
- **Experts** are the people responsible for each topic, such as the head of sales for pricing or the onboarding lead for setup. Nothing reaches reps until one of them approves it.

## Walking through the system

### 1. Reading the calls

The tool collects the calls it hasn't read yet. For each one, the model lists what the customer asked and what the rep said, and points to the lines in the transcript. The code copies the quotes from those lines, so the model can't invent one.

<img src="docs/hubspot-call.png" width="520" alt="Part of a transcript in HubSpot. Eve asks when employees get paid after she runs payroll. Marcus says two business days later, and next-day after three months." />

*Part of a made-up call, stored in HubSpot with its transcript.*

### 2. Grouping the questions

Customers rarely use the same words. "What am I looking at, cost-wise?" and "What do you charge?" are both filed under "How much does payroll cost?" A question enters the FAQ once it has come up on two calls.

This was the hardest part to get right. The first version created several headings for the same question. A later one split any heading that seemed to cover two questions, and broke "When is support available?" into four. The tool now files each question under an existing heading where one fits. If two headings still look alike, it suggests merging them and a person decides.

### 3. Comparing the answers

The model sorts the answers by what a customer would come away believing. "\$101 for 8 people" and "\$122 for 11 people" follow the same price rule, so they count as the same answer. The first version treated them as a disagreement.

Each question then goes to an expert with one of three labels: same answer, different answers, or no good answer.

### 4. Approving an answer

The expert sees what reps have been saying, edits the draft and approves it. When reps disagree, the draft describes the disagreement and leaves the choice to the expert. The page also lists customers who asked and didn't get an answer, so someone can get back to them.

<img src="docs/review-card.png" width="640" alt="How long does setup take? Different answers, asked in 18 calls. Reps said about two weeks on 10 calls and four weeks on 5. Two customers need a reply. Below is a draft for the onboarding lead to check and a button to approve it." />

*The setup question after the first 40 calls.*

### 5. Giving reps the answers

The approved answers are saved as an article in HubSpot's knowledge base, grouped by topic. Questions without an approved answer are listed at the end with the person to ask. Each update goes to the same article as a draft, and a person publishes it.

<img src="docs/hubspot-faq.jpg" width="560" alt="The FAQ as a HubSpot article, with short questions and answers grouped under Price and contract and Setup and switching. Each topic says who approved the answers and when." />

*The top of the payroll FAQ in HubSpot.*

### 6. Refreshing the FAQ

Most answers rarely change, so the FAQ is mainly built once. It needs a refresh when something does change, such as a price or a product, or when customers start asking about something new.

A refresh reads the calls made since the last one. New questions are added once two customers have asked them. Existing answers are compared with what reps now say. If most calls disagree with an approved answer, and more than one rep is saying so, the tool asks the expert to check it.

In the test, Larkfield changes a policy between the first 40 calls and the next 20. Next-day pay used to be open to every customer, and now it starts after three months. The company would know about its own change, but the FAQ would still show the old answer until someone updated it. The tool flagged it from the six new calls where the question came up. Until the support lead has looked at it, the FAQ tells reps to ask.

<img src="docs/changed-answer.png" width="640" alt="How fast do employees get paid? May have changed. The approved answer says next-day pay is available to every customer. Six new calls say it starts after three months." />

*The approved answer, and the six calls that no longer match it.*

## Testing

The questions and the right conclusions were set first, as an answer key, and the calls were written to match. The tool never sees the key. A separate script compares the two, and also plays the experts by approving the correct answers.

| Calls | Questions filed correctly | Right conclusion |
|---|---:|---:|
| Payroll (60) | 172 of 180 | 12 of 12 |
| Coffee machine rental (20) | 51 of 53 | 8 of 8 |
| Tutoring (20), run three times | 55, 54 and 57 of 57 | 7, 8 and 8 of 9 |

The tutoring row is the fairest one. I had already used the payroll and coffee calls to improve the tool, while the tutoring calls were written after it was finished.

It still makes mistakes. In one run, a rep was asked if a lesson is an hour and said "Just under. Fifty minutes." The tool read that as just under fifty minutes and flagged the rep. The review page shows the original quotes, so an expert can catch this.

These are short, clean, made-up calls. Real ones are longer, people interrupt each other, and transcripts have errors, so I would expect lower scores. [The full results](results) cover all four versions and what changed between them.

## Scaling

**Calls HubSpot records itself.** I loaded the payroll calls into a HubSpot test account and the tool read them back correctly. Transcripts that HubSpot makes from its own recordings were still in private beta for outside tools, so I haven't tested those. The tool would also need to work out which speaker is the rep.

**Finding an answer during a call.** No rep has used the FAQ yet. I would sit with a few of them to see whether they can find an answer while a customer waits. HubSpot's playbooks open next to the customer's record, so a playbook that links to the article may be quicker.

**When to run it again.** I first planned this as a weekly job, but most answers don't change that often. I would run it after a launch or a price change, or about once a quarter, and send each expert a message when a question is waiting for them.

**Starting from an existing FAQ.** The tool builds its own list of questions. For a company that already has an FAQ, I would add a way to load it first, so the calls only show what is missing or out of date.

**Privacy.** Full transcripts go to the AI provider. A company would need to agree to that and tell customers their calls are recorded.

**Knowing if it helps.** At each refresh, I would look at how many questions still get more than one answer and how often reps have to say they'll check.

It suits teams that have enough calls for questions to repeat and no FAQ they trust. A team with a few large deals a year would get little from it.

## Repository

The AI replies from the last run are saved here, so `python3 callfaq.py test payroll coffee tutoring` repeats the test without an API key.

- [Running it and connecting HubSpot](docs/running.md)
- [Results from every version](results)
- [The steps and the instructions given to the model](steps.py)
- [HubSpot connection](hubspot.py)
- [Review page and FAQ](page.py)
- [Made-up payroll calls](calls) and their [answer key](answer-key)
- [Coffee](coffee-test) and [tutoring](tutoring-test) calls
